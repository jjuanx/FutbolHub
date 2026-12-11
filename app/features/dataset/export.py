"""Exportación a JSON de un dataset de fútbol para FutbolHub (issue #22).

El documento reúne tres bloques:
- ``metadata``: metadatos del dataset (título, autores, versión, competición, temporada...).
- ``matches``: todos los partidos de los ficheros CSV del dataset.
- ``standings``: clasificación calculada con el servicio de #19 (`StandingsService`), sin duplicar sus reglas.
"""

from __future__ import annotations

import json
from typing import Any

from app.features.dataset.csv_validator import MatchRecord
from app.features.dataset.models import BaseDataset, FootballDataSet
from app.features.dataset.standings import StandingsService, extract_matches_from_sources

EXPORT_FORMAT_VERSION = 1


class DatasetExportError(Exception):
    """El dataset no se puede exportar a JSON (no es de fútbol o sus CSV no son válidos)."""


def match_to_dict(match: MatchRecord) -> dict[str, Any]:
    """Un partido como diccionario serializable a JSON (la fecha en formato AAAA-MM-DD)."""
    return {
        "jornada": match.jornada,
        "fecha": match.fecha.isoformat() if match.fecha else None,
        "local": match.local,
        "visitante": match.visitante,
        "goles_local": match.goles_local,
        "goles_visitante": match.goles_visitante,
    }


def _metadata(dataset: FootballDataSet, number_of_matches: int, number_of_teams: int) -> dict[str, Any]:
    meta = dataset.ds_meta_data
    return {
        "id": dataset.id,
        "title": meta.title,
        "description": meta.description,
        "authors": [author.to_dict() for author in meta.authors],
        "tags": meta.tags.split(",") if meta.tags else [],
        "version": dataset.get_version(),
        "dataset_doi": meta.dataset_doi,
        "dataset_concept_doi": meta.dataset_concept_doi,
        "publication_doi": meta.publication_doi,
        "created_at": dataset.created_at.isoformat() if dataset.created_at else None,
        "dataset_type": dataset.dataset_type,
        "competition": dataset.competition,
        "country": dataset.country,
        "season": dataset.season,
        "declared_number_of_teams": dataset.number_of_teams,
        "data_source": dataset.data_source,
        "files": [file.name for file in dataset.files()],
        "number_of_matches": number_of_matches,
        "number_of_teams": number_of_teams,
    }


def build_json_export(dataset: BaseDataset) -> dict[str, Any]:
    """Construye el documento JSON de un dataset de fútbol: metadatos, partidos y clasificación.

    Lanza `DatasetExportError` si el dataset no es de fútbol o si algún CSV no se puede leer.
    """
    if not isinstance(dataset, FootballDataSet):
        raise DatasetExportError("Solo los datasets de fútbol se pueden exportar a JSON.")

    try:
        matches = extract_matches_from_sources(dataset)
    except ValueError as error:
        raise DatasetExportError(str(error)) from error

    ordered = sorted(matches, key=lambda m: (m.jornada, m.fecha, m.local.casefold(), m.visitante.casefold()))
    standings = StandingsService().calculate_as_dicts(ordered)

    return {
        "format_version": EXPORT_FORMAT_VERSION,
        "metadata": _metadata(dataset, number_of_matches=len(ordered), number_of_teams=len(standings)),
        "matches": [match_to_dict(match) for match in ordered],
        "standings": standings,
    }


def dumps_json_export(document: dict[str, Any]) -> str:
    """Serializa el documento con sangría y sin escapar los acentos de los nombres de equipos."""
    return json.dumps(document, ensure_ascii=False, indent=2)
