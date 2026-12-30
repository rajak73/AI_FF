"""Keep ambiguous canonical skill names case-sensitive in job descriptions."""

import sqlalchemy as sa

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "skills",
        sa.Column("match_case", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.execute("UPDATE skills SET match_case = true WHERE canonical_name IN ('Go', 'R', 'Excel')")


def downgrade() -> None:
    op.drop_column("skills", "match_case")
