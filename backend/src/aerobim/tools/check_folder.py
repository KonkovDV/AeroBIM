"""Проверить папку с файлами проекта и получить отчёт, который открывается в браузере.

    python -m aerobim.tools.check_folder "Мой проект"
    python -m aerobim.tools.check_folder "Мой проект" --out отчёт.html --pdf

В папке лежат обычные файлы: модель IFC, листы PDF, ведомости Excel, задание Word. Страница
в браузере, учётные записи и сеть для этого не нужны. Исходные файлы программа не меняет.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import webbrowser
from collections.abc import Sequence
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from uuid import uuid4

from aerobim.application.use_cases.analyze_project_package import AnalyzeProjectPackageUseCase
from aerobim.core.config.settings import Settings
from aerobim.core.di.tokens import Tokens
from aerobim.domain.models import (
    DrawingSource,
    RequirementSource,
    SourceKind,
    ValidationReport,
    ValidationRequest,
)
from aerobim.infrastructure.di.bootstrap import bootstrap_container

_MODELS = frozenset({".ifc"})
_RULES = frozenset({".ids"})
_IMAGES = frozenset({".png", ".jpg", ".jpeg", ".dxf"})
_TEXTS = frozenset({".docx", ".pptx", ".xlsx", ".xlsm", ".csv", ".txt", ".md"})
_ADVICE = {
    ".doc": "сохраните как .docx",
    ".xls": "сохраните как .xlsx",
    ".dwg": "сохраните чертёж как PDF",
    ".rvt": "выгрузите из Revit модель IFC",
    ".nwd": "выгрузите IFC из программы, где сделана модель",
    ".lir": "сохраните расчётную записку как PDF или Excel",
    ".zip": "распакуйте архив",
    ".rar": "распакуйте архив",
    ".7z": "распакуйте архив",
}
# PDF с таким именем содержит текст или таблицу. Остальные PDF считаются листами чертежей.
_DOCUMENT_NAME = re.compile(
    r"(?:^|[^а-яёa-z])(?:тз|итз|техзад|техническ|задани|треб|специф|ведомост|экспликац|расч|записк)",
    re.IGNORECASE,
)


class FolderError(ValueError):
    """Папку нельзя проверить. Текст ошибки показывают человеку как есть."""


@dataclass(frozen=True)
class Folder:
    path: Path
    model: Path | None = None
    rules: Path | None = None
    sheets: tuple[Path, ...] = ()
    documents: tuple[Path, ...] = ()
    skipped: tuple[tuple[str, str], ...] = ()
    """Имя файла и что с ним сделать, чтобы программа его прочитала."""


def read_folder(path: Path) -> Folder:
    if not path.is_dir():
        raise FolderError(f"Папки «{path}» нет.")
    files = sorted(
        item
        for item in path.rglob("*")
        if item.is_file()
        and not any(part.startswith((".", "~$")) for part in item.relative_to(path).parts)
    )
    kinds: dict[str, list[Path]] = {"model": [], "rules": [], "sheet": [], "document": []}
    skipped = []
    for file in files:
        suffix = file.suffix.lower()
        if suffix in _MODELS:
            kinds["model"].append(file)
        elif suffix in _RULES:
            kinds["rules"].append(file)
        elif suffix in _IMAGES or (suffix == ".pdf" and not _DOCUMENT_NAME.search(file.stem)):
            kinds["sheet"].append(file)
        elif suffix in _TEXTS or suffix == ".pdf":
            kinds["document"].append(file)
        else:
            skipped.append((file.name, _ADVICE.get(suffix, "такой файл программа не читает")))
    for kind, what in (("model", "моделей IFC"), ("rules", "наборов правил IDS")):
        if len(kinds[kind]) > 1:
            names = ", ".join(f"«{file.name}»" for file in kinds[kind])
            raise FolderError(f"В папке несколько {what}: {names}. Оставьте один файл.")
    if not any(kinds.values()):
        raise FolderError(f"В папке «{path}» нет файлов, которые программа умеет читать.")
    return Folder(
        path=path,
        model=next(iter(kinds["model"]), None),
        rules=next(iter(kinds["rules"]), None),
        sheets=tuple(kinds["sheet"]),
        documents=tuple(kinds["document"]),
        skipped=tuple(skipped),
    )


def check(folder: Folder, *, name: str | None = None) -> ValidationReport:
    """Проверить файлы папки. Служебные файлы лежат во временной папке и потом удаляются."""

    with TemporaryDirectory(prefix="aerobim-") as storage:
        settings = Settings(
            application_name="aerobim-check-folder",
            environment="development",
            host="127.0.0.1",
            port=8080,
            storage_dir=Path(storage),
            debug=False,
            allow_anonymous_dev=True,
        )
        use_case = bootstrap_container(settings).resolve(Tokens.ANALYZE_PROJECT_PACKAGE_USE_CASE)
        assert isinstance(use_case, AnalyzeProjectPackageUseCase)
        report = use_case.execute(package_request(folder))
        return replace(report, project_name=name or folder.path.resolve().name)


def package_request(folder: Folder) -> ValidationRequest:
    return ValidationRequest(
        request_id=f"folder-{uuid4().hex[:12]}",
        ifc_path=folder.model,
        ids_path=folder.rules,
        requirement_source=RequirementSource(),
        other_documents=tuple(
            RequirementSource(
                path=path,
                source_kind=SourceKind.TECHNICAL_SPECIFICATION,
                source_id=path.name,
            )
            for path in folder.documents
        ),
        drawing_sources=tuple(
            DrawingSource(path=path, sheet_id=path.stem) for path in folder.sheets
        ),
    )


def report_data(report: ValidationReport, folder: Folder) -> dict[str, Any]:
    """Отчёт в том виде, в каком его печатают HTML и PDF. Пути на диске в него не попадают."""

    text = json.dumps(asdict(report), ensure_ascii=False, default=str)
    for root in {str(folder.path), str(folder.path.resolve())}:
        text = text.replace(json.dumps(root, ensure_ascii=False)[1:-1].rstrip("/\\") + "/", "")
        text = text.replace(json.dumps(f"{root}\\", ensure_ascii=False)[1:-1], "")
    return dict(json.loads(text))


def write_reports(
    report: ValidationReport,
    folder: Folder,
    target: Path,
    *,
    pdf: bool = False,
    sarif: bool = False,
) -> list[Path]:
    from aerobim.presentation.http.report_html import render_report_html

    data = report_data(report, folder)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(render_report_html(report.report_id, data), encoding="utf-8")
    written = [target]
    if pdf:
        from aerobim.presentation.http.report_pdf import render_report_pdf_bytes

        printed = target.with_suffix(".pdf")
        printed.write_bytes(render_report_pdf_bytes(report.report_id, data))
        written.append(printed)
    if sarif:
        from aerobim.domain.run_manifest import build_run_manifest
        from aerobim.domain.sarif_export import render_sarif_json

        manifest = build_run_manifest(report, request_id=report.request_id)
        sarif_path = target.with_suffix(".sarif.json")
        sarif_path.write_text(
            render_sarif_json(report, reproducibility_hash=manifest.reproducibility_hash),
            encoding="utf-8",
            newline="\n",
        )
        written.append(sarif_path)
    return written


def describe(report: ValidationReport, folder: Folder) -> str:
    """Короткий ответ для окна терминала. Подробности лежат в отчёте."""

    from aerobim.presentation.http.report_front import front_page

    page = front_page(report_data(report, folder))
    lines = [f"{page.verdict}. {page.lead.split('. ')[0].rstrip('.')}."]
    lines += [f"  {number}. {row.essence}" for number, row in enumerate(page.rows, start=1)]
    if page.for_a_person:
        lines += ["Посмотрите сами:", *(f"  - {line}" for line in page.for_a_person)]
    if folder.skipped:
        lines += ["Не прочитано:", *(f"  - {name}: {advice}" for name, advice in folder.skipped)]
    return "\n".join(lines)


def show(report: Path) -> None:
    """Открыть отчёт в браузере. На сервере без браузера просто ничего не произойдёт."""

    webbrowser.open(report.resolve().as_uri())


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Проверить папку с файлами проекта и сохранить отчёт HTML."
    )
    parser.add_argument("folder", type=Path, help="папка с моделью и документами")
    parser.add_argument("--out", type=Path, default=None, help="куда записать отчёт HTML")
    parser.add_argument("--name", default=None, help="человекочитаемое имя комплекта в отчёте")
    parser.add_argument("--pdf", action="store_true", help="записать ещё и PDF")
    parser.add_argument("--sarif", action="store_true", help="записать ещё и SARIF 2.1.0 JSON")
    parser.add_argument("--open", action="store_true", help="сразу открыть отчёт в браузере")
    parser.add_argument(
        "--strict", action="store_true", help="код возврата 1, если комплект не прошёл проверку"
    )
    args = parser.parse_args(argv)
    try:
        folder = read_folder(args.folder)
    except FolderError as problem:
        sys.stderr.write(f"{problem}\n")
        return 2
    report = check(folder, name=args.name)
    default = folder.path.resolve().with_name(f"{folder.path.resolve().name}. Отчёт AeroBIM.html")
    written = write_reports(report, folder, args.out or default, pdf=args.pdf, sarif=args.sarif)
    sys.stdout.write(describe(report, folder) + "\n")
    for path in written:
        sys.stdout.write(f"Отчёт: {path}\n")
    if args.open:
        show(written[0])
    return 1 if args.strict and not report.summary.passed else 0


if __name__ == "__main__":
    raise SystemExit(main())
