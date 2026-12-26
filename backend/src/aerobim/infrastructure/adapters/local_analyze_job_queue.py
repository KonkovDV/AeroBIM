"""Queue for a local launch: one background thread of the API, one package at a time.

A local launch has no Redis and no separate worker, yet the page submits a
package only through the job route. Customer contours keep the durable queue:
here a restart loses the job, and the job store then marks it as interrupted.
"""

from __future__ import annotations

from collections.abc import Callable
from queue import SimpleQueue
from threading import Lock, Thread

from aerobim.domain.logging import StructuredLogger
from aerobim.domain.models import ValidationRequest


class LocalAnalyzeJobQueue:
    def __init__(
        self,
        run_job: Callable[[str, ValidationRequest], None],
        logger: StructuredLogger,
    ) -> None:
        self._run_job = run_job
        self._logger = logger
        self._jobs: SimpleQueue[tuple[str, ValidationRequest]] = SimpleQueue()
        self._start_lock = Lock()
        self._thread: Thread | None = None

    def enqueue(self, job_id: str, request: ValidationRequest) -> None:
        self._jobs.put((job_id, request))
        with self._start_lock:
            if self._thread is None or not self._thread.is_alive():
                # Daemon: closing the program must not wait for a long analysis.
                self._thread = Thread(target=self._work, name="local-analyze", daemon=True)
                self._thread.start()

    def _work(self) -> None:
        while True:
            job_id, request = self._jobs.get()
            try:
                self._run_job(job_id, request)
            except Exception as exc:
                # The runner records its own failures. This one is outside it (a full
                # disk under the job snapshot); the next package must still be checked.
                self._logger.error("local analyze job crashed", job_id=job_id, detail=str(exc))
