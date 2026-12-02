import os
import re
from datetime import date, datetime, time
from pathlib import Path

import unidecode
from splent_framework.repositories.BaseRepository import BaseRepository
from sqlalchemy import func, or_

from app.features.dataset.csv_validator import validate_results_csv
from app.features.dataset.models import (
    Author,
    BaseDataset,
    DataSet,
    DatasetType,
    DSMetaData,
    DSMetrics,
    FootballDataSet,
    PublicationType,
)
from app.features.featuremodel.models import FeatureModel, FMMetaData
from app.features.resultsfile.models import ResultsFile


def _clean_str(value) -> str:
    if value is None or isinstance(value, bool):
        return ""
    return str(value).strip()


def _norm(value) -> str:
    return unidecode.unidecode(_clean_str(value)).lower()


def _parse_int(value) -> int | None:
    """Convierte un valor entero (int o str numérico); devuelve ``None`` si está vacío o no es entero."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    text = str(value).strip()
    if not text:
        return None
    try:
        return int(text)
    except ValueError:
        return None


def _parse_tags(raw_tags) -> list[str]:
    """Normaliza una lista de etiquetas o una cadena separada por comas."""
    if not raw_tags or isinstance(raw_tags, bool):
        return []
    if isinstance(raw_tags, str):
        return [t.strip() for t in raw_tags.split(",") if t.strip()]
    if isinstance(raw_tags, (list, tuple, set)):
        parsed = []
        for item in raw_tags:
            if isinstance(item, str):
                parsed.extend(t.strip() for t in item.split(",") if t.strip())
            elif item is not None and not isinstance(item, bool):
                cleaned = str(item).strip()
                if cleaned:
                    parsed.append(cleaned)
        return parsed
    return []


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
    norm_term = _norm(term)
    if not norm_term:
        return True

    for author in authors or []:
        raw_values = (
            getattr(author, "name", "") or "",
            getattr(author, "affiliation", "") or "",
            getattr(author, "orcid", "") or "",
        )
        for val in raw_values:
            if norm_term in _norm(val):
                return True
    return False


def _extract_dataset_teams(dataset: BaseDataset) -> list[str]:
    """Obtiene los equipos que disputan algún partido en los ficheros CSV de un FootballDataSet."""
    working_dir = os.getenv("WORKING_DIR", "")
    base_dir = Path(working_dir) / "uploads" / f"user_{dataset.user_id}" / f"dataset_{dataset.id}"

    csv_paths: list[Path] = []
    for hubfile in dataset.files():
        if hubfile.name and hubfile.name.lower().endswith(".csv"):
            candidate = base_dir / hubfile.name
            if candidate.is_file():
                csv_paths.append(candidate)

    teams: list[str] = []
    for csv_path in csv_paths:
        validation = validate_results_csv(csv_path)
        teams.extend(validation.teams)
    return teams


class ExploreRepository(BaseRepository):
    def __init__(self):
        super().__init__(BaseDataset)

    def filter(
        self,
        query="",
        sorting="newest",
        publication_type="any",
        tags=[],
        author="",
        date_from=None,
        date_to=None,
        competition="",
        season="",
        country="",
        team="",
        min_matches=None,
        max_matches=None,
        min_teams=None,
        max_teams=None,
        **kwargs,
    ):
        """Filtra datasets (UVL y fútbol) por texto, etiquetas, autor, fechas, dominio y métricas."""
        normalized_query = _norm(query)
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
            filters.append(FootballDataSet.competition.ilike(f"%{word}%"))
            filters.append(FootballDataSet.country.ilike(f"%{word}%"))
            filters.append(FootballDataSet.season.ilike(f"%{word}%"))

        datasets = (
            self.model.query.join(BaseDataset.ds_meta_data)
            .join(DSMetaData.authors)
            .outerjoin(DSMetaData.ds_metrics)
            .outerjoin(DataSet.feature_models)
            .outerjoin(FeatureModel.fm_meta_data)
            .outerjoin(FootballDataSet.results_files)
            .filter(or_(*filters))
            .filter(DSMetaData.dataset_doi.isnot(None))
            .filter(or_(FeatureModel.id.isnot(None), ResultsFile.id.isnot(None)))
        )

        if publication_type != "any":
            matching_type = None
            pub_str = _clean_str(publication_type).lower()
            for member in PublicationType:
                if member.value.lower() == pub_str:
                    matching_type = member
                    break

            if matching_type is not None:
                datasets = datasets.filter(DSMetaData.publication_type == matching_type.name)

        parsed_tags = _parse_tags(tags)
        if parsed_tags:
            datasets = datasets.filter(or_(*(DSMetaData.tags.ilike(f"%{tag}%") for tag in parsed_tags)))

        start_dt = _parse_date_boundary(date_from, end_of_day=False)
        end_dt = _parse_date_boundary(date_to, end_of_day=True)
        if start_dt is not None:
            datasets = datasets.filter(self.model.created_at >= start_dt)
        if end_dt is not None:
            datasets = datasets.filter(self.model.created_at <= end_dt)

        comp_term = _clean_str(competition)
        if comp_term:
            datasets = datasets.filter(FootballDataSet.competition.ilike(f"%{comp_term}%"))

        season_term = _clean_str(season)
        if season_term:
            datasets = datasets.filter(FootballDataSet.season.ilike(f"%{season_term}%"))

        country_term = _clean_str(country)
        if country_term:
            datasets = datasets.filter(FootballDataSet.country.ilike(f"%{country_term}%"))

        team_term = _norm(team)
        if team_term:
            datasets = datasets.filter(BaseDataset.dataset_type == DatasetType.FOOTBALL.value)

        min_m = _parse_int(min_matches)
        max_m = _parse_int(max_matches)
        min_t = _parse_int(min_teams)
        max_t = _parse_int(max_teams)

        if min_m is not None:
            datasets = datasets.filter(DSMetrics.number_of_matches >= min_m)
        if max_m is not None:
            datasets = datasets.filter(DSMetrics.number_of_matches <= max_m)

        teams_col = func.coalesce(DSMetrics.number_of_teams, FootballDataSet.number_of_teams)
        if min_t is not None:
            datasets = datasets.filter(teams_col >= min_t)
        if max_t is not None:
            datasets = datasets.filter(teams_col <= max_t)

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

        author_term = _clean_str(author)
        if author_term:
            filtered_by_author = []
            for ds in unique_results:
                ds_authors = list(ds.ds_meta_data.authors or [])
                if isinstance(ds, DataSet):
                    for fm in ds.feature_models or []:
                        if fm.fm_meta_data and fm.fm_meta_data.authors:
                            ds_authors.extend(fm.fm_meta_data.authors)
                if _author_matches_term(ds_authors, author_term):
                    filtered_by_author.append(ds)
            unique_results = filtered_by_author

        if team_term:
            unique_results = [
                ds for ds in unique_results if any(team_term in _norm(t) for t in _extract_dataset_teams(ds))
            ]

        return unique_results
