"""merge migration heads

Revision ID: b02926fa1d2f
Revises: 20261225_0003, d5fbbe6cac1e
Create Date: 2026-12-25 22:57:07.590723

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = 'b02926fa1d2f'
down_revision: Union[str, None] = ('20261225_0003', 'd5fbbe6cac1e')
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    pass


def downgrade() -> None:
    pass
