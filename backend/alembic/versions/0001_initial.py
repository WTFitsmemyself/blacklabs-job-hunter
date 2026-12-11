"""M1 tables. Skips tables that M1's create_all already made, so existing installs upgrade cleanly."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0001"
down_revision = None

JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")


def upgrade() -> None:
    have = set(sa.inspect(op.get_bind()).get_table_names())
    ts = lambda: sa.DateTime(timezone=True)  # noqa: E731
    now = sa.func.now()
    if "users" not in have:
        op.create_table("users", sa.Column("id", sa.Integer, primary_key=True), sa.Column("email", sa.String(320), nullable=False),
                        sa.Column("name", sa.String(200)), sa.Column("picture", sa.Text), sa.Column("created_at", ts(), nullable=False, server_default=now))
        op.create_index("ix_users_email", "users", ["email"], unique=True)
    if "resumes" not in have:
        op.create_table("resumes", sa.Column("id", sa.Integer, primary_key=True),
                        sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
                        sa.Column("filename", sa.String(255), nullable=False), sa.Column("file_key", sa.String(255), nullable=False),
                        sa.Column("sha256", sa.String(64), nullable=False), sa.Column("size", sa.Integer, nullable=False),
                        sa.Column("is_primary", sa.Boolean, nullable=False, server_default=sa.false()),
                        sa.Column("status", sa.String(20), nullable=False, server_default="pending"), sa.Column("error", sa.Text),
                        sa.Column("text", sa.Text), sa.Column("parsed_json", JSON), sa.Column("created_at", ts(), nullable=False, server_default=now))
        op.create_index("ix_resumes_user_id", "resumes", ["user_id"])
    for name in ("profiles", "preferences"):
        if name not in have:
            op.create_table(name, sa.Column("id", sa.Integer, primary_key=True),
                            sa.Column("user_id", sa.Integer, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False, unique=True),
                            sa.Column("data", JSON, nullable=False),
                            *([sa.Column("source_resume_id", sa.Integer)] if name == "profiles" else []),
                            sa.Column("updated_at", ts(), nullable=False, server_default=now))


def downgrade() -> None:
    for t in ("preferences", "profiles", "resumes", "users"):
        op.drop_table(t)
