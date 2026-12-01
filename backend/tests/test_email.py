import smtplib
from email.message import EmailMessage
from pathlib import Path
from ssl import SSLContext

import pytest

from backend.app.tools.outreach import SMTPEmail


def test_smtp_uses_tls_and_does_not_send_a_second_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    for field, value in {"HOST": "smtp.example.com", "USERNAME": "sender",
                         "PASSWORD": "credential", "FROM": "scout@example.com",
                         "SECURITY": "starttls", "PORT": "587"}.items():
        monkeypatch.setenv(f"SMTP_{field}", value)

    steps = []

    class Transport:
        def __init__(self, host: str, port: int, timeout: int) -> None:
            assert (host, port, timeout) == ("smtp.example.com", 587, 15)

        def starttls(self, context: SSLContext) -> None:
            assert context.check_hostname
            steps.append("tls")

        def login(self, username: str, password: str) -> None:
            assert (username, password) == ("sender", "credential")
            steps.append("login")

        def send_message(self, message: EmailMessage, from_addr: str, to_addrs: list[str]) -> None:
            assert from_addr == "scout@example.com" and to_addrs == ["agent@example.org"]
            assert message["Subject"] == "Scouting outreach"
            assert message.get_payload() == "Approved body\n"
            steps.append("send")

        def close(self) -> None:
            steps.append("close")

    monkeypatch.setattr(smtplib, "SMTP", Transport)
    database = tmp_path / "mail.sqlite"
    args = ("run:player", "agent@example.org", "Scouting outreach", "Approved body")
    receipt = SMTPEmail(database).send(*args)
    assert SMTPEmail(database).send(*args) == receipt
    assert steps == ["tls", "login", "send", "close"]
