import os
import smtplib
import ssl
from contextlib import contextmanager
from pathlib import Path
from email.message import EmailMessage
from dotenv import dotenv_values


class EmailDeliveryError(Exception):
    pass


@contextmanager
def gmail_smtp():
    context = ssl.create_default_context()
    try:
        connection = smtplib.SMTP_SSL('smtp.gmail.com', 465, timeout=10, context=context)
    except (OSError, smtplib.SMTPConnectError, smtplib.SMTPServerDisconnected):
        connection = smtplib.SMTP('smtp.gmail.com', 587, timeout=10)
        with connection:
            connection.ehlo()
            connection.starttls(context=context)
            connection.ehlo()
            yield connection
        return

    with connection:
        yield connection


def send_email_otp(recipient, otp, purpose):
    settings = dotenv_values(Path(__file__).resolve().parent / '.env')
    delivery_method = (os.getenv('EMAIL_DELIVERY_METHOD') or settings.get('EMAIL_DELIVERY_METHOD') or 'smtp').strip()
    sender = (os.getenv('GMAIL_SENDER') or settings.get('GMAIL_SENDER') or '').strip()
    password = (os.getenv('GMAIL_APP_PASSWORD') or settings.get('GMAIL_APP_PASSWORD') or '').replace(' ', '').strip()
    if not sender or (delivery_method == 'smtp' and not password):
        raise EmailDeliveryError('Email OTP delivery is unavailable. Configure the Gmail sender in the backend.')

    action = {
        'signup': 'verify your new account',
        'password_reset': 'reset your password',
    }.get(purpose, 'sign in to your account')
    message = EmailMessage()
    message['From'] = sender
    message['To'] = recipient
    message['Subject'] = 'Your password reset code' if purpose == 'password_reset' else 'Your account verification code'
    message.set_content(
        f'Your one-time code to {action} is {otp}.\n\n'
        'It expires in 5 minutes and can be used once.\n'
        'If you did not request this code, you can ignore this email.'
    )

    if delivery_method == 'gmail_api':
        try:
            from gmail_api import GmailApiError, send_gmail_message
        except ImportError as error:
            raise EmailDeliveryError('Gmail API libraries are missing. Install the backend authentication requirements.') from error
        try:
            send_gmail_message(message)
        except GmailApiError as error:
            raise EmailDeliveryError(str(error)) from error
        return
    if delivery_method != 'smtp':
        raise EmailDeliveryError('Invalid email delivery configuration.')

    try:
        with gmail_smtp() as smtp:
            smtp.login(sender, password)
            smtp.send_message(message)
    except smtplib.SMTPAuthenticationError as error:
        raise EmailDeliveryError('Gmail rejected the sender credentials. Check the sender email and Google app password.') from error
    except (OSError, smtplib.SMTPConnectError, smtplib.SMTPServerDisconnected) as error:
        raise EmailDeliveryError('Cannot connect to Gmail. Check your internet connection and SMTP access (ports 465 and 587).') from error
    except smtplib.SMTPException as error:
        raise EmailDeliveryError('Unable to send the verification email. Please try again later.') from error
