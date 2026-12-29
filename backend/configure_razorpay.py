"""Connect verified merchant API credentials without displaying the secret."""

from getpass import getpass
from pathlib import Path

from dotenv import set_key

from razorpay_gateway import GatewayError, api_request


def main():
    key_id = input('Razorpay Key ID: ').strip()
    secret = getpass('Razorpay Key Secret: ').strip()
    if not key_id.startswith(('rzp_test_', 'rzp_live_')) or not secret:
        raise SystemExit('Enter a Razorpay test or live Key ID and its matching secret.')
    if key_id.startswith('rzp_live_') and input('Live mode accepts real payments. Type LIVE to continue: ').strip() != 'LIVE':
        raise SystemExit('Configuration cancelled.')

    try:
        api_request({'key_id': key_id, 'key_secret': secret}, 'GET', '/orders', params={'count': 1})
    except GatewayError:
        raise SystemExit('Razorpay could not verify these API credentials. Check the key pair and your network.') from None

    webhook_secret = getpass('Webhook secret (optional for local testing, leave blank if not configured): ').strip()
    config_path = Path(__file__).resolve().parent / '.env'
    config_path.touch(exist_ok=True)
    set_key(str(config_path), 'RAZORPAY_KEY_ID', key_id)
    set_key(str(config_path), 'RAZORPAY_KEY_SECRET', secret)
    set_key(str(config_path), 'RAZORPAY_WEBHOOK_SECRET', webhook_secret)
    set_key(str(config_path), 'UPI_PAYMENT_MODE', 'razorpay')
    print('Razorpay credentials verified. Restart the backend and use the UPI checkout.')


if __name__ == '__main__':
    main()
