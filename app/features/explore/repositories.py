import re
from datetime import date, datetime, time

import unidecode
from splent_framework.repositories.BaseRepository import BaseRepository
from sqlalchemy import or_

from app.features.dataset.models import Author, DataSet, DSMetaData, PublicationType
from app.features.featuremodel.models import FeatureModel, FMMetaData


def _parse_date_boundary(value, end_of_day: bool = False) -> datetime | None:
    """Convierte una fecha (str 'AAAA-MM-DD', date o datetime) en un límite datetime (UTC).

    Si el valor está vacío o tiene un formato no válido, devuelve ``None`` y el filtro se ignora.
    """
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, datetime):
        return value
    if isinstance(value, date):
        return datetime.combine(value, time.max if end_of_day else time.min)
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned:
            return None
        try:
            parsed_date = datetime.strptime(cleaned, "%Y-%m-%d").date()
            return datetime.combine(parsed_date, time.max if end_of_day else time.min)
        except ValueError:
            try:
                return datetime.fromisoformat(cleaned)
            except ValueError:
                return None
    return None


def _author_matches_term(authors, term: str) -> bool:
    """Comprueba si algún autor coincide en nombre, afiliación u ORCID (insensible a mayúsculas y tildes)."""
    norm_term = unidecode.unidecode(term.strip()).lower()
    if not norm_term:
        return True

    for author in authors or []:
        raw_values = (
            getattr(author, "name", "") or "",
            getattr(author, "affiliation", "") or "",
            getattr(author, "orcid", "") or "",
        )
        for val in raw_values:
            if norm_term in unidecode.unidecode(str(val)).lower():
                return True
    return False


class ExploreRepository(BaseRepository):
    def __init__(self):
        super().__init__(DataSet)

    def filter(
        self,
        query="",
        sorting="newest",
        publication_type="any",
        tags=[],
        author="",
        date_from=None,
        date_to=None,
        **kwargs,
    ):
        """Filtra datasets por texto, tipo de publicación, etiquetas, autor y rango de fechas (created_at UTC).

        Las fechas mal formadas en ``date_from`` o ``date_to`` se ignoran sin lanzar error.
        """
        normalized_query = unidecode.unidecode(str(query or "")).lower()
        cleaned_query = re.sub(r'[,.":\'()\[\]^;!¡¿?]', "", normalized_query)

        filters = []
        for word in cleaned_query.split():
            filters.append(DSMetaData.title.ilike(f"%{word}%"))
            filters.append(DSMetaData.description.ilike(f"%{word}%"))
            filters.append(Author.name.ilike(f"%{word}%"))
            filters.append(Author.affiliation.ilike(f"%{word}%"))
            filters.append(Author.orcid.ilike(f"%{word}%"))
            filters.append(FMMetaData.uvl_filename.ilike(f"%{word}%"))
            filters.append(FMMetaData.title.ilike(f"%{word}%"))
            filters.append(FMMetaData.description.ilike(f"%{word}%"))
            filters.append(FMMetaData.publication_doi.ilike(f"%{word}%"))
            filters.append(FMMetaData.tags.ilike(f"%{word}%"))
            filters.append(DSMetaData.tags.ilike(f"%{word}%"))

        datasets = (
            self.model.query.join(DataSet.ds_meta_data)
            .join(DSMetaData.authors)
            .join(DataSet.feature_models)
            .join(FeatureModel.fm_meta_data)
            .filter(or_(*filters))
            .filter(DSMetaData.dataset_doi.isnot(None))
        )

        if publication_type != "any":
            matching_type = None
            for member in PublicationType:
                if member.value.lower() == str(publication_type).lower():
                    matching_type = member
                    break

            if matching_type is not None:
                datasets = datasets.filter(DSMetaData.publication_type == matching_type.name)

        if tags:
            datasets = datasets.filter(or_(*(DSMetaData.tags.ilike(f"%{tag}%") for tag in tags)))

        start_dt = _parse_date_boundary(date_from, end_of_day=False)
        end_dt = _parse_date_boundary(date_to, end_of_day=True)

        if start_dt is not None:
            datasets = datasets.filter(self.model.created_at >= start_dt)
        if end_dt is not None:
            datasets = datasets.filter(self.model.created_at <= end_dt)

        if sorting == "oldest":
            datasets = datasets.order_by(self.model.created_at.asc())
        else:
            datasets = datasets.order_by(self.model.created_at.desc())

        results = datasets.all()

        unique_results = []
        seen_ids = set()
        for ds in results:
            if ds.id not in seen_ids:
                seen_ids.add(ds.id)
                unique_results.append(ds)

        author_term = str(author if author is not None else "").strip()
        if author_term:
            filtered_by_author = []
            for ds in unique_results:
                ds_authors = list(ds.ds_meta_data.authors or [])
                for fm in ds.feature_models or []:
                    if fm.fm_meta_data and fm.fm_meta_data.authors:
                        ds_authors.extend(fm.fm_meta_data.authors)

                if _author_matches_term(ds_authors, author_term):
                    filtered_by_author.append(ds)
            unique_results = filtered_by_author

        return unique_results
