"""Track live sessions independently of imported audio."""

from alembic import op
import sqlalchemy as sa

revision = "0005"
down_revision = "0004"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "captures",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("status", sa.String(), nullable=False),
        sa.Column("options", sa.JSON(), nullable=False),
        sa.Column("cloud_started", sa.Boolean(), nullable=False, server_default="0"),
        sa.Column("ended_at", sa.DateTime()),
        sa.Column("samples", sa.Integer(), nullable=False, server_default="0"),
        sa.Column(
            "recording_id",
            sa.Integer(),
            sa.ForeignKey("recordings.id", ondelete="CASCADE"),
        ),
        sa.Column(
            "created_at",
            sa.DateTime(),
            server_default=sa.func.current_timestamp(),
            nullable=False,
        ),
    )
    op.create_index("ix_captures_recording_id", "captures", ["recording_id"])


def downgrade():
    op.drop_table("captures")
