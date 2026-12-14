"""M5: response tracking, replies, follow-ups, Gmail scopes."""
import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"
ts = lambda: sa.DateTime(timezone=True)  # noqa: E731


def upgrade() -> None:
    op.add_column("applications", sa.Column("response_at", ts()))
    op.add_column("gmail_connections", sa.Column("scopes", sa.Text, nullable=False, server_default="send"))
    op.create_table("replies", sa.Column("id", sa.Integer, primary_key=True),
                    sa.Column("application_id", sa.Integer, sa.ForeignKey("applications.id", ondelete="CASCADE"), nullable=False),
                    sa.Column("gmail_message_id", sa.String(100), nullable=False, unique=True), sa.Column("from_text", sa.String(300), nullable=False),
                    sa.Column("received_at", ts(), nullable=False), sa.Column("snippet", sa.String(300), nullable=False),
                    sa.Column("kind", sa.String(10), nullable=False), sa.Column("suggestion", sa.String(12)), sa.Column("seen", sa.Boolean, nullable=False, server_default=sa.false()))
    op.create_index("ix_replies_application_id", "replies", ["application_id"])
    op.create_table("followups", sa.Column("id", sa.Integer, primary_key=True),
                    sa.Column("application_id", sa.Integer, sa.ForeignKey("applications.id", ondelete="CASCADE"), nullable=False),
                    sa.Column("n", sa.Integer, nullable=False), sa.Column("status", sa.String(10), nullable=False),
                    sa.Column("subject", sa.String(300), nullable=False), sa.Column("body", sa.Text, nullable=False),
                    sa.Column("generated_by", sa.String(10), nullable=False), sa.Column("approved_hash", sa.String(40)), sa.Column("approved_at", ts()),
                    sa.Column("sent_at", ts()), sa.Column("gmail_message_id", sa.String(100)), sa.Column("send_error", sa.Text),
                    sa.Column("created_at", ts(), nullable=False, server_default=sa.func.now()))
    op.create_index("ix_followups_application_id", "followups", ["application_id"])


def downgrade() -> None:
    op.drop_table("followups")
    op.drop_table("replies")
    op.drop_column("gmail_connections", "scopes")
    op.drop_column("applications", "response_at")
