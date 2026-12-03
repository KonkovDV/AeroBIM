import { render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import VersionDiffPanel, { severityLabel } from "./VersionDiffPanel";
import { UI_COPY } from "../lib/ui-copy";
import type { RevisionDiffPayload } from "../lib/api";

vi.mock("../lib/api", () => ({
  fetchRevisionDiff: vi.fn(),
}));

import { fetchRevisionDiff } from "../lib/api";

const fetchRevisionDiffMock = vi.mocked(fetchRevisionDiff);

const REPORTS = [
  {
    report_id: "a".repeat(32),
    request_id: "req-a",
    created_at: "2026-12-01T10:00:00Z",
    passed: false,
    issue_count: 1,
  },
  {
    report_id: "b".repeat(32),
    request_id: "req-b",
    created_at: "2026-12-02T10:00:00Z",
    passed: false,
    issue_count: 1,
  },
];

function payload(overrides: Partial<RevisionDiffPayload> = {}): RevisionDiffPayload {
  return {
    artifact: "revision-diff",
    note: "finding delta",
    old_report_id: REPORTS[0].report_id,
    new_report_id: REPORTS[1].report_id,
    old_revision: null,
    new_revision: null,
    newly_reported: [],
    no_longer_reported: [],
    still_reported: ["fid:f1"],
    elements_only_in_old: [],
    elements_only_in_new: [],
    summary: {
      newly_reported: 0,
      no_longer_reported: 0,
      still_reported: 1,
      elements_only_in_old: 0,
      elements_only_in_new: 0,
    },
    ...overrides,
  };
}

describe("VersionDiffPanel", () => {
  beforeEach(() => {
    fetchRevisionDiffMock.mockReset();
  });

  it("asks for two reports and does not claim resolved", () => {
    render(<VersionDiffPanel reports={[]} />);
    expect(screen.getByTestId("version-diff-panel")).toBeTruthy();
    expect(screen.getByText(UI_COPY.diffNote)).toBeTruthy();
    expect(UI_COPY.diffNote).toContain("не доказывает исправление");
    expect(screen.getByText(/Нужны два сохранённых отчёта/)).toBeTruthy();
  });

  it("shows a warning that became an error instead of hiding it under still reported", async () => {
    fetchRevisionDiffMock.mockResolvedValue(
      payload({
        severity_changed: [{ key: "fid:f1", old_severity: "warning", new_severity: "error" }],
      }),
    );
    render(<VersionDiffPanel reports={REPORTS} />);
    const bucket = await screen.findByTestId("diff-severity-changed");
    expect(within(bucket).getByText(`${UI_COPY.diffSeverity} (1)`)).toBeTruthy();
    expect(bucket.textContent).toContain(
      `fid:f1: ${UI_COPY.severityWarning} → ${UI_COPY.severityError}`,
    );
    expect(within(screen.getByTestId("diff-still-reported")).getByText("fid:f1")).toBeTruthy();
  });

  it("reads an older server without the field as no severity change", async () => {
    fetchRevisionDiffMock.mockResolvedValue(payload());
    render(<VersionDiffPanel reports={REPORTS} />);
    const bucket = await screen.findByTestId("diff-severity-changed");
    expect(within(bucket).getByText(`${UI_COPY.diffSeverity} (0)`)).toBeTruthy();
    expect(within(bucket).getByText(UI_COPY.diffEmpty)).toBeTruthy();
  });

  it("labels every severity in Russian and never shows the raw value", () => {
    expect(severityLabel("error")).toBe(UI_COPY.severityError);
    expect(severityLabel(" WARNING ")).toBe(UI_COPY.severityWarning);
    expect(severityLabel("info")).toBe(UI_COPY.severityInfo);
    expect(severityLabel("critical")).toBe(UI_COPY.diffSeverityUnknown);
  });
});
