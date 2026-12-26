import { useCallback, useRef, useState } from "react";
import {
  applyUploadedFileResult,
  describePackDraftApplyNote,
  EMPTY_PACK_DRAFT,
  removeFromPackDraft,
  type PackDocumentRole,
  type PackDraft,
} from "../lib/pack-draft";
import { useUploads } from "./useUploads";

const DRAFT_STORAGE_KEY = "aerobim.packDraft.v1";

function loadStoredDraft(): PackDraft {
  try {
    const raw = window.sessionStorage.getItem(DRAFT_STORAGE_KEY);
    if (!raw) return EMPTY_PACK_DRAFT;
    const parsed = JSON.parse(raw) as Partial<PackDraft>;
    if (!parsed || typeof parsed !== "object") return EMPTY_PACK_DRAFT;
    return { ...EMPTY_PACK_DRAFT, ...parsed };
  } catch {
    return EMPTY_PACK_DRAFT;
  }
}

/** Комплект и его загрузки. Живёт выше экранов: уход с «Загрузки» не прерывает приём файлов. */
export function usePackDraft() {
  const [packDraft, setPackDraft] = useState<PackDraft>(() => loadStoredDraft());
  const packDraftRef = useRef(packDraft);
  const [draftApplyNote, setDraftApplyNote] = useState<string | null>(null);

  const store = useCallback((draft: PackDraft, note: string | null) => {
    packDraftRef.current = draft;
    setPackDraft(draft);
    setDraftApplyNote(note);
    try {
      window.sessionStorage.setItem(DRAFT_STORAGE_KEY, JSON.stringify(draft));
    } catch {
      // sessionStorage quota or private mode must not interrupt upload flow.
    }
  }, []);

  const applyUpload = useCallback(
    (path: string, filename: string, role?: PackDocumentRole) => {
      const { draft, note } = applyUploadedFileResult(packDraftRef.current, path, filename, role);
      store(draft, describePackDraftApplyNote(note));
    },
    [store],
  );

  const removeFile = useCallback(
    (path: string) => store(removeFromPackDraft(packDraftRef.current, path), null),
    [store],
  );

  const uploads = useUploads({ onUploadedPath: applyUpload });

  return { packDraft, draftApplyNote, applyUpload, removeFile, uploads };
}
