"""Email sending through any SMTP server, configured with environment variables.

SMTP_HOST, SMTP_PORT (default 587), SMTP_USER, SMTP_PASSWORD, SMTP_FROM,
SMTP_STARTTLS (default 1). Without SMTP_HOST nothing is sent.
"""
import os
import smtplib
from email.message import EmailMessage


def configured():
    return bool(os.environ.get("SMTP_HOST"))


def send_email(to, subject, body):
    host = os.environ["SMTP_HOST"]
    port = int(os.environ.get("SMTP_PORT", "587"))
    user, password = os.environ.get("SMTP_USER"), os.environ.get("SMTP_PASSWORD", "")
    msg = EmailMessage()
    msg["From"] = os.environ.get("SMTP_FROM") or user or "fintrack@localhost"
    msg["To"] = to
    msg["Subject"] = subject
    msg.set_content(body)
    if port == 465:
        server = smtplib.SMTP_SSL(host, port, timeout=20)
    else:
        server = smtplib.SMTP(host, port, timeout=20)
    with server:
        if port != 465 and os.environ.get("SMTP_STARTTLS", "1") == "1":
            server.starttls()
        if user:
            server.login(user, password)
        server.send_message(msg)
