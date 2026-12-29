from flask import Blueprint, request, jsonify
from flask_jwt_extended import jwt_required, get_jwt_identity, get_jwt
import datetime
import hashlib
from bson import ObjectId
from pymongo import ReturnDocument
from pymongo.errors import DuplicateKeyError
import joblib
import pandas as pd
import numpy as np
import os
import json
import uuid
from decimal import Decimal, InvalidOperation
from db import mongo
from payment_methods import PAYMENT_METHODS, CASH_ON_DELIVERY_LIMIT
from currency import convert_to_inr, product_price_inr
from address_proof import MAX_PROOF_BYTES, ProofError, normalize_address, verify_address_proof, verify_pan
from card_verification import CardError, verify_credit_card
from razorpay_gateway import (
    GatewayError, PAYMENT_ID, api_request, gateway_mode,
    payment_belongs, payment_matches, settings as payment_settings, signature_matches,
)
from direct_upi import cancel_payment, direct_checkout_response, submit_reference
from upi_payment_flow import assert_gateway_config, gateway_checkout_response, mark_captured, reconcile_payment

orders_bp = Blueprint('orders', __name__)

# Load model globally if possible, or lazy load
MODEL_PATH = os.path.join(os.path.dirname(__file__), '..', 'ml_model', 'fraud_model.pkl')
try:
    fraud_model = joblib.load(MODEL_PATH)
except:
    fraud_model = None


def count_shipping_addresses(user_id, current_address, user_orders):
    addresses = [current_address, *(order.get('shipping_address') for order in user_orders)]
    normalized = {normalize_address(address) for address in addresses if isinstance(address, str) and address.strip()}
    # Add address fingerprints atomically so simultaneous checkouts cannot miss a new address.
    keys = [hashlib.sha256(address.encode('utf-8')).hexdigest() for address in normalized if address]
    if ObjectId.is_valid(user_id):
        user = mongo.db.users.find_one_and_update(
            {'_id': ObjectId(user_id)},
            {'$addToSet': {'purchase_address_keys': {'$each': keys}}},
            projection={'purchase_address_keys': 1},
            return_document=ReturnDocument.AFTER,
        )
        if user is not None:
            return len(user.get('purchase_address_keys', []))
    return len(keys)

