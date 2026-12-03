"""Pinned quantized Sentence Transformers model, tokenization and mean pooling on CPU."""

from importlib.util import find_spec

MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
REV = "e8f8c211226b894fcb81acc59f3b34ba3efd5f42"
VERSION = MODEL + "@" + REV + "/quint8-avx2/mean/128-v1"


def directory(settings):
    return settings.data_dir / "models" / ("retrieval-" + REV[:8])


def ready(settings):
    root = directory(settings)
    return all(
        find_spec(name) is not None for name in ("numpy", "onnxruntime", "tokenizers")
    ) and all(
        (root / name).is_file()
        for name in ["onnx/model_quint8_avx2.onnx", "tokenizer.json"]
    )


class Encoder:
    def __init__(self, settings):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        root = directory(settings)
        self.tokenizer = Tokenizer.from_file(str(root / "tokenizer.json"))
        self.tokenizer.no_padding()
        self.tokenizer.no_truncation()
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        opts.inter_op_num_threads = 1
        self.net = ort.InferenceSession(
            str(root / "onnx/model_quint8_avx2.onnx"),
            sess_options=opts,
            providers=["CPUExecutionProvider"],
        )
        self.inputs = {v.name for v in self.net.get_inputs()}

    def windows(self, value):
        # Bound tokenizer input even for a single unbroken paragraph.
        for base in range(0, len(value), 8192):
            encoded = self.tokenizer.encode(
                value[base : base + 8192], add_special_tokens=False
            )
            for start in range(0, len(encoded.ids), 110):
                end = min(start + 126, len(encoded.ids))
                yield base + encoded.offsets[start][0], base + encoded.offsets[end - 1][
                    1
                ], [0, *encoded.ids[start:end], 2]
                if end == len(encoded.ids):
                    break

    def encode(self, batch):
        import numpy as np

        width = max(map(len, batch))
        ids = np.full((len(batch), width), 1, dtype=np.int64)
        mask = np.zeros_like(ids)
        for n, row in enumerate(batch):
            ids[n, : len(row)] = row
            mask[n, : len(row)] = 1
        inputs = {
            "input_ids": ids,
            "attention_mask": mask,
            "token_type_ids": np.zeros_like(ids),
        }
        hidden = self.net.run(
            None, {k: v for k, v in inputs.items() if k in self.inputs}
        )[0]
        mean = (hidden * mask[:, :, None]).sum(axis=1) / mask.sum(axis=1)[:, None]
        return (
            mean / np.maximum(np.linalg.norm(mean, axis=1, keepdims=True), 1e-12)
        ).astype("<f4")
