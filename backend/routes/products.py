from io import BytesIO

from flask import Blueprint, jsonify, send_file, url_for
from bson import ObjectId
from db import mongo
from currency import present_product

products_bp = Blueprint('products', __name__)


def product_response(product):
    result = present_product(product)
    result.pop('image_data', None)
    version = result.pop('image_version', None)
    if version:
        result['image_url'] = url_for(
            'products.product_image', product_id=product['_id'], version=version, _external=True,
        )
    return result


@products_bp.route('', methods=['GET'], strict_slashes=False)
def get_products():
    products = [product_response(product) for product in mongo.db.products.find({}, {'image_data': 0})]
    return jsonify(products), 200

@products_bp.route('/<product_id>', methods=['GET'])
def get_product(product_id):
    if not ObjectId.is_valid(product_id):
        return jsonify({"msg": "Product not found"}), 404
    product = mongo.db.products.find_one({"_id": ObjectId(product_id)}, {'image_data': 0})
    if not product:
        return jsonify({"msg": "Product not found"}), 404
    return jsonify(product_response(product)), 200


@products_bp.route('/<product_id>/image')
def product_image(product_id):
    if not ObjectId.is_valid(product_id):
        return jsonify({'msg': 'Product image not found.'}), 404
    product = mongo.db.products.find_one({'_id': ObjectId(product_id)}, {'image_data': 1, 'image_version': 1})
    if not product or not product.get('image_data'):
        return jsonify({'msg': 'Product image not found.'}), 404
    response = send_file(BytesIO(product['image_data']), mimetype='image/webp', etag=product['image_version'])
    response.headers['X-Content-Type-Options'] = 'nosniff'
    return response
