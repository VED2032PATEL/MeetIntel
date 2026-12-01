"""Start a real migrated backend against disposable test storage."""
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

import uvicorn

root = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(root / "backend"))
from app.core.config import Settings
from app.main import create_app

if __name__ == "__main__":
    for name in Settings.model_fields:
        os.environ.pop(name.upper(), None)
    with TemporaryDirectory(prefix="meetintel-e2e-") as tmp:
        settings = Settings(_env_file=None, data_dir=tmp, whisper_cache_dir=root / "data/models",
                            database_url="sqlite:///" + str(Path(tmp) / "test.db"))
        uvicorn.run(create_app(settings), host="127.0.0.1", port=18161, access_log=False)
