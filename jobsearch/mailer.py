"""Gmail SMTP delivery for CareerCompass AI."""

import logging
import os
import smtplib
import ssl
import time

from email.message import EmailMessage
from email.utils import parseaddr


logger = logging.getLogger(__name__)

SMTP_HOST = "smtp.gmail.com"
SMTP_PORT = 465

MAX_ATTEMPTS = 3
RETRY_DELAYS = (15, 30)


class MailConfigurationError(Exception):
    """Raised when required email configuration is missing or invalid."""


def validate_email(address):
    """Perform basic validation of a single email address."""
    if not isinstance(address, str) or not address.strip():
        return False

    address = address.strip()
    _, parsed_address = parseaddr(address)

    return (
        parsed_address == address
        and "@" in parsed_address
        and "." in parsed_address.rsplit("@", 1)[-1]
        and not any(character.isspace() for character in address)
    )


def get_email_config():
    """Read Gmail credentials and recipients from environment variables."""
    gmail_address = os.getenv("GMAIL_ADDRESS", "").strip()
    app_password = os.getenv("GMAIL_APP_PASSWORD", "").strip()
    to_email = os.getenv("TO_EMAIL", "").strip()

    cc_emails = [
        email.strip()
        for email in os.getenv("CC_EMAILS", "").split(",")
        if email.strip()
    ]

    if not gmail_address:
        raise MailConfigurationError("GMAIL_ADDRESS is missing.")
    if not app_password:
        raise MailConfigurationError("GMAIL_APP_PASSWORD is missing.")
    if not to_email:
        raise MailConfigurationError("TO_EMAIL is missing.")

    if not validate_email(gmail_address):
        raise MailConfigurationError("GMAIL_ADDRESS is invalid.")
    if not validate_email(to_email):
        raise MailConfigurationError("TO_EMAIL is invalid.")

    invalid_cc = [email for email in cc_emails if not validate_email(email)]
    if invalid_cc:
        raise MailConfigurationError(
            "Invalid CC email address(es): " + ", ".join(invalid_cc)
        )

    return gmail_address, app_password, to_email, cc_emails


def build_message(
    sender,
    recipient,
    cc_recipients,
    subject,
    plain_text,
    html_content,
):
    """Build a multipart email containing plain text and HTML."""
    message = EmailMessage()
    message["From"] = sender
    message["To"] = recipient

    if cc_recipients:
        message["Cc"] = ", ".join(cc_recipients)

    message["Subject"] = subject
    message.set_content(plain_text)
    message.add_alternative(html_content, subtype="html")

    return message


def send_email(
    subject,
    plain_text,
    html_content,
    recipient=None,
    cc_recipients=None,
):
    """
    Send an email through Gmail SMTP over SSL.

    Temporary network and SMTP 4xx errors are retried up to three times.
    Authentication and permanent SMTP errors are not retried.
    """
    sender, password, default_recipient, default_cc = get_email_config()

    recipient = recipient or default_recipient
    if cc_recipients is None:
        cc_recipients = default_cc
    elif isinstance(cc_recipients, str):
        cc_recipients = [
            item.strip() for item in cc_recipients.split(",") if item.strip()
        ]
    else:
        cc_recipients = list(cc_recipients)

    if not validate_email(recipient):
        raise MailConfigurationError(
            f"Invalid recipient email address: {recipient}"
        )

    cc_recipients = [
        email for email in cc_recipients
        if email.lower() != recipient.lower()
    ]

    for email in cc_recipients:
        if not validate_email(email):
            raise MailConfigurationError(
                f"Invalid CC email address: {email}"
            )

    all_recipients = list(dict.fromkeys([recipient] + cc_recipients))

    message = build_message(
        sender=sender,
        recipient=recipient,
        cc_recipients=cc_recipients,
        subject=subject,
        plain_text=plain_text,
        html_content=html_content,
    )

    ssl_context = ssl.create_default_context()

    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            logger.info(
                "Sending email. Attempt %s of %s.",
                attempt,
                MAX_ATTEMPTS,
            )

            with smtplib.SMTP_SSL(
                SMTP_HOST,
                SMTP_PORT,
                context=ssl_context,
                timeout=30,
            ) as server:
                server.login(sender, password)
                server.send_message(
                    message,
                    from_addr=sender,
                    to_addrs=all_recipients,
                )

            logger.info("Email sent successfully to %s.", recipient)
            return True

        except smtplib.SMTPAuthenticationError:
            logger.exception(
                "Gmail authentication failed. Check the Gmail App Password."
            )
            raise

        except smtplib.SMTPResponseException as error:
            if not 400 <= error.smtp_code < 500:
                logger.exception("Permanent SMTP error; email will not be retried.")
                raise

            logger.warning(
                "Temporary SMTP error on attempt %s: %s",
                attempt,
                error,
            )

            if attempt == MAX_ATTEMPTS:
                logger.exception("All email attempts failed.")
                raise

            delay = RETRY_DELAYS[attempt - 1]
            logger.info("Retrying in %s seconds.", delay)
            time.sleep(delay)

        except (OSError, smtplib.SMTPServerDisconnected) as error:
            logger.warning(
                "Network error on attempt %s: %s",
                attempt,
                error,
            )

            if attempt == MAX_ATTEMPTS:
                logger.exception("All email attempts failed.")
                raise

            delay = RETRY_DELAYS[attempt - 1]
            logger.info("Retrying in %s seconds.", delay)
            time.sleep(delay)

    return False
