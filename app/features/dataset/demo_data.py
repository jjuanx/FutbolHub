"""Demo data on Render (#62).

The database lives in filess.io and survives every deploy, but the files live on the container's disk,
which Render's free plan wipes on every deploy and every time the service sleeps. On every boot the
Render entrypoint calls :func:`prepare_demo_data`, which:

1. Runs every feature seeder when the example users are missing (an empty production database).
2. Copies back the example files of the seeded datasets that are missing on disk, so their pages,
   standings and downloads keep working.

Files uploaded on Render are not restored: there is no copy of them outside the wiped disk.
"""

import importlib
import importlib.util
import inspect
import logging
import os
import pkgutil
import shutil
from pathlib import Path

from splent_framework.seeders.BaseSeeder import BaseSeeder

from app import db
from app.features.auth.models import User
from app.features.dataset import storage
from app.features.dataset.models import BaseDataset, DSMetaData

logger = logging.getLogger(__name__)

# The seeders give every example dataset a DOI under this prefix and create this user first.
SEED_DOI_PREFIX = "10.1234/"
SEED_MARKER_EMAIL = "user1@example.com"

_HERE = Path(__file__).resolve().parent
EXAMPLE_DIRS = (_HERE / "csv_examples", _HERE / "uvl_examples")


def discover_seeders():
    """Every ``BaseSeeder`` declared in ``app/features/<feature>/seeders.py``, by priority (as ``rosemary db:seed``)."""
    import app.features as features_pkg

    seeders = []
    for _, name, ispkg in pkgutil.iter_modules(features_pkg.__path__):
        if not ispkg or importlib.util.find_spec(f"app.features.{name}.seeders") is None:
            continue
        module = importlib.import_module(f"app.features.{name}.seeders")
        for candidate in vars(module).values():
            if (
                inspect.isclass(candidate)
                and issubclass(candidate, BaseSeeder)
                and candidate is not BaseSeeder
                and candidate.__module__ == module.__name__
            ):
                seeders.append(candidate())
    seeders.sort(key=lambda seeder: getattr(seeder, "priority", 0))
    return seeders


def seed_if_empty() -> bool:
    """Run every seeder unless the example users already exist. Returns whether it seeded."""
    if User.query.filter_by(email=SEED_MARKER_EMAIL).first() is not None:
        return False
    for seeder in discover_seeders():
        try:
            seeder.run()
            logger.info("%s performed", type(seeder).__name__)
        except Exception:
            # Same as rosemary db:seed: one broken seeder must not stop the others or the boot.
            db.session.rollback()
            logger.exception("%s failed", type(seeder).__name__)
    return True


def _example(name):
    for folder in EXAMPLE_DIRS:
        candidate = Path(folder) / name
        if candidate.is_file():
            return candidate
    return None


def restore_example_files() -> int:
    """Copy back the missing files of the seeded datasets. Returns how many files it copied."""
    restored = 0
    seeded = BaseDataset.query.join(DSMetaData).filter(DSMetaData.dataset_doi.like(f"{SEED_DOI_PREFIX}%")).all()
    for dataset in seeded:
        if storage.version_major(dataset) != 1:
            # A new major version has files that only its owner uploaded: the examples are not them.
            continue
        folder = storage.version_folder(dataset)
        for hubfile in dataset.files():
            target = os.path.join(folder, hubfile.name)
            source = _example(hubfile.name)
            if os.path.exists(target) or source is None:
                continue
            os.makedirs(folder, exist_ok=True)
            shutil.copy(source, target)
            restored += 1
    return restored


def prepare_demo_data():
    """Seed an empty database and restore the example files. Returns ``(seeded, restored)``."""
    seeded = seed_if_empty()
    restored = restore_example_files()
    logger.info("Demo data: seeded=%s, restored files=%s", seeded, restored)
    return seeded, restored
