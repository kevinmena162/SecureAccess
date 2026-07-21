"""Blueprint: QR"""
from flask import Blueprint
qr_bp = Blueprint('qr', __name__)
from app.qr import routes  # noqa
