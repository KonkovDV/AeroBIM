import type { CSSProperties } from "react";
import type { PackageOutcome, ProblemZone, ValidationIssue, ValidationReport } from "../lib/types";
import { UI_COPY } from "../lib/ui-copy";

export function formatPackageOutcome(
  outcome: PackageOutcome | null | undefined,
  passed: boolean,
): string {
  switch (outcome) {
    case "pass":
      return UI_COPY.outcomePass;
    case "pass_with_warnings":
      return UI_COPY.outcomePassWarnings;
    case "review_required":
      return UI_COPY.outcomeReview;
    case "blocked":
      return UI_COPY.outcomeBlocked;
    case "failed":
      return UI_COPY.outcomeFailed;
    default:
      return passed ? UI_COPY.outcomeLegacyPass : UI_COPY.outcomeLegacyFail;
  }
}

/** Colour class so FAILED (violation) is distinct from BLOCKED (missing data). */
export function outcomeClass(
  outcome: PackageOutcome | null | undefined,
  passed: boolean,
): string {
  switch (outcome) {
    case "pass":
      return "outcome-pass";
    case "pass_with_warnings":
      return "outcome-warn";
    case "review_required":
      return "outcome-review";
    case "blocked":
      return "outcome-block";
    case "failed":
      return "outcome-fail";
    default:
      return passed ? "outcome-pass" : "outcome-block";
  }
}

export interface EvidenceSlicePanelProps {
  report: ValidationReport;
  issue: ValidationIssue | null;
  /** Sibling overlay PNG from the demo CLI, when the review shell has it. */
  overlaySrc?: string;
}

/** Letter-size page used by the fixture PDF generator (points). Not a real project sheet. */
export const SLICE_OVERLAY_PAGE = { width: 612, height: 792 } as const;

export function overlayRectStyle(zone: ProblemZone | null | undefined): CSSProperties | null {
  if (
    zone == null ||
    zone.x == null ||
    zone.y == null ||
    zone.width == null ||
    zone.height == null ||
    zone.width <= 0 ||
    zone.height <= 0
  ) {
    return null;
  }
  return {
    left: `${(zone.x / SLICE_OVERLAY_PAGE.width) * 100}%`,
    top: `${(zone.y / SLICE_OVERLAY_PAGE.height) * 100}%`,
    width: `${(zone.width / SLICE_OVERLAY_PAGE.width) * 100}%`,
    height: `${(zone.height / SLICE_OVERLAY_PAGE.height) * 100}%`,
  };
}

function fragmentQuote(issue: ValidationIssue | null): string {
  const fromRemark = issue?.remark?.body?.trim();
  if (fromRemark) {
    return fromRemark;
  }
  return (issue?.message ?? "").trim() || UI_COPY.sliceNoFragment;
}

function overlayHint(issue: ValidationIssue | null): string {
  const zone = issue?.problem_zone;
  if (!zone || zone.sheet_id == null) {
    return UI_COPY.sliceNoOverlay;
  }
  const page = String(zone.page_number ?? "?");
  const hasBox =
    zone.x != null && zone.y != null && zone.width != null && zone.height != null;
  return UI_COPY.sliceSheetPage(zone.sheet_id, page, hasBox ? "" : "");
}

/**
 * One-screen evidence slice: original fragment, finding, evidence link, overlay
 * hint, and package outcome. Fixture demo — not production accuracy.
 */
export default function EvidenceSlicePanel({
  report,
  issue,
  overlaySrc,
}: EvidenceSlicePanelProps) {
  const outcome = report.summary.outcome;
  const passed = report.summary.passed;
  const looksLikePass = passed === true || outcome === "pass" || outcome === "pass_with_warnings";
  const rectStyle = overlayRectStyle(issue?.problem_zone);

  return (
    <article className="evidence-slice" data-testid="evidence-slice">
      <p className="panel-kicker">{UI_COPY.sliceKicker}</p>
      <h3>{UI_COPY.sliceTitle}</h3>
      <p className="compact-copy">{UI_COPY.sliceBody}</p>
      <p>
        <span>{UI_COPY.sliceOutcome}</span>
        <strong
          className={`outcome-badge ${outcomeClass(outcome, passed)}`}
          data-testid="evidence-slice-outcome"
        >
          {formatPackageOutcome(outcome, passed)}
        </strong>
      </p>
      {looksLikePass ? (
        <p className="compact-copy" role="note">
          {UI_COPY.sliceUnexpectedPass}
        </p>
      ) : (
        <p className="compact-copy" role="note">
          {UI_COPY.sliceNotPass}
        </p>
      )}
      <dl className="detail-grid">
        <div>
          <dt>{UI_COPY.sliceFragment}</dt>
          <dd>
            <blockquote className="evidence-slice-quote">{fragmentQuote(issue)}</blockquote>
          </dd>
        </div>
        <div>
          <dt>{UI_COPY.sliceFinding}</dt>
          <dd>
            <code>{issue?.finding_id?.trim() || "—"}</code>
            {issue?.source_id?.trim() ? (
              <>
                {" · "}
                <span>{issue.source_id.trim()}</span>
              </>
            ) : null}
            {issue?.rule_id ? ` · ${issue.rule_id}` : ""}
          </dd>
        </div>
        <div>
          <dt>{UI_COPY.sliceEvidence}</dt>
          <dd>
            {(issue?.evidence_refs?.length ?? 0) > 0 ? (
              <ul className="evidence-ref-list">
                {issue!.evidence_refs!.map((ref) => (
                  <li key={ref}>
                    <code>{ref}</code>
                  </li>
                ))}
              </ul>
            ) : (
              "—"
            )}
          </dd>
        </div>
        <div>
          <dt>{UI_COPY.sliceOverlay}</dt>
          <dd>
            <figure className="evidence-overlay" data-testid="evidence-overlay">
              {overlaySrc ? (
                <img
                  src={overlaySrc}
                  alt={UI_COPY.sliceAlt}
                />
              ) : rectStyle ? (
                <div className="evidence-overlay-sheet" data-testid="evidence-overlay-bbox">
                  <div className="evidence-overlay-rect" style={rectStyle} />
                </div>
              ) : null}
              <figcaption>{overlayHint(issue)} · {UI_COPY.sliceDeterministic}</figcaption>
            </figure>
          </dd>
        </div>
      </dl>
    </article>
  );
}
