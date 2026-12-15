from unittest.mock import MagicMock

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
