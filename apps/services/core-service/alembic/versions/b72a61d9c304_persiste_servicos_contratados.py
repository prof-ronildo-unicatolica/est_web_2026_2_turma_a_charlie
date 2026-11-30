"""Persiste os servicos contratados na reserva."""

import sqlalchemy as sa

from alembic import op

revision = "b72a61d9c304"
down_revision = "5196cf4b4f93"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "reservas",
        sa.Column(
            "servicos_contratados",
            sa.JSON(),
            nullable=False,
            server_default=sa.text("'[]'"),
        ),
    )


def downgrade() -> None:
    op.drop_column("reservas", "servicos_contratados")
