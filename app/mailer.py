"""Posta in uscita via Gmail (SMTP + STARTTLS). MAIL_TRANSPORT=file salva i messaggi in MAIL_OUTBOX (test)."""
import os
import smtplib
import ssl
import uuid
from email.message import EmailMessage
from pathlib import Path


def build(to: str, subject: str, text: str) -> EmailMessage:
    sender = os.environ.get("GMAIL_USER", "no-reply@localhost")
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = sender, to, subject
    msg.set_content(text)
    return msg


def send(to: str, subject: str, text: str) -> None:
    msg = build(to, subject, text)
    if os.environ.get("MAIL_TRANSPORT") == "file":
        out = Path(os.environ["MAIL_OUTBOX"])
        out.mkdir(parents=True, exist_ok=True)
        (out / f"{uuid.uuid4().hex}.eml").write_bytes(bytes(msg))
        return
    # App password di Google (richiede la verifica in due passaggi), non la password dell'account
    with smtplib.SMTP("smtp.gmail.com", 587, timeout=20) as s:
        s.starttls(context=ssl.create_default_context())
        s.login(os.environ["GMAIL_USER"], os.environ["GMAIL_APP_PASSWORD"])
        s.send_message(msg)
