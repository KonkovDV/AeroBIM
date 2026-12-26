"""Text layer of PDF files through one isolated worker."""

from __future__ import annotations

import json
import sys
import tempfile
from collections.abc import Sequence
from pathlib import Path

from aerobim.domain.document_cells import TextCell
from aerobim.domain.models import ProblemZone
from aerobim.infrastructure.adapters.pdfium_isolate.process_isolate import run_isolated_argv

_WORKER_MODULE = "aerobim.infrastructure.adapters.pdf_text_worker"
_TIMEOUT_PER_FILE_S = 30.0
_MAX_PDF_BYTES = 64 * 1024 * 1024


class IsolatedPdfTextReader:
    """Implements ``PdfTextReader``. A file that failed does not stop the others."""

    def read_many(self, paths: Sequence[Path]) -> list[tuple[TextCell, ...] | Exception]:
        results: list[tuple[TextCell, ...] | Exception] = [
            RuntimeError("PDF text could not be read") for _path in paths
        ]
        pending: list[tuple[int, Path]] = []
        slots_by_path: dict[Path, list[int]] = {}
        for index, path in enumerate(paths):
            resolved = path.resolve()
            if not resolved.is_file():
                results[index] = FileNotFoundError(path)
            elif resolved.stat().st_size > _MAX_PDF_BYTES:
                results[index] = ValueError("PDF is larger than 64 MB")
            elif resolved in slots_by_path:
                slots_by_path[resolved].append(index)
            else:
                slots_by_path[resolved] = [index]
                pending.append((index, resolved))
        if not pending:
            return results
        with tempfile.TemporaryDirectory() as folder:
            spec = Path(folder) / "spec.json"
            output = Path(folder) / "cells.jsonl"
            spec.write_text(json.dumps([str(path) for _index, path in pending]), encoding="utf-8")
            argv = [sys.executable, "-m", _WORKER_MODULE, "--spec", str(spec)]
            try:
                run_isolated_argv(
                    [*argv, "--output", str(output)],
                    timeout_s=min(300.0, _TIMEOUT_PER_FILE_S * len(pending)),
                    timeout_message="PDF text reader timed out",
                )
            except TimeoutError as exc:
                for _index, path in pending:
                    for slot_idx in slots_by_path[path]:
                        results[slot_idx] = exc
            for record in _records(output):
                slot = record.get("index")
                if not isinstance(slot, int) or not 0 <= slot < len(pending):
                    continue
                target_path = pending[slot][1]
                rows = record.get("cells")
                if isinstance(rows, list):
                    parsed_cells = tuple(_cell(row) for row in rows)
                    for slot_idx in slots_by_path[target_path]:
                        results[slot_idx] = parsed_cells
                elif record.get("error") == "password":
                    for slot_idx in slots_by_path[target_path]:
                        results[slot_idx] = PermissionError("PDF is protected by a password")
        return results


def _records(path: Path) -> list[dict[str, object]]:
    if not path.is_file():
        return []
    records: list[dict[str, object]] = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            records.append(payload)
    return records


def _cell(row: Sequence[object]) -> TextCell:
    page, row_number, x, y, width, height, text = row
    left, wide = float(str(x)), float(str(width))
    number = int(str(page))
    return TextCell(
        text=str(text),
        block=f"page:{number}",
        row=int(str(row_number)),
        left=left,
        right=left + wide,
        place=f"страница {number}",
        zone=ProblemZone(
            page_number=number, x=left, y=float(str(y)), width=wide, height=float(str(height))
        ),
    )


__all__ = ["IsolatedPdfTextReader"]
