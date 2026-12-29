import datetime
import re

from address_proof import normalize_address


# Public test numbers paired with fictional billing addresses for the local demo.
DEMO_CARDS = {
    '4242424242424242': {
        'brand': 'Visa',
        'billing_address': '123 Main St, New York, NY',
    },
    '5555555555554444': {
        'brand': 'Mastercard',
        'billing_address': '123 Maple Road, Pune, Maharashtra 411001',
    },
}


class CardError(ValueError):
    pass


def verify_credit_card(details, billing_address, shipping_address):
    if not isinstance(details, dict):
        raise CardError('Enter your credit card details before continuing.')

    number = details.get('number', '')
    if not isinstance(number, str):
        raise CardError('The credit card number is incorrect.')
    number = re.sub(r'[\s-]', '', number)
    card = DEMO_CARDS.get(number)
    if card is None:
        raise CardError('The credit card number is incorrect. Use one of the displayed demo cards.')

    cardholder = details.get('cardholder', '')
    if not isinstance(cardholder, str) or len(cardholder.strip()) < 2:
        raise CardError('Enter the cardholder name.')

    expiry = details.get('expiry', '')
    match = re.fullmatch(r'(0[1-9]|1[0-2])\s*/\s*(\d{2}|\d{4})', expiry) if isinstance(expiry, str) else None
    if not match:
        raise CardError('The credit card expiry date is incorrect. Enter a future date in MM/YY format.')
    month, year = int(match.group(1)), int(match.group(2))
    if len(match.group(2)) == 2:
        year += 2000
    today = datetime.date.today()
    if (year, month) < (today.year, today.month):
        raise CardError('The credit card has expired.')

    cvv = details.get('cvv', '')
    if not isinstance(cvv, str) or not re.fullmatch(r'[0-9]{3}', cvv):
        raise CardError('The credit card CVV is incorrect. Enter three digits.')

    if not isinstance(billing_address, str) or not isinstance(shipping_address, str):
        raise CardError('Enter the billing and shipping addresses.')
    billing = normalize_address(billing_address)
    if billing != normalize_address(card['billing_address']):
        raise CardError('Credit card address mismatch. The billing address does not match the address registered to this demo card.')
    if billing != normalize_address(shipping_address):
        raise CardError('Address mismatch. The credit card billing address must match your shipping address and address proof.')

    return {'brand': card['brand'], 'last4': number[-4:], 'address_status': 'matched'}
