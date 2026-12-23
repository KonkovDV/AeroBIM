/** Draft of a pack assembled from successive uploads. Not a customer-pack claim. */

import { detectPackKind, type PackKind } from "./pack-kind";
import { UI_COPY } from "./ui-copy";

export type PackDrawing = { path: string; filename: string };

export type PackDraft = {
  ifcPath: string | null;
  idsPath: string | null;
  drawings: PackDrawing[];
  requirementPath: string | null;
  technicalSpecPath: string | null;
  calculationPath: string | null;
  /** Further schedules, room lists and notes. The server reads each one in full. */
  documents: PackDrawing[];
};

export const EMPTY_PACK_DRAFT: PackDraft = {
  ifcPath: null,
  idsPath: null,
  drawings: [],
  requirementPath: null,
  technicalSpecPath: null,
  calculationPath: null,
  documents: [],
};

export type AnalyzeSubmitBody = {
  ifc_path?: string;
  ids_path?: string;
  requirement_path?: string;
  technical_spec_path?: string;
  calculation_path?: string;
  document_paths?: string[];
  drawings?: Array<{ path: string; sheet_id: string }>;
};

export type PackDocumentRole =
  | "ifc"
  | "ids"
  | "drawing"
  | "requirement"
  | "technical_spec"
  | "calculation"
  | "document";

export type PackDraftSlot = Exclude<PackDocumentRole, "drawing" | "document">;

export type PackFile = PackDrawing & { role: PackDocumentRole };

export type PackDraftApplyNote =
  | { kind: "filled"; slot: PackDraftSlot }
  | { kind: "replaced"; slot: "ifc" | "ids"; previousPath: string }
  | { kind: "moved"; slot: PackDraftSlot; previousPath: string }
  | { kind: "drawing_added" }
  | { kind: "document_added" }
  | { kind: "not_in_draft"; packKind: PackKind };

export type PackDraftApplyResult = {
  draft: PackDraft;
  note: PackDraftApplyNote;
};

const SLOT_FIELDS = {
  ifc: "ifcPath",
  ids: "idsPath",
  requirement: "requirementPath",
  technical_spec: "technicalSpecPath",
  calculation: "calculationPath",
} as const satisfies Record<PackDraftSlot, keyof PackDraft>;

const SLOTS = Object.keys(SLOT_FIELDS) as PackDraftSlot[];

/** The server takes 128 characters; the rest is left for a number. */
const SHEET_NAME_MAX_CHARS = 120;

const DOCUMENT_ROLES: readonly PackDocumentRole[] = [
  "requirement",
  "technical_spec",
  "calculation",
  "document",
  "drawing",
];

export function packRoleLabel(role: PackDocumentRole): string {
  switch (role) {
    case "ifc":
      return UI_COPY.packRoleModel;
    case "ids":
      return UI_COPY.packRoleRules;
    case "drawing":
      return UI_COPY.packRoleDrawing;
    case "requirement":
      return UI_COPY.packRoleRequirement;
    case "technical_spec":
      return UI_COPY.packRoleSpec;
    case "calculation":
      return UI_COPY.packRoleCalculation;
    case "document":
      return UI_COPY.packRoleDocument;
  }
}

/** The server keeps an upload as `…/uploads/<id>/<name>`. */
function fileNameOf(path: string): string {
  return path.slice(path.lastIndexOf("/") + 1);
}

/** HD14-FE-01: replacement and not-in-draft must be visible, not a silent slot overwrite. */
export function describePackDraftApplyNote(note: PackDraftApplyNote): string | null {
  switch (note.kind) {
    case "replaced":
      return note.slot === "ifc"
        ? UI_COPY.packModelReplaced(fileNameOf(note.previousPath))
        : UI_COPY.packRulesReplaced(fileNameOf(note.previousPath));
    case "moved":
      return UI_COPY.packRoleMoved(packRoleLabel(note.slot), fileNameOf(note.previousPath));
    case "not_in_draft":
      return UI_COPY.packNotInDraft;
    case "filled":
    case "drawing_added":
    case "document_added":
      return null;
  }
}

