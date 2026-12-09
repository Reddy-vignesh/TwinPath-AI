"""Add shared throttling and supply the OTP table missing from earlier migrations."""

import sqlalchemy as sa
from alembic import op

revision = "da28e013adc1"
down_revision = "4c63d255c171"


def upgrade():
    op.create_table(
        "auth_limits",
        sa.Column("key", sa.String(64), primary_key=True),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("until", sa.BigInteger(), nullable=False),
    )
    op.create_index("ix_auth_limits_until", "auth_limits", ["until"])
    if not sa.inspect(op.get_bind()).has_table("otp_verifications"):
        op.create_table(
            "otp_verifications",
            sa.Column("id", sa.Uuid().with_variant(sa.CHAR(36), "sqlite"), primary_key=True),
            sa.Column("email", sa.String(255), nullable=False, index=True),
            sa.Column("otp_code", sa.String(255), nullable=False),
            sa.Column("purpose", sa.String(50), nullable=False),
            sa.Column("is_used", sa.Boolean(), nullable=False),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column(
                "created_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
            sa.Column(
                "updated_at",
                sa.DateTime(timezone=True),
                server_default=sa.func.now(),
                nullable=False,
            ),
        )


def downgrade():
    # Preserve OTP records, which may predate this migration.
    op.drop_table("auth_limits")
