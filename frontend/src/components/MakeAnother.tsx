// "Make another" on the watch page (docs/MAKE_ANOTHER.md). The three chips keep their place. Each opens Create filled in with the whole request of this video and one
// thing changed (W2.3). When the server offers it (W3.2), the shape chip and the language chip make THIS video again from its stored plan instead: a quiet line under the
// chips says what stays and what it costs, and a tap opens the credit card ("This video will use N credits") inside a sheet, with the shape or language to pick.
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ReactNode } from "react";
import { Sheet, Spinner } from "./ui";
import { AIcon } from "./app/icons";
import { CreditConfirm, CreditShort } from "./app/CreditConfirm";
import "../styles/credit-confirm.css";
import { initialChoice, languageTarget, remakeHref, reuseLines, SHAPE_KEYS, shapeTarget } from "../lib/makeAnother";
import type { ReuseKind, ReuseOffer } from "../lib/makeAnother";
import { getReuseOffer, startReuse } from "../lib/makeAnotherApi";
import { newRequestId } from "../lib/api";
import { APP_PATHS } from "../lib/links";

type T = (key: string, vars?: Record<string, string | number>) => string;
const LANG_KEYS: Record<string, string> = { es: "watch.another_es", en: "watch.another_en" };
const SHOWN_LANGUAGES = 4;   // the first languages shown in the sheet; the rest behind "More languages" (progressive disclosure)

export default function MakeAnother({ videoId, aspect, ready, locale, t, lead }: { videoId: string; aspect: string | null; ready: boolean; locale: string; t: T; /** docs/CLIP_SHORTS.md: "Make shorts", first in the group when offered */ lead?: ReactNode }) {
  const [offer, setOffer] = useState<ReuseOffer | null>(null);
  const [open, setOpen] = useState<ReuseKind | null>(null);
  const asked = useRef(false);
  useEffect(() => {
    if (!ready || !videoId || asked.current) return;
    asked.current = true;
    let alive = true;
    void getReuseOffer(videoId).then((o) => { if (alive) setOffer(o); });
    return () => { alive = false; };
  }, [ready, videoId]);

  const shape = shapeTarget(aspect);
  const lang = languageTarget(locale, offer, offer?.language.available ? offer.language.from : null);
  const langName = useMemo(() => languageName(lang, locale, offer), [lang, locale, offer]);
  const inLine = (n: string) => (locale === "es" ? n.toLowerCase() : n);   // Spanish writes a language name in lowercase inside a sentence
  const langLabel = LANG_KEYS[lang] ? t(LANG_KEYS[lang]) : t("watch.another_lang", { language: inLine(langName) });
  const shapeReuse = offer?.shape.available && initialChoice(offer.shape, shape.aspect) ? offer.shape : null;
  const langReuse = offer?.language.available ? offer.language : null;
  const lines = reuseLines(offer && { ...offer, shape: shapeReuse ?? { available: false, reason: "" } }, t, { shape: t(shape.aspect === "9:16" ? "watch.noun_short" : "watch.noun_wide"), language: langName });

  return (
    <>
      <p className="eyebrow">{t("watch.another")}</p>
      <div className="watch-chips" data-testid="make-another">
        {lead}
        {lead && shape.aspect === "9:16" ? null : shapeReuse   // docs/CLIP_SHORTS.md: with "Make shorts" offered, "Make it a Short" (Create re-planned at 30 s) would be its confusing twin: the real moments replace it
          ? <button type="button" className="chip" data-testid="another-shape" aria-haspopup="dialog" onClick={() => setOpen("shape")}><AIcon name="sparkle" size={15} />{t(shape.labelKey)}</button>
          : <a className="chip" data-testid="another-shape" href={remakeHref(videoId, { aspect: shape.aspect, minutes: shape.aspect === "9:16" ? 0.5 : undefined })}><AIcon name="sparkle" size={15} />{t(shape.labelKey)}</a>}
        {langReuse
          ? <button type="button" className="chip" data-testid="another-language" aria-haspopup="dialog" onClick={() => setOpen("language")}><AIcon name="sparkle" size={15} />{langLabel}</button>
          : <a className="chip" data-testid="another-language" href={remakeHref(videoId, { language: lang })}><AIcon name="sparkle" size={15} />{langLabel}</a>}
        <a className="chip" data-testid="another-again" href={remakeHref(videoId)}><AIcon name="sparkle" size={15} />{t("watch.another_again")}</a>
      </div>
      {lines.length > 0 && <ul className="watch-reuse" data-testid="reuse-lines">{lines.map((l) => <li key={l}>{keepPrice(l)}</li>)}</ul>}
      {open && offer && (
        <ReuseSheet kind={open} offer={offer} videoId={videoId} first={open === "shape" ? shape.aspect : lang} title={t(open === "shape" ? "watch.reuse_title_shape" : "watch.reuse_title_language")} locale={locale} t={t}
          onClose={() => setOpen(null)} />
      )}
    </>
  );
}

