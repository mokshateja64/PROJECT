"""Authorize a sender Gmail account over HTTPS using a desktop OAuth client."""

from email.message import EmailMessage
from pathlib import Path
import argparse
import secrets

from dotenv import dotenv_values, set_key
from google.auth.transport.requests import AuthorizedSession
from google_auth_oauthlib.flow import InstalledAppFlow

from gmail_api import BACKEND_DIR, CLIENT_PATH, SCOPES, save_token, send_gmail_message


def main():
    parser = argparse.ArgumentParser(description='Authorize the Gmail sender for email OTP delivery.')
    parser.add_argument('--client', type=Path, help='Path to the OAuth desktop client JSON.')
    parser.add_argument('--skip-test', action='store_true', help='Authorize without sending a test email.')
    args = parser.parse_args()
    if args.client:
        client_path = args.client.expanduser()
    else:
        provided = input(f'Path to downloaded OAuth Desktop client JSON [{CLIENT_PATH}]: ').strip().strip('"')
        client_path = Path(provided).expanduser() if provided else CLIENT_PATH
    if not client_path.is_file():
        raise SystemExit('OAuth client JSON was not found. Download the Desktop app credentials from Google Cloud.')

    stage = 'starting Google authorization'
    try:
        flow = InstalledAppFlow.from_client_secrets_file(str(client_path), SCOPES, autogenerate_code_verifier=True)
        stage = 'exchanging Google consent for credentials'
        credentials = flow.run_local_server(
            host='127.0.0.1', port=0, access_type='offline', prompt='consent',
            authorization_prompt_message=None,
            timeout_seconds=600,
            success_message='Google returned your consent. Check the setup window to confirm that the Gmail connection was saved.',
        )
        stage = 'checking the refresh token'
        if not credentials.refresh_token:
            raise RuntimeError('No refresh token was returned')
        stage = 'verifying the authorized Gmail address'
        with AuthorizedSession(credentials) as session:
            response = session.get('https://openidconnect.googleapis.com/v1/userinfo', timeout=20)
            response.raise_for_status()
            profile = response.json()
        sender = profile.get('email')
        if not sender or not profile.get('email_verified'):
            raise RuntimeError('The sender email could not be verified')
    except Exception as error:
        raise SystemExit(f'Gmail setup stopped while {stage} ({type(error).__name__}).') from None

    settings_path = BACKEND_DIR / '.env'
    settings_path.touch(exist_ok=True)
    settings = dotenv_values(settings_path)
    save_token(credentials)
    set_key(str(settings_path), 'EMAIL_DELIVERY_METHOD', 'gmail_api')
    set_key(str(settings_path), 'GMAIL_SENDER', sender)
    if not settings.get('JWT_SECRET_KEY'):
        set_key(str(settings_path), 'JWT_SECRET_KEY', secrets.token_urlsafe(48))

    if not args.skip_test and input('Send a test email to your authorized Gmail address? [y/N]: ').strip().lower() == 'y':
        message = EmailMessage()
        message['From'] = sender
        message['To'] = sender
        message['Subject'] = 'Ecommerce Gmail API connection test'
        message.set_content('Gmail API delivery is connected. Your application can now send email verification codes.')
        try:
            send_gmail_message(message)
        except Exception:
            raise SystemExit('Authorization was saved, but the test email failed. Check that the Gmail API is enabled for this OAuth client.') from None
        print('Test email sent successfully.')
    print('Gmail API authorized. Restart the backend if needed, then try signup or login.')


if __name__ == '__main__':
    main()
