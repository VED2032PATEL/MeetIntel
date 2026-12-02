import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.config import ROOT, Settings


def test_env_example_is_runnable(settings):
    s = Settings(_env_file=ROOT / "backend/.env.example")
    assert s.ai_provider == "offline" and s.max_concurrent_ai_jobs == 1
    assert not s.allow_paid_api and s.gemini_max_requests_per_day is None


def test_paths_ignore_working_directory(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    s = Settings(_env_file=None, data_dir="./data", database_url="sqlite:///./data/example.db")
    assert s.data_dir == ROOT / "data"
    assert s.database_url.endswith(str(ROOT / "data/example.db"))


def test_source_integrity_and_fts_cascade(engine):
    with engine.begin() as conn:
        run = lambda sql: conn.execute(text(sql))
        run("INSERT INTO recordings(id,title) VALUES(1,'A'),(2,'B')")
        run("INSERT INTO transcript_revisions(id,recording_id,number) VALUES(1,1,1),(2,2,1)")
        run("INSERT INTO segments(id,recording_id,revision_id,start_ms,end_ms,text) VALUES(1,1,1,2,7,'alpha')")
        run("INSERT INTO documents(id,title) VALUES(1,'D')")
        run("INSERT INTO document_revisions(id,document_id,number,file_path) VALUES(1,1,1,'lecture')")
        run("INSERT INTO document_pages(id,document_id,revision_id,number,kind) VALUES(1,1,1,5,'slide')")
        for cols, vals in [
            ("recording_id,transcript_revision_id,segment_id", "2,1,1"),
            ("recording_id,transcript_revision_id,segment_id", "1,2,1"),
            ("document_id,document_revision_id,page_number", "1,1,4"),
            ("recording_id", "1"),
            ("recording_id,transcript_revision_id,segment_id,document_id,document_revision_id,page_number", "1,1,1,1,1,5"),
        ]:
            with pytest.raises(IntegrityError):
                run(f"INSERT INTO source_references({cols}) VALUES({vals})")
        run("INSERT INTO source_references(id,recording_id,transcript_revision_id,segment_id) VALUES(1,1,1,1)")
        run("INSERT INTO source_references(id,document_id,document_revision_id,page_number) VALUES(2,1,1,5)")
        run("INSERT INTO search_entries(source_id,text) VALUES(1,'alpha'),(2,'beta')")
        assert run("SELECT rowid FROM source_fts WHERE source_fts MATCH 'alpha'").scalar() == 1
        run("UPDATE search_entries SET text='gamma' WHERE source_id=2")
        run("DELETE FROM recordings WHERE id=1")
        assert not run("SELECT rowid FROM source_fts WHERE source_fts MATCH 'alpha OR beta'").all()
        assert run("SELECT rowid FROM source_fts WHERE source_fts MATCH 'gamma'").all()
        assert run("PRAGMA foreign_key_check").all() == []


def test_migration_roundtrip(engine):
    config = Config(str(ROOT / "backend/alembic.ini"))
    with engine.begin() as conn:
        config.attributes["connection"] = conn
        command.downgrade(config, "base")
        command.upgrade(config, "head")
        assert conn.scalar(text("SELECT version_num FROM alembic_version")) == "0005"
