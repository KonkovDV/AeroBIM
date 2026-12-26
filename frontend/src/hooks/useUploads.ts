import { useCallback, useRef, useState } from "react";
import { uploadDocument } from "../lib/api";
import { detectPackKind, packKindHonesty, packKindVerdict } from "../lib/pack-kind";
import { UI_COPY } from "../lib/ui-copy";

export type UploadProgress = {
  filename: string;
  percent: number;
  position: number;
  total: number;
};

export type UploadProblem = { filename: string; reason: string };

export type UploadsState = {
  /** Файл, который отправляется сейчас. null: очередь пуста. */
  current: UploadProgress | null;
  /** Файлы последней партии, которые в комплект не попали, и почему. */
  problems: UploadProblem[];
  startFiles: (files: Iterable<File> | null | undefined) => Promise<void>;
  cancel: () => void;
};

/** Загрузка файлов комплекта по очереди: отказ по типу до отправки, прогресс, отмена. */
export function useUploads(options?: {
  onUploadedPath?: (path: string, filename: string) => void;
}): UploadsState {
  const [current, setCurrent] = useState<UploadProgress | null>(null);
  const [problems, setProblems] = useState<UploadProblem[]>([]);
  const queue = useRef<File[]>([]);
  const running = useRef(false);
  const abortRef = useRef<AbortController | null>(null);
  const onUploadedPathRef = useRef(options?.onUploadedPath);
  onUploadedPathRef.current = options?.onUploadedPath;

  const startFiles = useCallback(async (files: Iterable<File> | null | undefined) => {
    queue.current.push(...(files ?? []));
    // Файлы, брошенные во время загрузки, встают в ту же очередь: второй запрос
    // поверх первого сделал бы первую загрузку неотменяемой.
    if (running.current || queue.current.length === 0) {
      return;
    }
    running.current = true;
    setProblems([]);
    let position = 0;
    try {
      for (let file = queue.current.shift(); file; file = queue.current.shift()) {
        const filename = file.name;
        const refuse = (reason: string) =>
          setProblems((rows) => [...rows, { filename, reason }]);
        position += 1;
        const kind = detectPackKind(filename);
        if (packKindVerdict(kind) === "fail_closed") {
          refuse(packKindHonesty(kind));
          continue;
        }
        const progress = { filename, position, total: position + queue.current.length };
        setCurrent({ ...progress, percent: 0 });
        const controller = new AbortController();
        abortRef.current = controller;
        try {
          const result = await uploadDocument(file, {
            onProgress: (percent) => setCurrent({ ...progress, percent }),
            signal: controller.signal,
          });
          onUploadedPathRef.current?.(result.path, result.filename);
        } catch (error: unknown) {
          // Отмена эксперта — не сбой загрузки, красный текст здесь врёт.
          if (!controller.signal.aborted) {
            refuse(error instanceof Error ? error.message : UI_COPY.uploadFailed);
          }
        }
      }
    } finally {
      running.current = false;
      abortRef.current = null;
      setCurrent(null);
    }
  }, []);

  const cancel = useCallback(() => {
    queue.current = [];
    abortRef.current?.abort();
  }, []);

  return { current, problems, startFiles, cancel };
}
