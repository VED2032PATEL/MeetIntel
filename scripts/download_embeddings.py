"""Explicit, project-local download of the approved CPU retrieval model."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app.core.config import Settings
from app.services.retrieval.encoder import MODEL, REV, directory
from huggingface_hub import snapshot_download

if __name__ == "__main__":
    snapshot_download(
        MODEL,
        revision=REV,
        local_dir=directory(Settings()),
        token=False,
        allow_patterns=[
            "onnx/model_quint8_avx2.onnx",
            "tokenizer.json",
            "1_Pooling/config.json",
            "sentence_bert_config.json",
        ],
    )
