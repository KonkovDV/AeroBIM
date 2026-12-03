import { describe, expect, it } from "vitest";
import { buildExportUrl, exportFileName, type ExportFormat } from "./api";

const REPORT = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa";

// Route and file name per format, written out apart from the code.
const EXPECTED: Array<[ExportFormat, string, string]> = [
  ["json", "/export/json", `aerobim-report-${REPORT}.json`],
  ["html", "/export/html", `aerobim-report-${REPORT}.html`],
  ["pdf", "/export/pdf", `aerobim-report-${REPORT}.pdf`],
  ["bcf", "/export/bcf", `aerobim-report-${REPORT}.bcfzip`],
  ["bundle", "/export/bundle", `aerobim-report-${REPORT}-bundle.zip`],
];

describe("export routes and file names", () => {
  it.each(EXPECTED)("%s", (format, route, fileName) => {
    expect(buildExportUrl(REPORT, format).endsWith(`/v1/reports/${REPORT}${route}`)).toBe(true);
    expect(exportFileName(REPORT, format)).toBe(fileName);
  });

  it("adds the BCF version only to the BCF route", () => {
    expect(buildExportUrl(REPORT, "bcf", { bcfVersion: "3.0" }).endsWith("/export/bcf?version=3.0")).toBe(
      true,
    );
    expect(buildExportUrl(REPORT, "bundle", { bcfVersion: "3.0" }).endsWith("/export/bundle")).toBe(true);
  });
});
