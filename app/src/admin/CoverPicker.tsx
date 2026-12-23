import { useState } from "react";
import { useT } from "../i18n";
import { useObjectUrl } from "../ui/useObjectUrl";

// The server refuses more than this (server/images.py MAX_COVER_BYTES); say so before uploading.
const MAX_COVER_BYTES = 8 * 1024 * 1024;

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
  const [tooLarge, setTooLarge] = useState(false);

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
            const refused = chosen !== null && chosen.size > MAX_COVER_BYTES;
            setTooLarge(refused);
            if (refused) return;
            onFile(chosen);
            if (chosen) onUrl("");
          }}
        />
        <i aria-hidden="true">🖼</i>
        {t("new-reading-cover-file")}
      </label>
      {tooLarge && (
        <small className="problem" role="alert">
          {t("new-reading-cover-too-large", { limit: MAX_COVER_BYTES / (1024 * 1024) })}
        </small>
      )}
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
