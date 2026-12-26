import { describe, expect, it } from "vitest";
import {
  applyUploadedFile,
  applyUploadedFileResult,
  describePackDraftApplyNote,
  EMPTY_PACK_DRAFT,
  inferDocumentRole,
  packCompositionLine,
  packDraftGap,
  packDraftHasAny,
  packFiles,
  reassignPackDraftRole,
  removeFromPackDraft,
  roleAcceptsFilename,
  rolesForFilename,
  toAnalyzeSubmitBody,
} from "./pack-draft";

describe("pack-draft", () => {
  it("routes IFC, IDS, PDF and Office into analyze fields without claiming a customer pack", () => {
    let draft = applyUploadedFile(EMPTY_PACK_DRAFT, "models/walls.ifc", "walls.ifc");
    draft = applyUploadedFile(draft, "rules/fire.ids", "fire.ids");
    draft = applyUploadedFile(draft, "sheets/a101.pdf", "A-101.pdf");
    draft = applyUploadedFile(draft, "calc/lira.xlsx", "lira.xlsx");
    draft = applyUploadedFile(draft, "tz/brief.docx", "brief.docx");
    expect(packDraftHasAny(draft)).toBe(true);
    expect(toAnalyzeSubmitBody(draft)).toEqual({
      ifc_path: "models/walls.ifc",
      ids_path: "rules/fire.ids",
      requirement_path: "tz/brief.docx",
      calculation_path: "calc/lira.xlsx",
      drawings: [{ path: "sheets/a101.pdf", sheet_id: "A-101" }],
    });
  });

  it("names sheets by their files, so that the report can point at them", () => {
    const names = ["Лист АР-5.pdf", "Лист АР-5.pdf", `${"д".repeat(200)}.pdf`];
    const draft = names.reduce(
      (pack, name, index) => applyUploadedFile(pack, `u/${index}/${name}`, name),
      EMPTY_PACK_DRAFT,
    );
    const ids = toAnalyzeSubmitBody(draft).drawings?.map((row) => row.sheet_id);
    expect(ids?.slice(0, 2)).toEqual(["Лист АР-5", "Лист АР-5 (2)"]);
    expect(ids?.[2]).toHaveLength(120);
  });

  it("does not put fail-closed natives into the analyze body", () => {
    const draft = applyUploadedFile(EMPTY_PACK_DRAFT, "closed/tower.rvt", "tower.rvt");
    expect(toAnalyzeSubmitBody(draft)).toEqual({});
    expect(packDraftHasAny(draft)).toBe(false);
  });

  it("renders the pack composition line without claiming a processed pack", () => {
    expect(packCompositionLine(EMPTY_PACK_DRAFT)).toBe(
      "IFC — · IDS — · листы 0 · ТЗ — · спец. — · расчёт —",
    );
    let draft = applyUploadedFile(EMPTY_PACK_DRAFT, "models/walls.ifc", "walls.ifc");
    draft = applyUploadedFile(draft, "sheets/a101.pdf", "A-101.pdf");
    draft = applyUploadedFile(draft, "sheets/a102.pdf", "A-102.pdf");
    expect(packCompositionLine(draft)).toBe("IFC ✓ · IDS — · листы 2 · ТЗ — · спец. — · расчёт —");
  });

  it("routes .ifczip into the IFC slot", () => {
    const { draft, note } = applyUploadedFileResult(EMPTY_PACK_DRAFT, "models/a.ifczip", "a.ifczip");
    expect(draft.ifcPath).toBe("models/a.ifczip");
    expect(note).toEqual({ kind: "filled", slot: "ifc" });
  });

  it("reports a slot replacement instead of a silent overwrite", () => {
    const first = applyUploadedFile(EMPTY_PACK_DRAFT, "models/a.ifc", "a.ifc");
    const { draft, note } = applyUploadedFileResult(first, "models/b.ifc", "b.ifc");
    expect(draft.ifcPath).toBe("models/b.ifc");
    expect(note).toEqual({ kind: "replaced", slot: "ifc", previousPath: "models/a.ifc" });
    expect(describePackDraftApplyNote(note)).toMatch(/заменён/);
  });

  it("says uploaded-but-not-in-draft for zip and other kinds", () => {
    const { draft, note } = applyUploadedFileResult(EMPTY_PACK_DRAFT, "bundle.zip", "bundle.zip");
    expect(draft).toEqual(EMPTY_PACK_DRAFT);
    expect(note).toEqual({ kind: "not_in_draft", packKind: "zip" });
    expect(describePackDraftApplyNote(note)).toMatch(/не попал/);
  });

  it("puts Word, Excel and text files into the role their name asks for", () => {
    const expected: Array<[string, string]> = [
      ["Техническое задание.docx", "requirement"],
      ["ТЗ на стены.xlsx", "requirement"],
      ["тз.txt", "requirement"],
      ["Записка.txt", "requirement"],
      ["Ведомость стен.xlsx", "technical_spec"],
      ["Экспликация помещений.docx", "technical_spec"],
      ["Нагрузки на плиту.csv", "calculation"],
      ["Лист1.xlsx", "document"],
      ["Лист АР-5.pdf", "drawing"],
      ["Лист АР-5.png", "drawing"],
      ["Лист АР-5.dxf", "drawing"],
    ];
    for (const [filename, role] of expected) {
      expect([filename, inferDocumentRole(filename)]).toEqual([filename, role]);
    }
    expect(roleAcceptsFilename("technical_spec", "тз.txt")).toBe(true);
    expect(roleAcceptsFilename("ifc", "тз.txt")).toBe(false);
  });

  it("keeps every schedule when their roles coincide", () => {
    let draft = applyUploadedFile(EMPTY_PACK_DRAFT, "u/1/Ведомость стен.xlsx", "Ведомость стен.xlsx");
    const second = applyUploadedFileResult(draft, "u/2/Ведомость дверей.xlsx", "Ведомость дверей.xlsx");
    expect(second.note).toEqual({ kind: "document_added" });
    draft = applyUploadedFile(second.draft, "u/3/Лист1.xlsx", "Лист1.xlsx");
    expect(toAnalyzeSubmitBody(draft)).toEqual({
      technical_spec_path: "u/1/Ведомость стен.xlsx",
      document_paths: ["u/2/Ведомость дверей.xlsx", "u/3/Лист1.xlsx"],
    });
    expect(packCompositionLine(draft)).toContain("другие документы 2");
  });

  it("does not lose the document whose role the operator gave to another file", () => {
    const first = applyUploadedFile(EMPTY_PACK_DRAFT, "u/1/ТЗ.docx", "ТЗ.docx");
    const both = applyUploadedFile(first, "u/2/Письмо.docx", "Письмо.docx");
    const { draft, note } = reassignPackDraftRole(both, "u/2/Письмо.docx", "Письмо.docx", "requirement");
    expect(packFiles(draft)).toEqual([
      { path: "u/2/Письмо.docx", filename: "Письмо.docx", role: "requirement" },
      { path: "u/1/ТЗ.docx", filename: "ТЗ.docx", role: "document" },
    ]);
    expect(describePackDraftApplyNote(note)).toMatch(/«ТЗ\.docx» остался в комплекте/);
  });

  it("offers roles only where there is a choice, and removes a file from any place", () => {
    expect(rolesForFilename("Дом.ifc")).toEqual(["ifc"]);
    expect(rolesForFilename("Лист.dxf")).toEqual(["drawing"]);
    expect(rolesForFilename("Лист.pdf")).toContain("requirement");
    expect(rolesForFilename("архив.zip")).toEqual([]);
    let draft = applyUploadedFile(EMPTY_PACK_DRAFT, "u/1/Дом.ifc", "Дом.ifc");
    draft = applyUploadedFile(draft, "u/2/Лист.pdf", "Лист.pdf");
    draft = applyUploadedFile(draft, "u/3/Лист1.xlsx", "Лист1.xlsx");
    for (const file of packFiles(draft)) {
      draft = removeFromPackDraft(draft, file.path);
    }
    expect(draft).toEqual(EMPTY_PACK_DRAFT);
  });

  it("says before the run what the package cannot be compared with", () => {
    expect(packDraftGap(EMPTY_PACK_DRAFT)).toBeNull();
    const sheet = applyUploadedFile(EMPTY_PACK_DRAFT, "u/1/Лист.pdf", "Лист.pdf");
    expect(packDraftGap(sheet)).toMatch(/Модели IFC в комплекте нет/);
    const model = applyUploadedFile(EMPTY_PACK_DRAFT, "u/2/Дом.ifc", "Дом.ifc");
    expect(packDraftGap(model)).toMatch(/сверить её не с чем/);
    expect(packDraftGap(applyUploadedFile(model, "u/1/Лист.pdf", "Лист.pdf"))).toBeNull();
  });

  it("does not treat a waltz PDF as a TZ requirement", () => {
    const { draft } = applyUploadedFileResult(EMPTY_PACK_DRAFT, "sheets/waltz.pdf", "waltz.pdf");
    expect(draft.requirementPath).toBeNull();
    expect(draft.drawings).toEqual([{ path: "sheets/waltz.pdf", filename: "waltz.pdf" }]);
  });

  it("hints PDF role from the filename and lets the operator reassign it", () => {
    const tz = applyUploadedFileResult(EMPTY_PACK_DRAFT, "docs/tz.pdf", "TZ-01.pdf");
    expect(tz.draft.requirementPath).toBe("docs/tz.pdf");
    expect(tz.draft.drawings).toEqual([]);
    const lira = applyUploadedFileResult(tz.draft, "calc/note.pdf", "lira-arm.pdf");
    expect(lira.draft.calculationPath).toBe("calc/note.pdf");
    const spec = applyUploadedFileResult(lira.draft, "spec/q.docx", "specification.docx");
    expect(spec.draft.technicalSpecPath).toBe("spec/q.docx");
    const reassigned = reassignPackDraftRole(spec.draft, "docs/tz.pdf", "TZ-01.pdf", "drawing");
    expect(reassigned.draft.requirementPath).toBeNull();
    expect(reassigned.draft.drawings).toEqual([{ path: "docs/tz.pdf", filename: "TZ-01.pdf" }]);
    expect(toAnalyzeSubmitBody(reassigned.draft)).toMatchObject({
      calculation_path: "calc/note.pdf",
      technical_spec_path: "spec/q.docx",
      drawings: [{ path: "docs/tz.pdf", sheet_id: "TZ-01" }],
    });
  });
});
