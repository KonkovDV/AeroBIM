import { useEffect, useMemo, useState } from "react";
import {
  fetchRevisionDiff,
  type RevisionDiffPayload,
  type RevisionSeverityChange,
} from "../lib/api";
import type { ReportSummaryEntry } from "../lib/types";
import { UI_COPY } from "../lib/ui-copy";

export type VersionDiffPanelProps = {
  reports: ReportSummaryEntry[];
};

const SEVERITY_LABELS: Record<string, string> = {
  error: UI_COPY.severityError,
  warning: UI_COPY.severityWarning,
  info: UI_COPY.severityInfo,
};

export function severityLabel(value: string): string {
  return SEVERITY_LABELS[value.trim().toLowerCase()] ?? UI_COPY.diffSeverityUnknown;
}

function SeverityBucket({ changes }: { changes: RevisionSeverityChange[] }) {
  return (
    <article className="detail-block" data-testid="diff-severity-changed">
      <h3>
        {UI_COPY.diffSeverity} ({changes.length})
      </h3>
      {changes.length === 0 ? (
        <p className="compact-copy">{UI_COPY.diffEmpty}</p>
      ) : (
        <ul className="kpi-list">
          {changes.map((change) => (
            <li key={change.key}>
              <code>{change.key}</code>: {severityLabel(change.old_severity)} →{" "}
              {severityLabel(change.new_severity)}
            </li>
          ))}
        </ul>
      )}
    </article>
  );
}

function Bucket({
  title,
  keys,
  testId,
}: {
  title: string;
  keys: string[];
  testId: string;
}) {
  return (
    <article className="detail-block" data-testid={testId}>
      <h3>
        {title} ({keys.length})
      </h3>
      {keys.length === 0 ? (
        <p className="compact-copy">{UI_COPY.diffEmpty}</p>
      ) : (
        <ul className="kpi-list">
          {keys.map((key) => (
            <li key={key}>
              <code>{key}</code>
            </li>
          ))}
        </ul>
      )}
    </article>
  );
}

export default function VersionDiffPanel({ reports }: VersionDiffPanelProps) {
  const sorted = useMemo(
    () =>
      [...reports].sort((left, right) => {
        const leftTs = Date.parse(left.created_at) || 0;
        const rightTs = Date.parse(right.created_at) || 0;
        return leftTs - rightTs;
      }),
    [reports],
  );
  const [baselineId, setBaselineId] = useState<string | null>(null);
  const [headId, setHeadId] = useState<string | null>(null);
  const [diff, setDiff] = useState<RevisionDiffPayload | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [loadedPair, setLoadedPair] = useState<string>("");

  const effectiveBaseline = baselineId ?? sorted[0]?.report_id ?? "";
  const effectiveHead =
    headId ??
    [...sorted].reverse().find((row) => row.report_id !== effectiveBaseline)?.report_id ??
    "";

  useEffect(() => {
    if (!effectiveBaseline || !effectiveHead || effectiveBaseline === effectiveHead) {
      setDiff(null);
      setLoading(false);
      setLoadedPair("");
      return;
    }
    const pair = `${effectiveBaseline}:${effectiveHead}`;
    const controller = new AbortController();
    setDiff(null);
    setLoading(true);
    setError(null);
    fetchRevisionDiff(effectiveBaseline, effectiveHead, { signal: controller.signal })
      .then((payload) => {
        if (!controller.signal.aborted) {
          setDiff(payload);
          setLoadedPair(pair);
        }
      })
      .catch((err: unknown) => {
        if (!controller.signal.aborted) {
          setError(err instanceof Error ? err.message : UI_COPY.diffFailed);
          setDiff(null);
          setLoadedPair("");
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          setLoading(false);
        }
      });
    return () => controller.abort();
  }, [effectiveBaseline, effectiveHead]);

  return (
    <section className="panel" data-testid="version-diff-panel">
      <div className="panel-header">
        <div>
          <p className="panel-kicker">{UI_COPY.diffKicker}</p>
          <h2>{UI_COPY.diffTitle}</h2>
        </div>
      </div>
      <p className="compact-copy">{UI_COPY.diffNote}</p>
      {sorted.length < 2 ? (
        <p className="compact-copy">{UI_COPY.diffNeedTwo}</p>
      ) : (
        <div className="report-filters">
          <label>
            {UI_COPY.diffBaseline}
            <select
              aria-label={UI_COPY.diffBaseline}
              value={effectiveBaseline}
              onChange={(event) => setBaselineId(event.target.value)}
            >
              {sorted.map((row) => (
                <option key={`b-${row.report_id}`} value={row.report_id}>
                  {[row.project_name || "Без проекта", row.discipline || "", row.created_at.slice(0, 10), row.report_id.slice(0, 8)]
                    .filter(Boolean)
                    .join(" · ")}
                </option>
              ))}
            </select>
          </label>
          <label>
            {UI_COPY.diffHead}
            <select
              aria-label={UI_COPY.diffHead}
              value={effectiveHead}
              onChange={(event) => setHeadId(event.target.value)}
            >
              {sorted.map((row) => (
                <option key={`h-${row.report_id}`} value={row.report_id}>
                  {[row.project_name || "Без проекта", row.discipline || "", row.created_at.slice(0, 10), row.report_id.slice(0, 8)]
                    .filter(Boolean)
                    .join(" · ")}
                </option>
              ))}
            </select>
          </label>
        </div>
      )}
      {loading ? <p className="compact-copy">{UI_COPY.diffComputing}</p> : null}
      {error ? (
        <p className="compact-copy" role="alert">
          {error}
        </p>
      ) : null}
      {diff && loadedPair === `${effectiveBaseline}:${effectiveHead}` ? (
        <>
          <div className="summary-grid">
            <article className="summary-tile">
              <span>{UI_COPY.diffNew}</span>
              <strong>{diff.summary.newly_reported}</strong>
            </article>
            <article className="summary-tile">
              <span>{UI_COPY.diffGone}</span>
              <strong>{diff.summary.no_longer_reported}</strong>
            </article>
            <article className="summary-tile">
              <span>{UI_COPY.diffStill}</span>
              <strong>{diff.summary.still_reported}</strong>
            </article>
            <article className="summary-tile">
              <span>{UI_COPY.diffSeverity}</span>
              <strong>{(diff.severity_changed ?? []).length}</strong>
            </article>
          </div>
          <Bucket title={UI_COPY.diffNew} keys={diff.newly_reported} testId="diff-newly-reported" />
          <Bucket title={UI_COPY.diffGoneNote} keys={diff.no_longer_reported} testId="diff-no-longer-reported" />
          <Bucket title={UI_COPY.diffStill} keys={diff.still_reported} testId="diff-still-reported" />
          <SeverityBucket changes={diff.severity_changed ?? []} />
          <Bucket title="Элементы только в базовой версии" keys={diff.elements_only_in_old ?? []} testId="diff-elements-old" />
          <Bucket title="Элементы только в новой версии" keys={diff.elements_only_in_new ?? []} testId="diff-elements-new" />
        </>
      ) : null}
    </section>
  );
}
