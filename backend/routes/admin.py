from flask import Blueprint, jsonify, request
from flask_jwt_extended import jwt_required, get_jwt
from bson import ObjectId
import json
import os
import secrets
from decimal import Decimal, InvalidOperation
from io import BytesIO
from urllib.parse import urlsplit
from pymongo import ReturnDocument
from PIL import Image, ImageOps
from db import mongo
from direct_upi import review_reference
from currency import USD_TO_INR
from routes.products import product_response

admin_bp = Blueprint('admin', __name__)
MAX_PRODUCT_IMAGE_BYTES = 5 * 1024 * 1024
MAX_PRODUCT_IMAGE_PIXELS = 16_000_000

def admin_required():
    claims = get_jwt()
    if claims.get('role') != 'admin':
        return False
    return True


def product_changes():
    request.max_content_length = MAX_PRODUCT_IMAGE_BYTES + 65536
    if request.mimetype == 'multipart/form-data':
        data = request.form.to_dict()
        image = request.files.get('image')
    else:
        data = request.get_json(silent=True)
        image = None
    if not isinstance(data, dict):
        raise ValueError('Enter valid product details.')

    changes = {}
    for key, label, limit in (('name', 'product name', 150), ('category', 'product category', 100)):
        if key in data:
            value = data[key]
            if not isinstance(value, str) or not 1 <= len(value.strip()) <= limit:
                raise ValueError(f'Enter a valid {label}.')
            changes[key] = value.strip()
    if 'description' in data:
        description = data['description']
        if not isinstance(description, str) or len(description.strip()) > 2000:
            raise ValueError('Use at most 2,000 characters for the description.')
        changes['description'] = description.strip()
    if 'price_inr' in data:
        try:
            amount = Decimal(str(data['price_inr']))
            if not amount.is_finite() or amount <= 0 or amount != amount.quantize(Decimal('0.01')):
                raise InvalidOperation
            changes['price_inr'] = float(amount)
            changes['price'] = float(amount / USD_TO_INR)
        except (InvalidOperation, ValueError, OverflowError) as error:
            raise ValueError('Enter a positive INR price with up to two decimal places.') from error
    if image and image.filename:
        if 'image_url' in data:
            raise ValueError('Choose an image file or an image URL.')
        raw = image.stream.read(MAX_PRODUCT_IMAGE_BYTES + 1)
        if len(raw) > MAX_PRODUCT_IMAGE_BYTES:
            raise ValueError('Upload an image of 5 MB or less.')
        try:
            with Image.open(BytesIO(raw), formats=['JPEG', 'PNG', 'WEBP']) as photo:
                if photo.width * photo.height > MAX_PRODUCT_IMAGE_PIXELS:
                    raise ValueError('Image dimensions are too large.')
                photo = ImageOps.exif_transpose(photo).convert('RGBA')
                photo.thumbnail((1600, 1600))
                output = BytesIO()
                photo.save(output, format='WEBP', quality=85)
        except (OSError, ValueError, Image.DecompressionBombError) as error:
            raise ValueError('Upload a readable JPG, PNG or WebP image of up to 16 megapixels.') from error
        changes.update(image_data=output.getvalue(), image_version=secrets.token_hex(8))
    elif 'image_url' in data:
        value = data['image_url']
        url = value.strip() if isinstance(value, str) else ''
        if not url or len(url) > 2048 or any(character.isspace() for character in url):
            raise ValueError('Enter a valid HTTP or HTTPS image URL.')
        parsed = urlsplit(url)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username is not None:
            raise ValueError('Enter a valid HTTP or HTTPS image URL.')
        changes['image_url'] = url
    return changes


@admin_bp.route('/products', methods=['POST'])
@jwt_required()
def add_product():
    if not admin_required():
        return jsonify({'msg': 'Admin privileges required'}), 403
    try:
        product = product_changes()
    except ValueError as error:
        return jsonify({'msg': str(error)}), 400
    if not {'name', 'category', 'price_inr'}.issubset(product) or not ('image_version' in product or 'image_url' in product):
        return jsonify({'msg': 'Enter a name, category, INR price, and image.'}), 400
    product['_id'] = mongo.db.products.insert_one(product).inserted_id
    return jsonify(product_response(product)), 201


@admin_bp.route('/products/<product_id>', methods=['PATCH'])
@jwt_required()
def edit_product(product_id):
    if not admin_required():
        return jsonify({'msg': 'Admin privileges required'}), 403
    if not ObjectId.is_valid(product_id):
        return jsonify({'msg': 'Product not found'}), 404
    try:
        changes = product_changes()
    except ValueError as error:
        return jsonify({'msg': str(error)}), 400
    if not changes:
        return jsonify({'msg': 'Enter a product detail to update.'}), 400

    update = {'$set': changes}
    if 'image_url' in changes:
        update['$unset'] = {'image_data': '', 'image_version': ''}
    if 'image_version' in changes:
        update['$unset'] = {'image_url': ''}
    product = mongo.db.products.find_one_and_update(
        {'_id': ObjectId(product_id)}, update, projection={'image_data': 0},
        return_document=ReturnDocument.AFTER,
    )
    if product is None:
        return jsonify({'msg': 'Product not found'}), 404
    return jsonify(product_response(product)), 200

