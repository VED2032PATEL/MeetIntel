"""Rank a slide against transcript passages using a preinstalled local encoder."""

import json
import sys
from sentence_transformers import SentenceTransformer


def main():
    model = SentenceTransformer(
        sys.argv[1], local_files_only=True, device="cpu", trust_remote_code=False
    )
    data = json.load(sys.stdin)
    query = model.encode([data["slide"]], normalize_embeddings=True)[0]
    best = None
    for offset in range(0, len(data["segments"]), 16):
        batch = data["segments"][offset : offset + 16]
        scores = (
            model.encode([s["text"] for s in batch], normalize_embeddings=True) @ query
        )
        for segment, score in zip(batch, scores):
            if best is None or score > best[1]:
                best = (segment["id"], float(score))
    print(json.dumps(best))


if __name__ == "__main__":
    main()
