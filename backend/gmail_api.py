import base64
from pathlib import Path
from threading import Lock

from google.auth.exceptions import GoogleAuthError
from google.auth.transport.requests import AuthorizedSession
from google.oauth2.credentials import Credentials
from requests import RequestException


BACKEND_DIR = Path(__file__).resolve().parent
TOKEN_PATH = BACKEND_DIR / 'gmail_api_token.json'
CLIENT_PATH = BACKEND_DIR / 'gmail_client.json'
SCOPES = [
    'https://www.googleapis.com/auth/gmail.send',
    'openid',
    'https://www.googleapis.com/auth/userinfo.email',
]
_token_lock = Lock()


class GmailApiError(Exception):
    pass


def save_token(credentials):
    temporary_path = TOKEN_PATH.with_suffix('.json.tmp')
    temporary_path.write_text(credentials.to_json(), encoding='utf-8')
    temporary_path.replace(TOKEN_PATH)


def send_gmail_message(message):
    if not TOKEN_PATH.exists():
        raise GmailApiError('Gmail API is not authorized. Run the local Gmail API setup first.')

    raw = base64.urlsafe_b64encode(message.as_bytes()).decode('ascii')
    with _token_lock:
        try:
            credentials = Credentials.from_authorized_user_file(str(TOKEN_PATH), SCOPES)
            with AuthorizedSession(credentials) as session:
                response = session.post(
                    'https://gmail.googleapis.com/gmail/v1/users/me/messages/send',
                    json={'raw': raw}, timeout=20,
                )
            response.raise_for_status()
            save_token(credentials)
        except GoogleAuthError as error:
            raise GmailApiError('Gmail authorization has expired. Run the Gmail API setup again.') from error
        except (RequestException, OSError, ValueError) as error:
            raise GmailApiError('Unable to send email through Gmail API. Check the authorization and internet connection.') from error
