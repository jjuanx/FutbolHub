import logging
from datetime import datetime, timezone
from typing import Optional

from flask_login import current_user
from splent_framework.repositories.BaseRepository import BaseRepository
from sqlalchemy import desc

from app.features.dataset.models import (
    Author,
    BaseDataset,
    DataSet,
    DOIMapping,
    DSDownloadRecord,
    DSMetaData,
    DSViewRecord,
)

logger = logging.getLogger(__name__)


class AuthorRepository(BaseRepository):
    def __init__(self):
        super().__init__(Author)


class DSDownloadRecordRepository(BaseRepository):
    def __init__(self):
        super().__init__(DSDownloadRecord)

    def total_dataset_downloads(self) -> int:
        return self.model.query.count()

    def download_dates_by_dataset(self, dataset_id: int) -> list[datetime]:
        """One date per unique download of the dataset, for the monthly breakdown (#44)."""
        rows = self.model.query.with_entities(DSDownloadRecord.download_date).filter_by(dataset_id=dataset_id)
        return [row[0] for row in rows.all()]

    def count_by_dataset(self, dataset_id: int) -> int:
        """Unique downloads of one dataset: one row per (user or anonymous cookie)."""
        return self.model.query.filter_by(dataset_id=dataset_id).count()

    def find_by_user_dataset_cookie(self, user_id, dataset_id: int, cookie: str):
        return self.model.query.filter_by(user_id=user_id, dataset_id=dataset_id, download_cookie=cookie).first()


class DSMetaDataRepository(BaseRepository):
    def __init__(self):
        super().__init__(DSMetaData)

    def filter_by_doi(self, doi: str) -> Optional[DSMetaData]:
        return self.model.query.filter_by(dataset_doi=doi).first()

    def latest_by_concept_doi(self, concept_doi: str) -> Optional[DSMetaData]:
        """The latest published version of the concept with this DOI (#36), or ``None``."""
        return (
            self.model.query.filter(DSMetaData.dataset_concept_doi == concept_doi, DSMetaData.dataset_doi.isnot(None))
            .order_by(DSMetaData.version_major.desc())
            .first()
        )


class DSViewRecordRepository(BaseRepository):
    def __init__(self):
        super().__init__(DSViewRecord)

    def total_dataset_views(self) -> int:
        return self.model.query.count()

    def view_dates_by_dataset(self, dataset_id: int) -> list[datetime]:
        """One date per unique visit of the dataset, for the monthly breakdown (#44)."""
        rows = self.model.query.with_entities(DSViewRecord.view_date).filter_by(dataset_id=dataset_id)
        return [row[0] for row in rows.all()]

    def count_by_dataset(self, dataset_id: int) -> int:
        """Unique visits of one dataset: one row per (user or anonymous cookie)."""
        return self.model.query.filter_by(dataset_id=dataset_id).count()

    def the_record_exists(self, dataset: DataSet, user_cookie: str):
        return self.model.query.filter_by(
            user_id=current_user.id if current_user.is_authenticated else None,
            dataset_id=dataset.id,
            view_cookie=user_cookie,
        ).first()

    def create_new_record(self, dataset: DataSet, user_cookie: str) -> DSViewRecord:
        return self.create(
            user_id=current_user.id if current_user.is_authenticated else None,
            dataset_id=dataset.id,
            view_date=datetime.now(timezone.utc),
            view_cookie=user_cookie,
        )


class DataSetRepository(BaseRepository):
    def __init__(self):
        super().__init__(DataSet)

    # The datasets of a user, of every type: the model is ``DataSet`` (UVL), whose queries would hide the
    # football datasets that share the ``data_set`` table (#18).
    def get_synchronized(self, current_user_id: int) -> list[BaseDataset]:
        return (
            BaseDataset.query.join(DSMetaData)
            .filter(BaseDataset.user_id == current_user_id, DSMetaData.dataset_doi.isnot(None))
            .order_by(BaseDataset.created_at.desc())
            .all()
        )

    def get_unsynchronized(self, current_user_id: int) -> list[BaseDataset]:
        return (
            BaseDataset.query.join(DSMetaData)
            .filter(BaseDataset.user_id == current_user_id, DSMetaData.dataset_doi.is_(None))
            .order_by(BaseDataset.created_at.desc())
            .all()
        )

    def get_unsynchronized_dataset(self, current_user_id: int, dataset_id: int) -> Optional[BaseDataset]:
        return (
            BaseDataset.query.join(DSMetaData)
            .filter(
                BaseDataset.user_id == current_user_id,
                BaseDataset.id == dataset_id,
                DSMetaData.dataset_doi.is_(None),
            )
            .first()
        )

    # The home page and the profile count and list datasets of every type: a football dataset with a DOI
    # is as synchronized as a UVL one (#24, pending from the review of #18).
    def count_synchronized_datasets(self):
        return BaseDataset.query.join(DSMetaData).filter(DSMetaData.dataset_doi.isnot(None)).count()

    def count_unsynchronized_datasets(self):
        return BaseDataset.query.join(DSMetaData).filter(DSMetaData.dataset_doi.is_(None)).count()

    def paginate_for_user(self, user_id: int, page: int, per_page: int):
        return (
            BaseDataset.query.filter(BaseDataset.user_id == user_id)
            .order_by(BaseDataset.created_at.desc())
            .paginate(page=page, per_page=per_page, error_out=False)
        )

    def count_for_user(self, user_id: int) -> int:
        return BaseDataset.query.filter(BaseDataset.user_id == user_id).count()

    def latest_synchronized(self):
        return (
            BaseDataset.query.join(DSMetaData)
            .filter(DSMetaData.dataset_doi.isnot(None))
            .order_by(desc(BaseDataset.id))
            .limit(5)
            .all()
        )


class BaseDatasetRepository(BaseRepository):
    """Queries over datasets of every type (UVL and football)."""

    def __init__(self):
        super().__init__(BaseDataset)

    def get_all(self) -> list[BaseDataset]:
        return self.model.query.order_by(self.model.id).all()

    def get_versions(self, concept_rec_id: int) -> list[BaseDataset]:
        """Every version that shares the concept, oldest first (#33, #36)."""
        if concept_rec_id is None:
            return []
        return (
            self.model.query.join(DSMetaData)
            .filter(DSMetaData.concept_rec_id == concept_rec_id)
            .order_by(DSMetaData.version_major)
            .all()
        )

    def get_latest_version(self, concept_rec_id: int) -> Optional[BaseDataset]:
        versions = self.get_versions(concept_rec_id)
        return versions[-1] if versions else None


class DOIMappingRepository(BaseRepository):
    def __init__(self):
        super().__init__(DOIMapping)

    def get_new_doi(self, old_doi: str) -> str:
        return self.model.query.filter_by(dataset_doi_old=old_doi).first()