/** "· 4 credits" never breaks across lines (a narrow side column wrapped "4 / credits"). */
const keepPrice = (line: string): string => line.replace(/ · (.+)$/, (_m, price: string) => "\u00a0·\u00a0" + price.replace(/ /g, "\u00a0"));

function languageName(code: string, locale: string, offer: ReuseOffer | null): string {
  try {
    const n = new Intl.DisplayNames([locale], { type: "language" }).of(code);
    if (n) return locale === "es" ? n.charAt(0).toUpperCase() + n.slice(1) : n;
  } catch { /* an older browser: the server's own name */ }
  const o = offer && offer.language.available ? offer.language.options.find((x) => x.id === code) : null;
  return o?.label ?? code;
}

function ReuseSheet({ kind, offer, videoId, first, title, locale, t, onClose }: { kind: ReuseKind; offer: ReuseOffer; videoId: string; first: string; title: string; locale: string; t: T; onClose: () => void }) {
  const p = kind === "shape" ? offer.shape : offer.language;
  const [choice, setChoice] = useState<string>(() => initialChoice(p, first) ?? first);
  const [credits, setCredits] = useState(p.available ? p.credits : 0);
  const [more, setMore] = useState(false);
  const [phase, setPhase] = useState<"confirm" | "busy" | "error">("confirm");
  const [msg, setMsg] = useState("");
  const [round, setRound] = useState(0);   // a new card (a new countdown) after a price change or an error
  const rid = useRef(newRequestId());
  const go = useCallback(async () => {
    setPhase("busy");
    const out = await startReuse(videoId, kind, choice, credits, rid.current);
    if (out.ok) { location.assign(`${APP_PATHS.watch}?id=${encodeURIComponent(out.videoId)}`); return; }
    if (out.kind === "price" && out.credits) { setCredits(out.credits); setMsg(t("watch.reuse_price_changed", { n: out.credits })); setPhase("confirm"); setRound((r) => r + 1); return; }
    setMsg(out.kind === "gone" ? t("watch.reuse_gone") : out.kind === "credits" ? out.message || t("watch.reuse_error") : t("watch.reuse_error"));
    setPhase("error");
  }, [videoId, kind, choice, credits, t]);
  if (!p.available) return null;
  const short = !offer.unlimited && offer.balance < credits;
  const options = kind === "language" && !more ? p.options.filter((o, i) => i < SHOWN_LANGUAGES || o.id === choice) : p.options;
  const name = (id: string) => kind === "shape" ? t(SHAPE_KEYS[id] ?? id) : languageName(id, locale, offer);
  const lead = kind === "shape" ? t("watch.reuse_shape_lead") : t("watch.reuse_language_lead", { language: locale === "es" ? name(choice).toLowerCase() : name(choice) });

  return (
    <Sheet title={title} onClose={onClose} className="reuse-sheet" labelledBy="reuse-title">
      <div className="reuse-body" data-testid="reuse-sheet" data-kind={kind}>
        <p className="reuse-lead">{lead}</p>
        {phase === "error"
          ? (
            <div className="reuse-error" role="alert">
              <p>{msg}</p>
              <div className="cc-actions">
                <a className="btn btn-line btn-sm" href={remakeHref(videoId, kind === "shape" ? { aspect: choice } : { language: choice })}>{t("watch.reuse_in_create")}</a>
                <button type="button" className="btn btn-primary btn-sm" onClick={onClose}>{t("gen.close")}</button>
              </div>
            </div>
          )
          : short
            ? <CreditShort needed={credits} balance={offer.balance} t={t} onEdit={onClose} editLabel={t("watch.reuse_not_now")} body={t("watch.reuse_short_body")} />
            : phase === "busy"
              ? <p className="reuse-busy" role="status" data-testid="reuse-busy"><Spinner />{t("watch.reuse_starting")}</p>
              : (
              <CreditConfirm key={round} credits={credits} t={t} onStart={() => void go()} onCancel={onClose}>
                <div className="reuse-choices" role="radiogroup" aria-label={t(kind === "shape" ? "watch.reuse_pick_shape" : "watch.reuse_pick_language")}>
                  {options.map((o) => (
                    <button key={o.id} type="button" role="radio" className="chip" aria-checked={o.id === choice} data-id={o.id} onClick={() => setChoice(o.id)}>
                      {kind === "shape" && <span className={`reuse-shape s-${o.id.replace(":", "x")}`} aria-hidden="true" />}{name(o.id)}
                    </button>
                  ))}
                  {kind === "language" && !more && p.options.length > options.length && (
                    <button type="button" className="chip reuse-more" onClick={() => setMore(true)}>{t("watch.reuse_more_languages", { n: p.options.length - options.length })}</button>
                  )}
                </div>
                {msg && <p className="reuse-note" role="status">{msg}</p>}
              </CreditConfirm>
            )}
        {phase === "confirm" && !short && <a className="reuse-alt" href={remakeHref(videoId, kind === "shape" ? { aspect: choice } : { language: choice })}>{t("watch.reuse_in_create")}</a>}
      </div>
    </Sheet>
  );
}