function looksLike(filename: string, needles: readonly string[]): boolean {
  const tokens = filename
    .toLowerCase()
    .split(/[^a-zа-яё0-9]+/)
    .filter(Boolean);
  return needles.some(
    (needle) => tokens.includes(needle) || tokens.some((token) => token.startsWith(needle)),
  );
}

/** The role a document name asks for, if it asks for one. */
function roleFromName(filename: string): PackDraftSlot | null {
  if (looksLike(filename, ["tz", "тз", "итз", "eir", "brief", "треб", "техзад", "техническое"])) {
    return "requirement";
  }
  if (looksLike(filename, ["lira", "лира", "calc", "расч", "смет", "арматур", "нагруз"])) {
    return "calculation";
  }
  if (looksLike(filename, ["spec", "специф", "ведомост", "экспликац"])) {
    return "technical_spec";
  }
  return null;
}

/** Filename is a hint, not a proven document class. */
export function inferDocumentRole(filename: string): PackDocumentRole | "unsupported" {
  const kind = detectPackKind(filename);
  if (kind === "ifc") {
    return "ifc";
  }
  if (kind === "ids") {
    return "ids";
  }
  if (kind === "image" || kind === "dxf") {
    return "drawing";
  }
  if (kind === "pdf") {
    return roleFromName(filename) ?? "drawing";
  }
  if (kind === "office" || kind === "text") {
    // A table without a telling name is not a structural calculation.
    const table = /\.(xlsx|xlsm|csv)$/i.test(filename.trim());
    return roleFromName(filename) ?? (table ? "document" : "requirement");
  }
  return "unsupported";
}

/** Roles the operator can give to this file. One role means there is nothing to choose. */
export function rolesForFilename(filename: string): readonly PackDocumentRole[] {
  const kind = detectPackKind(filename);
  if (kind === "pdf" || kind === "office" || kind === "text") {
    return DOCUMENT_ROLES;
  }
  const only = inferDocumentRole(filename);
  return only === "unsupported" ? [] : [only];
}

export function roleAcceptsFilename(role: PackDocumentRole, filename: string): boolean {
  return rolesForFilename(filename).includes(role);
}

export function removeFromPackDraft(draft: PackDraft, path: string): PackDraft {
  const next: PackDraft = {
    ...draft,
    drawings: draft.drawings.filter((row) => row.path !== path),
    documents: draft.documents.filter((row) => row.path !== path),
  };
  for (const slot of SLOTS) {
    if (next[SLOT_FIELDS[slot]] === path) {
      next[SLOT_FIELDS[slot]] = null;
    }
  }
  return next;
}

/**
 * A package has one model and one rule set, so a new one replaces the old one.
 * A document never leaves the package because another document took its role.
 */
function placeRole(
  draft: PackDraft,
  file: PackDrawing,
  role: PackDocumentRole,
  chosen: boolean,
): PackDraftApplyResult {
  const cleaned = removeFromPackDraft(draft, file.path);
  if (role === "drawing") {
    return {
      draft: { ...cleaned, drawings: [...cleaned.drawings, file] },
      note: { kind: "drawing_added" },
    };
  }
  const previous = role === "document" ? null : cleaned[SLOT_FIELDS[role]];
  const replaceable = role === "ifc" || role === "ids";
  if (role === "document" || (previous && !chosen && !replaceable)) {
    return {
      draft: { ...cleaned, documents: [...cleaned.documents, file] },
      note: { kind: "document_added" },
    };
  }
  const placed: PackDraft = { ...cleaned, [SLOT_FIELDS[role]]: file.path };
  if (!previous) {
    return { draft: placed, note: { kind: "filled", slot: role } };
  }
  if (replaceable) {
    return { draft: placed, note: { kind: "replaced", slot: role, previousPath: previous } };
  }
  return {
    draft: {
      ...placed,
      documents: [...cleaned.documents, { path: previous, filename: fileNameOf(previous) }],
    },
    note: { kind: "moved", slot: role, previousPath: previous },
  };
}

