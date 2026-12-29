"""Replace the seeded admin's placeholder email and password without resetting the database."""

from datetime import datetime, timezone
from getpass import getpass

import bcrypt

from app import app
from db import mongo
from routes.auth import _email, _find_user, _is_placeholder, _valid_password


def main():
    email = _email(input('Your real admin email: '))
    if not email or email.endswith('@example.com'):
        raise SystemExit('Enter an email address you control.')
    password = getpass('New admin password (at least 8 characters): ')
    confirm = getpass('Confirm new admin password: ')
    if not _valid_password(password) or password != confirm:
        raise SystemExit('The passwords must match and contain at least 8 characters and at most 72 bytes.')

    with app.app_context():
        existing = _find_user(email)
        placeholder = mongo.db.users.find_one({'role': 'admin', 'email': 'admin@example.com'})
        if placeholder and not _is_placeholder(placeholder):
            placeholder = None
        if existing and (placeholder is None or existing['_id'] != placeholder['_id']):
            raise SystemExit('That email already belongs to an account. No changes made.')
        if placeholder is None and mongo.db.users.find_one({'role': 'admin'}):
            raise SystemExit('An admin account is already configured. No changes made.')
        fields = {
            'email': email, 'name': 'Admin User', 'role': 'admin',
            'password_hash': bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()),
            'email_verified': False, 'demo_placeholder': False,
        }
        mongo.db.users.create_index('email', unique=True)
        if placeholder:
            mongo.db.users.update_one({'_id': placeholder['_id']}, {'$set': fields, '$unset': {'email_verified_at': ''}})
        else:
            mongo.db.users.insert_one({**fields, 'created_at': datetime.now(timezone.utc)})
        print('Admin account configured. Sign in and verify the OTP sent to your email.')


if __name__ == '__main__':
    main()
