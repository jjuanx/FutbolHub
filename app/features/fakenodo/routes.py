"""Availability endpoint; deposition operations belong to issue #27."""

from app.features.fakenodo import fakenodo_bp


@fakenodo_bp.get("/health")
def health():
    return {"service": "fakenodo", "status": "ok"}, 200
