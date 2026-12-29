from datetime import datetime, timezone
import re

from bson import ObjectId
from flask import jsonify, request
from flask_jwt_extended import get_jwt_identity
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError

from db import mongo
from upi_payment_flow import preserve_fraud_score


def direct_checkout_response(db, order):
    preserve_fraud_score(db, order)
    return {'msg': 'Order processed', 'order': order,
            'risk_level': order['risk_assessment']['risk_level']}


def cancel_payment(order_id):
    if not ObjectId.is_valid(order_id):
        return jsonify({'msg': 'Payment order not found.'}), 404
    owned = {
        '_id': ObjectId(order_id), 'user_id': get_jwt_identity(),
        'gateway_provider': 'direct_upi',
    }
    orders = mongo.db.orders
    result = orders.update_one(
        {**owned, 'status': 'payment_pending', 'payment_status': 'pending',
         'payment_reference': {'$in': [None, '']}},
        {'$set': {'status': 'cancelled', 'payment_status': 'cancelled',
                  'cancelled_at': datetime.now(timezone.utc)}},
    )
    if not result.modified_count:
        order = orders.find_one(owned, {'status': 1})
        if not order:
            return jsonify({'msg': 'Payment order not found.'}), 404
        if order['status'] != 'cancelled':
            return jsonify({'msg': 'Only unpaid orders without a submitted reference can be cancelled here.'}), 409
    return jsonify({'msg': 'Payment cancelled.'}), 200


def submit_reference(order_id):
    if not ObjectId.is_valid(order_id):
        return jsonify({'msg': 'Payment order not found.'}), 404
    data = request.get_json(silent=True)
    reference = data.get('reference', '').strip() if isinstance(data, dict) and isinstance(data.get('reference'), str) else ''
    if not re.fullmatch(r'[0-9]{12}', reference):
        return jsonify({'msg': 'Enter the 12-digit UPI reference number.'}), 400
    order = mongo.db.orders.find_one_and_update(
        {'_id': ObjectId(order_id), 'user_id': get_jwt_identity(),
         'gateway_provider': 'direct_upi', 'status': 'payment_pending',
         'payment_status': {'$in': ['pending', 'rejected']}},
        {'$set': {'payment_reference': reference, 'payment_status': 'submitted',
                  'payment_submitted_at': datetime.now(timezone.utc)}},
        return_document=ReturnDocument.AFTER,
    )
    if not order:
        return jsonify({'msg': 'This payment is unavailable or already submitted.'}), 409
    return jsonify(order), 200


def review_reference(order_id):
    if not ObjectId.is_valid(order_id):
        return jsonify({'msg': 'Payment order not found.'}), 404
    data = request.get_json(silent=True)
    if not isinstance(data, dict) or data.get('decision') not in ('approve', 'reject'):
        return jsonify({'msg': 'Invalid payment decision.'}), 400
    reference = data.get('reference')
    if not isinstance(reference, str) or not re.fullmatch(r'[0-9]{12}', reference):
        return jsonify({'msg': 'Invalid payment reference.'}), 400
    approve = data['decision'] == 'approve'
    changes = {'payment_status': 'paid' if approve else 'rejected',
               'payment_reviewed_at': datetime.now(timezone.utc),
               'payment_reviewed_by': get_jwt_identity()}
    if approve:
        changes.update(status='placed', verified_upi_reference=reference,
                       paid_at=datetime.now(timezone.utc))
    try:
        if approve:
            mongo.db.orders.create_index('verified_upi_reference', unique=True, sparse=True)
        order = mongo.db.orders.find_one_and_update(
            {'_id': ObjectId(order_id), 'gateway_provider': 'direct_upi',
             'status': 'payment_pending', 'payment_status': 'submitted',
             'payment_reference': reference},
            {'$set': changes}, return_document=ReturnDocument.AFTER,
        )
    except DuplicateKeyError:
        return jsonify({'msg': 'This UPI reference has already been verified for an order.'}), 409
    if not order:
        return jsonify({'msg': 'Payment changed or has already been reviewed. Refresh and check again.'}), 409
    return jsonify(order), 200
