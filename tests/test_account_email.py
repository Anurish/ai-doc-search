from unittest.mock import MagicMock

import smtplib

import pytest
from pydantic import SecretStr

from app.core.account_email import EMAIL_ACTIONS, deliver_email
from app.core.config import get_settings


@pytest.mark.parametrize("security", ["starttls", "tls"])
def test_smtp_delivery_uses_encryption_and_sends_the_link(monkeypatch, security):
    settings = get_settings()
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "smtp_security", security)
    monkeypatch.setattr(settings, "smtp_from", "accounts@example.com")
    monkeypatch.setattr(settings, "smtp_username", "synthetic-user")
    monkeypatch.setattr(settings, "smtp_password", SecretStr("synthetic-password"))
    connect = MagicMock()
    factory = "smtplib.SMTP_SSL" if security == "tls" else "smtplib.SMTP"
    monkeypatch.setattr(factory, connect)
    link = "https://documind.example.com/reset-password#token=synthetic"
    deliver_email("test@example.com", "Reset your DocuMind password", link, 30)
    connection = connect.return_value.__enter__.return_value
    connection.login.assert_called_once_with("synthetic-user", "synthetic-password")
    connection.send_message.assert_called_once()
    message = connection.send_message.call_args.args[0]
    assert message["To"] == "test@example.com"
    assert message["From"] == "accounts@example.com"
    assert link in message.get_content()
    if security == "starttls":
        assert [call[0] for call in connection.method_calls] == ["starttls", "login", "send_message"]
    else:
        assert connect.call_args.kwargs["context"] is not None
        connection.starttls.assert_not_called()


@pytest.mark.parametrize("reject_recipient", [False, True])
def test_verification_smtp_policy_failure_is_redacted(monkeypatch, caplog, reject_recipient):
    settings = get_settings()
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "smtp_security", "starttls")
    monkeypatch.setattr(settings, "smtp_from", "accounts@example.com")
    monkeypatch.setattr(settings, "smtp_username", "synthetic-user")
    monkeypatch.setattr(settings, "smtp_password", SecretStr("synthetic-password"))
    connect = MagicMock()
    monkeypatch.setattr(smtplib, "SMTP", connect)
    recipient = "recipient@example.com"
    reply = b"You can only send testing emails to your own email address (owner@example.com)."
    connection = connect.return_value.__enter__.return_value
    connection.send_message.side_effect = (
        smtplib.SMTPRecipientsRefused({recipient: (550, reply)}) if reject_recipient else
        smtplib.SMTPDataError(550, reply)
    )

    deliver_email(recipient, EMAIL_ACTIONS["verify"][0], "http://localhost:3000/verify-email#token=private-token", 60)

    assert "resend_test_sender_restriction smtp_status=550" in caplog.text
    assert recipient not in caplog.text
    assert "owner@example.com" not in caplog.text
    assert "private-token" not in caplog.text
