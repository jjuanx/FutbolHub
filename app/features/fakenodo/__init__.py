"""Development-only simulator for the Zenodo API."""

from splent_framework.blueprints.base_blueprint import BaseBlueprint

fakenodo_bp = BaseBlueprint("fakenodo", __name__, url_prefix="/fakenodo")
