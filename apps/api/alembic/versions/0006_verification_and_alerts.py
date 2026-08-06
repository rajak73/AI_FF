"""verification and alerts: identities face dedupe columns, abuse_cases,
alert_preferences, notifications, institution_domains, refresh_tokens
session-limit columns

Revision ID: 0006
Revises: 0005
Create Date: 2026-08-06

"""
from collections.abc import Sequence

import sqlalchemy as sa
from pgvector.sqlalchemy import Vector
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # vector extension already exists (created in 0001).

    # create_type=False: the types are created explicitly below via .create(),
    # so create_table() must not try to (re-)create them itself.
    abuse_case_type = postgresql.ENUM(
        "duplicate_face",
        "session_anomaly",
        "liveness_review",
        name="abuse_case_type",
        create_type=False,
    )
    abuse_case_status = postgresql.ENUM(
        "open", "blocked", "allowed", name="abuse_case_status", create_type=False
    )
    alert_frequency = postgresql.ENUM(
        "instant", "daily", "weekly", "off", name="alert_frequency", create_type=False
    )
    notification_kind = postgresql.ENUM(
        "strong_match",
        "digest",
        "deadline_t3",
        "deadline_t1",
        name="notification_kind",
        create_type=False,
    )
    notification_channel = postgresql.ENUM(
        "push", "email", "whatsapp", name="notification_channel", create_type=False
    )
    notification_status = postgresql.ENUM(
        "queued", "sent", "failed", name="notification_status", create_type=False
    )

    bind = op.get_bind()
    abuse_case_type.create(bind, checkfirst=True)
    abuse_case_status.create(bind, checkfirst=True)
    alert_frequency.create(bind, checkfirst=True)
    notification_kind.create(bind, checkfirst=True)
    notification_channel.create(bind, checkfirst=True)
    notification_status.create(bind, checkfirst=True)

    # identities: face dedupe + selfie retention + biometric consent (US-2.1/2.2)
    op.add_column("identities", sa.Column("face_embedding", Vector(128), nullable=True))
    op.add_column("identities", sa.Column("selfie_ref", sa.String(length=512), nullable=True))
    op.add_column(
        "identities",
        sa.Column("selfie_retention_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "identities",
        sa.Column("liveness_attempts", sa.Integer(), nullable=False, server_default="0"),
    )
    op.add_column(
        "identities",
        sa.Column("consent_biometric_at", sa.DateTime(timezone=True), nullable=True),
    )

    # refresh_tokens: session/device limits (US-2.4)
    op.add_column(
        "refresh_tokens",
        sa.Column("device_fingerprint", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "refresh_tokens", sa.Column("last_used_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_index(
        "ix_refresh_tokens_device_fingerprint", "refresh_tokens", ["device_fingerprint"]
    )

    op.create_table(
        "abuse_cases",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("type", abuse_case_type, nullable=False),
        sa.Column("status", abuse_case_status, nullable=False, server_default="open"),
        sa.Column("evidence", postgresql.JSONB(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("resolved_by", sa.String(length=255), nullable=True),
        sa.Column("resolution_note", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_abuse_cases_user_id", "abuse_cases", ["user_id"])

    op.create_table(
        "alert_preferences",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column("frequency", alert_frequency, nullable=False, server_default="daily"),
        sa.Column("channels", postgresql.JSONB(), nullable=False),
        sa.Column("unsubscribe_token", sa.String(length=64), nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index(
        "ix_alert_preferences_unsubscribe_token", "alert_preferences", ["unsubscribe_token"]
    )

    op.create_table(
        "notifications",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("kind", notification_kind, nullable=False),
        sa.Column("channel", notification_channel, nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column(
            "job_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("jobs.id", ondelete="CASCADE"),
            nullable=True,
        ),
        sa.Column("status", notification_status, nullable=False, server_default="queued"),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_notifications_user_id", "notifications", ["user_id"])
    # Dedupe guard for job-scoped kinds: a job never alerts the same user
    # twice on the same channel (INSERT ... ON CONFLICT DO NOTHING).
    op.create_index(
        "uq_notifications_user_kind_job_channel",
        "notifications",
        ["user_id", "kind", "job_id", "channel"],
        unique=True,
        postgresql_where=sa.text("job_id IS NOT NULL"),
    )

    op.create_table(
        "institution_domains",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("domain", sa.String(length=255), nullable=False, unique=True),
        sa.Column("enabled", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("added_by", sa.String(length=255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_institution_domains_domain", "institution_domains", ["domain"])


def downgrade() -> None:
    op.drop_index("ix_institution_domains_domain", table_name="institution_domains")
    op.drop_table("institution_domains")

    op.drop_index("uq_notifications_user_kind_job_channel", table_name="notifications")
    op.drop_index("ix_notifications_user_id", table_name="notifications")
    op.drop_table("notifications")

    op.drop_index("ix_alert_preferences_unsubscribe_token", table_name="alert_preferences")
    op.drop_table("alert_preferences")

    op.drop_index("ix_abuse_cases_user_id", table_name="abuse_cases")
    op.drop_table("abuse_cases")

    op.drop_index("ix_refresh_tokens_device_fingerprint", table_name="refresh_tokens")
    op.drop_column("refresh_tokens", "last_used_at")
    op.drop_column("refresh_tokens", "device_fingerprint")

    op.drop_column("identities", "consent_biometric_at")
    op.drop_column("identities", "liveness_attempts")
    op.drop_column("identities", "selfie_retention_expires_at")
    op.drop_column("identities", "selfie_ref")
    op.drop_column("identities", "face_embedding")

    bind = op.get_bind()
    postgresql.ENUM(name="notification_status").drop(bind, checkfirst=True)
    postgresql.ENUM(name="notification_channel").drop(bind, checkfirst=True)
    postgresql.ENUM(name="notification_kind").drop(bind, checkfirst=True)
    postgresql.ENUM(name="alert_frequency").drop(bind, checkfirst=True)
    postgresql.ENUM(name="abuse_case_status").drop(bind, checkfirst=True)
    postgresql.ENUM(name="abuse_case_type").drop(bind, checkfirst=True)