@orders_bp.route('', methods=['POST'], strict_slashes=False)
@jwt_required()
def create_order():
    user_id = get_jwt_identity()
    request.max_content_length = 2 * MAX_PROOF_BYTES + 1024 * 1024
    if request.mimetype != 'multipart/form-data':
        return jsonify({"msg": "Upload an address proof to complete checkout."}), 400
    try:
        data = json.loads(request.form.get('order', '{}'))
    except (ValueError, TypeError):
        return jsonify({"msg": "Invalid order data."}), 400
    if not isinstance(data, dict):
        return jsonify({"msg": "Invalid order data."}), 400
    
    items = data.get('items', [])
    payment_method = data.get('payment_method')
    if payment_method not in PAYMENT_METHODS:
        return jsonify({"msg": "Unsupported payment method"}), 400
    gateway_config = payment_settings() if payment_method.startswith('upi_') else None
    mode = gateway_mode(gateway_config) if gateway_config else 'demo'
    if mode == 'unavailable':
        return jsonify({'msg': 'Razorpay UPI payments are not configured yet.'}), 503
    use_gateway = mode in ('test', 'live')
    use_direct = mode == 'direct'
    verified_payment = use_gateway or use_direct
    provider = 'direct_upi' if use_direct else 'razorpay'
    checkout_id = None
    if verified_payment:
        try:
            attempt = str(uuid.UUID(data.get('checkout_attempt_id', '')))
        except (ValueError, TypeError, AttributeError):
            return jsonify({'msg': 'Refresh checkout and try again.'}), 400
        checkout_id = ObjectId(hashlib.sha256(f'{user_id}:{attempt}'.encode()).digest()[:12])
        existing = mongo.db.orders.find_one({'_id': checkout_id, 'user_id': user_id})
        if existing:
            if existing.get('gateway_provider') != provider or existing.get('payment_method') != payment_method:
                return jsonify({'msg': 'This checkout already has an order. Check your order history.'}), 409
            response = direct_checkout_response(mongo.db, existing) if use_direct else gateway_checkout_response(mongo.db, existing, gateway_config)
            return jsonify(response), 200
    # Every payment uses current catalog prices so an admin edit cannot create a stale charge.
    verified_items = []
    verified_amount = Decimal('0.00')
    verified_amount_inr = Decimal('0.00')
    price_changed = False
    if not isinstance(items, list) or not items:
        return jsonify({'msg': 'Your cart is empty or invalid.'}), 400
    for item in items:
        if not isinstance(item, dict):
            return jsonify({'msg': 'Invalid cart item.'}), 400
        product_id = item.get('product_id')
        quantity = item.get('quantity')
        if not ObjectId.is_valid(product_id) or type(quantity) is not int or quantity <= 0:
            return jsonify({'msg': 'Invalid product or quantity.'}), 400
        product = mongo.db.products.find_one({'_id': ObjectId(product_id)}, {'image_data': 0})
        if not product:
            return jsonify({'msg': 'A product in your cart is unavailable.'}), 400
        price = Decimal(str(product['price']))
        price_inr = product_price_inr(product)
        verified_amount += price * quantity
        verified_amount_inr += price_inr * quantity
        verified_items.append({'product_id': str(product_id), 'name': product['name'], 'price': float(price), 'price_inr': float(price_inr), 'quantity': quantity})
        try:
            submitted_price = Decimal(str(item['price_inr'])) if 'price_inr' in item else convert_to_inr(item['price'])
        except (KeyError, InvalidOperation, ValueError, TypeError):
            return jsonify({'msg': 'Invalid cart price.'}), 400
        if not submitted_price.is_finite():
            return jsonify({'msg': 'Invalid cart price.'}), 400
        if submitted_price != price_inr:
            price_changed = True

    if price_changed:
        return jsonify({'msg': 'Product prices have changed. Review your updated cart before continuing.', 'items': verified_items}), 409
    if payment_method == 'cash_on_delivery' and verified_amount_inr > CASH_ON_DELIVERY_LIMIT:
        return jsonify({'msg': 'Cash on Delivery is available for orders up to ₹5,000.'}), 422
    amount = float(verified_amount)
    amount_inr = float(verified_amount_inr)
    if use_gateway and verified_amount_inr < 1:
        return jsonify({'msg': 'Razorpay UPI payments require a minimum order amount of ₹1.'}), 422
    items = verified_items
    shipping_address = data.get('shipping_address')
    billing_address = data.get('billing_address')
    device_info = data.get('device_info', 'desktop')
    ip_address = data.get('ip_address', '127.0.0.1')
    card_verification = None
    if payment_method == 'credit_card':
        try:
            card_verification = verify_credit_card(data.get('credit_card'), billing_address, shipping_address)
        except CardError as error:
            return jsonify({"msg": str(error)}), 422
    try:
        proof_type = data.get('address_proof_type')
        if proof_type == 'pan':
            verify_pan(request.files.get('pan_card'))
            address_proof = verify_address_proof(request.files.get('address_proof'), data.get('supporting_proof_type'), shipping_address)
            address_proof = {'type': 'pan', 'supporting_type': address_proof['type'], 'status': address_proof['status']}
        else:
            address_proof = verify_address_proof(request.files.get('address_proof'), proof_type, shipping_address)
    except ProofError as error:
        return jsonify({"msg": str(error)}), 422
    except ImportError:
        return jsonify({"msg": "Address proof reading is unavailable. Please contact support."}), 503
    
    # 1. Feature Engineering for the Model
    # amount_zscore, transaction_velocity, time_of_day, address_mismatch, new_device
    
    # Address mismatch
    address_mismatch = 1 if card_verification is None and shipping_address != billing_address else 0
    
    # Transaction velocity (last 24h)
    yesterday = datetime.datetime.utcnow() - datetime.timedelta(hours=24)
    tx_count = mongo.db.orders.count_documents({"user_id": user_id, "created_at": {"$gte": yesterday}})
    transaction_velocity = tx_count + 1
    
    # Amount z-score (using simple mock for this demo if not enough history)
    user_orders = list(mongo.db.orders.find({"user_id": user_id}))
    distinct_shipping_addresses = count_shipping_addresses(user_id, shipping_address, user_orders)
    if len(user_orders) > 1:
        amounts = [o['amount'] for o in user_orders]
        mean_amt = np.mean(amounts)
        std_amt = np.std(amounts) if np.std(amounts) > 0 else 1
        amount_zscore = (amount - mean_amt) / std_amt
    else:
        amount_zscore = 0.0
        
    # Time of day
    time_of_day = datetime.datetime.utcnow().hour
    
    # New device (mocked logic: if device changed from last order)
    new_device = 0
    if user_orders:
        if user_orders[-1].get('device_info') != device_info:
            new_device = 1
    else:
        new_device = 1 # First order is a new device
        
    # Build feature vector
    features = pd.DataFrame([{
        'amount': amount,
        'transaction_velocity': transaction_velocity,
        'amount_zscore': amount_zscore,
        'address_mismatch': address_mismatch,
        'new_device': new_device,
        'time_of_day': time_of_day
    }])
    
    # 2. Score with Model
    fraud_prob = 0.0
    risk_level = "Low"
    status = "placed"
    
    global fraud_model
    if not fraud_model:
        try:
            fraud_model = joblib.load(MODEL_PATH)
        except Exception as e:
            print(f"Warning: Model not loaded, default scoring applied. {e}")
            
    if fraud_model:
        fraud_prob = float(fraud_model.predict_proba(features)[:, 1][0])
        
        if fraud_prob > 0.8:
            risk_level = "High"
            status = "blocked"
        elif fraud_prob > 0.5:
            risk_level = "Medium"
            status = "under_review"

    risk_reason = None
    if distinct_shipping_addresses > 1:
        risk_level = 'High'
        status = 'blocked'
        risk_reason = 'Multiple shipping addresses used by the same customer account'
    if verified_payment and risk_level == 'Low':
        status = 'payment_pending'
    
    transaction_id = "TXN-" + str(uuid.uuid4().hex[:8]).upper()

    # 3. Create Order
    order = {
        "user_id": user_id,
        "transaction_id": transaction_id,
        "items": items,
        "amount": amount,
        "amount_inr": amount_inr,
        "payment_method": payment_method,
        "shipping_address": shipping_address,
        "billing_address": billing_address,
        "address_proof": address_proof,
        "device_info": device_info,
        "ip_address": ip_address,
        "status": status,
        "created_at": datetime.datetime.utcnow()
    }
    if card_verification is not None:
        order['card_verification'] = card_verification
    if payment_method == 'cash_on_delivery' and status != 'blocked':
        order['payment_status'] = 'pending_on_delivery'

    assessment = {
        'fraud_probability': fraud_prob,
        'risk_level': risk_level,
        'risk_reason': risk_reason,
        'distinct_shipping_addresses': distinct_shipping_addresses,
        'user_name': get_jwt().get('name'),
        'model_used': 'XGBoost_Mock',
        'flagged': risk_level in ['Medium', 'High'],
    }
    if verified_payment:
        order.update({
            '_id': checkout_id,
            'gateway_provider': provider, 'gateway_mode': mode,
            **({'gateway_key_id': gateway_config['key_id'], 'gateway_amount_paise': int(verified_amount_inr * 100)} if use_gateway else {}),
            'risk_assessment': assessment,
            'payment_status': 'pending' if status == 'payment_pending' else 'not_initiated',
        })
        try:
            mongo.db.orders.insert_one(order)
        except DuplicateKeyError:
            order = mongo.db.orders.find_one({'_id': checkout_id, 'user_id': user_id})
            if not order or order.get('payment_method') != payment_method or order.get('gateway_provider') != provider:
                return jsonify({'msg': 'This checkout already has an order. Check your order history.'}), 409
        response = direct_checkout_response(mongo.db, order) if use_direct else gateway_checkout_response(mongo.db, order, gateway_config)
        return jsonify(response), 201
    
    order_id = mongo.db.orders.insert_one(order).inserted_id
    
    # 4. Save Fraud Score
    fraud_score = {
        "order_id": str(order_id),
        "transaction_id": transaction_id,
        "user_id": user_id,
        "amount": amount,
        "amount_inr": amount_inr,
        "payment_method": payment_method,
        **assessment,
        "reviewed_by_admin": False,
        "admin_decision": None,
        "created_at": datetime.datetime.utcnow()
    }
    mongo.db.fraud_scores.insert_one(fraud_score)
    
    order['_id'] = str(order_id)
    return jsonify({"msg": "Order processed", "order": order, "risk_level": risk_level}), 201

