import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { PackageOutcome, ReportSummaryEntry } from "../../lib/types";
import { UI_COPY } from "../../lib/ui-copy";
import ReportListPanel from "./ReportListPanel";

const noop = () => undefined;

function entry(index: number, outcome: PackageOutcome | null, passed: boolean): ReportSummaryEntry {
  return {
    report_id: `${index}`.padStart(32, "0"),
    request_id: `req-${index}`,
    created_at: "2026-12-03T00:00:00Z",
    passed,
    issue_count: 0,
    project_name: `project-${index}`,
    outcome,
  };
}

function renderList(reports: ReportSummaryEntry[]) {
  return render(
    <ReportListPanel
      reportsLoading={false}
      filteredReports={reports}
      groupedReports={new Map()}
      selectedReportId={null}
      search=""
      groupByProject={false}
      projectFilter=""
      disciplineFilter=""
      statusFilter="all"
      shareLinkState="idle"
      presetTransferState="idle"
      presetTransferDraft=""
      presetNameDraft=""
      presetScopeDraft="browser"
      filterPresets={[]}
      onSearchChange={noop}
      onGroupByProjectToggle={noop}
      onProjectFilterChange={noop}
      onDisciplineFilterChange={noop}
      onStatusFilterChange={noop}
      onSelectReport={noop}
      onCopyShareLink={noop}
      onPresetNameChange={noop}
      onPresetScopeChange={noop}
      onSavePreset={noop}
      onCopyPresets={noop}
      onDownloadPresets={noop}
      onImportPresets={noop}
      onImportPresetFile={noop}
      onPresetDraftChange={noop}
      onApplyPreset={noop}
      onRemovePreset={noop}
    />,
  );
}

// Audit 1.2: `passed` is false for review, blocked and failed alike, so the card
// reads the outcome. The expectation is written out here, apart from the code.
const CASES: Array<[PackageOutcome | null, boolean, string, string]> = [
  ["pass", true, UI_COPY.outcomePass, "outcome-pass"],
  ["pass_with_warnings", true, UI_COPY.outcomePassWarnings, "outcome-warn"],
  ["review_required", false, UI_COPY.outcomeReview, "outcome-review"],
  ["blocked", false, UI_COPY.outcomeBlocked, "outcome-block"],
  ["failed", false, UI_COPY.outcomeFailed, "outcome-fail"],
  [null, true, UI_COPY.outcomeLegacyPass, "outcome-pass"],
  [null, false, UI_COPY.outcomeLegacyFail, "outcome-block"],
];

describe("report list card (audit 1.2)", () => {
  it.each(CASES)("outcome %s, passed %s", (outcome, passed, label, className) => {
    renderList([entry(1, outcome, passed)]);
    const badge = screen.getByTestId("report-card-outcome");
    expect(badge.textContent).toBe(label);
    expect(badge.classList.contains(className)).toBe(true);
  });

  it("gives each not-passed outcome its own label", () => {
    renderList([
      entry(1, "review_required", false),
      entry(2, "blocked", false),
      entry(3, "failed", false),
    ]);
    const labels = screen.getAllByTestId("report-card-outcome").map((badge) => badge.textContent);
    expect(new Set(labels).size).toBe(3);
  });
});
