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
    if os.environ.get("MEETINTEL_REAL_ASR") == "1":
        from hashlib import sha256
        from app.services.transcription.media import normalize
        fixture = root / ".local/jfk.flac"
        if sha256(fixture.read_bytes()).hexdigest() != "63a4b1e4c1dc655ac70961ffbf518acd249df237e5a0152faae9a4a836949715":
            raise ValueError("Unexpected public speech fixture")
        normalize(fixture, root / ".local/live-test.wav", "flac", 60)
    with TemporaryDirectory(prefix="meetintel-e2e-") as tmp:
        settings = Settings(_env_file=None, data_dir=tmp, whisper_cache_dir=root / "data/models",
                            database_url="sqlite:///" + str(Path(tmp) / "test.db"))
        uvicorn.run(create_app(settings), host="127.0.0.1", port=18161, access_log=False)
