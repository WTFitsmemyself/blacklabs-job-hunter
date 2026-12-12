"""M3: per-user job match scores."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003"
down_revision = "0002"

JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    op.create_table("job_matches", sa.Column("id", sa.Integer, primary_key=True),
                    sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
                    sa.Column("job_id", sa.Integer, sa.ForeignKey("jobs.id", ondelete="CASCADE"), nullable=False),
                    sa.Column("profile_hash", sa.String(40), nullable=False), sa.Column("score", sa.Integer, nullable=False),
                    sa.Column("skills_score", sa.Integer, nullable=False), sa.Column("experience_score", sa.Integer, nullable=False),
                    sa.Column("seniority_score", sa.Integer, nullable=False), sa.Column("industry_score", sa.Integer, nullable=False),
                    sa.Column("remote_score", sa.Integer, nullable=False), sa.Column("gate_failed", sa.Text),
                    sa.Column("reasons", JSON, nullable=False), sa.Column("method", sa.String(10), nullable=False),
                    sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
                    sa.UniqueConstraint("user_id", "job_id"))
    op.create_index("ix_job_matches_job_id", "job_matches", ["job_id"])
    op.create_index("ix_job_matches_rank", "job_matches", ["user_id", "score"])


def downgrade() -> None:
    op.drop_table("job_matches")
