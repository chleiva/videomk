// The share sheet (R349, docs/SHARE_LINK_R349.md): three choices, "Share link" first and recommended, "Share video file", "Download" (the owner's own). The link panel always shows the
// warning in plain words BEFORE a link is made, and shows the link's state (on / off) every time the sheet opens. Logic: lib/shareSheet.ts; network: lib/share.ts. Tokens only (styles/share.css).
import { useCallback, useEffect, useRef, useState } from "react";
import { Icon, Sheet, Spinner } from "./ui";
import { Button } from "./ui/Button";
import { createShare, getShare, revokeShare } from "../lib/share";
import { askTurnOff, choicesFor, defaultChoice, dismissFailure, finishCreate, finishTurnOff, keepOn, stageFromLoad, startCreate, startTurnOff, stageStatusKey } from "../lib/shareSheet";
import type { LinkStage, ShareChoice } from "../lib/shareSheet";
import { useLocale } from "../lib/useLocale";

const canNativeShare = () => typeof navigator !== "undefined" && typeof navigator.share === "function";

/** The link panel for one stage (presentational: the sheet owns the stage). Exported for the tests and the screenshots. */
export function LinkPanel({ stage, url, onCreate, onCopy, onShare, onAsk, onKeep, onTurnOff, onRetry, copied, nativeShare }: {
  stage: LinkStage; url?: string; onCreate: () => void; onCopy: () => void; onShare: () => void; onAsk: () => void; onKeep: () => void; onTurnOff: () => void; onRetry: () => void; copied?: boolean; nativeShare?: boolean;
}) {
  const { t } = useLocale();
  const failed = stage.k === "failed" ? stage : null;
  const shown = failed ? failed.back : stage;
  const status = stageStatusKey(shown);
  const on = shown.k === "on" || shown.k === "confirmOff" || shown.k === "turningOff";
  return (
    <div className="shr-link" data-testid="share-link-panel" data-stage={stage.k}>
      <div className="shr-notice" role="note" data-testid="share-notice">
        <Icon name="info" size={20} />
        <div><strong>{t("share.notice_title")}</strong><p>{t("share.notice")}</p></div>
      </div>
      {shown.k === "loading" && <p className="shr-wait" role="status"><Spinner /> {t("share.checking")}</p>}
      {status && <p className={`shr-status ${on ? "is-on" : "is-off"}`} data-testid="share-status"><span className="shr-dot" aria-hidden="true" />{t(status)}</p>}
      {(shown.k === "off" || shown.k === "creating") && (
        <Button variant="primary" block busy={shown.k === "creating"} onClick={onCreate}>{shown.k === "creating" ? t("share.creating") : t(shown.k === "off" && shown.wasOn ? "share.create_new" : "share.create")}</Button>
      )}
      {on && shown.k !== "confirmOff" && (
        <>
          <input id="share-url" className="field shr-url" type="text" readOnly value={url ?? ""} onFocus={(e) => e.currentTarget.select()} aria-label={t("share.link_label")} />
          <div className="shr-row">
            <Button variant="tonal" onClick={onCopy} disabled={shown.k === "turningOff"}>{copied ? t("share.copied") : t("share.copy")}</Button>
            {nativeShare && <Button variant="tonal" onClick={onShare} disabled={shown.k === "turningOff"}>{t("share.share_btn")}</Button>}
          </div>
          <Button variant="line" block busy={shown.k === "turningOff"} onClick={onAsk}>{shown.k === "turningOff" ? t("share.turning_off") : t("share.turn_off")}</Button>
        </>
      )}
      {shown.k === "confirmOff" && (
        <div className="shr-confirm" role="group" aria-labelledby="share-confirm-title" data-testid="share-confirm">
          <h3 id="share-confirm-title">{t("share.confirm_title")}</h3>
          <p>{t("share.confirm_body")}</p>
          <div className="shr-row">
            <Button variant="tonal" onClick={onKeep} data-autofocus="">{t("share.keep_on")}</Button>
            <Button variant="danger" onClick={onTurnOff}>{t("share.turn_off")}</Button>
          </div>
        </div>
      )}
      {failed && (
        <div className="notice notice-bad" role="alert">
          <p>{t(`share.err_${failed.why}`)}</p>
          {failed.why !== "not_ready" && <Button variant="tonal" small onClick={onRetry}>{t("share.retry")}</Button>}
        </div>
      )}
    </div>
  );
}

