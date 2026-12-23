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

/** Комплект и его загрузки. Живёт выше экранов: уход с «Загрузки» не прерывает приём файлов. */
export function usePackDraft() {
  const [packDraft, setPackDraft] = useState(EMPTY_PACK_DRAFT);
  const packDraftRef = useRef(packDraft);
  const [draftApplyNote, setDraftApplyNote] = useState<string | null>(null);

  const store = useCallback((draft: PackDraft, note: string | null) => {
    packDraftRef.current = draft;
    setPackDraft(draft);
    setDraftApplyNote(note);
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
