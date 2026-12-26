import type { CapabilityState, ReportCapabilities } from "./types";

export const CAPABILITY_ORDER: Array<keyof ReportCapabilities> = [
  "ifc_schema",
  "ifc_validation",
  "ids",
  "unit_scale",
  "clash",
  "norm_rule_packs",
  "section_pairing",
  "raster",
  "dwg_dxf",
  "cv_human_level",
  "mep_system_clash",
  "calculation_match",
  "calculation_correctness",
  "quantity",
  "office_ingest",
  "package_completeness",
  "llm_advisory",
  "extraction_integrity",
  "qualified_signature",
];

export const BLOCKING_STATES: ReadonlySet<CapabilityState> = new Set(["failed", "missing"]);

const LABEL_RU: Record<string, string> = {
  ifc_schema: "схема IFC",
  ifc_validation: "проверка IFC",
  ids: "IDS",
  unit_scale: "единицы",
  clash: "коллизии",
  norm_rule_packs: "нормативные пакеты",
  section_pairing: "сшивка ПД/РД",
  raster: "растр чертежа",
  dwg_dxf: "DWG",
  cv_human_level: "чтение чертежа как у эксперта",
  mep_system_clash: "коллизии инженерных сетей",
  calculation_match: "сверка расчёта",
  calculation_correctness: "пересчёт расчёта",
  quantity: "сверка объёмов и марок",
  office_ingest: "чтение документов",
  package_completeness: "комплектность",
  llm_advisory: "советующий ИИ",
  extraction_integrity: "целостность извлечения",
  qualified_signature: "квалифицированная подпись",
};

const REASON_RU_PREFIXES: readonly [string, string][] = [
  ["IDS validation not requested", "файл IDS не приложен"],
  ["ifc_path omitted", "модель не приложена"],
  ["IfcClash unavailable", "на этом сервере не установлен модуль проверки коллизий"],
  ["clash detector not configured", "на этом сервере не установлен модуль проверки коллизий"],
  ["norm rule packs not requested", "набор нормативных правил не приложен"],
  ["PD/RD section pairing not requested", "сшивка ПД/РД не запрашивалась"],
  ["package completeness not requested", "опись комплекта не приложена"],
  ["numeric calculation match not evaluated", "расчёт с заявленными значениями не приложен"],
  ["quantity consistency not evaluated", "в документах нет размеров, площадей и количества"],
  ["no raster drawing sources", "листы чертежей не приложены"],
  ["raster drawing analysis produced zero annotations", "надписей на листах не найдено"],
  ["no IFC property requirements", "правил для свойств модели не задано"],
  ["no PDF drawing sources", "листы PDF не приложены"],
  ["SPF FILE_SCHEMA pre-gate only", "проверен заголовок файла, полная схема не проверялась"],
  ["IFC unit scale not probed", "масштаб единиц не проверялся"],
  ["llm advisory", "отключён, на итог не влияет"],
  ["MS Office ingest not evaluated", "файлов Word и Excel в комплекте нет"],
  ["native DWG parser is not implemented", "нативный разбор DWG не реализован"],
];

export function formatCapabilityReasonRu(reason?: string | null): string {
  const raw = reason?.trim();
  if (!raw) return "—";
  for (const [prefix, translated] of REASON_RU_PREFIXES) {
    if (raw.startsWith(prefix)) {
      return translated;
    }
  }
  return raw;
}

export type CapabilityRow = {
  key: string;
  status: CapabilityState;
  reason?: string | null;
};

export function capabilityRows(capabilities: ReportCapabilities): CapabilityRow[] {
  return CAPABILITY_ORDER.flatMap((key) => {
    const entry = capabilities[key];
    if (!entry) return [];
    return [{ key, ...entry }];
  });
}

export function formatCapabilityLabel(key: string): string {
  return LABEL_RU[key] ?? key.replaceAll("_", " ");
}

const STATUS_RU: Record<CapabilityState, string> = {
  ok: "выполнена",
  skipped: "пропущена",
  failed: "не выполнена",
  missing: "отсутствует",
  not_verified: "не проверена",
  not_implemented: "не реализована",
};

export function formatCapabilityState(status: CapabilityState): string {
  return STATUS_RU[status];
}

export function capabilityStatusPhrase(row: CapabilityRow): string {
  return `${formatCapabilityLabel(row.key)}: ${formatCapabilityState(row.status)}`;
}

export function humanCapabilityLine(row: CapabilityRow): string {
  if (row.key === "mep_system_clash" && row.status !== "ok") {
    return "Проверка коллизий инженерных сетей не выполнена (сети в IFC не переданы) → отсутствие результата не означает, что проверка пройдена";
  }
  const label = formatCapabilityLabel(row.key);
  if (row.status === "ok") {
    return `Проверка «${label}» выполнена`;
  }
  if (BLOCKING_STATES.has(row.status)) {
    return `Проверка «${label}» не выполнена → итог комплекта отрицательный`;
  }
  return `Проверка «${label}» не выполнена → отсутствие результата не означает, что проверка пройдена`;
}

export const RUN_ENGINE_GROUPS: Array<{
  id: string;
  title: string;
  keys: Array<keyof ReportCapabilities>;
}> = [
  { id: "model", title: "модель", keys: ["ifc_schema", "ifc_validation", "unit_scale"] },
  { id: "rules", title: "правила", keys: ["ids", "norm_rule_packs", "clash"] },
  { id: "docs", title: "документы", keys: ["raster", "office_ingest", "section_pairing", "calculation_match", "quantity"] },
  { id: "report", title: "отчёт", keys: ["package_completeness", "extraction_integrity"] },
];

const ENGINE_RANK: Record<CapabilityState, number> = {
  failed: 50,
  missing: 40,
  not_implemented: 30,
  not_verified: 25,
  skipped: 20,
  ok: 10,
};

export type EngineGroupStatus = CapabilityState | "pending";

export function formatEngineGroupStatus(status: EngineGroupStatus): string {
  if (status === "pending") {
    return "ожидание";
  }
  return formatCapabilityState(status);
}

export function engineGroupStatus(
  capabilities: ReportCapabilities | null | undefined,
  keys: ReadonlyArray<keyof ReportCapabilities>,
): EngineGroupStatus {
  if (!capabilities) {
    return "pending";
  }
  let worst: CapabilityState | null = null;
  let worstRank = -1;
  for (const key of keys) {
    const entry = capabilities[key];
    if (!entry) {
      continue;
    }
    const rank = ENGINE_RANK[entry.status] ?? 0;
    if (rank > worstRank) {
      worst = entry.status;
      worstRank = rank;
    }
  }
  return worst ?? "pending";
}
