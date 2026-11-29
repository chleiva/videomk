// R216: one calm question before a big add (1 GB or more of video in all): how much, how long on this connection, a word about mobile data. Small adds never see it.
// The Dialog is a Sheet: focus is trapped and returned, Escape and the scrim cancel. No Wi-Fi-only choice here: a browser cannot wait in the background, so the one honest line is "keep this tab open".
import { Dialog } from "../ui/Dialog";
import { advice, onMobileData } from "../../lib/uploadAdvice";

type T = (k: string, v?: Record<string, string | number>) => string;

export default function BigAddDialog({ files, bytesPerSecond, mobile, t, onAdd, onCancel }: { files: File[]; bytesPerSecond: number | null; mobile?: boolean; t: T; onAdd: () => void; onCancel: () => void }) {
  const a = advice({ totalBytes: files.reduce((n, f) => n + f.size, 0), count: files.length, bytesPerSecond }, t);
  const cell = mobile ?? onMobileData();
  return (
    <Dialog title={t("media.v_big_title", { n: a.count })} confirmLabel={t("media.v_big_add")} cancelLabel={t("media.v_big_cancel")} onCancel={onCancel} onConfirm={onAdd}>
      <p data-testid="big-add-body">{a.estimateText ? t("media.v_big_body", { size: a.sizeText, estimate: a.estimateText }) : t("media.v_big_size_only", { size: a.sizeText })}</p>
      {cell && <p data-testid="big-add-mobile">{t("media.v_big_mobile", { size: a.sizeText })}</p>}
      <p className="dialog-note" data-testid="big-add-open">{t("media.v_big_keep_open")}</p>
    </Dialog>
  );
}
