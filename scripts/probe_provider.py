"""Explicit maintainer smoke checks for the optional Phase 1 adapters."""
import argparse
import asyncio
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.core.config import Settings
from app.core.database import connect, migrate
from app.core.resources import ResourceManager
from app.services.ai.policy import ProviderPolicy
from app.services.ai.providers import Providers


async def check_live(provider):
    async with provider.open():
        print("Authenticated live session opened. No microphone samples sent.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", choices=["whisper", "ollama", "gemini-text", "gemini-batch", "gemini-live"])
    parser.add_argument("--media", type=Path)
    parser.add_argument("--model-dir", type=Path, help="An existing local Faster Whisper model directory")
    parser.add_argument("--device", choices=["cpu", "cuda"])
    parser.add_argument("--authorize-google", action="store_true")
    args = parser.parse_args()
    if args.provider == "gemini-batch":
        from smoke_speech import main as smoke
        if args.media or not args.authorize_google:
            parser.error("Use scripts/smoke_speech.py --provider cloud --authorize-google for the pinned public sample.")
        smoke(["--provider", "cloud", "--authorize-google"])
        return
    if args.provider in {"whisper", "gemini-batch"} and (not args.media or not args.media.is_file()):
        parser.error("Batch transcription requires --media pointing to an existing file.")
    settings = Settings()
    if args.model_dir:
        if not args.model_dir.is_dir():
            parser.error("The model directory must exist.")
        settings.whisper_model = str(args.model_dir.resolve())
    if args.device:
        settings.whisper_device = args.device
        settings.enable_cpu_fallback = False
    engine = connect(settings)
    try:
        migrate(engine)
        adapters = Providers(ProviderPolicy(settings, engine), ResourceManager(settings.data_dir))
        if args.provider == "gemini-live":
            asyncio.run(check_live(adapters.cloud_live))
            return
        if args.provider in {"whisper", "gemini-batch"}:
            batch = adapters.local_batch if args.provider == "whisper" else adapters.cloud_batch
            output = batch.transcribe(args.media)
        else:
            generator = adapters.local_text if args.provider == "ollama" else adapters.cloud_text
            output = generator.generate("Reply with the word ready.", frozenset({"text"}))
        if not output.strip():
            raise RuntimeError("Empty provider output")
        print(f"{args.provider} returned {len(output)} characters.")
    finally:
        engine.dispose()


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        # Upstream exceptions can contain private paths, prompts or request metadata.
        print(f"Probe failed ({type(error).__name__}). Check configuration, consent and runtime.", file=sys.stderr)
        sys.exit(1)
