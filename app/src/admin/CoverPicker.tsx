import { useEffect, useState } from "react";
import { useT } from "../i18n";

/**
 * The two routes to a cover: a file (a plain file input already offers the gallery and the
 * camera on a phone) or a pasted link the server fetches. They exclude each other, because the
 * server refuses both at once: choosing one clears the other.
 */
export function CoverPicker({
  file,
  url,
  onFile,
  onUrl,
}: {
  file: File | null;
  url: string;
  onFile: (file: File | null) => void;
  onUrl: (url: string) => void;
}) {
  const t = useT();
  const preview = useObjectUrl(file);

  return (
    <div className="drop">
      {preview ? (
        <img className="cover drop-preview" src={preview} alt="" />
      ) : (
        <span className="ic" aria-hidden="true">
          💋
        </span>
      )}
      <label className="way">
        <input
          type="file"
          accept="image/*"
          className="visually-hidden"
          onChange={(event) => {
            const chosen = event.target.files?.[0] ?? null;
            onFile(chosen);
            if (chosen) onUrl("");
          }}
        />
        <i aria-hidden="true">🖼</i>
        {t("new-reading-cover-file")}
      </label>
      <small>{file ? t("new-reading-cover-file-picked", { name: file.name }) : t("new-reading-cover-file-hint")}</small>

      <p className="orline">{t("new-reading-cover-or")}</p>
      <input
        type="url"
        className="field"
        aria-label={t("new-reading-cover-url")}
        placeholder="https://"
        value={url}
        onChange={(event) => {
          onUrl(event.target.value);
          if (event.target.value) onFile(null);
        }}
      />
    </div>
  );
}

/** A preview URL for a picked file, revoked when the file changes or the picker goes away. */
function useObjectUrl(file: File | null): string | null {
  const [state, setState] = useState<{ file: File; url: string } | null>(null);
  useEffect(() => {
    if (!file) return;
    const url = URL.createObjectURL(file);
    setState({ file, url });
    return () => URL.revokeObjectURL(url);
  }, [file]);
  return file && state?.file === file ? state.url : null;
}
