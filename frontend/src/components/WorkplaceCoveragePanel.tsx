import { WORKPLACE_SCREENS } from "../lib/workplace-screens";
import { WORKPLACE_CAPABILITY_ROWS, workplaceCapabilityView } from "../lib/workplace-capabilities";
import { capabilityStatusLabel } from "../lib/status-labels";
import { UI_COPY } from "../lib/ui-copy";
import type { WorkspaceView } from "./WorkspaceNav";

export type WorkplaceCoveragePanelProps = {
  onOpenScreen?: (view: WorkspaceView) => void;
};

const SCREEN_VIEW: Record<string, WorkspaceView> = {
  "SCR-PROJECTS": "projects",
  "SCR-UPLOAD": "upload",
  "SCR-RUN": "run",
  "SCR-EXPERT": "review",
  "SCR-REMARK": "remark",
  "SCR-EXPORT": "export",
  "SCR-DIFF": "diff",
  "SCR-USER": "user",
};

export default function WorkplaceCoveragePanel({ onOpenScreen }: WorkplaceCoveragePanelProps) {
  return (
    <section className="panel tz-coverage-panel" data-testid="workplace-coverage">
      <div className="panel-header">
        <div>
          <p className="panel-kicker">{UI_COPY.workplaceCoverageKicker}</p>
          <h2>{UI_COPY.workplaceCoverageTitle}</h2>
        </div>
      </div>
      <p className="compact-copy">{UI_COPY.workplaceCoverageBody}</p>
      <table className="coverage-table" data-testid="workplace-capability-map">
        <thead>
          <tr>
            <th scope="col">{UI_COPY.workplaceColFn}</th>
            <th scope="col">{UI_COPY.workplaceColPoint}</th>
            <th scope="col">{UI_COPY.workplaceColEvidence}</th>
            <th scope="col">{UI_COPY.workplaceColStatus}</th>
          </tr>
        </thead>
        <tbody>
          {WORKPLACE_CAPABILITY_ROWS.map((row) => {
            const view = workplaceCapabilityView(row.id);
            return (
              <tr key={row.id} data-requirement-id={row.id}>
                <td>
                  {onOpenScreen && view ? (
                    <button
                      type="button"
                      className="linkish"
                      data-testid={row.id}
                      onClick={() => onOpenScreen(view)}
                    >
                      {row.fn}
                    </button>
                  ) : (
                    <span data-testid={row.id}>{row.fn}</span>
                  )}
                </td>
                <td>{row.scope}</td>
                <td className="cov-reason">{row.evidence}</td>
                <td>{capabilityStatusLabel(row.status)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <h3>{UI_COPY.workplaceEightScreens}</h3>
      <table className="coverage-table">
        <thead>
          <tr>
            <th scope="col">{UI_COPY.workplaceColScreen}</th>
            <th scope="col">{UI_COPY.workplaceColStatus}</th>
            <th scope="col">{UI_COPY.workplaceColNote}</th>
          </tr>
        </thead>
        <tbody>
          {WORKPLACE_SCREENS.map((row) => {
            const view = SCREEN_VIEW[row.id];
            return (
              <tr key={row.id} data-screen-id={row.id}>
                <td>
                  {onOpenScreen && view ? (
                    <button
                      type="button"
                      className="linkish"
                      data-testid={row.id}
                      onClick={() => onOpenScreen(view)}
                    >
                      {row.title}
                    </button>
                  ) : (
                    <span data-testid={row.id}>{row.title}</span>
                  )}
                </td>
                <td>{capabilityStatusLabel(row.status)}</td>
                <td className="cov-reason">{row.note}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </section>
  );
}
