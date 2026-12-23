import { useState, type DragEvent } from "react";
import { UI_COPY } from "../lib/ui-copy";
import {
  EMPTY_PACK_DRAFT,
  packDraftGap,
  packFiles,
  packRoleLabel,
  rolesForFilename,
  type PackDocumentRole,
  type PackDraft,
  type PackFile,
} from "../lib/pack-draft";
import { useUploads, type UploadsState } from "../hooks/useUploads";

export type PackUploadPanelProps = {
  onUploadedPath?: (path: string, filename: string) => void;
  onContinueToRun?: () => void;
  /** HD14-FE-01: slot replacement / not-in-draft. Not a pack-processed claim. */
  draftApplyNote?: string | null;
  /** Текущий draft комплекта: состав виден до перехода к прогону. */
  packDraft?: PackDraft;
  onChooseRole?: (file: PackFile, role: PackDocumentRole) => void;
  onRemoveFile?: (file: PackFile) => void;
  /** Поднятая очередь загрузок: переживает уход с экрана. Без пропа хук живёт в панели. */
  uploads?: UploadsState;
};

function PackFileRow({
  file,
  onChooseRole,
  onRemoveFile,
}: {
  file: PackFile;
  onChooseRole?: PackUploadPanelProps["onChooseRole"];
  onRemoveFile?: PackUploadPanelProps["onRemoveFile"];
}) {
  const roles = rolesForFilename(file.filename);
  return (
    <li className="pack-file">
      <span className="pack-file-name">{file.filename}</span>
      {onChooseRole && roles.length > 1 ? (
        <select
          className="pack-file-role"
          aria-label={UI_COPY.packRoleFor(file.filename)}
          value={file.role}
          onChange={(event) => onChooseRole(file, event.target.value as PackDocumentRole)}
        >
          {roles.map((role) => (
            <option key={role} value={role}>
              {packRoleLabel(role)}
            </option>
          ))}
        </select>
      ) : (
        <span className="pack-file-role">{packRoleLabel(file.role)}</span>
      )}
      {onRemoveFile ? (
        <button
          type="button"
          className="toolbar-button"
          aria-label={UI_COPY.packRemoveFor(file.filename)}
          onClick={() => onRemoveFile(file)}
        >
          {UI_COPY.packRemove}
        </button>
      ) : null}
    </li>
  );
}

export default function PackUploadPanel({
  onUploadedPath,
  onContinueToRun,
  draftApplyNote,
  packDraft = EMPTY_PACK_DRAFT,
  onChooseRole,
  onRemoveFile,
  uploads,
}: PackUploadPanelProps) {
  const owned = useUploads({ onUploadedPath });
  const { current, problems, startFiles, cancel } = uploads ?? owned;
  const [dragging, setDragging] = useState(false);
  const files = packFiles(packDraft);
  const gap = packDraftGap(packDraft);

  function onDrag(event: DragEvent<HTMLDivElement>, over: boolean): void {
    event.preventDefault();
    setDragging(over);
  }

  return (
    <section className="panel upload-panel" data-testid="pack-upload-panel">
      <div className="panel-header">
        <div>
          <p className="panel-kicker">{UI_COPY.uploadKicker}</p>
          <h2>{UI_COPY.uploadTitle}</h2>
        </div>
      </div>
      <p className="compact-copy">{UI_COPY.uploadHint}</p>
      <div
        className={`pack-dropzone ${dragging ? "dragging" : ""}`}
        data-testid="pack-dropzone"
        onDragEnter={(event) => onDrag(event, true)}
        onDragOver={(event) => onDrag(event, true)}
        onDragLeave={(event) => onDrag(event, false)}
        onDrop={(event) => {
          onDrag(event, false);
          void startFiles(event.dataTransfer.files);
        }}
      >
        <p>{UI_COPY.dropHint}</p>
        <label className="toolbar-button preset-file-upload">
          {UI_COPY.chooseFile}
          <input
            type="file"
            multiple
            aria-label={UI_COPY.packFileUpload}
            onChange={(event) => {
              void startFiles(event.target.files);
              event.target.value = "";
            }}
          />
        </label>
      </div>
      <p className="compact-copy" data-testid="upload-size-honesty">
        {UI_COPY.uploadSizeHonesty}
      </p>
      {current ? (
        <div className="upload-progress" data-testid="upload-progress" role="status">
          <span>{UI_COPY.uploadingFile(current.filename, current.position, current.total)}</span>
          <progress max={100} value={current.percent} aria-label={UI_COPY.uploadProgress}>
            {current.percent}%
          </progress>
          <span>{current.percent}%</span>
          <button type="button" className="toolbar-button" onClick={cancel}>
            {UI_COPY.cancelUpload}
          </button>
        </div>
      ) : null}
      {problems.length > 0 ? (
        <div className="upload-honesty" role="alert" data-testid="pack-kind-honesty">
          <strong>{UI_COPY.uploadRefused(problems.length)}</strong>
          <ul className="upload-problems">
            {problems.map((row, index) => (
              <li key={`${index}-${row.filename}`}>
                <span className="pack-file-name">{row.filename}</span>. {row.reason}
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {draftApplyNote ? (
        <p className="pack-draft-apply-note" role="status" data-testid="pack-draft-apply-note">
          {draftApplyNote}
        </p>
      ) : null}
      {files.length > 0 ? (
        <div data-testid="pack-composition">
          <h3>{UI_COPY.packFilesTitle(files.length)}</h3>
          <p className="compact-copy">{UI_COPY.packRoleHint}</p>
          <ul className="pack-files">
            {files.map((file) => (
              <PackFileRow
                key={file.path}
                file={file}
                onChooseRole={onChooseRole}
                onRemoveFile={onRemoveFile}
              />
            ))}
          </ul>
          {gap ? (
            <p className="compact-copy" data-testid="pack-gap">
              {gap}
            </p>
          ) : null}
          {onContinueToRun ? (
            <button
              type="button"
              className="toolbar-button toolbar-button-primary"
              onClick={onContinueToRun}
              disabled={current !== null}
            >
              {UI_COPY.toRun}
            </button>
          ) : null}
        </div>
      ) : null}
    </section>
  );
}
