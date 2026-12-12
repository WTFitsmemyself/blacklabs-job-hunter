"""M4: contacts, applications, drafts, tailored CVs, Gmail connection, audit log."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0004"
down_revision = "0003"
JSON = sa.JSON().with_variant(postgresql.JSONB(), "postgresql")
ts = lambda: sa.DateTime(timezone=True)  # noqa: E731
now = sa.func.now()


def fk(col, table, nullable=False, ondelete="CASCADE"):
    return sa.Column(col, sa.Integer, sa.ForeignKey(f"{table}.id", ondelete=ondelete), nullable=nullable)


def upgrade() -> None:
    op.create_table("contacts", sa.Column("id", sa.Integer, primary_key=True), fk("user_id", "users"), fk("job_id", "jobs"),
                    sa.Column("company_name", sa.String(200), nullable=False), sa.Column("name", sa.String(200)), sa.Column("role", sa.String(200)),
                    sa.Column("email", sa.String(320), nullable=False), sa.Column("kind", sa.String(10), nullable=False),
                    sa.Column("source_url", sa.Text), sa.Column("source_type", sa.String(10), nullable=False),
                    sa.Column("status", sa.String(20), nullable=False), sa.Column("retrieved_at", ts(), nullable=False, server_default=now),
                    sa.UniqueConstraint("user_id", "job_id", "email"))
    op.create_index("ix_contacts_user_id", "contacts", ["user_id"])
    op.create_index("ix_contacts_job_id", "contacts", ["job_id"])
    op.create_table("applications", sa.Column("id", sa.Integer, primary_key=True), fk("user_id", "users"), fk("job_id", "jobs"),
                    fk("contact_id", "contacts", True, "SET NULL"), sa.Column("apply_mode", sa.String(10), nullable=False),
                    sa.Column("status", sa.String(20), nullable=False), sa.Column("prep_status", sa.String(10), nullable=False),
                    sa.Column("prep_error", sa.Text), sa.Column("attach", sa.String(10), nullable=False), sa.Column("notes", sa.Text),
                    sa.Column("follow_up_at", ts()), sa.Column("created_at", ts(), nullable=False, server_default=now),
                    sa.Column("updated_at", ts(), nullable=False, server_default=now), sa.UniqueConstraint("user_id", "job_id"))
    op.create_index("ix_applications_user_id", "applications", ["user_id"])
    op.create_table("email_drafts", sa.Column("id", sa.Integer, primary_key=True), fk("application_id", "applications"),
                    sa.Column("to_email", sa.String(320)), sa.Column("subject", sa.String(300), nullable=False), sa.Column("body", sa.Text, nullable=False),
                    sa.Column("generated_by", sa.String(10), nullable=False), sa.Column("approved_hash", sa.String(40)),
                    sa.Column("approved_at", ts()), sa.Column("sent_at", ts()), sa.Column("gmail_message_id", sa.String(100)),
                    sa.Column("gmail_thread_id", sa.String(100)), sa.Column("send_error", sa.Text),
                    sa.Column("updated_at", ts(), nullable=False, server_default=now), sa.UniqueConstraint("application_id"))
    op.create_table("tailored_resumes", sa.Column("id", sa.Integer, primary_key=True), fk("application_id", "applications"),
                    sa.Column("content", JSON, nullable=False), sa.Column("changes", JSON, nullable=False),
                    sa.Column("file_key", sa.String(255), nullable=False), sa.Column("sha256", sa.String(64), nullable=False),
                    sa.Column("created_at", ts(), nullable=False, server_default=now), sa.UniqueConstraint("application_id"))
    op.create_table("gmail_connections", sa.Column("id", sa.Integer, primary_key=True), fk("user_id", "users"),
                    sa.Column("email", sa.String(320), nullable=False), sa.Column("refresh_token_enc", sa.Text, nullable=False),
                    sa.Column("connected_at", ts(), nullable=False, server_default=now), sa.UniqueConstraint("user_id"))
    op.create_table("audit_log", sa.Column("id", sa.Integer, primary_key=True), fk("user_id", "users"),
                    sa.Column("actor", sa.String(10), nullable=False), sa.Column("action", sa.String(40), nullable=False),
                    sa.Column("entity", sa.String(30), nullable=False), sa.Column("entity_id", sa.Integer),
                    sa.Column("payload", JSON, nullable=False), sa.Column("created_at", ts(), nullable=False, server_default=now))
    op.create_index("ix_audit_log_user_id", "audit_log", ["user_id"])
    op.create_index("ix_audit_log_created_at", "audit_log", ["created_at"])


def downgrade() -> None:
    for t in ("audit_log", "gmail_connections", "tailored_resumes", "email_drafts", "applications", "contacts"):
        op.drop_table(t)
