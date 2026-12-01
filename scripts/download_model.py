"""Explicitly cache an approved multilingual Whisper model for offline inference."""

import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.core.config import Settings


def main():
    from faster_whisper.utils import download_model

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "model", choices=["tiny", "base", "small"], default="base", nargs="?"
    )
    args = parser.parse_args()
    path = Path(download_model(args.model, cache_dir=str(Settings().model_cache)))
    if not all(
        (path / name).is_file()
        for name in ("model.bin", "config.json", "tokenizer.json")
    ):
        raise RuntimeError("Model download is incomplete")
    print(f"Multilingual {args.model} is ready for offline use.")


if __name__ == "__main__":
    main()
