"""Aggregate activity before joining it, so downloads and views cannot multiply each other."""

from sqlalchemy import func
from sqlalchemy.orm import contains_eager

from app import db
from app.features.dataset.models import BaseDataset, DSDownloadRecord, DSMetaData, DSViewRecord


class TrendingRepository:
    @staticmethod
    def _counts(model, date_column, start, end):
        return (
            db.session.query(model.dataset_id, func.count().label("total"))
            .filter(date_column >= start, date_column <= end)
            .group_by(model.dataset_id)
            .subquery()
        )

    def rank(self, *, metric, start, end, limit):
        downloads = self._counts(DSDownloadRecord, DSDownloadRecord.download_date, start, end)
        views = self._counts(DSViewRecord, DSViewRecord.view_date, start, end)
        download_count = func.coalesce(downloads.c.total, 0)
        view_count = func.coalesce(views.c.total, 0)
        score = {"downloads": download_count, "views": view_count}[metric]
        return (
            db.session.query(BaseDataset, download_count.label("downloads"), view_count.label("views"))
            .join(DSMetaData, BaseDataset.ds_meta_data_id == DSMetaData.id)
            .outerjoin(downloads, downloads.c.dataset_id == BaseDataset.id)
            .outerjoin(views, views.c.dataset_id == BaseDataset.id)
            .options(contains_eager(BaseDataset.ds_meta_data).selectinload(DSMetaData.authors))
            .filter(DSMetaData.dataset_doi.isnot(None), DSMetaData.dataset_doi != "", score > 0)
            .order_by(score.desc(), BaseDataset.id.asc())
            .limit(limit)
            .all()
        )
