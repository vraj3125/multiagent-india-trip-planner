"""Soft-delete (archive) for itinerary versions and approval record on trips.

Revision ID: 0002
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def _has(table: str, col: str) -> bool:
    return col in {c["name"] for c in sa.inspect(op.get_bind()).get_columns(table)}


def upgrade() -> None:
    json_t = sa.JSON().with_variant(sa.dialects.postgresql.JSONB(), "postgresql")
    for table, col, type_, kw in [
        ("itineraries", "archived", sa.Boolean(), {"nullable": False, "server_default": sa.false()}),
        ("itineraries", "archived_at", sa.DateTime(timezone=True), {}),
        ("trips", "approved_version", sa.Integer(), {}),
        ("trips", "approved_at", sa.DateTime(timezone=True), {}),
        ("trips", "booking", json_t, {}),
    ]:
        if not _has(table, col):
            op.add_column(table, sa.Column(col, type_, **kw))


def downgrade() -> None:
    for table, col in [("itineraries", "archived"), ("itineraries", "archived_at"), ("trips", "approved_version"), ("trips", "approved_at"), ("trips", "booking")]:
        op.drop_column(table, col)
