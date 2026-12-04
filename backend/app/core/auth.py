"""Local accounts, hashed session tokens, and AuctionForge workspace roles."""

import argparse
import getpass
import hashlib
import hmac
import os
import re
import secrets
import time
from pathlib import Path
from typing import Literal, get_args

from pydantic import BaseModel

from backend.app.data.store import ROOT, connect

Role = Literal["viewer", "analyst", "approver"]
LEVEL: dict[Role, int] = {"viewer": 0, "analyst": 1, "approver": 2}
COOKIE = "auctionforge_session"
SESSION_SECONDS = 8 * 60 * 60
FAILURE_WINDOW = 300


class User(BaseModel):
    username: str
    role: Role

    def allows(self, role: Role) -> bool:
        return LEVEL[self.role] >= LEVEL[role]


class LoginThrottled(ValueError):
    pass


def account_path(root: Path | None = None) -> Path:
    return (root or Path(os.getenv("VAR_DIR", str(ROOT / "var")))) / "auth.sqlite"


def password_hash(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=32768, r=8, p=1, maxmem=64 << 20)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


class Accounts:
    def __init__(self, path: Path) -> None:
        self.path = path

    def setup(self) -> None:
        with connect(self.path) as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS users(
                    username TEXT PRIMARY KEY, role TEXT NOT NULL, salt BLOB NOT NULL,
                    password BLOB NOT NULL, enabled INTEGER NOT NULL DEFAULT 1
                );
                CREATE TABLE IF NOT EXISTS sessions(
                    token TEXT PRIMARY KEY, username TEXT NOT NULL, expires INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS login_failures(
                    username TEXT PRIMARY KEY, attempts INTEGER NOT NULL, expires INTEGER NOT NULL
                );
            """)

    def upsert(self, username: str, role: Role, password: str) -> None:
        user = User(username=username.strip().lower(), role=role)
        if not re.fullmatch(r"[a-z0-9][a-z0-9_.@+-]{0,79}", user.username):
            raise ValueError("Enter a username with 1 to 80 letters, digits or email characters")
        if not 12 <= len(password) <= 256:
            raise ValueError("Use a password between 12 and 256 characters")
        salt = secrets.token_bytes(16)
        hashed = password_hash(password, salt)
        with connect(self.path) as db:
            db.execute("""
                INSERT INTO users VALUES (?,?,?,?,1) ON CONFLICT(username) DO UPDATE SET
                role=excluded.role, salt=excluded.salt, password=excluded.password, enabled=1
            """, (user.username, user.role, salt, hashed))
            db.execute("DELETE FROM sessions WHERE username=?", (user.username,))
            db.execute("DELETE FROM login_failures WHERE username=?", (user.username,))

    def disable(self, username: str) -> bool:
        username = username.strip().lower()
        with connect(self.path) as db:
            updated = db.execute("UPDATE users SET enabled=0 WHERE username=?", (username,)).rowcount
            db.execute("DELETE FROM sessions WHERE username=?", (username,))
        return bool(updated)

    def login(self, username: str, password: str) -> tuple[User, str] | None:
        username = username.strip().lower()
        now = int(time.time())
        with connect(self.path) as db:
            failure = db.execute("SELECT attempts, expires FROM login_failures WHERE username=?",
                                 (username,)).fetchone()
            row = db.execute("SELECT * FROM users WHERE username=? AND enabled=1", (username,)).fetchone()
        if failure and failure["attempts"] >= 8 and failure["expires"] > now:
            raise LoginThrottled("Too many sign-in attempts. Try again in a few minutes.")
        hashed = password_hash(password, row["salt"] if row else bytes(16))
        if not row or not hmac.compare_digest(hashed, row["password"]):
            with connect(self.path) as db:
                db.execute("DELETE FROM login_failures WHERE expires<=?", (now,))
                db.execute("""
                    INSERT INTO login_failures VALUES (?,1,?) ON CONFLICT(username)
                    DO UPDATE SET attempts=attempts+1
                """, (username, now + FAILURE_WINDOW))
            return None
        token = secrets.token_urlsafe(32)
        with connect(self.path) as db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT password FROM users WHERE username=? AND enabled=1",
                                 (username,)).fetchone()
            if not current or not hmac.compare_digest(hashed, current["password"]):
                return None
            db.execute("DELETE FROM login_failures WHERE username=?", (username,))
            db.execute("DELETE FROM sessions WHERE expires<=?", (now,))
            db.execute("INSERT INTO sessions VALUES (?,?,?)", (token_hash(token), username, now + SESSION_SECONDS))
        return User(username=username, role=row["role"]), token

    def identify(self, token: str) -> User | None:
        if not token or len(token) > 128:
            return None
        with connect(self.path) as db:
            row = db.execute("""
                SELECT users.username, users.role FROM sessions JOIN users USING(username)
                WHERE sessions.token=? AND sessions.expires>? AND users.enabled=1
            """, (token_hash(token), int(time.time()))).fetchone()
        return User(username=row["username"], role=row["role"]) if row else None

    def logout(self, token: str) -> None:
        if token and len(token) <= 128:
            with connect(self.path) as db:
                db.execute("DELETE FROM sessions WHERE token=?", (token_hash(token),))


def main() -> None:
    parser = argparse.ArgumentParser(description="Manage AuctionForge accounts")
    actions = parser.add_subparsers(dest="action", required=True)
    add = actions.add_parser("upsert", help="Create an account or reset its password and role")
    add.add_argument("username")
    add.add_argument("--role", required=True, choices=get_args(Role))
    disable = actions.add_parser("disable", help="Disable an account and revoke all of its sessions")
    disable.add_argument("username")
    args = parser.parse_args()
    accounts = Accounts(account_path())
    accounts.setup()
    try:
        if args.action == "upsert":
            password = getpass.getpass("Password: ")
            if not hmac.compare_digest(password.encode(), getpass.getpass("Confirm password: ").encode()):
                raise ValueError("Passwords do not match")
            accounts.upsert(args.username, args.role, password)
            print(f"Account saved with role {args.role}")
        elif accounts.disable(args.username):
            print("Account disabled")
        else:
            raise ValueError("Account not found")
    except ValueError as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