export function applyUploadedFileResult(
  draft: PackDraft,
  path: string,
  filename: string,
  role?: PackDocumentRole,
): PackDraftApplyResult {
  const resolved = role ?? inferDocumentRole(filename);
  if (resolved === "unsupported" || !roleAcceptsFilename(resolved, filename)) {
    return { draft, note: { kind: "not_in_draft", packKind: detectPackKind(filename) } };
  }
  return placeRole(draft, { path, filename }, resolved, role !== undefined);
}

export function reassignPackDraftRole(
  draft: PackDraft,
  path: string,
  filename: string,
  role: PackDocumentRole,
): PackDraftApplyResult {
  return applyUploadedFileResult(draft, path, filename, role);
}

export function applyUploadedFile(draft: PackDraft, path: string, filename: string): PackDraft {
  return applyUploadedFileResult(draft, path, filename).draft;
}

/** Every file the next run will see, with its role. */
export function packFiles(draft: PackDraft): PackFile[] {
  return [
    ...SLOTS.flatMap((role): PackFile[] => {
      const path = draft[SLOT_FIELDS[role]];
      return path ? [{ path, filename: fileNameOf(path), role }] : [];
    }),
    ...draft.documents.map((row): PackFile => ({ ...row, role: "document" })),
    ...draft.drawings.map((row): PackFile => ({ ...row, role: "drawing" })),
  ];
}

export function packDraftHasAny(draft: PackDraft): boolean {
  return packFiles(draft).length > 0;
}

/** What the package lacks for a comparison. The report says the same after a run. */
export function packDraftGap(draft: PackDraft): string | null {
  const files = packFiles(draft);
  if (files.length === 0) {
    return null;
  }
  if (!draft.ifcPath) {
    return UI_COPY.packGapNoModel;
  }
  return files.length === 1 ? UI_COPY.packGapOnlyModel : null;
}

/** Однострочный состав пакета для экранов загрузки и прогона. Не «пакет обработан». */
export function packCompositionLine(draft: PackDraft): string {
  const parts = [
    `IFC ${draft.ifcPath ? "✓" : "—"}`,
    `IDS ${draft.idsPath ? "✓" : "—"}`,
    `листы ${draft.drawings.length}`,
    `ТЗ ${draft.requirementPath ? "✓" : "—"}`,
    `спец. ${draft.technicalSpecPath ? "✓" : "—"}`,
    `расчёт ${draft.calculationPath ? "✓" : "—"}`,
  ];
  if (draft.documents.length > 0) {
    parts.push(`другие документы ${draft.documents.length}`);
  }
  return parts.join(" · ");
}

/** A sheet is called in the report by its file name. Equal names get a number. */
function withSheetIds(drawings: readonly PackDrawing[]): Array<{ path: string; sheet_id: string }> {
  const seen = new Map<string, number>();
  return drawings.map(({ path, filename }) => {
    const name = filename.replace(/\.[^.]+$/, "").slice(0, SHEET_NAME_MAX_CHARS);
    const number = (seen.get(name) ?? 0) + 1;
    seen.set(name, number);
    return { path, sheet_id: number === 1 ? name : `${name} (${number})` };
  });
}

export function toAnalyzeSubmitBody(draft: PackDraft): AnalyzeSubmitBody {
  const body: AnalyzeSubmitBody = {};
  if (draft.ifcPath) {
    body.ifc_path = draft.ifcPath;
  }
  if (draft.idsPath) {
    body.ids_path = draft.idsPath;
  }
  if (draft.requirementPath) {
    body.requirement_path = draft.requirementPath;
  }
  if (draft.technicalSpecPath) {
    body.technical_spec_path = draft.technicalSpecPath;
  }
  if (draft.calculationPath) {
    body.calculation_path = draft.calculationPath;
  }
  if (draft.documents.length > 0) {
    body.document_paths = draft.documents.map((row) => row.path);
  }
  if (draft.drawings.length > 0) {
    body.drawings = withSheetIds(draft.drawings);
  }
  return body;
}

export function packDraftFromIfc(ifcPath: string | null): PackDraft {
  return { ...EMPTY_PACK_DRAFT, ifcPath };
}
