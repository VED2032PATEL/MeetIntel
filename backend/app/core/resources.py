from contextlib import contextmanager

from filelock import FileLock


class ResourceManager:
    """Serialize local inference and extraction across processes sharing the workspace."""

    def __init__(self, directory):
        directory.mkdir(parents=True, exist_ok=True)
        self.lock = FileLock(directory / "local-workload.lock")

    @contextmanager
    def acquire(self):
        with self.lock:
            yield
