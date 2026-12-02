import json
import os
import subprocess
import pymupdf
from app.core.config import ROOT
from .extract import InvalidDocument


def pages(path, settings, ocr):
    python = ROOT / ".venv-docling/Scripts/python.exe"
    models = settings.data_dir / "models/docling"
    if not python.is_file() or not models.is_dir():
        raise InvalidDocument(
            "Install the isolated Docling environment and offline assets, or use lightweight extraction."
        )
    with pymupdf.open(path) as pdf:
        count = len(pdf)
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper() not in {"HF_TOKEN", "GEMINI_API_KEY", "GOOGLE_API_KEY"}
    }
    env.update(
        HF_HUB_OFFLINE="1",
        TRANSFORMERS_OFFLINE="1",
        DO_NOT_TRACK="1",
        PYTHONIOENCODING="utf-8",
    )
    with subprocess.Popen(
        [
            str(python),
            str(ROOT / "scripts/docling_pages.py"),
            str(path),
            str(models),
            str(count),
            str(int(ocr)),
        ],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        encoding="utf-8",
    ) as proc:
        seen = 0
        try:
            for line in proc.stdout:
                page = json.loads(line)
                seen += 1
                if page[0] != seen:
                    raise InvalidDocument(
                        "Docling returned an incomplete page sequence."
                    )
                yield page
            if proc.wait() or seen != count:
                raise InvalidDocument(
                    "Docling extraction failed. Verify offline models or use lightweight extraction."
                )
        finally:
            if proc.poll() is None:
                proc.kill()
