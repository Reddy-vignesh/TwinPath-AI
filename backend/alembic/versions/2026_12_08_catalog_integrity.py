"""Align career fields and add feedback without replacing existing data."""

import sqlalchemy as sa
from alembic import op

revision = "cb0432bf2701"
down_revision = "da28e013adc1"


def upgrade():
    inspector = sa.inspect(op.get_bind())
    profile_fields = {
        "coding_platform": sa.String(50),
        "coding_url": sa.String(2048),
        "coding_profiles": sa.JSON(),
        "career_stage": sa.String(50),
        "education_level": sa.String(50),
        "current_job_role": sa.String(100),
        "years_in_org": sa.Integer(),
        "current_ctc_lpa": sa.Float(),
        "company_type": sa.String(50),
        "preferred_team_size": sa.String(50),
        "preferred_job_location": sa.String(100),
    }
    for table, columns in [
        ("student_profiles", profile_fields),
        ("user_skills", {"application_contexts": sa.JSON()}),
    ]:
        existing = {c["name"] for c in inspector.get_columns(table)}
        for key, typ in columns.items():
            if key not in existing:
                op.add_column(table, sa.Column(key, typ))
    fields = {c["name"] for c in inspector.get_columns("careers")}
    for field, length in [
        ("short_description", 500),
        ("job_outlook", 50),
        ("required_education", 100),
    ]:
        if field not in fields:
            op.add_column("careers", sa.Column(field, sa.String(length)))
    if "education_level_min" in fields:
        op.execute(
            "UPDATE careers SET required_education=education_level_min WHERE required_education IS NULL"
        )
    if not inspector.has_table("feedback_reports"):
        uid = sa.UUID().with_variant(sa.CHAR(36), "sqlite")
        op.create_table(
            "feedback_reports",
            sa.Column("id", uid, primary_key=True),
            sa.Column("user_id", uid, sa.ForeignKey("users.id", ondelete="SET NULL"), index=True),
            sa.Column("user_email", sa.String(255)),
            sa.Column("report_type", sa.String(50), nullable=False, index=True),
            sa.Column("category", sa.String(100)),
            sa.Column("rating", sa.Integer()),
            sa.Column("message", sa.Text(), nullable=False),
            sa.Column("page_url", sa.String(500)),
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
    # These fields and feedback may already have existed before this revision.
    pass
