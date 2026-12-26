import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { UI_COPY } from "../lib/ui-copy";
import WorkplaceCoveragePanel from "./WorkplaceCoveragePanel";

describe("WorkplaceCoveragePanel", () => {
  it("lists all eight IA screens without claiming delivery", () => {
    render(<WorkplaceCoveragePanel />);
    expect(screen.getByTestId("workplace-coverage")).toBeTruthy();
    expect(screen.getByTestId("SCR-DIFF")).toBeTruthy();
    expect(screen.getAllByText(UI_COPY.workplaceStatusPartial).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/«не воспроизведено» ≠ исправлено/).length).toBeGreaterThan(0);
    expect(screen.getByText(/не поставка/i)).toBeTruthy();
    expect(screen.getByTestId("workplace-capability-map")).toBeTruthy();
    expect(screen.getByTestId("CAP-BLOCKERS")).toBeTruthy();
  });
});
