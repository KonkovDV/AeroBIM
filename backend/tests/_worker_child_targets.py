"""Child-process targets for ``test_worker_job_isolation.py``.

They live in their own module because a ``spawn`` child imports its target by
module name. ``payload`` carries a file path the child writes to.
"""

from __future__ import annotations

import os
import time
from pathlib import Path


def write_pid(job_id: str, payload: str) -> None:
    Path(payload).write_text(f"{job_id}:{os.getpid()}", encoding="utf-8")


def crash(_job_id: str, _payload: str) -> None:
    # A native fault or an OOM kill ends the process without Python cleanup.
    os._exit(3)


def raise_error(_job_id: str, _payload: str) -> None:
    raise RuntimeError("analysis blew up outside the runner")


def hang(_job_id: str, payload: str) -> None:
    Path(payload).write_text("started", encoding="utf-8")
    time.sleep(60)
