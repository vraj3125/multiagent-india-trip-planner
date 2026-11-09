"""Initial schema plus PostGIS geography columns.

Revision ID: 0001
"""
from alembic import op

from app.db.tables import Base

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

GEO_TABLES = ("destinations", "attractions")


def upgrade() -> None:
    bind = op.get_bind()
    postgres = bind.dialect.name == "postgresql"
    if postgres:
        op.execute("CREATE EXTENSION IF NOT EXISTS postgis")
    Base.metadata.create_all(bind)
    if postgres:
        for table in GEO_TABLES:
            op.execute(
                f"ALTER TABLE {table} ADD COLUMN geog geography(Point,4326) "
                "GENERATED ALWAYS AS (ST_SetSRID(ST_MakePoint(lon, lat), 4326)::geography) STORED"
            )
            op.execute(f"CREATE INDEX ix_{table}_geog ON {table} USING GIST (geog)")


def downgrade() -> None:
    Base.metadata.drop_all(op.get_bind())
