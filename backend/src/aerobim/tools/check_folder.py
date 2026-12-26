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
_CALC_NAME = re.compile(
    r"(?:^|[^а-яёa-z])(?:расч[её]т|лира|lira|scad|скад|calc|load)",
    re.IGNORECASE,
)


class FolderError(ValueError):
    """Папку нельзя проверить. Текст ошибки показывают человеку как есть."""


@dataclass(frozen=True)
class Folder:
    path: Path
    model: Path | None = None
    rules: Path | None = None
    calculation: Path | None = None
    sheets: tuple[Path, ...] = ()
    documents: tuple[Path, ...] = ()
    skipped: tuple[tuple[str, str], ...] = ()
    """Имя файла и что с ним сделать, чтобы программа его прочитала."""


def read_folder(path: Path) -> Folder:
    from aerobim.core.security.path_jail import PathJailError, reject_symlinks

    if not path.is_dir():
        raise FolderError(f"Папки «{path}» нет.")
    base = path.resolve()
    files: list[Path] = []
    for item in sorted(base.rglob("*")):
        try:
            reject_symlinks(item, base=base)
        except PathJailError as exc:
            raise FolderError(f"В папке обнаружена символическая ссылка: {item.name}") from exc
        if item.is_file() and not any(
            part.startswith((".", "~$")) for part in item.relative_to(base).parts
        ):
            files.append(item)
    kinds: dict[str, list[Path]] = {
        "model": [],
        "rules": [],
        "sheet": [],
        "document": [],
        "calculation": [],
    }
    skipped = []
    for file in files:
        suffix = file.suffix.lower()
        if suffix in _MODELS:
            kinds["model"].append(file)
        elif suffix in _RULES:
            kinds["rules"].append(file)
        elif suffix in _IMAGES or (suffix == ".pdf" and not _DOCUMENT_NAME.search(file.stem)):
            kinds["sheet"].append(file)
        elif suffix in {".xlsx", ".xlsm", ".csv"} and _CALC_NAME.search(file.stem):
            kinds["calculation"].append(file)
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
    calculation = next(iter(kinds["calculation"]), None)
    extra_calcs = kinds["calculation"][1:]
    return Folder(
        path=path,
        model=next(iter(kinds["model"]), None),
        rules=next(iter(kinds["rules"]), None),
        calculation=calculation,
        sheets=tuple(kinds["sheet"]),
        documents=tuple([*kinds["document"], *extra_calcs]),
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
        calculation_source=(
            RequirementSource(
                path=folder.calculation,
                source_kind=SourceKind.CALCULATION,
                source_id=folder.calculation.name,
            )
            if folder.calculation is not None
            else None
        ),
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


def _redact_roots(value: Any, roots: tuple[str, ...]) -> Any:
    if isinstance(value, str):
        normalized = value.replace("\\", "/")
        for root in roots:
            prefix = root.rstrip("/") + "/"
            if normalized.startswith(prefix):
                return normalized[len(prefix) :]
            if prefix in normalized:
                normalized = normalized.replace(prefix, "")
        return normalized
    if isinstance(value, dict):
        return {k: _redact_roots(v, roots) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact_roots(v, roots) for v in value]
    return value


def report_data(report: ValidationReport, folder: Folder) -> dict[str, Any]:
    """Отчёт в том виде, в каком его печатают HTML и PDF. Пути на диске в него не попадают."""

    raw = json.loads(json.dumps(asdict(report), ensure_ascii=False, default=str))
    roots = tuple(
        sorted(
            {str(folder.path).replace("\\", "/"), str(folder.path.resolve()).replace("\\", "/")},
            key=len,
            reverse=True,
        )
    )
    redacted = _redact_roots(raw, roots)
    return dict(redacted) if isinstance(redacted, dict) else {}


def write_reports(
    report: ValidationReport,
    folder: Folder,
    target: Path,
    *,
    pdf: bool = False,
    sarif: bool = False,
    bcf: str | None = None,
    emit_json: bool = False,
    ito: bool = False,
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
    if emit_json:
        json_path = target.with_suffix(".json")
        json_path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        written.append(json_path)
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
    if bcf in {"2.1", "3.0"}:
        bcf_path = target.with_suffix(".bcf")
        if bcf == "3.0":
            from aerobim.infrastructure.adapters.bcf3_exporter import export_bcf3

            bcf_path.write_bytes(export_bcf3(report))
        else:
            from aerobim.infrastructure.adapters.bcf_report_exporter import export_bcf

            bcf_path.write_bytes(export_bcf(report))
        written.append(bcf_path)
    if ito and folder.model is not None:
        from aerobim.domain.information_takeoff import render_ito_csv
        from aerobim.tools.export_information_takeoff import run_ifc_information_takeoff

        ito_path = target.with_suffix(".ito.csv")
        ito_result = run_ifc_information_takeoff(folder.model)
        ito_path.write_text(render_ito_csv(ito_result, utf8_bom=True), encoding="utf-8")
        written.append(ito_path)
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
    parser.add_argument("--json", action="store_true", help="записать ещё и JSON отчёт")
    parser.add_argument("--sarif", action="store_true", help="записать ещё и SARIF 2.1.0 JSON")
    parser.add_argument("--bcf", choices=("2.1", "3.0"), default=None, help="записать BCF 2.1/3.0")
    parser.add_argument("--ito", action="store_true", help="записать ведомость объёмов ITO CSV")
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
    try:
        report = check(folder, name=args.name)
    except (OSError, RuntimeError, ValueError) as problem:
        sys.stderr.write(f"Не удалось проверить папку: {problem}\n")
        return 2
    default = folder.path.resolve().with_name(f"{folder.path.resolve().name}. Отчёт AeroBIM.html")
    written = write_reports(
        report,
        folder,
        args.out or default,
        pdf=args.pdf,
        sarif=args.sarif,
        bcf=args.bcf,
        emit_json=args.json,
        ito=args.ito,
    )
    sys.stdout.write(describe(report, folder) + "\n")
    for path in written:
        sys.stdout.write(f"Отчёт: {path}\n")
    if args.open:
        show(written[0])
    failed_strict = not report.summary.passed or bool(folder.skipped)
    return 1 if args.strict and failed_strict else 0


if __name__ == "__main__":
    raise SystemExit(main())