@admin_bp.route('/dashboard/summary', methods=['GET'])
@jwt_required()
def dashboard_summary():
    if not admin_required():
        return jsonify({"msg": "Admin privileges required"}), 403
        
    # Using MongoDB Aggregation Pipeline
    total_tx = mongo.db.orders.count_documents({})
    flagged_tx = mongo.db.fraud_scores.count_documents({"flagged": True})
    
    fraud_rate = (flagged_tx / total_tx * 100) if total_tx > 0 else 0
    
    amount_pipeline = [
        {"$match": {"flagged": True}},
        {"$group": {"_id": None, "total_amount": {"$sum": "$amount"},
                    "total_amount_inr": {"$sum": {"$ifNull": ["$amount_inr", {"$multiply": ["$amount", float(USD_TO_INR)]}]}}}}
    ]
    amount_res = list(mongo.db.fraud_scores.aggregate(amount_pipeline))
    amount_at_risk = amount_res[0]['total_amount'] if amount_res else 0
    
    return jsonify({
        "total_transactions": total_tx,
        "flagged_transactions": flagged_tx,
        "fraud_rate": round(fraud_rate, 2),
        "amount_at_risk": round(amount_at_risk, 2),
        "amount_at_risk_inr": round(amount_res[0]['total_amount_inr'], 2) if amount_res else 0,
    }), 200

@admin_bp.route('/transactions', methods=['GET'])
@jwt_required()
def get_transactions():
    if not admin_required():
        return jsonify({"msg": "Admin privileges required"}), 403
        
    # Aggregation to join orders and fraud_scores
    pipeline = [
        {
            "$lookup": {
                "from": "orders",
                "let": {"order_id": {"$toObjectId": "$order_id"}},
                "pipeline": [
                    {"$match": {"$expr": {"$eq": ["$_id", "$$order_id"]}}}
                ],
                "as": "order_details"
            }
        },
        {"$unwind": {"path": "$order_details", "preserveNullAndEmptyArrays": True}},
        {"$sort": {"created_at": -1}},
        {"$limit": 50} # Recent 50
    ]
    
    results = list(mongo.db.fraud_scores.aggregate(pipeline))
    return jsonify(results), 200

@admin_bp.route('/history', methods=['GET'])
@jwt_required()
def get_history():
    if not admin_required():
        return jsonify({"msg": "Admin privileges required"}), 403
        
    page = int(request.args.get('page', 1))
    limit = int(request.args.get('limit', 10))
    skip = (page - 1) * limit
    
    pipeline = [
        {
            "$lookup": {
                "from": "fraud_scores",
                "let": {"order_id": {"$toString": "$_id"}},
                "pipeline": [
                    {"$match": {"$expr": {"$eq": ["$order_id", "$$order_id"]}}}
                ],
                "as": "fraud_info"
            }
        },
        {"$unwind": {"path": "$fraud_info", "preserveNullAndEmptyArrays": True}},
        {"$sort": {"created_at": -1}},
        {"$skip": skip},
        {"$limit": limit}
    ]
    
    total = mongo.db.orders.count_documents({})
    results = list(mongo.db.orders.aggregate(pipeline))
    
    return jsonify({
        "data": results,
        "total": total,
        "page": page,
        "pages": (total // limit) + (1 if total % limit > 0 else 0)
    }), 200

@admin_bp.route('/analytics', methods=['GET'])
@jwt_required()
def get_analytics():
    if not admin_required():
        return jsonify({"msg": "Admin privileges required"}), 403
        
    # Breakdown by risk level
    risk_pipeline = [
        {"$group": {"_id": "$risk_level", "count": {"$sum": 1}}}
    ]
    risk_breakdown = list(mongo.db.fraud_scores.aggregate(risk_pipeline))
    
    # Breakdown by device (from orders)
    device_pipeline = [
        {"$group": {"_id": "$device_info", "count": {"$sum": 1}}}
    ]
    device_breakdown = list(mongo.db.orders.aggregate(device_pipeline))
    
    return jsonify({
        "risk_breakdown": risk_breakdown,
        "device_breakdown": device_breakdown
    }), 200

@admin_bp.route('/model-performance', methods=['GET'])
@jwt_required()
def get_model_performance():
    if not admin_required():
        return jsonify({"msg": "Admin privileges required"}), 403
        
    try:
        metrics_path = os.path.join(os.path.dirname(__file__), '..', 'ml_model', 'metrics.json')
        with open(metrics_path, 'r') as f:
            metrics = json.load(f)
        return jsonify(metrics), 200
    except Exception as e:
        return jsonify({"msg": "Metrics not available", "error": str(e)}), 500

@admin_bp.route('/transactions/<score_id>/review', methods=['PATCH'])
@jwt_required()
def review_transaction(score_id):
    if not admin_required():
        return jsonify({"msg": "Admin privileges required"}), 403
        
    data = request.get_json()
    decision = data.get('decision') # 'confirmed_fraud' or 'false_positive'
    
    if decision not in ['confirmed_fraud', 'false_positive']:
        return jsonify({"msg": "Invalid decision"}), 400
        
    mongo.db.fraud_scores.update_one(
        {"_id": ObjectId(score_id)},
        {"$set": {
            "reviewed_by_admin": True,
            "admin_decision": decision
        }}
    )
    
    return jsonify({"msg": "Review saved successfully"}), 200


@admin_bp.route('/orders/<order_id>/upi-reference', methods=['PATCH'])
@jwt_required()
def review_upi_reference(order_id):
    if not admin_required():
        return jsonify({'msg': 'Admin privileges required'}), 403
    return review_reference(order_id)
