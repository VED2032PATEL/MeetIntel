import pytest

from app.core.config import Settings
from app.core.database import connect, migrate


@pytest.fixture
def settings(tmp_path, monkeypatch):
    # Isolate from both backend/.env and operator environment overrides.
    for name in Settings.model_fields:
        monkeypatch.delenv(name.upper(), raising=False)
    return Settings(_env_file=None, data_dir=tmp_path, database_url="sqlite:///" + str(tmp_path / "test.db"))


@pytest.fixture
def engine(settings):
    engine = connect(settings)
    migrate(engine)
    yield engine
    engine.dispose()
