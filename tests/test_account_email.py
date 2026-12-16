from unittest.mock import MagicMock

import smtplib

import pytest
from pydantic import SecretStr

from app.core.account_email import deliver_email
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
    deliver_email("test@example.com", "reset", link)
    connection = connect.return_value.__enter__.return_value
    connection.login.assert_called_once_with("synthetic-user", "synthetic-password")
    connection.send_message.assert_called_once()
    message = connection.send_message.call_args.args[0]
    assert message["To"] == "test@example.com"
    assert message["From"] == "accounts@example.com"
    assert message["Subject"] == "Reset your DocuMind password"
    assert message.get_content_type() == "text/plain"
    assert link in message.get_content()
    if security == "starttls":
        assert [call[0] for call in connection.method_calls] == ["starttls", "login", "send_message"]
    else:
        assert connect.call_args.kwargs["context"] is not None
        connection.starttls.assert_not_called()


def test_verification_smtp_uses_verify_button_and_matching_plain_text_link(monkeypatch):
    settings = get_settings()
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "smtp_security", "starttls")
    monkeypatch.setattr(settings, "smtp_from", "accounts@example.com")
    monkeypatch.setattr(settings, "smtp_username", "synthetic-user")
    monkeypatch.setattr(settings, "smtp_password", SecretStr("synthetic-password"))
    connect = MagicMock()
    monkeypatch.setattr(smtplib, "SMTP", connect)
    link = "https://documind.example.com/verify-email?from=mail&flow=signup#token=synthetic"

    deliver_email("test@example.com", "verify", link)

    message = connect.return_value.__enter__.return_value.send_message.call_args.args[0]
    assert message["Subject"] == "Verify your email — DocuMind"
    assert link in message.get_body(preferencelist=("plain",)).get_content()
    html = message.get_body(preferencelist=("html",)).get_content()
    assert 'href="' + link.replace("&", "&amp;") + '"' in html
    assert ">Verify Email</a>" in html
    assert "/reset-password" not in html


@pytest.mark.parametrize("error_type", [smtplib.SMTPDataError, smtplib.SMTPRecipientsRefused])
def test_verification_smtp_failure_is_redacted(monkeypatch, caplog, error_type):
    settings = get_settings()
    monkeypatch.setattr(settings, "smtp_host", "smtp.example.com")
    monkeypatch.setattr(settings, "smtp_security", "starttls")
    monkeypatch.setattr(settings, "smtp_from", "accounts@example.com")
    monkeypatch.setattr(settings, "smtp_username", "synthetic-user")
    monkeypatch.setattr(settings, "smtp_password", SecretStr("synthetic-password"))
    connect = MagicMock()
    monkeypatch.setattr(smtplib, "SMTP", connect)
    recipient = "recipient@example.com"
    reply = b"Recipient rejected by policy (owner@example.com)."
    connection = connect.return_value.__enter__.return_value
    connection.send_message.side_effect = (
        error_type({recipient: (550, reply)}) if error_type is smtplib.SMTPRecipientsRefused else error_type(550, reply)
    )

    deliver_email(recipient, "verify", "http://localhost:3000/verify-email#token=private-token")

    assert f"reason={error_type.__name__} smtp_status=550" in caplog.text
    assert recipient not in caplog.text
    assert "owner@example.com" not in caplog.text
    assert "private-token" not in caplog.text
