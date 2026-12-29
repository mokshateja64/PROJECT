from decimal import Decimal, ROUND_HALF_UP


# Fixed demo conversion to match the website while preserving USD model inputs.
USD_TO_INR = Decimal('92.4')


def convert_to_inr(usd_amount):
    return (Decimal(str(usd_amount)) * USD_TO_INR).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def product_price_inr(product):
    if product.get('price_inr') is not None:
        return Decimal(str(product['price_inr'])).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)
    return convert_to_inr(product['price'])


def present_product(product):
    return {**product, 'price_inr': float(product_price_inr(product))}
