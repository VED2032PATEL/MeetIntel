from alembic import op
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"
branch_labels = depends_on = None


def upgrade():
    op.add_column(
        "documents",
        sa.Column("local_only", sa.Boolean(), nullable=False, server_default="1"),
    )
    for table, col in [
        ("document_revisions", "info"),
        ("document_pages", "info"),
        ("artifacts", "details"),
    ]:
        op.add_column(table, sa.Column(col, sa.JSON()))
    op.add_column("artifacts", sa.Column("cache_key", sa.String()))
    op.create_index("ix_artifacts_cache_key", "artifacts", ["cache_key"])
    op.create_table(
        "generation_parts",
        sa.Column(
            "job_id",
            sa.Integer(),
            sa.ForeignKey("jobs.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("digest", sa.String(), primary_key=True),
        sa.Column("content", sa.JSON(), nullable=False),
    )


def downgrade():
    op.drop_table("generation_parts")
    op.drop_index("ix_artifacts_cache_key", table_name="artifacts")
    for table, col in [
        ("artifacts", "cache_key"),
        ("artifacts", "details"),
        ("document_pages", "info"),
        ("document_revisions", "info"),
        ("documents", "local_only"),
    ]:
        op.drop_column(table, col)
