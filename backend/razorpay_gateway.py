import hashlib
import hmac
import os
import re
from pathlib import Path

import requests
from dotenv import dotenv_values


API_URL = 'https://api.razorpay.com/v1'
ORDER_ID = re.compile(r'^order_[A-Za-z0-9]+$')
PAYMENT_ID = re.compile(r'^pay_[A-Za-z0-9]+$')


class GatewayError(Exception):
    pass


def settings():
    local = dotenv_values(Path(__file__).resolve().parent / '.env')
    return {
        'mode': os.getenv('UPI_PAYMENT_MODE') or local.get('UPI_PAYMENT_MODE') or 'demo',
        'key_id': os.getenv('RAZORPAY_KEY_ID') or local.get('RAZORPAY_KEY_ID') or '',
        'key_secret': os.getenv('RAZORPAY_KEY_SECRET') or local.get('RAZORPAY_KEY_SECRET') or '',
        'webhook_secret': os.getenv('RAZORPAY_WEBHOOK_SECRET') or local.get('RAZORPAY_WEBHOOK_SECRET') or '',
    }


def gateway_mode(config):
    if config['mode'] in ('demo', 'direct'):
        return config['mode']
    if config['mode'] != 'razorpay' or not config['key_secret']:
        return 'unavailable'
    if config['key_id'].startswith('rzp_test_'):
        return 'test'
    if config['key_id'].startswith('rzp_live_'):
        return 'live'
    return 'unavailable'


def api_request(config, method, path, **kwargs):
    try:
        response = requests.request(method, f'{API_URL}{path}', auth=(config['key_id'], config['key_secret']), timeout=(5, 20), **kwargs)
        response.raise_for_status()
        data = response.json()
        if not isinstance(data, dict):
            raise ValueError('Unexpected gateway response')
        return data
    except (requests.RequestException, ValueError) as error:
        raise GatewayError('Razorpay is temporarily unavailable. Check the payment status before retrying.') from error


def find_order(config, receipt):
    orders = api_request(config, 'GET', '/orders', params={'receipt': receipt, 'count': 10})
    matches = [order for order in orders.get('items', []) if order.get('receipt') == receipt]
    if len(matches) > 1:
        raise GatewayError('Multiple gateway orders were found. Contact support before making a payment.')
    return matches[0] if matches else None


def create_or_find_order(config, receipt, amount_paise):
    order = find_order(config, receipt)
    if order is None:
        try:
            order = api_request(config, 'POST', '/orders', json={
                'amount': amount_paise, 'currency': 'INR', 'receipt': receipt, 'partial_payment': False,
            })
        except GatewayError:
            # A timed-out creation may have succeeded. Recover by the same unique receipt.
            order = find_order(config, receipt)
            if order is None:
                raise
    if not ORDER_ID.fullmatch(str(order.get('id', ''))) or order.get('receipt') != receipt or order.get('amount') != amount_paise or order.get('currency') != 'INR':
        raise GatewayError('Razorpay returned an unexpected order. Contact support before making a payment.')
    return order


def signature_matches(secret, payload, signature):
    if not isinstance(signature, str) or not secret:
        return False
    expected = hmac.new(secret.encode('utf-8'), payload, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)


def payment_belongs(payment, order):
    return (
        PAYMENT_ID.fullmatch(str(payment.get('id', ''))) is not None
        and payment.get('order_id') == order.get('gateway_order_id')
        and payment.get('amount') == order.get('gateway_amount_paise')
        and payment.get('currency') == 'INR'
        and payment.get('method') == 'upi'
    )


def payment_matches(payment, order):
    return (
        payment_belongs(payment, order)
        and payment.get('status') == 'captured'
        and payment.get('captured') is True
        and payment.get('amount_refunded', 0) == 0
    )
