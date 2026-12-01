"""Persist transcription provenance, job ownership and outstanding provider files."""
from alembic import op
import sqlalchemy as sa

revision = "0003"
down_revision = "0002"
branch_labels = depends_on = None


def upgrade():
    op.execute("ALTER TABLE jobs ADD COLUMN recording_id INTEGER REFERENCES recordings(id) ON DELETE CASCADE")
    op.create_index("ix_jobs_recording_id", "jobs", ["recording_id"])
    op.create_index("uq_active_transcription", "jobs", ["recording_id"], unique=True,
                    sqlite_where=sa.text("kind='transcribe' AND state IN ('queued','processing')"))
    op.add_column("transcript_revisions", sa.Column("result_info", sa.JSON()))
    op.add_column("provider_usage", sa.Column("reported_usage", sa.JSON()))
    op.create_table("provider_files",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("recording_id", sa.Integer, sa.ForeignKey("recordings.id", ondelete="SET NULL")),
        sa.Column("remote_name", sa.String, nullable=False, unique=True),
        sa.Column("created_at", sa.DateTime, nullable=False, server_default=sa.func.current_timestamp()))


def downgrade():
    op.drop_table("provider_files")
    op.drop_column("provider_usage", "reported_usage")
    op.drop_column("transcript_revisions", "result_info")
    op.drop_index("uq_active_transcription", table_name="jobs")
    op.drop_index("ix_jobs_recording_id", table_name="jobs")
    with op.batch_alter_table("jobs", recreate="always", naming_convention={
        "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s"
    }) as batch:
        batch.drop_constraint("fk_jobs_recording_id_recordings", type_="foreignkey")
        batch.drop_column("recording_id")
