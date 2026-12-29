"""Configure the application's Gmail sender without exposing the app password."""

from getpass import getpass
from pathlib import Path
import secrets
import smtplib

from dotenv import dotenv_values, set_key
from email_otp import gmail_smtp


def main():
    path = Path(__file__).resolve().parent / '.env'
    sender = input('Gmail sender email: ').strip().lower()
    password = getpass('Google app password (16 characters): ').replace(' ', '').strip()
    if not sender.endswith(('@gmail.com', '@googlemail.com')) or len(password) != 16:
        raise SystemExit('Enter a Gmail address and its 16-character app password.')

    try:
        with gmail_smtp() as smtp:
            smtp.login(sender, password)
    except smtplib.SMTPAuthenticationError as error:
        raise SystemExit(f'Google rejected these credentials (SMTP {error.smtp_code}). Use the Gmail account that generated the 16-character app password.') from None
    except (OSError, smtplib.SMTPConnectError, smtplib.SMTPServerDisconnected):
        raise SystemExit('Cannot connect to Gmail on SMTP ports 465 or 587. Try another network and run setup again.') from None
    except smtplib.SMTPException:
        raise SystemExit('Gmail SMTP setup failed. Please try again later.') from None

    path.touch(exist_ok=True)
    settings = dotenv_values(path)
    set_key(str(path), 'GMAIL_SENDER', sender)
    set_key(str(path), 'GMAIL_APP_PASSWORD', password)
    set_key(str(path), 'EMAIL_DELIVERY_METHOD', 'smtp')
    if not settings.get('JWT_SECRET_KEY'):
        set_key(str(path), 'JWT_SECRET_KEY', secrets.token_urlsafe(48))
    print('Gmail connected. Restart the backend to enable email OTP delivery.')


if __name__ == '__main__':
    main()