export default function ShareSheet({ videoId, title, fileUrl, linkAvailable, owner, saving, onSave, onClose }: {
  videoId: string; title: string; fileUrl: string | null; linkAvailable: boolean; owner: boolean; saving?: boolean; onSave: () => void; onClose: () => void;
}) {
  const { t } = useLocale();
  const choices = choicesFor({ linkAvailable, owner });
  const [choice, setChoice] = useState<ShareChoice>(defaultChoice(choices));
  const [stage, setStage] = useState<LinkStage>({ k: "loading" });
  const [copied, setCopied] = useState(false);
  const [line, setLine] = useState("");
  const live = useRef(() => {}); live.current = onClose;
  const close = useCallback(() => live.current(), []);

  const load = useCallback(async () => { setStage({ k: "loading" }); setStage(stageFromLoad(await getShare(videoId))); }, [videoId]);
  useEffect(() => { if (linkAvailable) void load(); }, [linkAvailable, load]);   // the link's state is read EVERY time the sheet opens

  const url = stage.k === "on" || stage.k === "confirmOff" || stage.k === "turningOff" ? stage.url : stage.k === "failed" && "url" in stage.back ? stage.back.url : undefined;
  const create = async () => { setLine(""); const s = startCreate(stage); setStage(s); setStage(finishCreate(s, await createShare(videoId))); };
  const turnOff = async () => { const s = startTurnOff(stage); setStage(s); const r = await revokeShare(videoId); const n = finishTurnOff(s, r); setStage(n); if (n.k === "off") setLine(t("share.off_done")); };
  const copy = async () => { if (!url) return; try { await navigator.clipboard.writeText(url); setCopied(true); setTimeout(() => setCopied(false), 2500); } catch { /* the field is selectable */ } };
  const shareLink = async () => { if (!url) return; try { await navigator.share({ title, url }); } catch { /* cancelled */ } };
  const retry = () => { if (stage.k === "failed" && stage.why === "load") void load(); else setStage(dismissFailure(stage)); };
  const shareFile = async () => {
    if (!fileUrl) return;
    try { if (canNativeShare()) await navigator.share({ title, url: fileUrl }); else { await navigator.clipboard.writeText(fileUrl); setLine(t("share.file_copied")); } } catch { /* cancelled */ }
  };

  return (
    <Sheet title={t("share.title")} onClose={close} labelledBy="share-title" className="shr-sheet">
      <div className="shr">
        {choices.length > 1 && (
          <div role="radiogroup" aria-label={t("share.choose")} className="shr-choices">
            {choices.map((c) => (
              <label key={c} className="shr-opt">
                <input type="radio" name="share-choice" value={c} checked={choice === c} onChange={() => { setChoice(c); setLine(""); }} />
                <span className="shr-opt-text">
                  <strong>{t(`share.opt_${c}`)}{c === "link" && <em className="shr-rec">{t("share.recommended")}</em>}</strong>
                  <small>{t(`share.opt_${c}_hint`)}</small>
                </span>
              </label>
            ))}
          </div>
        )}
        {choice === "link" && linkAvailable && (
          <LinkPanel stage={stage} url={url} copied={copied} nativeShare={canNativeShare()} onCreate={create} onCopy={copy} onShare={shareLink} onAsk={() => setStage(askTurnOff(stage))} onKeep={() => setStage(keepOn(stage))} onTurnOff={turnOff} onRetry={retry} />
        )}
        {choice === "file" && <Button variant="tonal" block disabled={!fileUrl} onClick={shareFile}>{t("share.file_btn")}</Button>}
        {choice === "download" && owner && <Button variant="tonal" block busy={saving} disabled={!fileUrl} onClick={onSave}>{t("share.download_btn")}</Button>}
        <p className="shr-line" role="status" aria-live="polite">{line}</p>
      </div>
    </Sheet>
  );
}
