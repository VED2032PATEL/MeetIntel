"""Index source text with SQLite FTS5."""
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("CREATE VIRTUAL TABLE source_fts USING fts5(text, content='search_entries', content_rowid='id')")
    op.execute("""CREATE TRIGGER search_insert AFTER INSERT ON search_entries BEGIN
        INSERT INTO source_fts(rowid, text) VALUES (new.id, new.text); END""")
    op.execute("""CREATE TRIGGER search_delete AFTER DELETE ON search_entries BEGIN
        INSERT INTO source_fts(source_fts, rowid, text) VALUES ('delete', old.id, old.text); END""")
    op.execute("""CREATE TRIGGER search_update AFTER UPDATE OF text ON search_entries BEGIN
        INSERT INTO source_fts(source_fts, rowid, text) VALUES ('delete', old.id, old.text);
        INSERT INTO source_fts(rowid, text) VALUES (new.id, new.text); END""")
    op.execute("INSERT INTO source_fts(source_fts) VALUES ('rebuild')")


def downgrade():
    for trigger in ("search_update", "search_delete", "search_insert"):
        op.execute(f"DROP TRIGGER {trigger}")
    op.execute("DROP TABLE source_fts")
