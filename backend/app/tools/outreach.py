"""Send explicitly approved outreach over authenticated TLS SMTP."""

import os
import smtplib
import ssl
from email.errors import MessageError
from email.headerregistry import Address
from email.message import EmailMessage
from hashlib import sha256
from pathlib import Path
from typing import Protocol

from backend.app.data.store import connect


def email_address(value: str) -> str:
    value = value.strip()
    if not value.isascii() or len(value) > 254:
        raise ValueError("Enter one email address")
    try:
        address = Address(addr_spec=value)
    except MessageError as exc:
        raise ValueError("Enter one email address") from exc
    if not address.username or "." not in address.domain:
        raise ValueError("Enter one email address")
    return address.addr_spec


class EmailTool(Protocol):
    def send(self, key: str, recipient: str, subject: str, body: str) -> str: ...


class SMTPEmail:
    def __init__(self, database: Path) -> None:
        self.database = database
        required = ("SMTP_HOST", "SMTP_USERNAME", "SMTP_PASSWORD", "SMTP_FROM")
        missing = [key for key in required if not os.getenv(key)]
        if missing:
            raise ValueError(f"Set email settings: {', '.join(missing)}")
        self.host, self.username, self.password, sender = (os.environ[key] for key in required)
        try:
            self.sender = email_address(sender)
        except ValueError:
            raise ValueError("SMTP_FROM must contain one valid sender address") from None
        self.security = os.getenv("SMTP_SECURITY", "starttls")
        if self.security not in {"starttls", "ssl"}:
            raise ValueError("SMTP_SECURITY must be starttls or ssl")
        try:
            self.port = int(os.getenv("SMTP_PORT", "465" if self.security == "ssl" else "587"))
        except ValueError:
            raise ValueError("SMTP_PORT must be an integer") from None
        if not 1 <= self.port <= 65535:
            raise ValueError("SMTP_PORT is outside the valid port range")

    def send(self, key: str, recipient: str, subject: str, body: str) -> str:
        message = EmailMessage()
        message["From"] = self.sender
        message["To"] = email_address(recipient)
        message["Subject"] = subject
        message_id = f"<{sha256(key.encode()).hexdigest()}@{self.sender.rsplit('@', 1)[1]}>"
        message["Message-ID"] = message_id
        message.set_content(body)

        with connect(self.database) as db:
            db.execute("CREATE TABLE IF NOT EXISTS email_delivery(id TEXT PRIMARY KEY, accepted INTEGER)")
            cursor = db.execute("INSERT OR IGNORE INTO email_delivery VALUES (?,0)", (message_id,))
            if not cursor.rowcount:
                prior = db.execute("SELECT accepted FROM email_delivery WHERE id=?", (message_id,))
                if prior.fetchone()[0]:
                    return message_id
                raise RuntimeError("A previous attempt exists. Check your mail provider before sending again.")

        context = ssl.create_default_context()
        client = (smtplib.SMTP_SSL(self.host, self.port, timeout=15, context=context)
                  if self.security == "ssl" else smtplib.SMTP(self.host, self.port, timeout=15))
        try:
            if self.security == "starttls":
                client.starttls(context=context)
            client.login(self.username, self.password)
            client.send_message(message, from_addr=self.sender, to_addrs=[recipient])
            with connect(self.database) as db:
                db.execute("UPDATE email_delivery SET accepted=1 WHERE id=?", (message_id,))
        finally:
            client.close()
        return message_id