@orders_bp.route('/history', methods=['GET'])
@jwt_required()
def get_order_history():
    user_id = get_jwt_identity()
    
    orders = list(mongo.db.orders.find({"user_id": user_id, "status": {"$ne": "cancelled"}}).sort("created_at", -1))
    return jsonify(orders), 200


@orders_bp.route('/payment-config', methods=['GET'])
@jwt_required()
def get_payment_config():
    return jsonify({'upi_mode': gateway_mode(payment_settings())}), 200


def owned_gateway_order(order_id):
    if not ObjectId.is_valid(order_id):
        return None
    return mongo.db.orders.find_one({'_id': ObjectId(order_id), 'user_id': get_jwt_identity(), 'gateway_provider': 'razorpay'})


@orders_bp.route('/<order_id>/payment', methods=['POST'])
@jwt_required()
def resume_payment(order_id):
    order = owned_gateway_order(order_id)
    if not order:
        return jsonify({'msg': 'Payment order not found.'}), 404
    return jsonify(gateway_checkout_response(mongo.db, order, payment_settings())), 200


@orders_bp.route('/<order_id>/payment/verify', methods=['POST'])
@jwt_required()
def verify_payment(order_id):
    order = owned_gateway_order(order_id)
    if not order or not order.get('gateway_order_id') or order.get('payment_status') not in ('pending', 'paid'):
        return jsonify({'msg': 'Payment order not found.'}), 404
    data = request.get_json(silent=True) or {}
    if not isinstance(data, dict):
        return jsonify({'msg': 'Invalid payment details.'}), 400
    payment_id = data.get('razorpay_payment_id')
    if not isinstance(payment_id, str) or not PAYMENT_ID.fullmatch(payment_id) or data.get('razorpay_order_id') != order['gateway_order_id']:
        return jsonify({'msg': 'Payment details do not match this order.'}), 400
    config = payment_settings()
    try:
        assert_gateway_config(order, config)
        payload = f"{order['gateway_order_id']}|{payment_id}".encode('utf-8')
        if not signature_matches(config['key_secret'], payload, data.get('razorpay_signature')):
            return jsonify({'msg': 'Payment signature could not be verified.'}), 400
        payment = api_request(config, 'GET', f'/payments/{payment_id}')
        if payment.get('id') != payment_id or not payment_belongs(payment, order):
            return jsonify({'msg': 'Payment amount, currency, or method does not match this order.'}), 400
        paid = mark_captured(mongo.db, order, payment)
        return jsonify({'payment_status': 'paid' if paid else 'pending'}), 200 if paid else 202
    except GatewayError as error:
        return jsonify({'msg': str(error)}), 502


