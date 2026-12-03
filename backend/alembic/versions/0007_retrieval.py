"""Current-source retrieval snapshot, vectors and interactive artifacts."""

from alembic import op
import sqlalchemy as sa

revision = "0007"
down_revision = "0006"
branch_labels = depends_on = None
WATCH = (
    "recordings",
    "transcript_revisions",
    "segments",
    "documents",
    "document_revisions",
    "document_pages",
    "document_elements",
    "artifacts",
    "tags",
    "recording_tags",
    "document_tags",
)


def upgrade():
    op.create_table(
        "source_sequences",
        sa.Column("name", sa.String, primary_key=True),
        sa.Column("last_id", sa.Integer, nullable=False),
    )
    for table in ("recordings", "documents", "folders"):
        op.execute(
            f"INSERT INTO source_sequences SELECT '{table}',coalesce(max(id),0) FROM {table}"
        )
        op.execute(
            f"""CREATE TRIGGER high_water_{table} AFTER INSERT ON {table}
            BEGIN UPDATE source_sequences SET last_id=new.id WHERE name='{table}' AND last_id<new.id; END"""
        )
    op.create_table(
        "passages",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column(
            "created_at",
            sa.DateTime(),
            nullable=False,
            server_default=sa.func.current_timestamp(),
        ),
        sa.Column("key", sa.String(), nullable=False, unique=True),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("kind", sa.String(), nullable=False),
        sa.Column("locator", sa.JSON(), nullable=False),
        sa.Column("fingerprint", sa.String(), nullable=False),
        sa.Column("encoded", sa.String()),
    )
    op.create_table(
        "passage_vectors",
        sa.Column(
            "passage_id",
            sa.Integer(),
            sa.ForeignKey("passages.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("part", sa.Integer(), primary_key=True),
        sa.Column("start", sa.Integer(), nullable=False),
        sa.Column("end", sa.Integer(), nullable=False),
        sa.Column("vector", sa.LargeBinary(), nullable=False),
    )
    op.create_table(
        "retrieval_state",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("dirty", sa.Boolean(), nullable=False),
    )
    op.execute(
        "INSERT INTO retrieval_state VALUES (1, EXISTS(SELECT 1 FROM recordings) OR EXISTS(SELECT 1 FROM documents))"
    )
    for table in WATCH:
        for event in ("insert", "update", "delete"):
            op.execute(
                f"CREATE TRIGGER sync_{table}_{event} AFTER {event} ON {table} BEGIN UPDATE retrieval_state SET dirty=1 WHERE id=1 AND dirty=0; END"
            )
    op.execute(
        "CREATE TRIGGER sync_extraction AFTER UPDATE OF state ON jobs WHEN new.kind='extract' BEGIN UPDATE retrieval_state SET dirty=1 WHERE id=1; END"
    )
    if (
        op.get_bind()
        .exec_driver_sql("SELECT sqlite_compileoption_used('ENABLE_FTS5')")
        .scalar()
    ):
        op.execute(
            """CREATE VIRTUAL TABLE passage_fts USING fts5(text,tokenize="unicode61 remove_diacritics 0 categories 'L* N* M*'")"""
        )
        for event, sql in [
            ("insert", "INSERT INTO passage_fts(rowid,text) VALUES(new.id,new.text);"),
            ("delete", "DELETE FROM passage_fts WHERE rowid=old.id;"),
            (
                "update of text",
                "UPDATE passage_fts SET text=new.text WHERE rowid=new.id;",
            ),
        ]:
            op.execute(
                f"CREATE TRIGGER passage_{event.split()[0]} AFTER {event} ON passages BEGIN {sql} END"
            )
    for table, col in [
        ("conversations", "scope"),
        ("messages", "details"),
        ("mind_maps", "graph"),
    ]:
        op.add_column(table, sa.Column(col, sa.JSON()))


def downgrade():
    for table in ("recordings", "documents", "folders"):
        op.execute(f"DROP TRIGGER high_water_{table}")
    op.drop_table("source_sequences")
    for table, col in [
        ("conversations", "scope"),
        ("messages", "details"),
        ("mind_maps", "graph"),
    ]:
        op.drop_column(table, col)
    for table in WATCH:
        for event in ("insert", "update", "delete"):
            op.execute(f"DROP TRIGGER sync_{table}_{event}")
    op.execute("DROP TRIGGER sync_extraction")
    op.execute("DROP TABLE IF EXISTS passage_fts")
    for table in ("passage_vectors", "passages", "retrieval_state"):
        op.drop_table(table)
