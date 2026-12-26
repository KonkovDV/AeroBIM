import { useState } from "react";
import { downloadExport, type ExportFormat } from "../../lib/api";
import { classifyRequestFailure, type RequestFailureKind } from "../../lib/request-failure";
import { requestFailureBody } from "../../lib/request-failure-copy";
import { UI_COPY } from "../../lib/ui-copy";
import ExportUnsavedDialog from "./ExportUnsavedDialog";

export type ExportActionsBarProps = {
  reportId: string;
  unsavedRemark?: boolean;
  showLimits?: boolean;
};

type ExportRequest = { format: ExportFormat; bcfVersion?: "2.1" | "3.0"; includeSarif?: boolean };
type LabelledExportRequest = ExportRequest & { label: string };

const EXPORT_ACTIONS: readonly LabelledExportRequest[] = [
  { format: "html", label: "HTML" },
  { format: "json", label: "JSON" },
  { format: "sarif", label: "SARIF" },
  { format: "ito", label: "ITO" },
  { format: "bcf", label: "BCF" },
  { format: "bcf", bcfVersion: "3.0", label: "BCF 3.0" },
  { format: "bundle", includeSarif: true, label: UI_COPY.exportBundle },
];

/**
 * Подсказка про PDF живёт ровно в одном месте — в видимом абзаце. Раньше тот же
 * текст дублировался в title кнопки, и скринридер произносил его дважды.
 */
const PDF_HINT_ID = "export-pdf-hint";

function actionKey(action: ExportRequest): string {
  return action.bcfVersion ? `${action.format}-${action.bcfVersion}` : action.format;
}

export default function ExportActionsBar({
  reportId,
  unsavedRemark = false,
  showLimits = false,
}: ExportActionsBarProps) {
  const [pendingKey, setPendingKey] = useState<string | null>(null);
  const [errorKind, setErrorKind] = useState<RequestFailureKind | null>(null);
  /**
   * FE-CRUFT-02: решение о выгрузке поверх несохранённого черновика принимает
   * диалог оболочки, а не нативное окно браузера. Ждущий формат держим в
   * состоянии, чтобы подтверждение запускало ровно ту выгрузку, о которой
   * спросили, даже если пользователь тем временем передумал и нажал другую.
   */
  const [confirmRequest, setConfirmRequest] = useState<LabelledExportRequest | null>(null);

  async function run(action: ExportRequest): Promise<void> {
    setPendingKey(actionKey(action));
    setErrorKind(null);
    try {
      await downloadExport(reportId, action.format, {
        bcfVersion: action.bcfVersion,
        includeSarif: action.includeSarif,
      });
    } catch (err: unknown) {
      setErrorKind(classifyRequestFailure(err));
    } finally {
      setPendingKey(null);
    }
  }

  function request(action: LabelledExportRequest): void {
    if (unsavedRemark) {
      setConfirmRequest(action);
      return;
    }
    void run(action);
  }

  const busy = pendingKey !== null;

  return (
    <div
      className="export-actions"
      id="export-actions"
      data-testid="export-actions"
      aria-busy={busy}
    >
      <div className="export-actions-row">
        {EXPORT_ACTIONS.map((action) => (
          <button
            key={actionKey(action)}
            type="button"
            disabled={busy}
            onClick={() => request(action)}
          >
            {pendingKey === actionKey(action) ? UI_COPY.exportInProgress : action.label}
          </button>
        ))}
        <button
          type="button"
          aria-label={UI_COPY.exportPdf}
          aria-describedby={PDF_HINT_ID}
          disabled={busy}
          onClick={() => request({ format: "pdf", label: UI_COPY.exportPdf })}
        >
          {pendingKey === "pdf" ? UI_COPY.exportInProgress : UI_COPY.exportPdf}
        </button>
      </div>
      <aside className="export-honesty">
        <p className="compact-copy" id={PDF_HINT_ID}>
          {UI_COPY.exportPdfHint}
        </p>
        <p className="compact-copy">{UI_COPY.exportSavedOnlyHint}</p>
        <p className="compact-copy">{UI_COPY.exportBundleHint}</p>
        {showLimits ? <p className="compact-copy">{UI_COPY.xlsxNotMvp}</p> : null}
      </aside>
      {errorKind ? (
        <p className="compact-copy export-error" role="alert" data-testid="export-error" data-kind={errorKind}>
          {requestFailureBody(errorKind)}
        </p>
      ) : null}
      {confirmRequest ? (
        <ExportUnsavedDialog
          formatLabel={confirmRequest.label}
          onConfirm={() => {
            const action = confirmRequest;
            setConfirmRequest(null);
            void run(action);
          }}
          onCancel={() => setConfirmRequest(null)}
        />
      ) : null}
    </div>
  );
}
