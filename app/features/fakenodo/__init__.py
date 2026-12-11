"""Simulator for the Zenodo API: development, and production on Render since #62."""

from splent_framework.blueprints.base_blueprint import BaseBlueprint

fakenodo_bp = BaseBlueprint("fakenodo", __name__, url_prefix="/fakenodo")
