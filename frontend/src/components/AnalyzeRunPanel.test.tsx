import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import AnalyzeRunPanel from "./AnalyzeRunPanel";
import type { ReportCapabilities } from "../lib/types";
import { UI_COPY } from "../lib/ui-copy";
import { RUN_JOURNAL_STORAGE_KEY } from "../lib/run-journal";

const { submitAnalyzeProjectPackageMock, cancelAnalyzeJobMock, fetchAnalyzeJobMock } = vi.hoisted(() => ({
  submitAnalyzeProjectPackageMock: vi.fn(),
  cancelAnalyzeJobMock: vi.fn(),
  fetchAnalyzeJobMock: vi.fn(),
}));

vi.mock("../lib/api", async () => {
  const actual = await vi.importActual<typeof import("../lib/api")>("../lib/api");
  return {
    ...actual,
    submitAnalyzeProjectPackage: (...args: unknown[]) => submitAnalyzeProjectPackageMock(...args),
    cancelAnalyzeJob: (...args: unknown[]) => cancelAnalyzeJobMock(...args),
    fetchAnalyzeJob: (...args: unknown[]) => fetchAnalyzeJobMock(...args),
  };
});

describe("AnalyzeRunPanel", () => {
  beforeEach(() => {
    submitAnalyzeProjectPackageMock.mockReset();
    cancelAnalyzeJobMock.mockReset();
    fetchAnalyzeJobMock.mockReset();
    fetchAnalyzeJobMock.mockImplementation(async (jobId: string) => ({
      job_id: jobId,
      status: "running",
    }));
    sessionStorage.removeItem(RUN_JOURNAL_STORAGE_KEY);
  });
  it("shows elapsed-timer copy without claiming SLA", () => {
    render(<AnalyzeRunPanel ifcPath="walls.ifc" />);
    const timer = screen.getByTestId("analyze-elapsed");
    expect(timer.textContent).toMatch(/Цель ТЗ записана как 30:00/);
    expect(timer.textContent).toMatch(/SLA не заявляем/);
    expect(screen.getByTestId("analyze-size-honesty").textContent).toMatch(/256 МиБ/);
    expect(screen.getByTestId("analyze-size-honesty").textContent).toMatch(/1,5 ГБ/);
  });

  it("offers a repeat run only after a terminal state", () => {
    render(<AnalyzeRunPanel ifcPath="walls.ifc" />);
    expect(screen.queryByRole("button", { name: "Повторный прогон" })).toBeNull();
  });

  it("shows engine groups as pending until capabilities exist", () => {
    render(<AnalyzeRunPanel ifcPath={null} />);
    const list = screen.getByTestId("analyze-engine-groups");
    expect(list.textContent).toMatch(/модель: ожидание/);
    expect(list.textContent).toMatch(/правила: ожидание/);
  });

  it("maps skipped and failed engines without calling them success", () => {
    const capabilities = {
      ifc_schema: { status: "ok" },
      ifc_validation: { status: "ok" },
      unit_scale: { status: "ok" },
      ids: { status: "ok" },
      clash: { status: "skipped" },
      raster: { status: "failed" },
    } as ReportCapabilities;
    render(<AnalyzeRunPanel ifcPath="walls.ifc" capabilities={capabilities} />);
    const list = screen.getByTestId("analyze-engine-groups");
    expect(list.textContent).toMatch(/модель: выполнена/);
    expect(list.textContent).toMatch(/правила: пропущена/);
    expect(list.textContent).toMatch(/документы: не выполнена/);
  });

  it("hides the previous report matrix while a new job is still running", async () => {
    const capabilities = {
      ifc_schema: { status: "ok" },
      ifc_validation: { status: "ok" },
      unit_scale: { status: "ok" },
      ids: { status: "ok" },
      clash: { status: "ok" },
      raster: { status: "ok" },
    } as ReportCapabilities;
    submitAnalyzeProjectPackageMock.mockResolvedValue({
      job_id: "job-running-cap",
      status: "running",
    });
    render(
      <AnalyzeRunPanel
        ifcPath="walls.ifc"
        capabilities={capabilities}
        capabilitiesReportId={"a".repeat(32)}
      />,
    );
    expect(screen.getByTestId("analyze-engine-groups").textContent).toMatch(/модель: выполнена/);
    fireEvent.click(screen.getByRole("button", { name: "Запустить анализ" }));
    expect(await screen.findByTestId("analyze-job-status")).toBeTruthy();
    expect(screen.getByTestId("analyze-engine-groups").textContent).toMatch(/модель: ожидание/);
    expect(screen.getByTestId("run-status-strip").textContent).toContain(UI_COPY.runEvidenceNone);
    const startButton = screen.getByRole("button", { name: /запустить анализ|запускаем/i });
    expect(startButton).toHaveProperty("disabled", true);
    expect(startButton.getAttribute("aria-busy")).toBe("true");
  });

  it("resumes GET of the same job after a poll error without a second POST", async () => {
    submitAnalyzeProjectPackageMock.mockResolvedValue({
      job_id: "job-resume-1",
      status: "running",
    });
    fetchAnalyzeJobMock.mockRejectedValue(new Error("Нет связи с сервером"));
    render(<AnalyzeRunPanel ifcPath="walls.ifc" />);
    fireEvent.click(screen.getByRole("button", { name: "Запустить анализ" }));
    expect(await screen.findByTestId("analyze-poll-error")).toBeTruthy();
    fireEvent.click(screen.getByTestId("analyze-resume-poll"));
    expect(submitAnalyzeProjectPackageMock).toHaveBeenCalledTimes(1);
    expect(fetchAnalyzeJobMock.mock.calls.some((call) => call[0] === "job-resume-1")).toBe(true);
    expect(
      fetchAnalyzeJobMock.mock.calls.some(
        (call) => call[0] === "job-resume-1" && call[1] && typeof (call[1] as { signal?: AbortSignal }).signal?.aborted === "boolean",
      ),
    ).toBe(true);
  });

  it("records a finished job in the tab journal without calling it a CDE audit", async () => {
    sessionStorage.removeItem(RUN_JOURNAL_STORAGE_KEY);
    submitAnalyzeProjectPackageMock.mockResolvedValue({
      job_id: "job-session-1",
      status: "succeeded",
      report_id: "r".repeat(32),
    });
    render(<AnalyzeRunPanel ifcPath="walls.ifc" />);
    fireEvent.click(screen.getByRole("button", { name: "Запустить анализ" }));
    const journal = await screen.findByTestId("run-journal");
    await waitFor(() => {
      expect(journal.querySelector('[data-job-id="job-session-1"]')).toBeTruthy();
      expect(journal.textContent).toMatch(/завершён/);
    });
    expect(screen.getByText(UI_COPY.runJournalHonesty)).toBeTruthy();
  });

  it("writes a terminal run to the journal once, not on every tick", async () => {
    submitAnalyzeProjectPackageMock.mockResolvedValue({
      job_id: "job-once-1",
      status: "succeeded",
      report_id: "r".repeat(32),
    });
    render(<AnalyzeRunPanel ifcPath="walls.ifc" />);
    fireEvent.click(screen.getByRole("button", { name: "Запустить анализ" }));
    const journal = await screen.findByTestId("run-journal");
    await waitFor(() => {
      expect(journal.querySelector('[data-job-id="job-once-1"]')).toBeTruthy();
    });
    // Запись шла и из start(), и из эффекта; сторож по job_id оставляет одну строку.
    expect(journal.querySelectorAll("li")).toHaveLength(1);
  });

  it("keeps the submit error and the poll error in separate alerts", async () => {
    submitAnalyzeProjectPackageMock.mockRejectedValueOnce(new Error("Отправка не удалась"));
    render(<AnalyzeRunPanel ifcPath="walls.ifc" />);
    fireEvent.click(screen.getByRole("button", { name: "Запустить анализ" }));
    const alert = await screen.findByTestId("analyze-error");
    expect(alert.textContent).toMatch(/Отправка не удалась/);
    // Канал опроса независим: своя область, а не общий тернарник.
    expect(screen.queryByTestId("analyze-poll-error")).toBeNull();
  });

  it("says in plain words why a check stopped, without the server text", async () => {
    const reasons: Array<[string, string]> = [
      ["Interrupted by process restart; resubmit the job", UI_COPY.runFailedRestart],
      ["Lease expired; job marked failed for recovery/resubmit", UI_COPY.runFailedRestart],
      ["No requirements were extracted or synthesized from the provided sources", UI_COPY.runFailedEmpty],
      ["[Errno 2] No such file or directory: '/srv/aerobim/x.ifc'", UI_COPY.runFailedUnknown],
    ];
    for (const [index, [error_message, expected]] of reasons.entries()) {
      submitAnalyzeProjectPackageMock.mockResolvedValue({
        job_id: `job-failed-${index}`,
        status: "failed",
        stage_progress: "failed",
        error_message,
      });
      const { unmount } = render(<AnalyzeRunPanel ifcPath="walls.ifc" />);
      fireEvent.click(screen.getByRole("button", { name: "Запустить анализ" }));
      expect((await screen.findByTestId("analyze-failure")).textContent).toBe(expected);
      expect(screen.getByTestId("analyze-run-panel").textContent).not.toContain(error_message);
      expect(screen.getByTestId("analyze-stages").textContent).toContain(UI_COPY.runStageStopped);
      unmount();
    }
  });

  it("waits for the files that are still on their way", () => {
    render(<AnalyzeRunPanel ifcPath="walls.ifc" uploading />);
    expect(screen.getByRole("button", { name: "Запустить анализ" })).toHaveProperty("disabled", true);
    expect(screen.getByText(UI_COPY.runWaitUpload)).toBeTruthy();
  });

  it("asks before cancelling a running job", async () => {
    submitAnalyzeProjectPackageMock.mockResolvedValue({
      job_id: "job-running-1",
      status: "running",
    });
    cancelAnalyzeJobMock.mockResolvedValue({
      job_id: "job-running-1",
      status: "cancelled",
    });
    render(<AnalyzeRunPanel ifcPath="walls.ifc" />);
    fireEvent.click(screen.getByRole("button", { name: "Запустить анализ" }));
    expect(await screen.findByTestId("analyze-job-status")).toBeTruthy();
    expect(screen.getByTestId("analyze-job-status").getAttribute("data-job-id")).toBe("job-running-1");
    expect(screen.getByTestId("analyze-job-status").textContent).toMatch(/выполняется/);
    fireEvent.click(screen.getByRole("button", { name: "Отменить" }));
    expect(screen.getByTestId("run-cancel-confirm")).toBeTruthy();
    expect(cancelAnalyzeJobMock).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Оставить прогон" }));
    expect(screen.queryByTestId("run-cancel-confirm")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Отменить" }));
    fireEvent.click(screen.getByRole("button", { name: "Да, отменить" }));
    await waitFor(() => {
      expect(cancelAnalyzeJobMock).toHaveBeenCalledWith("job-running-1");
    });
  });
});
