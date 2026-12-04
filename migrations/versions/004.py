"""metadata change log: who edited which field of a dataset, when, from what to what

Every edit of a dataset's metadata (#37) leaves one row per changed field (#39), so that the page of
the dataset can show its history. ``old_value`` and ``new_value`` are NULL when the field was or is
empty. Deleting a dataset deletes its log, which the application does through the relationship.

Revision ID: 004
Revises: 003
Create Date: 2026-12-04 12:00:00.000000

"""

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision = "004"
down_revision = "003"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "metadata_change",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("data_set_id", sa.Integer(), nullable=False),
        sa.Column("user_id", sa.Integer(), nullable=False),
        sa.Column("changed_at", sa.DateTime(), nullable=False),
        sa.Column("field", sa.String(length=60), nullable=False),
        sa.Column("old_value", sa.Text(), nullable=True),
        sa.Column("new_value", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["data_set_id"], ["data_set.id"]),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"]),
        sa.PrimaryKeyConstraint("id"),
    )


def downgrade():
    op.drop_table("metadata_change")
