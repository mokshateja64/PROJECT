from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import re
import secrets

import bcrypt
from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import create_access_token
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from db import mongo
from email_otp import EmailDeliveryError, send_email_otp


auth_bp = Blueprint('auth', __name__)
OTP_LIFETIME = timedelta(minutes=5)
RESEND_DELAY = timedelta(seconds=60)
MAX_ATTEMPTS = 5
EMAIL_PATTERN = re.compile(r'^[^\s@<>]+@[^\s@<>.]+(?:\.[^\s@<>.]+)+$')
RESET_MESSAGE = 'If this email has an account, a password reset code will be sent.'


def _now():
    return datetime.now(timezone.utc)


def _request_data():
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def _email(value):
    if not isinstance(value, str):
        return ''
    email = value.strip().lower()
    return email if len(email) <= 254 and EMAIL_PATTERN.fullmatch(email) else ''


def _valid_password(password):
    return isinstance(password, str) and len(password) >= 8 and len(password.encode('utf-8')) <= 72


def _find_user(email):
    # Case-insensitive lookup also supports users created before email normalization.
    return mongo.db.users.find_one({'email': {'$regex': f'^{re.escape(email)}$', '$options': 'i'}})


def _is_placeholder(user):
    return user.get('demo_placeholder', (
        (user.get('email') == 'admin@example.com' and user.get('role') == 'admin')
        or user.get('email') == 'john@example.com'
    ))


def _otp_hash(challenge_id, otp):
    key = current_app.config['JWT_SECRET_KEY'].encode('utf-8')
    return hmac.new(key, f'{challenge_id}:{otp}'.encode('utf-8'), hashlib.sha256).hexdigest()


def _send_challenge(email, purpose, pending_user=None, user_id=None, previous_id=None):
    now = _now()
    challenge_id = secrets.token_urlsafe(32)
    otp = f'{secrets.randbelow(1_000_000):06d}'
    is_reset = purpose == 'password_reset'
    challenges = mongo.db.password_reset_challenges if is_reset else mongo.db.auth_challenges
    challenges.create_index('expires_at', expireAfterSeconds=0)
    query = {'_id': email, 'next_send_at': {'$lte': now}}
    if previous_id:
        query.update({'challenge_id': previous_id, 'expires_at': {'$gt': now}})

    try:
        challenge = challenges.find_one_and_update(
            query,
            {'$set': {
                'challenge_id': challenge_id,
                'purpose': purpose,
                'pending_user': pending_user,
                'user_id': user_id,
                'otp_hash': _otp_hash(challenge_id, otp),
                'expires_at': now + OTP_LIFETIME,
                'next_send_at': now + RESEND_DELAY,
                'attempts_left': MAX_ATTEMPTS,
            }},
            upsert=previous_id is None,
            return_document=ReturnDocument.AFTER,
        )
    except DuplicateKeyError:
        challenge = None
    if challenge is None:
        return jsonify({'msg': 'Please wait 60 seconds before requesting another code.'}), 429

    try:
        if not is_reset or user_id is not None:
            send_email_otp(email, otp, purpose)
    except EmailDeliveryError as error:
        current_app.logger.warning('Email OTP delivery failed')
        if not is_reset:
            challenges.delete_one({'_id': email, 'challenge_id': challenge_id})
            return jsonify({'msg': str(error)}), 503

    return jsonify({
        'msg': RESET_MESSAGE if is_reset else 'A verification code was sent to your email.',
        'challenge_id': challenge_id,
        'email': email,
        'purpose': purpose,
        'expires_in': int(OTP_LIFETIME.total_seconds()),
        'resend_after': int(RESEND_DELAY.total_seconds()),
    }), 200


@auth_bp.route('/signup', methods=['POST'])
def signup():
    data = _request_data()
    email = _email(data.get('email'))
    password = data.get('password')
    name = data.get('name')
    if not email or email.endswith('@example.com'):
        return jsonify({'msg': 'Enter a valid email address you can access.'}), 400
    if not _valid_password(password):
        return jsonify({'msg': 'Use a password with at least 8 characters and at most 72 bytes.'}), 400
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 100:
        return jsonify({'msg': 'Enter your full name.'}), 400
    mongo.db.users.create_index('email', unique=True)
    if _find_user(email):
        return jsonify({'msg': 'An account with this email already exists. Please sign in.'}), 409

    pending_user = {
        'email': email,
        'password_hash': bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt()),
        'name': name.strip(),
        'role': 'customer',
    }
    return _send_challenge(email, 'signup', pending_user=pending_user)


@auth_bp.route('/login', methods=['POST'])
def login():
    data = _request_data()
    email = _email(data.get('email'))
    password = data.get('password')
    if not _valid_password(password):
        return jsonify({'msg': 'Password must be at least 8 characters and at most 72 bytes.'}), 400
    user = _find_user(email) if email else None
    if not user or not bcrypt.checkpw(password.encode('utf-8'), user['password_hash']):
        return jsonify({'msg': 'Incorrect email or password.'}), 401
    if _is_placeholder(user):
        return jsonify({'msg': 'This sample account has a placeholder email. Configure a real admin email or sign up with your own email.'}), 403
    return _send_challenge(email, 'login', user_id=user['_id'])


