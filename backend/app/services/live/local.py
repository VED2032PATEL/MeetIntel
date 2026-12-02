from concurrent.futures import ThreadPoolExecutor
import asyncio
from collections import deque


class LocalWindows:
    """Run the model and its file lock on a single dedicated thread per session."""

    def __init__(self, provider, selection, language):
        self.provider = provider
        self.selection = selection
        self.language = language
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.model = None
        self.locked = False
        self.audio = bytearray()
        self.start = 0
        self.window = provider.settings.live_window_seconds * 32000
        self.overlap = provider.settings.live_overlap_ms * 32
        self.recent = deque(maxlen=40)

    async def call(self, fn, *args):
        return await asyncio.get_running_loop().run_in_executor(self.pool, fn, *args)

    def load(self):
        from faster_whisper import WhisperModel

        self.provider.resources.lock.acquire(timeout=0)
        self.locked = True
        self.model = WhisperModel(
            str(self.provider.model_directory(self.selection)),
            device="cpu",
            compute_type="int8",
            local_files_only=True,
            cpu_threads=4,
        )

    def release(self):
        self.model = None
        if self.locked:
            self.provider.resources.lock.release()
            self.locked = False

    async def close(self):
        await self.call(self.release)
        self.pool.shutdown()

    def decode(self, data, start, tail):
        import numpy as np

        audio = np.frombuffer(data, dtype="<i2").astype(np.float32) / 32768
        stream, _ = self.model.transcribe(
            audio,
            language=self.language,
            word_timestamps=True,
            beam_size=1,
            vad_filter=True,
            vad_parameters={"min_silence_duration_ms": 300},
            condition_on_previous_text=False,
        )
        cutoff = start + len(data) // 32 - (0 if tail else self.overlap // 64)
        final, interim = [], []
        end = start
        for segment in stream:
            for w in segment.words or []:
                right = start + round(w.end * 1000)
                left = start + round(w.start * 1000)
                midpoint = (left + right) // 2
                token = w.word.strip().casefold()
                if any(
                    t == token and min(right, b) > max(left, a)
                    for t, a, b in self.recent
                ):
                    continue
                if midpoint <= cutoff:
                    final.append(w.word)
                    end = right
                    self.recent.append((token, left, right))
                else:
                    interim.append(w.word)
        return "".join(final).strip(), "".join(interim).strip(), end

    async def feed(self, data, start_sample, flush=False):
        if not self.audio:
            self.start = start_sample
        self.audio.extend(data)
        if not self.audio or (not flush and len(self.audio) < self.window):
            return None
        consumed = len(self.audio) if flush else self.window - self.overlap
        block = bytes(self.audio if flush else self.audio[: self.window])
        result = await self.call(self.decode, block, self.start // 16, flush)
        del self.audio[:consumed]
        self.start += consumed // 2
        return result