@orders_bp.route('/<order_id>/payment-status', methods=['POST'])
@jwt_required()
def payment_status(order_id):
    order = owned_gateway_order(order_id)
    if not order:
        return jsonify({'msg': 'Payment order not found.'}), 404
    try:
        order = reconcile_payment(mongo.db, order, payment_settings())
        return jsonify({'payment_status': order['payment_status'], 'order': order}), 200
    except GatewayError as error:
        return jsonify({'msg': str(error)}), 502


@orders_bp.route('/razorpay-webhook', methods=['POST'])
def razorpay_webhook():
    request.max_content_length = 1024 * 1024
    config = payment_settings()
    raw = request.get_data()
    if not signature_matches(config['webhook_secret'], raw, request.headers.get('X-Razorpay-Signature')):
        return jsonify({'msg': 'Invalid webhook signature.'}), 400
    try:
        event = json.loads(raw)
    except (ValueError, TypeError):
        return jsonify({'msg': 'Invalid webhook event.'}), 400
    if not isinstance(event, dict) or event.get('event') not in ('payment.captured', 'order.paid'):
        return jsonify({'msg': 'Event ignored.'}), 200
    try:
        payment = event['payload']['payment']['entity']
    except (KeyError, TypeError):
        return jsonify({'msg': 'Invalid payment event.'}), 400
    if not isinstance(payment, dict) or not payment.get('order_id'):
        return jsonify({'msg': 'Invalid payment event.'}), 400
    order = mongo.db.orders.find_one({'gateway_provider': 'razorpay', 'gateway_order_id': payment.get('order_id'), 'gateway_key_id': config['key_id']})
    if not order:
        return jsonify({'msg': 'Unknown payment order.'}), 404
    if not payment_matches(payment, order) or not mark_captured(mongo.db, order, payment):
        return jsonify({'msg': 'Payment verification failed.'}), 400
    return jsonify({'msg': 'Payment recorded.'}), 200


@orders_bp.route('/<order_id>/upi-reference', methods=['POST'])
@jwt_required()
def submit_upi_reference(order_id):
    return submit_reference(order_id)


@orders_bp.route('/<order_id>/cancel-payment', methods=['POST'])
@jwt_required()
def cancel_order_payment(order_id):
    return cancel_payment(order_id)
