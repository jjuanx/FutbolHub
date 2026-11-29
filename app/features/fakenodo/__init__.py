"""Development-only simulator for the Zenodo API."""

from flask import Blueprint

fakenodo_bp = Blueprint("fakenodo", __name__, url_prefix="/fakenodo")