@auth_bp.route('/resend-otp', methods=['POST'])
def resend_otp():
    data = _request_data()
    email = _email(data.get('email'))
    challenge_id = data.get('challenge_id')
    if not email or not isinstance(challenge_id, str):
        return jsonify({'msg': 'Start authentication again.'}), 400
    challenge = mongo.db.auth_challenges.find_one({
        '_id': email, 'challenge_id': challenge_id, 'expires_at': {'$gt': _now()},
    })
    if challenge is None:
        return jsonify({'msg': 'Your verification session has expired. Please start again.'}), 400
    return _send_challenge(
        email, challenge['purpose'], pending_user=challenge.get('pending_user'),
        user_id=challenge.get('user_id'), previous_id=challenge_id,
    )


def _consume_otp(challenges, email, challenge_id, otp):
    if not email or not isinstance(challenge_id, str) or not isinstance(otp, str) or not re.fullmatch(r'[0-9]{6}', otp):
        return None, (jsonify({'msg': 'Enter the six-digit verification code.'}), 400)

    active = {
        '_id': email, 'challenge_id': challenge_id,
        'expires_at': {'$gt': _now()}, 'attempts_left': {'$gt': 0},
    }
    challenge = challenges.find_one_and_delete({**active, 'otp_hash': _otp_hash(challenge_id, otp)})
    if challenge is None:
        result = challenges.update_one(active, {'$inc': {'attempts_left': -1}})
        if result.modified_count:
            return None, (jsonify({'msg': 'Incorrect verification code. Please try again.'}), 401)
        return None, (jsonify({'msg': 'This code has expired or has too many failed attempts. Request a new code or start again.'}), 400)
    return challenge, None


@auth_bp.route('/forgot-password', methods=['POST'])
def forgot_password():
    email = _email(_request_data().get('email'))
    if not email:
        return jsonify({'msg': 'Enter a valid email address.'}), 400
    user = _find_user(email)
    user_id = user['_id'] if user and not _is_placeholder(user) else None
    return _send_challenge(email, 'password_reset', user_id=user_id)


@auth_bp.route('/reset-password', methods=['POST'])
def reset_password():
    data = _request_data()
    email = _email(data.get('email'))
    password = data.get('password')
    if not _valid_password(password):
        return jsonify({'msg': 'Use a password with at least 8 characters and at most 72 bytes.'}), 400

    challenge, error = _consume_otp(
        mongo.db.password_reset_challenges, email, data.get('challenge_id'), data.get('otp'),
    )
    if error:
        return error
    user = _find_user(email)
    if not user or user['_id'] != challenge['user_id'] or _is_placeholder(user):
        return jsonify({'msg': 'This password reset code is invalid. Request a new code.'}), 400
    password_hash = bcrypt.hashpw(password.encode('utf-8'), bcrypt.gensalt())
    result = mongo.db.users.update_one(
        {'_id': user['_id'], 'email': user['email']},
        {'$set': {'password_hash': password_hash}},
    )
    if not result.matched_count:
        return jsonify({'msg': 'This password reset code is invalid. Request a new code.'}), 400
    return jsonify({'msg': 'Password updated. Sign in with your new password.'}), 200


@auth_bp.route('/verify-otp', methods=['POST'])
def verify_otp():
    data = _request_data()
    email = _email(data.get('email'))
    challenge, error = _consume_otp(
        mongo.db.auth_challenges, email, data.get('challenge_id'), data.get('otp'),
    )
    if error:
        return error

    verified_at = _now()
    if challenge['purpose'] == 'signup':
        if _find_user(email):
            return jsonify({'msg': 'An account with this email already exists. Please sign in.'}), 409
        user = {
            **challenge['pending_user'], 'email_verified': True,
            'email_verified_at': verified_at, 'created_at': verified_at,
        }
        try:
            user['_id'] = mongo.db.users.insert_one(user).inserted_id
        except DuplicateKeyError:
            return jsonify({'msg': 'An account with this email already exists. Please sign in.'}), 409
    else:
        user = mongo.db.users.find_one({'_id': challenge['user_id']})
        if user is None or _email(user.get('email')) != email or _is_placeholder(user):
            return jsonify({'msg': 'Your account has changed. Please sign in again.'}), 401
        mongo.db.users.update_one({'_id': user['_id']}, {'$set': {'email_verified': True, 'email_verified_at': verified_at}})

    access_token = create_access_token(
        identity=str(user['_id']), additional_claims={
            'role': user['role'], 'name': user['name'], 'email': user['email'], 'email_verified': True,
        },
    )
    return jsonify(access_token=access_token, user={'id': str(user['_id']), 'name': user['name'], 'role': user['role'], 'email': user['email']}), 200
