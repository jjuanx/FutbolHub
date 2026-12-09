"""Where the files of a dataset live on disk (#34).

Every major version keeps its own files: ``uploads/user_<id>/dataset_<id>/v<N>/``, where ``N`` is the
``version_major`` of the dataset (#33). A new major version (#35) is its own dataset with its own folder,
so publishing it never touches the files of the previous one.

Datasets uploaded before #34 have their files directly in ``dataset_<id>/``. They are read from there
until they are moved: ``files_folder`` falls back to that folder when it holds files and the folder of
the version does not exist, and ``move_legacy_files`` moves them into ``v<N>/``.
"""

import os
import shutil


def uploads_root() -> str:
    """The uploads folder of the application, under ``WORKING_DIR`` (the root the upload and the seeders use)."""
    return os.path.join(os.getenv("WORKING_DIR", ""), "uploads")


def dataset_root(user_id, dataset_id, root: str | None = None) -> str:
    """``<uploads>/user_<id>/dataset_<id>``: the folder of a dataset, with one subfolder per major version."""
    return os.path.join(root if root is not None else uploads_root(), f"user_{user_id}", f"dataset_{dataset_id}")


def version_major(dataset) -> int:
    """The major version of ``dataset`` (1 when it has no metadata yet)."""
    value = getattr(getattr(dataset, "ds_meta_data", None), "version_major", None)
    return value if isinstance(value, int) and value >= 1 else 1


def version_folder(dataset, user_id=None, root: str | None = None) -> str:
    """Where the files of the current version of ``dataset`` are written: ``dataset_<id>/v<N>``."""
    owner = dataset.user_id if user_id is None else user_id
    return os.path.join(dataset_root(owner, dataset.id, root), f"v{version_major(dataset)}")


def files_folder(dataset, user_id=None, root: str | None = None) -> str:
    """Where the files of ``dataset`` are read from: its version folder, or the folder of before #34."""
    folder = version_folder(dataset, user_id, root)
    if os.path.isdir(folder):
        return folder
    legacy = os.path.dirname(folder)
    if _legacy_files(legacy):
        return legacy
    return folder


def move_legacy_files(dataset, user_id=None, root: str | None = None) -> int:
    """Move the files of a dataset uploaded before #34 into its version folder. Returns how many moved."""
    folder = version_folder(dataset, user_id, root)
    legacy = os.path.dirname(folder)
    names = _legacy_files(legacy)
    if not names:
        return 0
    os.makedirs(folder, exist_ok=True)
    for name in names:
        shutil.move(os.path.join(legacy, name), os.path.join(folder, name))
    return len(names)


def _legacy_files(folder: str) -> list[str]:
    """The plain files directly under ``folder`` (the version folders and anything else are left alone)."""
    if not os.path.isdir(folder):
        return []
    return sorted(name for name in os.listdir(folder) if os.path.isfile(os.path.join(folder, name)))
