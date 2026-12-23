/** Pack kind from filename. Not a product capability matrix. */

export type PackKind =
  | "ifc"
  | "ids"
  | "pdf"
  | "office"
  | "office_old"
  | "text"
  | "image"
  | "dxf"
  | "dwg"
  | "rvt"
  | "nwd"
  | "lir"
  | "zip"
  | "other";

export type PackKindVerdict = "upload_ok" | "fail_closed";

/** Kinds the check cannot use. Sending them would only look like a success. */
const FAIL_CLOSED: ReadonlySet<PackKind> = new Set([
  "dwg",
  "rvt",
  "nwd",
  "lir",
  "office_old",
  "zip",
  "other",
]);
const OFFICE_EXTENSIONS: ReadonlySet<string> = new Set([".xlsx", ".xlsm", ".docx", ".pptx"]);
const OLD_OFFICE_EXTENSIONS: ReadonlySet<string> = new Set([".doc", ".xls", ".odt", ".ods", ".rtf"]);
const TEXT_EXTENSIONS: ReadonlySet<string> = new Set([".txt", ".md", ".csv"]);
const IMAGE_EXTENSIONS: ReadonlySet<string> = new Set([".png", ".jpg", ".jpeg"]);

export function detectPackKind(filename: string): PackKind {
  const lower = filename.trim().toLowerCase();
  const dot = lower.lastIndexOf(".");
  const ext = dot >= 0 ? lower.slice(dot) : "";
  if (ext === ".ifc" || ext === ".ifczip") return "ifc";
  if (ext === ".ids") return "ids";
  if (ext === ".pdf") return "pdf";
  if (OFFICE_EXTENSIONS.has(ext)) return "office";
  if (OLD_OFFICE_EXTENSIONS.has(ext)) return "office_old";
  if (TEXT_EXTENSIONS.has(ext)) return "text";
  if (IMAGE_EXTENSIONS.has(ext)) return "image";
  if (ext === ".dxf") return "dxf";
  if (ext === ".dwg") return "dwg";
  if (ext === ".rvt" || ext === ".rte") return "rvt";
  if (ext === ".nwd" || ext === ".nwc") return "nwd";
  if (ext === ".lir" || ext === ".spr") return "lir";
  if (ext === ".zip") return "zip";
  return "other";
}

export function packKindVerdict(kind: PackKind): PackKindVerdict {
  return FAIL_CLOSED.has(kind) ? "fail_closed" : "upload_ok";
}

export function packKindHonesty(kind: PackKind): string {
  switch (kind) {
    case "dwg":
      return "Файл DWG программа не открывает. Это жёсткий отказ, не тихий пропуск. Сохраните чертёж как PDF.";
    case "rvt":
      return "Файл Revit программа не открывает. Это жёсткий отказ. Выгрузите из Revit модель IFC.";
    case "nwd":
      return "Файл Navisworks программа не открывает. Сам Navisworks не пишет IFC: выгрузите IFC из программы, где сделана модель.";
    case "lir":
      return "Файл ЛИРА программа не открывает. Сохраните расчётную записку как PDF или Excel.";
    case "zip":
      return "Архив программа не распаковывает. Распакуйте его и добавьте файлы.";
    case "ids":
      return "Набор правил IDS 1.0. Если он не читается, это жёсткий отказ.";
    case "ifc":
      return "Модель IFC. Просмотр в браузере и обычный разбор: до 256 МиБ.";
    case "pdf":
      return "Лист или документ PDF. Нужен текст, который можно выделить мышью.";
    case "office":
      return "Word и Excel читаются целиком. Что программа поняла и чего не поняла, будет в отчёте.";
    case "office_old":
      return "Старый формат не читается. Откройте файл и сохраните его как .docx или .xlsx.";
    case "text":
      return "Текст читается по предложениям. Что программа поняла и чего не поняла, будет в отчёте.";
    case "image":
      return "Снимок листа. Русский текст на снимке программа не читает: сверить его должен человек.";
    case "dxf":
      return "Чертёж DXF читается, если на сервере подключено чтение DXF. Иначе сохраните чертёж как PDF.";
    default:
      return "Такой файл программа не читает. Подойдут IFC, IDS, PDF, DOCX, XLSX, CSV, TXT, PNG и JPG.";
  }
}
