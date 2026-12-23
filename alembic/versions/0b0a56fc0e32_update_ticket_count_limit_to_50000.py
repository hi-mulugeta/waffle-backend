"""update ticket_count limit to 50000

Revision ID: 0b0a56fc0e32
Revises: b71df7ca70b5
Create Date: 2026-12-20 22:57:09.367744

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '0b0a56fc0e32'
down_revision: Union[str, Sequence[str], None] = 'b71df7ca70b5'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    pass


def downgrade() -> None:
    """Downgrade schema."""
    pass
