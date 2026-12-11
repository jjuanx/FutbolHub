import logging
import os

from flask import jsonify, render_template, request
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError

from app import db
from app.features.dataset.services import DataSetService
from app.features.dataset.trending import TrendingService
from app.features.hubfile.services import HubfileService
from app.features.public import public_bp

logger = logging.getLogger(__name__)

dataset_service = DataSetService()
hubfile_service = HubfileService()
trending_service = TrendingService()


@public_bp.route("/health")
def health():
    """Report readiness and the actual Render revision without exposing SQL details."""
    try:
        db.session.execute(text("SELECT 1"))
    except SQLAlchemyError:
        db.session.rollback()
        return jsonify(status="unavailable"), 503
    return jsonify(status="ok", commit=os.environ.get("RENDER_GIT_COMMIT"))


@public_bp.route("/")
def index():
    logger.info("Access index")
    period = request.args.get("period", "week")
    if period not in ("week", "month"):
        period = "week"
    return render_template(
        "public/index.html",
        trending=trending_service.rank(period=period),
        trending_period=period,
        datasets=dataset_service.latest_synchronized(),
        datasets_counter=dataset_service.count_synchronized_datasets(),
        files_counter=hubfile_service.count(),
        total_dataset_downloads=dataset_service.total_dataset_downloads(),
        total_file_downloads=hubfile_service.total_hubfile_downloads(),
        total_dataset_views=dataset_service.total_dataset_views(),
        total_file_views=hubfile_service.total_hubfile_views(),
    )
