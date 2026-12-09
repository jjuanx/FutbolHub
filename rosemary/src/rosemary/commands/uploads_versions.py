"""``rosemary uploads:versions`` — move the files of the datasets of before #34 into ``v<N>/``.

The application already reads those files from their old folder, so running it is optional: it only
leaves every dataset with the layout of #34 (``uploads/user_<id>/dataset_<id>/v<N>/``).
"""

import click
from flask.cli import with_appcontext


@click.command("uploads:versions", help="Move the files of older datasets into their version folder (v<N>).")
@with_appcontext
def uploads_versions():
    from app.features.dataset import storage
    from app.features.dataset.models import BaseDataset

    moved = datasets = 0
    for dataset in BaseDataset.query.order_by(BaseDataset.id).all():
        count = storage.move_legacy_files(dataset)
        if count:
            datasets += 1
            moved += count
            click.echo(f"dataset {dataset.id}: {count} file(s) -> {storage.version_folder(dataset)}")
    click.echo(click.style(f"{moved} file(s) of {datasets} dataset(s) moved.", fg="green"))
