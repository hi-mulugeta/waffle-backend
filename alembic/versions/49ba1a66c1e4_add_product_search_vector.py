"""add product search vector

Revision ID: 49ba1a66c1e4
Revises: 5a1b187f59b6
Create Date: 2026-12-22 19:55:46.477986

"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "49ba1a66c1e4"
down_revision: Union[str, Sequence[str], None] = "5a1b187f59b6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade():
    op.execute("""
    ALTER TABLE products ADD COLUMN search_vector tsvector
    GENERATED ALWAYS AS (
        to_tsvector('english', coalesce(title, '') || ' ' || coalesce(description, ''))
    ) STORED
""")

    op.execute("CREATE INDEX idx_products_search ON products USING GIN(search_vector)")


def downgrade():
    op.execute("DROP INDEX IF EXISTS idx_products_search")
    op.execute("ALTER TABLE products DROP COLUMN IF EXISTS search_vector")
