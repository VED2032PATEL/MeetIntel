"""Isolated pyannote process. Inputs and output are local files."""

import json
import sys
import wave
from pathlib import Path

import torch
from pyannote.audio import Pipeline


def main(model, audio, destination, count):
    with wave.open(audio, "rb") as wav:
        assert (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) == (
            1,
            2,
            16000,
        )
        waveform = torch.frombuffer(
            bytearray(wav.readframes(wav.getnframes())), dtype=torch.int16
        )
    pipeline = Pipeline.from_pretrained(model)
    annotation = pipeline(
        {"waveform": waveform.float().div_(32768).unsqueeze(0), "sample_rate": 16000},
        **({"num_speakers": int(count)} if count else {}),
    ).speaker_diarization
    turns = [
        [round(t.start * 1000), round(t.end * 1000), name]
        for t, _, name in annotation.itertracks(yield_label=True)
    ]
    Path(destination).write_text(json.dumps(turns), encoding="utf-8")


if __name__ == "__main__":
    main(*sys.argv[1:])
