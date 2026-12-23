import { describe, expect, it } from "vitest";
import { detectPackKind, packKindHonesty, packKindVerdict } from "./pack-kind";

describe("pack-kind", () => {
  it("fail-closes native Autodesk and LIRA before upload", () => {
    expect(detectPackKind("model.rvt")).toBe("rvt");
    expect(packKindVerdict("rvt")).toBe("fail_closed");
    expect(packKindHonesty("rvt")).toMatch(/жёсткий отказ/i);
    expect(packKindHonesty("dwg")).toMatch(/не тихий пропуск/i);
    expect(packKindHonesty("nwd")).toMatch(/не пишет IFC/i);
    expect(packKindVerdict("ifc")).toBe("upload_ok");
    expect(packKindHonesty("ifc")).toMatch(/256 МиБ/);
    expect(packKindHonesty("ifc")).not.toMatch(/DWG-ready/);
  });

  it("reads current Office and text files, and names the way out for the old formats", () => {
    for (const name of ["ТЗ.docx", "Ведомость.xlsx", "Расчёт.XLSM"]) {
      expect(detectPackKind(name)).toBe("office");
    }
    for (const name of ["тз.txt", "таблица.csv", "readme.md"]) {
      expect(detectPackKind(name)).toBe("text");
    }
    expect(packKindVerdict("text")).toBe("upload_ok");
    for (const name of ["ТЗ.doc", "Ведомость.xls"]) {
      expect(detectPackKind(name)).toBe("office_old");
    }
    expect(packKindVerdict("office_old")).toBe("fail_closed");
    expect(packKindHonesty("office_old")).toMatch(/сохраните его как \.docx или \.xlsx/);
  });

  it("stops files the check would never see, before they are sent", () => {
    for (const name of ["комплект.zip", "модель.step", "без расширения"]) {
      expect([name, packKindVerdict(detectPackKind(name))]).toEqual([name, "fail_closed"]);
    }
    expect(packKindHonesty("zip")).toMatch(/Распакуйте/);
    expect(packKindHonesty("other")).toMatch(/Подойдут IFC/);
  });

  it("takes a photo of a sheet, and says that its Russian text is not read", () => {
    expect(detectPackKind("Лист.PNG")).toBe("image");
    expect(detectPackKind("скан.jpeg")).toBe("image");
    expect(packKindVerdict("image")).toBe("upload_ok");
    expect(packKindHonesty("image")).toMatch(/не читает/);
  });

  it("treats .ifczip as the IFC slot kind", () => {
    expect(detectPackKind("model.ifczip")).toBe("ifc");
    expect(detectPackKind("MODEL.IFCZIP")).toBe("ifc");
    expect(packKindVerdict("ifc")).toBe("upload_ok");
  });
});
