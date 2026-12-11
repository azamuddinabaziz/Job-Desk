"""
mailer.py - put an application email in your Gmail, with attachments.

Two ways, both through your own Gmail account:
  save_draft() - puts the email in your Gmail Drafts. You open Gmail,
                 check it, and press Send yourself. (Recommended.)
  send()       - sends it straight away.

Gmail needs an "App Password" for this: a separate 16-letter password just
for Job Desk, which you can cancel at any time in your Google account. It
is stored only on your Mac, in Job Desk's private data folder.
"""

import imaplib
import re
import smtplib
import time
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid

IMAP_HOST, IMAP_PORT = "imap.gmail.com", 993
SMTP_HOST, SMTP_PORT = "smtp.gmail.com", 465
TIMEOUT = 30
MAX_TOTAL_BYTES = 20 * 1024 * 1024  # Gmail's limit is 25 MB; keep room for encoding

EMAIL_PATTERN = re.compile(r"^[^@\s,;<>]+@[^@\s,;<>]+\.[A-Za-z]{2,}$")


class MailError(Exception):
    """Something went wrong talking to Gmail (message is safe to show)."""


def valid_email(address):
    return bool(EMAIL_PATTERN.match(address or ""))


def build_message(from_addr, from_name, to_addr, subject, body, attachments):
    """attachments: list of (filename, bytes, "type/subtype")."""
    total = sum(len(data) for _, data, _ in attachments)
    if total > MAX_TOTAL_BYTES:
        raise MailError("Attachments are too big for Gmail (%.1f MB). Untick some "
                        "documents." % (total / 1024 / 1024))

    message = EmailMessage()
    message["From"] = formataddr((from_name, from_addr)) if from_name else from_addr
    message["To"] = to_addr
    message["Subject"] = subject
    message["Date"] = formatdate(localtime=True)
    message["Message-ID"] = make_msgid(domain="gmail.com")
    message.set_content(body)
    for filename, data, mime_type in attachments:
        maintype, _, subtype = (mime_type or "application/octet-stream").partition("/")
        message.add_attachment(data, maintype=maintype, subtype=subtype or "octet-stream",
                               filename=filename)
    return message


def _login_imap(address, app_password):
    try:
        imap = imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT, timeout=TIMEOUT)
    except OSError:
        raise MailError("Couldn't reach Gmail. Check your internet connection.")
    try:
        imap.login(address, app_password.replace(" ", ""))
    except imaplib.IMAP4.error:
        raise MailError("Gmail didn't accept the login. Check the Gmail address and "
                        "the 16-letter App Password.")
    return imap


def test_login(address, app_password):
    """Raises MailError if Gmail rejects the details."""
    imap = _login_imap(address, app_password)
    imap.logout()


def _drafts_folder(imap):
    """Gmail's Drafts folder name depends on your language setting, so we
    look for the folder Gmail marks as \\Drafts."""
    status, folders = imap.list()
    if status == "OK":
        for raw in folders or []:
            line = raw.decode("utf-8", "replace")
            if "\\Drafts" in line:
                match = re.search(r'"([^"]+)"\s*$', line) or re.search(r"(\S+)\s*$", line)
                if match:
                    return match.group(1)
    return "[Gmail]/Drafts"


def save_draft(address, app_password, message):
    imap = _login_imap(address, app_password)
    try:
        folder = _drafts_folder(imap)
        status, _ = imap.append('"%s"' % folder, "\\Draft",
                                imaplib.Time2Internaldate(time.time()), message.as_bytes())
        if status != "OK":
            raise MailError("Gmail didn't save the draft. Try again.")
    except imaplib.IMAP4.error:
        raise MailError("Gmail didn't save the draft. Try again.")
    finally:
        try:
            imap.logout()
        except Exception:
            pass


def send(address, app_password, message):
    try:
        with smtplib.SMTP_SSL(SMTP_HOST, SMTP_PORT, timeout=TIMEOUT) as smtp:
            smtp.login(address, app_password.replace(" ", ""))
            smtp.send_message(message)
    except smtplib.SMTPAuthenticationError:
        raise MailError("Gmail didn't accept the login. Check the Gmail address and "
                        "the 16-letter App Password.")
    except smtplib.SMTPRecipientsRefused:
        raise MailError("Gmail refused the recruiter's address. Check it's typed correctly.")
    except (smtplib.SMTPException, OSError):
        raise MailError("Couldn't send through Gmail. Check your internet connection "
                        "and try again.")
