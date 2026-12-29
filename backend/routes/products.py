from flask import Blueprint, jsonify
from bson import ObjectId
from db import mongo
from currency import present_product

products_bp = Blueprint('products', __name__)

@products_bp.route('', methods=['GET'], strict_slashes=False)
def get_products():
    products = [present_product(product) for product in mongo.db.products.find()]
    return jsonify(products), 200

@products_bp.route('/<product_id>', methods=['GET'])
def get_product(product_id):
    if not ObjectId.is_valid(product_id):
        return jsonify({"msg": "Product not found"}), 404
    product = mongo.db.products.find_one({"_id": ObjectId(product_id)})
    if not product:
        return jsonify({"msg": "Product not found"}), 404
    return jsonify(present_product(product)), 200
