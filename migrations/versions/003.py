"""dataset versions: concept DOI and major.minor version number in ds_meta_data

Versioning follows Zenodo (#33, #196, #195): every major version is its own dataset, with its own
deposition, DOI and files, and all the versions of a dataset share the same concept.

- ``concept_rec_id`` and ``dataset_concept_doi`` store the concept that Zenodo/fakenodo returns
  (``conceptrecid`` and ``conceptdoi``). They are NULL until the dataset is published.
- ``version_major`` and ``version_minor`` store the version number. Existing datasets become v1.0.
- A concept has at most one dataset per major version: a new minor version updates the same row.

Revision ID: 003
Revises: 002
Create Date: 2026-11-28 12:00:00.000000

"""

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "003"
down_revision = "002"
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table("ds_meta_data", schema=None) as batch_op:
        batch_op.add_column(sa.Column("concept_rec_id", sa.Integer(), nullable=True))
        batch_op.add_column(sa.Column("dataset_concept_doi", sa.String(length=120), nullable=True))
        batch_op.add_column(sa.Column("version_major", sa.Integer(), server_default="1", nullable=False))
        batch_op.add_column(sa.Column("version_minor", sa.Integer(), server_default="0", nullable=False))
        batch_op.create_unique_constraint("uq_ds_meta_data_concept_version_major", ["concept_rec_id", "version_major"])


def downgrade():
    with op.batch_alter_table("ds_meta_data", schema=None) as batch_op:
        batch_op.drop_constraint("uq_ds_meta_data_concept_version_major", type_="unique")
        batch_op.drop_column("version_minor")
        batch_op.drop_column("version_major")
        batch_op.drop_column("dataset_concept_doi")
        batch_op.drop_column("concept_rec_id")
