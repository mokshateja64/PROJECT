from datetime import datetime, timezone

from razorpay_gateway import GatewayError, api_request, create_or_find_order, gateway_mode, payment_belongs, payment_matches


def preserve_fraud_score(db, order):
    # Idempotent creation also recovers if an order was saved before its fraud record.
    score = {
        'order_id': str(order['_id']), 'transaction_id': order['transaction_id'],
        'user_id': order['user_id'], 'amount': order['amount'], 'amount_inr': order['amount_inr'],
        'payment_method': order['payment_method'], 'created_at': order['created_at'],
        **order['risk_assessment'],
        'reviewed_by_admin': False, 'admin_decision': None,
    }
    db.fraud_scores.update_one({'_id': order['_id']}, {'$setOnInsert': score}, upsert=True)


def assert_gateway_config(order, config):
    if gateway_mode(config) not in ('test', 'live') or config['key_id'] != order.get('gateway_key_id'):
        raise GatewayError('This order uses a different or unavailable payment configuration. Contact support before paying.')


def mark_captured(db, order, payment):
    if not payment_matches(payment, order):
        return False
    db.orders.update_one(
        {'_id': order['_id'], 'status': 'payment_pending', 'payment_status': 'pending', 'gateway_order_id': order['gateway_order_id']},
        {'$set': {
            'status': 'placed', 'payment_status': 'paid', 'gateway_payment_id': payment['id'],
            'paid_at': datetime.now(timezone.utc),
        }},
    )
    updated = db.orders.find_one({'_id': order['_id']})
    return bool(updated and updated.get('payment_status') == 'paid' and updated.get('gateway_payment_id') == payment['id'])


def reconcile_payment(db, order, config):
    if order.get('payment_status') == 'paid' or not order.get('gateway_order_id'):
        return order
    assert_gateway_config(order, config)
    result = api_request(config, 'GET', f"/orders/{order['gateway_order_id']}/payments")
    payments = result.get('items', [])
    for payment in payments:
        if mark_captured(db, order, payment):
            break
    authorization_pending = any(payment_belongs(payment, order) and payment.get('status') == 'authorized' for payment in payments)
    review_required = any(payment.get('status') in ('captured', 'refunded') for payment in payments)
    db.orders.update_one(
        {'_id': order['_id'], 'payment_status': 'pending'},
        {'$set': {'gateway_authorization_pending': authorization_pending, 'gateway_review_required': review_required}},
    )
    return db.orders.find_one({'_id': order['_id']})


def gateway_checkout_response(db, order, config):
    preserve_fraud_score(db, order)
    response = {'msg': 'Order processed', 'order': order, 'risk_level': order['risk_assessment']['risk_level']}
    if order.get('status') != 'payment_pending':
        return response

    try:
        assert_gateway_config(order, config)
        if not order.get('gateway_order_id'):
            receipt = f"txn_{order['_id']}"
            gateway_order = create_or_find_order(config, receipt, order['gateway_amount_paise'])
            db.orders.update_one({'_id': order['_id'], 'gateway_order_id': {'$exists': False}}, {'$set': {'gateway_order_id': gateway_order['id']}})
            order = db.orders.find_one({'_id': order['_id']})
            if gateway_order.get('status') in ('attempted', 'paid'):
                order = reconcile_payment(db, order, config)
                if gateway_order.get('status') == 'paid' and order.get('payment_status') != 'paid':
                    response.update(order=order, payment_error='Payment verification is pending. Check the order status before retrying.')
                    return response
        else:
            order = reconcile_payment(db, order, config)

        response['order'] = order
        if order.get('payment_status') == 'paid':
            return response
        if order.get('gateway_authorization_pending') or order.get('gateway_review_required'):
            response['payment_error'] = 'A previous payment is awaiting verification. Check its status before attempting another payment.'
            return response
        response['payment'] = {
            'key_id': config['key_id'], 'order_id': order['gateway_order_id'],
            'amount': order['gateway_amount_paise'], 'currency': 'INR',
            'mode': order['gateway_mode'], 'local_order_id': str(order['_id']),
            'transaction_id': order['transaction_id'],
        }
    except GatewayError as error:
        response['payment_error'] = str(error)
    return response
