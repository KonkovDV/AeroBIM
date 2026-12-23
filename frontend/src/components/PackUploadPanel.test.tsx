import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";

const uploadDocumentMock = vi.fn();

vi.mock("../lib/api", () => ({
  uploadDocument: (...args: unknown[]) => uploadDocumentMock(...args),
}));

import PackUploadPanel from "./PackUploadPanel";
import { applyUploadedFile, EMPTY_PACK_DRAFT } from "../lib/pack-draft";
import { UI_COPY } from "../lib/ui-copy";

describe("PackUploadPanel", () => {
  beforeEach(() => {
    uploadDocumentMock.mockReset();
  });

  it("does not upload native RVT and shows fail-closed copy", async () => {
    render(<PackUploadPanel />);
    const input = screen.getByLabelText(UI_COPY.packFileUpload) as HTMLInputElement;
    const file = new File(["x"], "tower.rvt", { type: "application/octet-stream" });
    fireEvent.change(input, { target: { files: [file] } });
    const honesty = await screen.findByTestId("pack-kind-honesty");
    expect(honesty.textContent).toMatch(/жёсткий отказ/i);
    expect(uploadDocumentMock).not.toHaveBeenCalled();
    expect(screen.getByTestId("pack-dropzone")).toBeTruthy();
    expect(screen.getByTestId("upload-size-honesty").textContent).toMatch(/256 МиБ/);
    expect(screen.getByTestId("upload-size-honesty").textContent).toMatch(/1,5 ГБ/);
    expect(screen.getByTestId("upload-size-honesty").textContent).toMatch(/отправить заново/i);
  });

  it("cancels an in-flight upload via AbortSignal", async () => {
    let capturedSignal: AbortSignal | undefined;
    uploadDocumentMock.mockImplementation(
      (_file: File, options?: { signal?: AbortSignal }) =>
        new Promise((_resolve, reject) => {
          capturedSignal = options?.signal;
          options?.signal?.addEventListener("abort", () => {
            reject(new Error("Upload cancelled"));
          });
        }),
    );
    render(<PackUploadPanel />);
    const input = screen.getByLabelText(UI_COPY.packFileUpload) as HTMLInputElement;
    const file = new File(["IFC"], "walls.ifc", { type: "application/octet-stream" });
    fireEvent.change(input, { target: { files: [file] } });
    const cancel = await screen.findByRole("button", { name: UI_COPY.cancelUpload });
    fireEvent.click(cancel);
    expect(capturedSignal?.aborted).toBe(true);
    await waitFor(() => {
      expect(screen.queryByRole("button", { name: UI_COPY.cancelUpload })).toBeNull();
    });
    // Отмена эксперта — не сбой: английский reject из мока не должен всплыть в UI.
    expect(screen.queryByText("Upload cancelled")).toBeNull();
    expect(screen.queryByText(/отменена/i)).toBeNull();
  });

  it("lists every file of the pack and lets the operator correct its role or take it out", () => {
    const onChooseRole = vi.fn();
    const onRemoveFile = vi.fn();
    const files: Array<[string, string]> = [
      ["tenants/t/uploads/1/Дом.ifc", "Дом.ifc"],
      ["tenants/t/uploads/2/Лист АР-5.pdf", "Лист АР-5.pdf"],
    ];
    const packDraft = files.reduce(
      (draft, [path, filename]) => applyUploadedFile(draft, path, filename),
      EMPTY_PACK_DRAFT,
    );
    render(
      <PackUploadPanel packDraft={packDraft} onChooseRole={onChooseRole} onRemoveFile={onRemoveFile} />,
    );
    const list = screen.getByTestId("pack-composition");
    expect(list.textContent).toContain("Дом.ifc");
    expect(list.textContent).not.toContain("tenants/");
    expect(screen.queryByLabelText(UI_COPY.packRoleFor("Дом.ifc"))).toBeNull();
    fireEvent.change(screen.getByLabelText(UI_COPY.packRoleFor("Лист АР-5.pdf")), {
      target: { value: "requirement" },
    });
    expect(onChooseRole).toHaveBeenCalledWith(
      expect.objectContaining({ path: files[1][0] }),
      "requirement",
    );
    fireEvent.click(screen.getByRole("button", { name: UI_COPY.packRemoveFor("Дом.ifc") }));
    expect(onRemoveFile).toHaveBeenCalledWith(expect.objectContaining({ path: files[0][0] }));
  });

  it("sends several files one after another and names those that were not taken", async () => {
    let active = 0;
    let most = 0;
    uploadDocumentMock.mockImplementation(async (file: File) => {
      active += 1;
      most = Math.max(most, active);
      await Promise.resolve();
      active -= 1;
      if (file.name === "битый.xlsx") {
        throw new Error("Файл не распаковывается.");
      }
      return { filename: file.name, path: `uploads/1/${file.name}` };
    });
    const onUploadedPath = vi.fn();
    render(<PackUploadPanel onUploadedPath={onUploadedPath} />);
    fireEvent.drop(screen.getByTestId("pack-dropzone"), {
      dataTransfer: {
        files: ["Дом.ifc", "старый.xls", "битый.xlsx", "Лист.pdf"].map((name) => new File(["x"], name)),
      },
    });
    await waitFor(() => expect(onUploadedPath).toHaveBeenCalledTimes(2));
    expect(onUploadedPath.mock.calls.map((call) => call[1])).toEqual(["Дом.ifc", "Лист.pdf"]);
    expect(most).toBe(1);
    const refused = screen.getByTestId("pack-kind-honesty");
    expect(refused.textContent).toContain(UI_COPY.uploadRefused(2));
    expect(refused.textContent).toMatch(/старый\.xls\. Старый формат не читается/);
    expect(refused.textContent).toMatch(/битый\.xlsx\. Файл не распаковывается/);
    await waitFor(() => expect(screen.queryByTestId("upload-progress")).toBeNull());
  });

  it("cancels the whole queue, not only the file on its way", async () => {
    uploadDocumentMock.mockImplementation(
      (_file: File, options?: { signal?: AbortSignal }) =>
        new Promise((_resolve, reject) => {
          options?.signal?.addEventListener("abort", () => reject(new Error("aborted")));
        }),
    );
    render(<PackUploadPanel />);
    fireEvent.change(screen.getByLabelText(UI_COPY.packFileUpload), {
      target: { files: [new File(["x"], "1.pdf"), new File(["x"], "2.pdf")] },
    });
    expect((await screen.findByTestId("upload-progress")).textContent).toContain("файл 1 из 2");
    fireEvent.click(screen.getByRole("button", { name: UI_COPY.cancelUpload }));
    await waitFor(() => expect(screen.queryByTestId("upload-progress")).toBeNull());
    expect(uploadDocumentMock).toHaveBeenCalledTimes(1);
  });

  it("shows a draft-slot replacement note when the parent reports one", () => {
    render(<PackUploadPanel draftApplyNote="Модель «a.ifc» заменён новым файлом." />);
    expect(screen.getByTestId("pack-draft-apply-note").textContent).toMatch(/заменён/);
  });
});
