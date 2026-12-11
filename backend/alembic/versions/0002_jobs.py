"""M2: job sources, company boards, jobs, per-user job state."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0002"
down_revision = "0001"

JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    ts = lambda: sa.DateTime(timezone=True)  # noqa: E731
    now = sa.func.now()
    op.create_table("job_sources", sa.Column("key", sa.String(40), primary_key=True),
                    sa.Column("last_attempt_at", ts()), sa.Column("last_success_at", ts()), sa.Column("last_error", sa.Text),
                    sa.Column("last_new_count", sa.Integer, nullable=False, server_default="0"),
                    sa.Column("running", sa.Boolean, nullable=False, server_default=sa.false()))
    op.create_table("company_boards", sa.Column("id", sa.Integer, primary_key=True), sa.Column("provider", sa.String(20), nullable=False),
                    sa.Column("token", sa.String(80), nullable=False), sa.Column("company_name", sa.String(200), nullable=False),
                    sa.Column("created_at", ts(), nullable=False, server_default=now), sa.UniqueConstraint("provider", "token"))
    op.create_table("jobs", sa.Column("id", sa.Integer, primary_key=True), sa.Column("source", sa.String(40), nullable=False),
                    sa.Column("external_id", sa.String(200), nullable=False), sa.Column("board", sa.String(80)),
                    sa.Column("title", sa.String(300), nullable=False), sa.Column("company_name", sa.String(200), nullable=False),
                    sa.Column("company_logo", sa.Text), sa.Column("url", sa.Text, nullable=False), sa.Column("apply_url", sa.Text),
                    sa.Column("description", sa.Text, nullable=False, server_default=""), sa.Column("location_raw", sa.String(300)),
                    sa.Column("remote_type", sa.String(12), nullable=False, server_default="unknown"),
                    sa.Column("remote_regions", JSON, nullable=False), sa.Column("employment_type", sa.String(20)),
                    sa.Column("seniority", sa.String(20)), sa.Column("salary_min", sa.Integer), sa.Column("salary_max", sa.Integer),
                    sa.Column("salary_currency", sa.String(3)), sa.Column("tags", JSON, nullable=False), sa.Column("posted_at", ts()),
                    sa.Column("first_seen_at", ts(), nullable=False), sa.Column("last_seen_at", ts(), nullable=False),
                    sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
                    sa.Column("canonical_hash", sa.String(40), nullable=False),
                    sa.Column("duplicate_of_id", sa.Integer, sa.ForeignKey("jobs.id", ondelete="SET NULL")),
                    sa.UniqueConstraint("source", "external_id"))
    op.create_index("ix_jobs_source", "jobs", ["source"])
    op.create_index("ix_jobs_canonical_hash", "jobs", ["canonical_hash"])
    op.create_index("ix_jobs_listing", "jobs", ["is_active", "posted_at"])
    op.create_table("job_states", sa.Column("id", sa.Integer, primary_key=True),
                    sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
                    sa.Column("job_id", sa.Integer, sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
                    sa.Column("state", sa.String(10), nullable=False), sa.Column("updated_at", ts(), nullable=False, server_default=now),
                    sa.UniqueConstraint("user_id", "job_id"))
    op.create_index("ix_job_states_user_id", "job_states", ["user_id"])
    op.create_index("ix_job_states_job_id", "job_states", ["job_id"])


def downgrade() -> None:
    for t in ("job_states", "jobs", "company_boards", "job_sources"):
        op.drop_table(t)
