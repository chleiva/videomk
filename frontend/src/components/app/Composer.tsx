// Create (docs/WEB_REDESIGN_2026.md 6.3): "What should we make?", ONE composer card: prompt, ONE attach button (photos, videos and presentations, R371), voice button, three pills (made for, length, look), an Options
// popover for everything else, Create with its price. Everything the server offers comes from capabilities (docs/CREATE_API.md); the AI decides voice, music and pace.
// Same flow as the apps: request check (kind questions, or a polite "we can't make this") then generate; a retry can never bill twice (same request id).
import { addLeaveGuard, allowLeave } from "../../lib/leaveGuard";
import "../../styles/app-b.css";
import { useCallback, useEffect, useLayoutEffect, useMemo, useReducer, useRef, useState, useSyncExternalStore } from "react";
import { Sheet, Spinner } from "../ui";
import { AIcon as Icon, shapeGlyph } from "./icons";
import { hasFinishedVideo } from "./firstVideo";
import { Menu, Popover, Segmented } from "./Menu";
import DeckPicker, { useDeck } from "../DeckPicker";
import DocChip from "../DocChip";
import LinkChip from "../LinkChip";
import { hostOf, readLink, soleUrl, webAddressField } from "../../lib/webLink";
import type { LinkSource } from "../../lib/webLink";
import { afterPaste, docCheck, documentsField, pastedFile, shouldConvertPaste } from "../../lib/docs";
import type { DocMode } from "../../lib/docs";
import MediaPicker from "./MediaPicker";
import LookPicker from "./LookPicker";
import { SettingsSheet } from "./SettingsSheet";
import { SlotTiles, StartFromLink, SuggestionLine, TemplateGallery, TemplateNote, TemplateStrip } from "./Templates";
import { blockLine, chipLabel, emptyAttachSlots, factsOf, findTemplate, nextBlank, noteLine, pickFor, readDismissed, addDismissed, scaffoldInsert, scaffoldRemove, sectionOf, stripUntouched, suggestTemplate, suggestionLine, templateBlock, templateErrorLine, templateObject, requestFor, templatesOffered, touchedFields, touchedFromPick } from "../../lib/templates";
import type { AttachCounts, TplItem } from "../../lib/templates";
import type { ExtraRequest } from "../../lib/createV2";
import { DEFAULT_EXTRA, changedCount, chipParts, chipText, createV2On, duplicatesLine, extraRequest, keyboardOpen, motionRequest, polishRequest, polishShown, reducedMotion, shortName, softenRequest, softenShown, styleRequest, tightenRequest, tightenShown, tileOf } from "../../lib/createV2";
import type { SettingsExtra } from "../../lib/createV2";
import { chooseMood, liveSound, soundChanged, soundRequest, voiceLanguage, voicesFor } from "../../lib/soundPicker";
import CreateLocked from "./CreateLocked";
import Shortcuts from "./Shortcuts";
import { AttachDock, DropOverlay, UndoBar } from "./AttachDock";
import AttachGrid from "./AttachGrid";
import { useUploadQueue } from "./useUploadQueue";
import { useClipUploads } from "./useClipUploads";
import { useLibraryClips } from "./useLibraryClips";
import { useWholeVideos } from "./useWholeVideos";
import { wholeVideoDeps } from "../../lib/rawVideoDeps";
import { rawContentType } from "../../lib/rawVideos";
import { blocksCreate, libraryRidesWhole, prepareAfterCreate, routeOf, stopTitleKey, videoRoom, videosPendingExtra, wholeEntry, wholeFailureLine } from "../../lib/wholeRules";
import { clipDeps, libraryClipDeps } from "../../lib/videoClipDeps";
import { libraryEntry } from "../../lib/libraryClips";
import { DEFAULT_MAX_PHOTOS, maxVideoPhotos } from "../../lib/photoLimit";
import type { LibraryMediaEntry } from "../../lib/libraryClips";
import { clipAllowance, looksLikeVideo, videoAssetsExtra, videoGate } from "../../lib/videoClips";
import { aiConsent, aiConsentRefused, requestAiConsent } from "../../lib/aiConsentApi";
import { AiConsentHost } from "./AiConsent";
import { PhotoMetaHost } from "./PhotoMetaConsent";
import { askBeforeUpload } from "../../lib/consentsApi";
import type { ClipItem } from "../../lib/videoClips";
import { ClipPrep } from "../../lib/clipPrep";
import type { PrepItem } from "../../lib/clipPrep";
import { canTrimInBrowser, probeVideo, trimClip } from "../../lib/localVideo";
import { UNDO_MS, dragHasFiles, etaWords, failedCount, fitLine, hasWords, inFlight, intake, orderItems, pastedFiles, removeBatch, roomLeft, showExamples, undoBatch, visibleItems } from "../../lib/attach";
import type { AttachItem } from "../../lib/attach";
import { QuoteClient, browserQuoteDeps, quoteBody, tokenFor } from "../../lib/quote";
import { CreditConfirm, CreditShort } from "./CreditConfirm";   // R340: the credits come from the first review, then a short confirmation
import { confirmSeconds } from "../../lib/creditConfirm";
import { UnderstoodLines, spokenUnderstood } from "./UnderstoodLines";   // AI flow slice 5: the quiet "We understood" lines, with the credit confirmation
import { applyOffer, cardAnswers, confirmSecondsWith, usableLines, waitsForAnswer } from "../../lib/understood";
import type { AskAnswer, ScriptAnswer, UnderstoodLine } from "../../lib/understood";
import type { ReviewCredits } from "../../lib/creditConfirm";
import { autoLengthLabel, autoMinutes, autoNoteKey, autoOffered, autoPill, autoSelected } from "../../lib/autoLength";
import { filesFromDrop } from "../../lib/droppedFiles";
import { newRequestId, startGeneration, getWallet } from "../../lib/api";
import type { Wallet } from "../../lib/api";
import {
  DEFAULT_PASTE_TO_FILE, DEFAULT_PROMPT_MAX, FALLBACK_CAPS, LOOKS, buildOptions, cachedCapabilities, checkRequest, creditsFor, defaultForm, fetchCapabilities, fourKAdvice, freshCapsCount, getCapabilities, lengthLabel, lengthMenu, loadSaved, requestKey, mediaExtras, minutesForPhotos,
  normalize, overPlatformLimit, photoCapacity, pillValues, platformOf, qualityChoices, resolutionOf, saveChoices, selectPlatform,
} from "../../lib/create";
import type { Answer, Capabilities, Form, Question } from "../../lib/create";
import { capsNotice, classifyCaps, loadCaps } from "../../lib/capsLoad";
import type { CapsPhase, CapsProblem } from "../../lib/capsLoad";
import CapsLine, { SpokenCaps, spokenCaps } from "./CapsLine";
import { AUTO, LOOK_TAGS_SHOWN, colorsApply, experimentalLine, isCutoutExperimental, isExperimental, loadLook, lookHints, normalizeChoice, optionOf, presetFor, saveLook } from "../../lib/looks";
import type { LookChoice } from "../../lib/looks";
import BackdropPicker from "./BackdropPicker";   // R485: the Background choice beside the characters (docs/BACKGROUND_PICKER_R485.md)
import { AUTO_BACKDROP, backdropKey, backdropRequest, loadBackdrop } from "../../lib/backdrop";
import type { BackdropChoice } from "../../lib/backdrop";
import { draftPatch } from "../../lib/makeAnother";   // docs/MAKE_ANOTHER.md (W2.3): "Make another" opens Create with the whole request of a finished video
import { getDraft } from "../../lib/makeAnotherApi";
import { noteRefundLineSeen, refundLineSeen, showRefundLine } from "../../lib/experimentalRefund";
import { createLock, planName } from "../../lib/plan";
import { DECK_ASPECT, deckAspectWarning, deckCredits, deckGenerateExtras, deckMinutes } from "../../lib/deck";
import { dictationSupported, speechLang, startDictation } from "../../lib/dictation";
import type { Dictation } from "../../lib/dictation";
import { betterAvailable, betterErrorKey, betterPreferred, DictationIds, recordingSupported, setBetterPreferred, showUpgradeHint, startBetter } from "../../lib/betterDictation";
import type { BetterHandle } from "../../lib/betterDictation";
import { announcementKey, effectiveLimitS, elapsedS, feedbackReduce, initialFeedback, LevelMeter, waitState, warningFor } from "../../lib/dictationFeedback";
import DictationPanel from "./DictationPanel";
import { APP_PATHS } from "../../lib/links";
import { rememberPrompt } from "../../lib/prompts";
import { attachAccept, planFiles, uploadLabelKey } from "../../lib/attachRoute";
import { fromClip, fromLib, fromPhoto, fromPrep, fromWhole } from "../../lib/attachItems";
import { directDeps } from "../../lib/uploadDeps";
import { useLocale } from "../../lib/useLocale";
import { walletChanged, watchWallet } from "../../lib/walletSync";
import { deletePhotos, isVideo } from "../../lib/library";
import type { Photo } from "../../lib/library";

const EXAMPLES = ["create.example1", "create.example2", "create.example3"];   // three (the apps show the same three); two on a short window (CSS)
const MEDIA_SELECTION = "vmk_media_selection";   // My media keeps its ticked photos here while the composer is open, so Back returns to the same selection
const HANDOFF = "vmk_compose_library";       // My media -> "Make a video": the chosen photos wait here for the composer
// The scene-style row stays hidden until the server's VECTOR_SCENES switch is on in this environment (docs/VECTOR_SCENE_POLICY.md): set PUBLIC_SCENE_STYLE=1 at build time then.
const SCENE_STYLE_ON = ["1", "true", "on"].includes(String(((import.meta as any).env ?? {}).PUBLIC_SCENE_STYLE ?? "").toLowerCase());

type Stage =
  | { k: "form" }
  | { k: "checking" }
  | { k: "confirm"; credits: ReviewCredits; brief?: Record<string, string> }   // R340: reviewed, credits known: "This video will use N credits" counts down and goes on by itself
  | { k: "short"; needed: number; balance: number }                             // R340: the review says the balance cannot pay: nothing started
  | { k: "questions"; questions: Question[]; i: number; answers: Answer[] }
  | { k: "stop"; kind: "not_supported" | "blocked" | "paused"; message?: string; suggestion?: string; /** R314: "needs_media" = attach your recording */ reason?: string };
/** A My media item attached to this video. A video is made ready by the server with its first seconds and the sound switch as they are when it is attached (no question). */
interface LibPick { id: string; thumb_url: string; kind?: "photo" | "video"; duration?: number; hasAudio?: boolean;
  /** An older 5-second copy in My media: it has nothing to prepare, so it is sent as its id, as before. */ legacy?: boolean }

function readHandoff(): LibPick[] {
  try {
    const raw = sessionStorage.getItem(HANDOFF);
    if (!raw) return [];
    sessionStorage.removeItem(HANDOFF);
    const a = JSON.parse(raw);
    return Array.isArray(a) ? a.filter((p: any) => typeof p?.id === "string").map((p: any): LibPick => ({ id: p.id, thumb_url: typeof p.thumb_url === "string" ? p.thumb_url : "", ...(p.kind === "video" ? { kind: "video" as const, duration: typeof p.duration === "number" ? p.duration : undefined, ...(typeof p.hasAudio === "boolean" ? { hasAudio: p.hasAudio } : {}), ...(p.legacy === true ? { legacy: true } : {}) } : {}) })).slice(0, maxVideoPhotos()) : [];
  } catch { return []; }
}

/** "Pro" with a small lock: a length (or anything else) the plan does not make. There is no buy button: nothing can be bought yet (`can_upgrade` is false). */
function PlanTag({ plan, t }: { plan: string | null; t: (k: string, p?: Record<string, string | number>) => string }) {
  return <span className="plan-tag"><Icon name="lock" size={14} />{plan && <span aria-hidden="true">{plan}</span>}<span className="sr-only-vmk">{plan ? t("create.plan_needs", { plan }) : t("create.plan_locked")}</span></span>;
}
/** "Landscape": a shape in the server's words. */
const shapeName = (id: string, c: Capabilities): string => c.aspects.find((a) => a.id === id)?.label ?? id;

/** How long "Starting your video…" may stay before the page says the video may already be on its way. */
export const START_SLOW_MS = 45000;

export default function Composer() {
  const { t, locale } = useLocale();
  const [caps, setCaps] = useState<Capabilities | null>(null);
  const [live, setLive] = useState(false);
  // R218: Create's options: loading / ready / failed, why it failed, and Try again (a counter the load effect restarts on); `capsRef`/`liveRef`: what is on screen, for the loader
  const [capsPhase, setCapsPhase] = useState<CapsPhase>("loading");
  const [capsProblem, setCapsProblem] = useState<CapsProblem | null>(null);
  const [capsTry, setCapsTry] = useState(0);
  const [capsSpoken, setCapsSpoken] = useState("");
  const capsRef = useRef<Capabilities | null>(null);
  const liveRef = useRef(false);
  const formNow = useRef<Form | null>(null);
  const builtForm = useRef<string | null>(null);   // the form as the options built it (text left out): while it is unchanged a later, better answer rebuilds it
  const [form, setForm] = useState<Form | null>(null);
  const [wallet, setWallet] = useState<Wallet | null>(null);
  const [walletRead, setWalletRead] = useState(false);
  const [bg, setBg] = useState<BackdropChoice>(() => loadBackdrop() ?? AUTO_BACKDROP);   // R485: the Background choice (Automatic sends nothing)
  const [lookLine, setLookLine] = useState<string | null>(null);   // one line when a chosen look went back to Auto (photos or a deck were attached)
  const briefNote = useRef<string | undefined>(undefined);
  const [scriptAnswer, setScriptAnswer] = useState<ScriptAnswer>("auto");   // AI flow slice 7 (docs/SCRIPT_MODE.md): the answer to "Use your text as written?"; back to "auto" whenever the text changes
  const [understood, setUnderstood] = useState<UnderstoodLine[]>([]);   // AI flow slice 5: what the review understood of THIS request (at most four lines); empty for none, an older server, or a failed review
  const [stage, setStage] = useState<Stage>({ k: "form" });
  const [hint, setHint] = useState<{ text: string; credits?: boolean; soft?: boolean; calm?: boolean } | null>(null);   // soft: a tap on the inactive Create said what is missing; it fades by itself
  const [finished, setFinished] = useState<boolean | null>(null);   // has this account finished a video (null: not known yet)
  const [sending, setSending] = useState(false);
  const [other, setOther] = useState("");
  const [picker, setPicker] = useState(false);
  const [libPicks, setLibPicks] = useState<LibPick[]>([]);
  const [previews, setPreviews] = useState<Record<string, string>>({});
  const [listening, setListening] = useState(false);
  const [micError, setMicError] = useState<null | "denied" | "language">(null);
  const [better, setBetter] = useState(() => betterPreferred());   // the person's choice in Options (default on)
  const [working, setWorking] = useState(false);                    // Better dictation: the clip is being turned into text
  const [micNote, setMicNote] = useState<string | null>(null);      // a short line after a fallback or the 6 minute stop
  const dictIds = useRef(new DictationIds());
  // dictation feedback: phase machine, real mic level, the handle for Cancel / Retry (docs/DICTATION_FEEDBACK_2026-11-28.md)
  const [fb, fbDispatch] = useReducer(feedbackReduce, undefined, initialFeedback);
  const meter = useRef(new LevelMeter(24));
  const bh = useRef<BetterHandle | null>(null);
  const voiceBase = useRef("");
  const [voice, setVoice] = useState<"better" | "native">("better");
  const [inserted, setInserted] = useState(false);
  const [announce, setAnnounce] = useState("");
  const [picked, setPicked] = useState<number | null>(null);   // the length chosen for a deck video (null: the deck's suggestion)
  const [autoPick, setAutoPick] = useState<boolean | null>(null);   // R283: the length choice made by hand: true Auto, false a preset, null untouched (Auto when something is attached)
  const req = useRef<{ key: string; id: string }>({ key: "", id: "" });
  const area = useRef<HTMLTextAreaElement>(null);
  const files = useRef<HTMLInputElement>(null);
  const dict = useRef<Dictation | null>(null);
  const textNow = useRef("");
  const voiceVisible = fb.phase === "recording" || fb.phase === "transcribing" || fb.phase === "failed";
  useEffect(() => {   // clock for the timer and the wait hints (4 Hz is enough for a seconds display)
    if (fb.phase !== "recording" && fb.phase !== "transcribing") return;
    const id = setInterval(() => fbDispatch({ type: "tick", nowMs: Date.now() }), 250); return () => clearInterval(id);
  }, [fb.phase]);
  useEffect(() => { if (fb.phase === "inserted") { const id = setTimeout(() => fbDispatch({ type: "dismiss" }), 1300); return () => clearTimeout(id); } }, [fb.phase]);
  const akey = announcementKey(fb);
  useEffect(() => {   // screen-reader line: only when the state changes, never per tick
    const w = warningFor(fb);
    const text: Record<string, string> = { listening: t("create.voice_listening"), warn_soon: t("create.voice_soon_a11y", { s: w.remainingS }), warn_final: t("create.voice_final_a11y"), transcribing: t("create.voice_wait_a11y"), slow: t("create.voice_slow_a11y"), failed: t("create.voice_failed_a11y"), inserted: t("create.voice_inserted_a11y") };
    if (akey) setAnnounce(text[akey] ?? "");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [akey]);   // what the box holds right now: dictation reads it to notice hand edits
  const urls = useRef<string[]>([]);
  const topEl = useRef<HTMLDivElement>(null);   // prompt, photos, notes: locked (inert, dimmed) while a request is checked or sent
  const toolRow = useRef<HTMLDivElement>(null);
  const checkRun = useRef(0);   // a request check that was cancelled must not act when its answer arrives late

  const photos = useUploadQueue(directDeps);
  // the person's own video clips (docs/VIDEO_UPLOAD_CLIENTS_2026-11-28.md): sent to capabilities.video_upload.api_url, shown in the same strip as the photos
  const vcaps = caps?.video_upload;
  const clipDepsNow = useMemo(() => (vcaps ? clipDeps(vcaps.apiUrl) : null), [vcaps?.apiUrl]); // eslint-disable-line react-hooks/exhaustive-deps
  const clips = useClipUploads(clipDepsNow);
  const libDepsNow = useMemo(() => (vcaps ? libraryClipDeps(vcaps.apiUrl) : null), [vcaps?.apiUrl]); // eslint-disable-line react-hooks/exhaustive-deps
  const lib = useLibraryClips(libDepsNow);   // My media videos: the server prepares the chosen 5 seconds
  // ---- R250: ONE list of everything attached, in the order it was attached: photos, videos of this computer, My media photos and videos (lib/attach.ts)
  const [order, setOrder] = useState<string[]>([]);
  const [hidden, setHidden] = useState<ReadonlySet<string>>(() => new Set<string>());   // removed, until the Undo window ends
  const [undo, setUndo] = useState<{ ids: string[] } | null>(null);
  const [gridOpen, setGridOpen] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [mixed, setMixed] = useState<{ file: File; media: File[] } | null>(null);   // R371: a presentation came with photos or videos: one line asks which to use
  const [soundOn, setSoundOn] = useState(true);   // "Use the sound of my videos" (Options): on unless the person turns it off
  // Create v2 (R363, one flag): the summary chip and the one Video settings sheet replace the three pills and the Options popover
  const [v2] = useState(() => createV2On());
  const [sheetOpen, setSheetOpen] = useState(false);
  const [extra, setExtra] = useState<SettingsExtra>(DEFAULT_EXTRA);
  const [kb, setKb] = useState(false);          // the on-screen keyboard is open: the tray collapses to one row
  const [coach, setCoach] = useState(() => { try { return localStorage.getItem("vmk_v2_coach") !== "1"; } catch { return false; } });
  const chipRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!v2 || typeof window === "undefined" || !window.visualViewport) return;
    const vv = window.visualViewport, on = () => setKb(keyboardOpen(window.innerHeight, vv.height));
    on(); vv.addEventListener("resize", on);
    return () => vv.removeEventListener("resize", on);
  }, [v2]);
  const closeSheet = useCallback(() => { setSheetOpen(false); setTplJump(undefined); setTimeout(() => chipRef.current?.focus(), 0); }, []);
  const dismissCoach = () => { setCoach(false); try { localStorage.setItem("vmk_v2_coach", "1"); } catch { /* shown again next time */ } };
  const [queued, setQueued] = useState(false);    // Create was tapped while uploads were still going: it starts by itself when they are done
  const soundRef = useRef(true);
  const vcapsRef = useRef(vcaps); vcapsRef.current = vcaps;
  const uploaderRef = useRef(clips.uploader); uploaderRef.current = clips.uploader;
  // R315: a video longer than the server's light threshold goes up WHOLE (a hidden "transient" My media video, in parts, never read into memory), exactly as the Android app sends it
  const whole = useWholeVideos(vcaps?.whole, wholeVideoDeps, deletePhotos);
  const wholeRef = useRef(whole); wholeRef.current = whole;
  const prepRef = useRef<ClipPrep | null>(null);
  if (!prepRef.current) prepRef.current = new ClipPrep({
    probe: probeVideo, trim: trimClip, canTrim: canTrimInBrowser, caps: () => vcapsRef.current!, sound: () => soundRef.current, hand: (input) => uploaderRef.current!.add(input),
    whole: {
      wants: (file, probe) => { const vc = vcapsRef.current; return !!vc && routeOf(vc.whole, { duration: probe.duration, typeOk: !!rawContentType(file) }, clipAllowance(vc, uploaderRef.current?.snapshot().items ?? [])) === "whole"; },
      hand: (file, probe) => wholeRef.current.add(file, { duration: probe.duration, poster: probe.poster, aspect: probe.aspect, hasAudio: probe.hasAudio }),
    },
  });
  const prep = prepRef.current;
  const prepSnap = useSyncExternalStore((fn) => prep.subscribe(fn), () => prep.snapshot(), () => prep.snapshot());
  const quoteRef = useRef<QuoteClient | null>(null);
  if (!quoteRef.current) quoteRef.current = new QuoteClient(browserQuoteDeps);
  const qc = quoteRef.current;
  const qs = useSyncExternalStore((fn) => qc.subscribe(fn), () => qc.snapshot(), () => qc.snapshot());
  const undoTimer = useRef<number | undefined>(undefined);
  const clipsReadyN = clips.items.filter((i) => i.state === "ready").length;
  const gotFresh = (x: Capabilities) => { capsRef.current = x; liveRef.current = true; setCaps(x); setLive(true); setCapsProblem(null); setCapsPhase("ready"); };   // a fresh answer from anywhere ends the options line
  useEffect(() => { if (clipsReadyN > 0) void getCapabilities().then((x) => { if (x) gotFresh(x); }); }, [clipsReadyN]);   // eslint-disable-line react-hooks/exhaustive-deps -- today's clips left changed
  const lockedNow = sending || queued || stage.k === "checking" || stage.k === "confirm" || stage.k === "short";
  useEffect(() => { const el = topEl.current; if (!el) return; el.toggleAttribute("inert", lockedNow); if (lockedNow) (document.activeElement as HTMLElement | null)?.blur?.(); }, [lockedNow]);

  useEffect(() => { if (!hint?.soft) return; const id = window.setTimeout(() => setHint(null), 6000); return () => window.clearTimeout(id); }, [hint]);

  // Create's options (R218): the copy kept for this account and language at once, then the server; a failure says why and the page keeps asking by itself (2/5/12 s, then every 30 to 120 s)
  useEffect(() => {
    let alive = true;
    const timers = new Set<number>();
    const qs = new URLSearchParams(location.search);
    const prompt = qs.get("prompt")?.slice(0, 500) ?? "";
    const base = (cc: Capabilities): Form => {
      // "Make another" on the video page opens Create with one thing changed (shape, length or language); anything the stack does not offer is ignored
      const pre: Partial<Form> = {};
      const a = qs.get("aspect"), m = Number(qs.get("minutes")), l = qs.get("language");
      if (a && cc.aspects.some((x) => x.id === a && x.ready)) pre.aspect = a;
      if (m > 0 && m <= 12) pre.minutes = m;
      if (l && cc.languages.some((x) => x.id === l)) pre.language = l;
      return normalize({ ...defaultForm(cc, loadSaved()), pick: loadLook() ?? AUTO, ...pre, text: "" }, cc);   // the look chosen last time, when it is still offered
    };
    const show = (cc: Capabilities, fromServer: boolean) => {
      capsRef.current = cc; liveRef.current = fromServer; setLive(fromServer); setCaps(cc);
      const x = formNow.current;
      if (x && JSON.stringify({ ...x, text: "" }) !== builtForm.current) setForm((y) => (y ? normalize(y, cc) : y));   // the person already changed something: keep it, only inside what is offered
      else { const b = base(cc); builtForm.current = JSON.stringify(b); setForm((y) => ({ ...b, text: y?.text ?? prompt })); }
    };
    void cachedCapabilities().then((kept) => {
      if (!alive) return;
      return loadCaps<Capabilities>({
        cached: () => kept,
        fetch: async () => {
          try { return await fetchCapabilities(); } catch (e) {
            if (alive) { setCapsProblem(classifyCaps(e)); if (!capsRef.current) show(FALLBACK_CAPS, false); }   // nothing known: the basics, never "coming soon"; the line says why
            throw e;
          }
        },
        hasAnswer: () => liveRef.current,
        showCached: (k) => show(k, true),
        apply: (c) => show(c, true),
        setPhase: (p) => { if (alive) setCapsPhase(p); },
        setProblem: (p) => { if (alive) setCapsProblem(p); },
        freshAnswers: freshCapsCount,
        isCurrent: () => alive,
        wait: (ms) => new Promise<void>((resolve) => { const id = window.setTimeout(() => { timers.delete(id); resolve(); }, ms); timers.add(id); }),
      });
    });
    return () => { alive = false; timers.forEach((id) => window.clearTimeout(id)); };
  }, [capsTry]);

  useEffect(() => {
    let alive = true;
    getWallet().then((w) => { if (alive) { setWallet(w); setWalletRead(true); } });
    hasFinishedVideo().then((v) => { if (alive) setFinished(v); });
    const handed = readHandoff();   // My media: "Make a video" with the chosen photos and videos
    setLibPicks(handed); setOrder((o) => [...o, ...handed.map((p) => `l:${p.id}`)]);
    return () => { alive = false; dict.current?.stop(); urls.current.forEach((u) => URL.revokeObjectURL(u)); };
  }, []);

  // R552: one live balance. Create's own copy of the wallet follows the server like the sidebar card: tab back, every minute, any announced change; and a refusal for credits ("You need N and have M") announces
  // itself so the sidebar card reads again at once (it used to keep the number it read when the page opened).
  useEffect(() => {
    let alive = true;
    const off = watchWallet(() => { void getWallet().then((w) => { if (alive && w) setWallet(w); }); });
    return () => { alive = false; off(); };
  }, []);
  useEffect(() => { if (stage.k === "short") walletChanged(); }, [stage.k]);

  // W2.3 (docs/MAKE_ANOTHER.md): `?from=<video>`: the words, the My media items that still exist and every choice of that video (voice, pace, music, look, background), with the
  // chip's one change (`aspect`, `minutes`, `language`) on top. Once, as soon as Create's options are known; nothing is sent: the price is shown and Create waits as always.
  const fromDone = useRef(false);
  const libPicksRef = useRef(libPicks); libPicksRef.current = libPicks;
  useEffect(() => {
    const qs = new URLSearchParams(location.search);
    const from = qs.get("from");
    if (!from || !caps || fromDone.current) return;
    fromDone.current = true;
    let alive = true;
    void getDraft(from).then((d) => {
      if (!alive || !d) return;
      const m = Number(qs.get("minutes"));
      const patch = draftPatch(d, { aspect: qs.get("aspect"), minutes: m > 0 && m <= 12 ? m : null, language: qs.get("language") });
      setForm((y) => (y ? normalize({ ...y, ...patch.form, text: y.text.trim() ? y.text : d.prompt.slice(0, capsRef.current?.prompt_max ?? DEFAULT_PROMPT_MAX) }, capsRef.current ?? caps) : y));
      setExtra((x) => ({ ...x, ...patch.extra }));
      if (patch.backdrop) setBg(patch.backdrop.id === "custom" && patch.backdrop.media && patch.backdrop.from ? { id: "custom", own: { media: patch.backdrop.media, from: patch.backdrop.from } } as BackdropChoice : { id: patch.backdrop.id } as BackdropChoice);
      if (d.items.length) {
        const have = new Set(libPicksRef.current.map((p) => p.id));
        const add = d.items.filter((i) => !have.has(i.id)).slice(0, maxVideoPhotos());
        setLibPicks((p) => [...p, ...add]);
        setOrder((o) => [...o, ...add.map((i) => `l:${i.id}`)]);
      }
      const missing = d.phonePhotos + d.gone;
      setHint({ text: missing ? t("create.from_video_missing", { n: missing }) : t("create.from_video"), calm: true });
    });
    return () => { alive = false; };
  }, [caps]);   // eslint-disable-line react-hooks/exhaustive-deps -- once, when the options are first known

  const notice = capsNotice(capsPhase, live, capsProblem);
  useEffect(() => { setCapsSpoken((prev) => spokenCaps(prev, notice, t)); }, [notice?.phase, notice?.key]); // eslint-disable-line react-hooks/exhaustive-deps

  formNow.current = form;
  const c = caps ?? FALLBACK_CAPS;
  const promptMax = c.prompt_max ?? DEFAULT_PROMPT_MAX;   // R407: the server's one prompt limit (capabilities.prompt_max_chars), never a number of this page
  const firstRun = c.first_video?.active === true;
  const f = form;
  textNow.current = f?.text ?? "";
  const set = useCallback((patch: Partial<Form>) => setForm((x) => (x ? normalize({ ...x, ...patch }, c) : x)), [c]);
  const deck = useDeck(c.deck);
  const ready = deck.state.k === "ready" ? deck.state : null;
  const deckId = ready?.id;
  useEffect(() => { setPicked(null); if (deckId) setForm((x) => (x ? normalize({ ...x, aspect: DECK_ASPECT }, c) : x)); }, [deckId]); // eslint-disable-line react-hooks/exhaustive-deps
  const deckActive = deck.state.k !== "idle";
  // R408: the attached TEXT (a paste turned into a file, a .txt/.md/.rtf/.docx, a PDF that reads as text): its own slot with the same journey; the server reads it and decides what a PDF is
  const docCaps = live ? c.documents : undefined;
  const docs = useDeck(docCaps ? { max_mb: Math.max(docCaps.max_mb, c.deck?.max_mb ?? 0), max_slides: docCaps.max_pages, formats: docCaps.formats } : undefined, docCheck);
  const [docMode, setDocMode] = useState<DocMode>("auto");
  const [pasted, setPasted] = useState<{ text: string } | null>(null);
  const [docPreview, setDocPreview] = useState<string | null>(null);
  const [docScript, setDocScript] = useState(false);   // the person chose "use the text as the script" for a PDF the server read as slides
  const [mixedDoc, setMixedDoc] = useState(false);     // a PDF read as slides while photos are attached: the one question
  // R475 (docs/WEB_ADDRESS_INPUT.md): a pasted link uses the SAME slot as an attached text (one source text per video): the server reads the page and answers a ready reference document
  const webCaps = live && docCaps ? c.web_address : undefined;
  const [link, setLink] = useState<{ url: string; source: LinkSource | null } | null>(null);
  const docState = docs.state;
  const docReady = docState.k === "ready" ? docState : null;
  const activeDoc = docReady && (docReady.kind === "document" || docScript) ? docReady : null;   // the text that goes with this request (a deck-looking PDF only after the person said so)
  const busyDoc = docState.k === "uploading" || docState.k === "processing";
  const busyDeck = deck.state.k === "uploading" || deck.state.k === "processing" || busyDoc;
  const docDocs = { ...documentsField(activeDoc, link ? "auto" : docMode), ...(activeDoc && link ? webAddressField(link) : {}) };   // the typed `documents` field of quote and generate (R475: plus `web_address` when the text is a page)
  const docId = docReady?.id ?? "";
  useEffect(() => { setDocMode("auto"); setDocScript(false); setMixedDoc(false); }, [docId]);
  useEffect(() => {   // a PDF the server read as slides: with nothing attached it simply becomes the presentation (today's card); with photos attached the person is asked (below)
    if (!docReady || docReady.kind !== "deck" || docScript) return;
    if (attachedNRef.current === 0) { deck.adopt(docReady.id, docReady.name, docReady); docs.cancel(); setPasted(null); setDocPreview(null); return; }
    setMixedDoc(true);
  }, [docId]); // eslint-disable-line react-hooks/exhaustive-deps

  // ---- everything attached: one list, one counter, one cap (the server's number for this account, photos and videos together)
  const libChoice = (p: LibPick, on = soundOn) => ({ start: 0, sound: on && p.hasAudio !== false });
  /** R315: a My media video longer than the light threshold is understood whole by the server (no cut is made for it here); it rides on `prepare_after_create`, as on Android. */
  const ridesWhole = (p: LibPick) => libraryRidesWhole(vcaps ? { ...vcaps.whole, prepareAfterCreate: vcaps.prepareAfterCreate } : null, p);
  const wholeByKey = new Map(whole.list.map((w) => [w.key, w] as const));
  const libEntry = (p: LibPick): LibraryMediaEntry => (p.kind === "video" && !p.legacy ? libraryEntry(p.id, libChoice(p), p.duration) : p.id);
  const clipByKey = new Map(clips.items.map((i) => [i.key, i] as const));
  const prepByKey = new Map(prepSnap.items.map((i: PrepItem) => [i.key, i] as const));
  const byId = new Map<string, AttachItem>();
  for (const i of photos.items) { const it = fromPhoto(i, previews[i.key]); if (it) byId.set(it.id, it); }
  for (const k of prep.keys()) {
    const ck = prep.clipKeyOf(k), ci: ClipItem | undefined = ck ? clipByKey.get(ck) : undefined, pi = prepByKey.get(k);
    const wk = prep.wholeKeyOf(k), wi = wk ? wholeByKey.get(wk) : undefined;
    if (wi) byId.set(k, fromWhole(wi, k)); else if (ci) byId.set(k, fromClip(ci, k)); else if (pi) byId.set(k, fromPrep(pi));
  }
  for (const p of libPicks) byId.set(`l:${p.id}`, fromLib(p, lib.clips[p.id], !!vcaps && !ridesWhole(p)));
  const everything = orderItems(order, byId);
  const shown = visibleItems(everything, hidden);
  const attachedN = shown.length;
  const photoMax = maxVideoPhotos();   // this account's total from the server (lib/photoLimit.ts)
  const room = roomLeft(photoMax, attachedN);
  const flying = inFlight(shown);
  const libShown = libPicks.filter((p) => !hidden.has(`l:${p.id}`));
  const readyPhotoIds = photos.items.filter((i) => (i.state === "done" || i.state === "duplicate") && i.id && !hidden.has(`p:${i.key}`)).map((i) => i.id as string);
  const readyClipIds = prep.keys().flatMap((k) => { const ck = prep.clipKeyOf(k), ci = ck ? clipByKey.get(ck) : undefined; return ci && ci.state === "ready" && ci.id && !hidden.has(k) ? [ci.id] : []; });
  // the whole videos of the draft (not the ones waiting for their Undo window to end); a ready one is a library video `{id, start: 0, sound}` in every request
  const wholeShown = prep.keys().flatMap((k) => { const wk = prep.wholeKeyOf(k), wi = wk ? wholeByKey.get(wk) : undefined; return wi && !hidden.has(k) ? [wi] : []; });
  const wholeEntries = wholeShown.flatMap((w) => (w.stage === "ready" && w.libraryId ? [wholeEntry(w.libraryId, soundOn, w.hasAudio)] : []));
  const libraryAll = (): LibraryMediaEntry[] => [...libShown.map(libEntry), ...wholeEntries];
  const gateV = vcaps ? videoGate(vcaps) : null;
  const clipRoom = vcaps ? clipAllowance(vcaps, clips.items, room) : 0;
  const stripEmpty = attachedN === 0;
  const hasVideos = shown.some((i) => i.kind === "video");
  const photoCount = () => shown.length;   // the request check reads "my own pictures and videos are the brief" from the number attached
  const briefExtra = () => (ready ? {} : { ...clipExtra(), ...(libraryAll().length ? { library_media: libraryAll() } : {}), ...videosPendingExtra(shown) });   // `videos_pending`: attached videos with no id yet (none while Create waits for the uploads; sent whenever the check is asked earlier)
  const totalPhotos = shown.filter((i) => i.kind === "photo").length;
  const videoCount = attachedN - totalPhotos;
  const lookCtx = useMemo(() => ({ photos: attachedN > 0, deck: deckActive }), [attachedN > 0, deckActive]); // eslint-disable-line react-hooks/exhaustive-deps
  const pick = f?.pick ?? AUTO;
  const sketchOn = !!c.looks && !!tileOf(pick, c.looks) && (pick.look === "whiteboard" || !!pick.ingredients?.includes("sketch"));   // the sketchboard is in the video (the cut-out and split rows)
  // R277: once the one-time experimental refund is used, the first few times the person chooses Cartoon a calm line says what happens from here (never a dialog)
  const [xrefSeen] = useState(() => refundLineSeen());
  const xrefLine = !!c.looks && pick.look !== "auto" && showRefundLine(isExperimental(pick.look, c.experimental), c.experimental?.refund, xrefSeen);
  const xrefNoted = useRef(false);
  useEffect(() => { if (xrefLine && !xrefNoted.current) { xrefNoted.current = true; noteRefundLineSeen(); } }, [xrefLine]);
  useEffect(() => {   // with the server's `looks_with_media` nothing happens here: a chosen look is kept with media (normalizeChoice); only a presentation or an older server still resets one
    if (!c.looks) return;
    const n = normalizeChoice(pick, c.looks, lookCtx);
    if (!n.reset) return;
    setLookLine(t(n.reset === "deck" ? "create.pick_reset_deck" : "create.pick_reset_photos", { look: optionOf(c.looks, pick.look)?.label ?? "", auto: t("create.look_auto") }));
    setForm((x) => (x ? { ...x, pick: AUTO } : x));
  }, [lookCtx, pick, c.looks]); // eslint-disable-line react-hooks/exhaustive-deps
  const choosePick = (next: LookChoice) => { setLookLine(null); saveLook(next); set({ pick: next }); };

  // ---- R398 templates (docs/TEMPLATES_R387.md): only where the server lists them and the v2 sheet exists; everything below is inert (no state change, no extra field in any request) otherwise
  const tplCaps = v2 ? c.templates : undefined;
  const tplOn = templatesOffered(tplCaps, v2);
  interface TplState { id: string; version: number; touched: string[]; basePick: LookChoice; inserted: string | null; prev: { pick: LookChoice; extra: SettingsExtra; platform: string; aspect: string; captions: boolean } }
  const [tplOpen, setTplOpen] = useState(false);
  const [tpl, setTpl] = useState<TplState | null>(null);
  const [tplJump, setTplJump] = useState<string | undefined>(undefined);
  const [tplDismissed, setTplDismissed] = useState<string[]>(() => readDismissed());   // "No thanks": for this session (sessionStorage, never the server)
  const [tplNote, setTplNote] = useState<string | null>(null);                        // the request check's note (template_hard_kept)
  const [sugText, setSugText] = useState("");                                          // the prompt as it was 600 ms after the last key: the suggestion reads this
  const tplItem = tpl ? findTemplate(tplCaps, tpl.id) : null;
  useEffect(() => { if (tpl && !tplItem) setTpl(null); }, [tpl, tplItem]);              // the server withdrew it (knob off, version gone): back to a plain Create
  useEffect(() => { if (!tplOn) return; const id = setTimeout(() => setSugText(f?.text ?? ""), 600); return () => clearTimeout(id); }, [tplOn, f?.text]);
  useEffect(() => { setTplNote(null); }, [tpl?.id, tpl?.touched.join(",")]);
  const attachedNRef = useRef(0); attachedNRef.current = attachedN;
  const tplCounts: AttachCounts = { photos: totalPhotos, videos: videoCount, total: attachedN, deck: deckActive, text: f?.text ?? "" };
  const tplBlock = tplItem ? templateBlock(tplItem, tplCounts) : null;
  /** The request as the server wants it for a template: only what the person changed, plus `template`. With no template it is the very same object (nothing changes). */
  const shape = (b: Record<string, unknown>): Record<string, unknown> => requestFor(tplItem && tpl ? tplItem : null, tpl?.touched ?? [], b);
  const shapeOptions = (b: Record<string, unknown>): Record<string, unknown> => (tplItem && tpl ? stripUntouched(b, tplItem, tpl.touched) : b);
  const touch = (...names: string[]) => { if (!tplItem) return; const n = names.filter((x) => x in tplItem.settings); if (n.length) setTpl((x) => (x ? { ...x, touched: [...new Set([...x.touched, ...n])] } : x)); };
  /** The template's values become the Create state (so the chip and the sheet show them); only what the person changes afterwards is sent. */
  function applyTemplateValues(item: TplItem, base: LookChoice | null) {
    const s = item.settings, patch: Partial<Form> = {};
    if (base) patch.pick = base;
    if (typeof s.aspect === "string") { patch.platform = "other"; patch.aspect = s.aspect; }
    if (typeof s.captions === "boolean") patch.captions = s.captions;
    if (Object.keys(patch).length) set(patch);
    setExtra((x) => ({ ...x,
      ...(s.layout !== undefined ? { split: s.layout === "split" } : {}), ...(s.cutout === "off" || s.cutout === "key" || s.cutout === "person" ? { cutout: s.cutout } : {}),
      ...(s.voice_polish !== undefined ? { polish: s.voice_polish === "on" } : {}), ...(s.music === "auto" || s.music === "off" ? { music: s.music } : {}) }));
  }
  function chooseTemplate(item: TplItem) {
    if (!f) return;
    const base = pickFor(item, looks);
    const sc = scaffoldInsert(f.text, item.scaffold, tpl?.inserted ?? null);
    const prev = tpl?.prev ?? { pick, extra, platform: f.platform, aspect: f.aspect, captions: f.captions };
    setLookLine(null); setHint(null);
    applyTemplateValues(item, base);
    if (sc.text !== f.text) set({ text: sc.text });
    setTpl({ id: item.id, version: item.version, touched: [], basePick: base ?? pick, inserted: sc.inserted, prev });
    setTplOpen(false); setAnnounce(t("tpl.chosen_a11y", { name: item.name }));
    setTimeout(() => { const el = area.current; if (!el) return; el.focus(); const r = sc.inserted ? nextBlank(el.value, item.scaffold, 0) : null; if (r) el.setSelectionRange(r.start, r.end); }, 60);
  }
  function removeTemplate(keepText = false) {
    if (!tpl) return;
    const text = keepText || !f ? f?.text ?? "" : scaffoldRemove(f.text, tpl.inserted);
    set({ text, pick: tpl.prev.pick, platform: tpl.prev.platform, aspect: tpl.prev.aspect, captions: tpl.prev.captions });
    setExtra(tpl.prev.extra); setTpl(null); setTplJump(undefined); setSheetOpen(false); setAnnounce(t("tpl.removed_a11y"));
  }
  function resetToTemplate() { if (!tplItem || !tpl) return; applyTemplateValues(tplItem, pickFor(tplItem, looks)); setLookLine(null); setTpl({ ...tpl, touched: [], basePick: pickFor(tplItem, looks) ?? tpl.basePick }); }
  /** A template_* answer (quote, request check or Create): one plain inline line; a choice that cannot be used as it is is dropped (the text stays) so the person starts again from the gallery. */
  function templateFailed(code: string, message?: string) {
    const e = templateErrorLine(code, message, t);
    if (!e) return false;
    setStage({ k: "form" }); setSending(false); setHint({ text: e.text });
    if (e.clear) { removeTemplate(true); if (code === "template_version_old" || code === "template_unknown") void getCapabilities().then((x) => { if (x) gotFresh(x); }); }
    return true;
  }
  const templateFailedRef = useRef(templateFailed); templateFailedRef.current = templateFailed;
  const qsTplError = qs.templateError?.code;
  useEffect(() => { if (tplItem && qs.templateError) templateFailedRef.current(qs.templateError.code, qs.templateError.message); }, [qsTplError]); // eslint-disable-line react-hooks/exhaustive-deps
  const choosePickT = (next: LookChoice) => {
    if (tplItem && tpl) { touch(...touchedFromPick(tplItem, tpl.basePick, next)); setLookLine(null); set({ pick: next }); }   // inside a template the look is not remembered as the person's own default
    else choosePick(next);
  };

  // the status of the grid, the strip and the Create button all read the same list; what is removed leaves for good when the Undo window ends
  const commitRemoval = useCallback((ids: string[]) => {
    for (const id of ids) {
      if (id.startsWith("p:")) removePhoto(id.slice(2));
      else if (id.startsWith("l:")) removeLib(id.slice(2));
      else { const ck = prep.clipKeyOf(id), wk = prep.wholeKeyOf(id); if (ck) clips.uploader?.remove(ck); if (wk) wholeRef.current.remove(wk); prep.remove(id); }   // a whole video: its upload stops and the copy the server holds for this draft goes
    }
    setOrder((o) => o.filter((x) => !ids.includes(x)));
    setHidden((h) => { const n = new Set(h); ids.forEach((x) => n.delete(x)); return n; });
  }, [prep, clips.uploader]); // eslint-disable-line react-hooks/exhaustive-deps
  const commitRef = useRef(commitRemoval); commitRef.current = commitRemoval;
  function settleUndo() { window.clearTimeout(undoTimer.current); setUndo((u) => { if (u) commitRef.current(u.ids); return null; }); }
  function removeIds(ids: string[]) {
    if (!ids.length) return;
    if (undo) commitRef.current(undo.ids);   // an earlier batch is final the moment another one starts
    window.clearTimeout(undoTimer.current);
    setHidden((h) => removeBatch(h, ids));
    setUndo({ ids });
    setAnnounce(t("cx.removed.a11y", { n: ids.length }));
    undoTimer.current = window.setTimeout(settleUndo, UNDO_MS);
  }
  function undoRemoval() {
    if (!undo) return;
    window.clearTimeout(undoTimer.current);
    setHidden((h) => undoBatch(h, undo.ids));
    setAnnounce(t("cx.restored.a11y", { n: undo.ids.length }));
    setUndo(null);
  }
  useEffect(() => () => window.clearTimeout(undoTimer.current), []);

  // ---- adding: the file chooser, a drop anywhere on the page, a paste. Photos and videos go the same way (no question), in the order they came.
  /** R269: a video is read by AI services as soon as it is added, so the first one asks the AI data consent (once). "Not now": the videos are left out, the photos still go in. */
  function addFiles(all: File[]) {
    if (!all.length) return;
    // R371: ONE attach control: photos, videos and a presentation come through the same door and are routed by type
    const plan = planFiles(all, live ? c.deck : undefined, { attached: attachedN, deckActive, docActive: docState.k !== "idle" }, docCaps);
    if (plan.k === "doc") {   // R408: a text: never a question; the photos of the same selection go in as usual
      setMixed(null); setPasted(null); setDocPreview(null);
      setHint(plan.replaced ? { text: t("deck.doc.replaced", { name: plan.file.name }), soft: true, calm: true } : null); setAnnounce(t("deck.doc.a11y_attached", { name: plan.file.name }));
      setLink(null); void docs.begin(plan.file); readPreview(plan.file);
      if (plan.media.length) addMedia(plan.media);
      return;
    }
    if (plan.k === "doc_blocked_by_deck") { setHint({ text: t("deck.doc.with_deck"), soft: true }); setAnnounce(t("deck.doc.with_deck")); return; }
    if (plan.k === "deck") { setMixed(null); setHint(plan.replaced ? { text: t("deck.one_deck_replaced", { name: plan.file.name }), soft: true, calm: true } : null); setAnnounce(t("deck.one_deck_recognised.a11y", { name: plan.file.name })); void deck.begin(plan.file); return; }
    if (plan.k === "ask") { setHint(null); setMixed({ file: plan.file, media: plan.media }); setAnnounce(t("deck.one_mixed", { n: plan.media.length })); return; }
    if (plan.k === "blocked_by_media") { setHint({ text: t("deck.one_deck_needs_empty"), soft: true }); setAnnounce(t("deck.one_deck_needs_empty")); return; }
    if (plan.k === "deck_blocks_media") { setHint({ text: t("deck.one_media_with_deck"), soft: true }); setAnnounce(t("deck.one_media_with_deck")); return; }
    addMedia(plan.files);
  }
  /** The first part of a plain text file, for the chip's preview (read in the browser, never uploaded for this). Word and PDF have none. */
  function readPreview(file: File) {
    setDocPreview(null);
    if (!/\.(txt|md)$/i.test(file.name)) return;
    void file.slice(0, 4096).text().then((x) => setDocPreview(x)).catch(() => undefined);
  }
  /** R407: a paste longer than the server's threshold becomes an attached text (the box keeps the person's own words, short for their own instruction). */
  function onPasteText(e: React.ClipboardEvent<HTMLTextAreaElement>) {
    const text = e.clipboardData?.getData("text/plain") ?? "";
    if (!text || e.clipboardData.files?.length) return;
    const pastedUrl = webCaps && !deckActive ? soleUrl(text) : null;   // R475: a link pasted on its own becomes the page chip; the box keeps the person's own words
    if (pastedUrl) { e.preventDefault(); attachLink(pastedUrl); return; }
    if (!shouldConvertPaste(text, c.paste_to_file ?? DEFAULT_PASTE_TO_FILE, !!docCaps)) return;
    e.preventDefault();
    const el = e.currentTarget;
    const rest = afterPaste(el.value, el.selectionStart ?? el.value.length, el.selectionEnd ?? el.value.length);
    if (rest !== el.value) set({ text: rest });
    attachPasted(text);
    setAnnounce(t("deck.doc.pasted", { n: text.length.toLocaleString(), c: text.length }));
  }
  /** R475: read the page of a pasted link (the server fetches it; nothing is charged) and show it as the chip. A second link, or a text, replaces it: one source text per video. */
  function attachLink(url: string) {
    const replaced = docState.k !== "idle";
    setMixed(null); setMixedDoc(false); setDocScript(false); setDocPreview(null); setPasted(null); setLink({ url, source: null });
    setAnnounce(t("deck.link.a11y_reading", { site: hostOf(url) }));
    setHint(replaced ? { text: t("deck.link.replaced"), soft: true, calm: true } : null);
    void docs.beginLink(hostOf(url), async () => {
      const r = await readLink(url);
      if (r.ok) {   // the quiet line about how the page is used appears only once the page is really there (never under a refusal)
        setLink((cur) => (cur && cur.url === url ? { url, source: r.value.source } : cur)); setAnnounce(t("deck.link.a11y_ready", { title: r.value.source.title || r.value.source.site }));
        setHint({ text: t("deck.link.hint"), soft: true, calm: true });
      } else setHint(null);
      return r;
    });
  }
  function attachPasted(text: string) {
    setLink(null);
    setMixed(null); setDocPreview(null); setPasted({ text });
    setHint(docState.k !== "idle" ? { text: t("deck.doc.replaced", { name: t("deck.doc.pasted", { n: text.length.toLocaleString(), c: text.length }) }), soft: true, calm: true } : { text: t("deck.doc.pasted_hint"), soft: true, calm: true });
    void docs.begin(pastedFile(text));
  }
  function removeDoc() { const wasLink = !!link; docs.cancel(); setPasted(null); setDocPreview(null); setDocScript(false); setMixedDoc(false); setLink(null); if (wasLink) area.current?.focus(); }   // (the chip's own remove button is gone with it: focus returns to the box)
  function docToSlides() { if (docReady && docReady.slides > 0) { deck.adopt(docReady.id, docReady.name, docReady); removeDoc(); } }
  /** The one question when a PDF reads as slides and photos are attached (R404 2.3): the presentation, the photos, or the text as the script with the photos as pictures. */
  function resolveMixedDoc(choice: "deck" | "media" | "script") {
    setMixedDoc(false);
    if (choice === "script") { setDocScript(true); return; }
    if (choice === "media") { removeDoc(); return; }
    if (docReady) { removeIds(shown.map((i) => i.id)); deck.adopt(docReady.id, docReady.name, docReady); removeDoc(); }
  }
  /** The person chose: the presentation alone, or the photos and videos. */
  function resolveMixed(useDeck: boolean) {
    const m = mixed; setMixed(null); if (!m) return;
    if (useDeck) { setAnnounce(t("deck.one_deck_recognised.a11y", { name: m.file.name })); void deck.begin(m.file); } else addMedia(m.media);
  }
  function addMedia(list: File[]) {
    if (!list.length) return;
    if (vcaps && !aiConsent.isGranted && list.some((x) => looksLikeVideo(x))) {
      void requestAiConsent().then((ok) => { const keep = ok ? list : list.filter((x) => !looksLikeVideo(x)); void askBeforeUpload(keep).then(() => addNowRef.current(keep)); });
      return;
    }
    void askBeforeUpload(list).then(() => addFilesNow(list));   // R351: the first upload with time or place data asks about them (once)
  }
  function addFilesNow(list: File[]) {
    if (!list.length) return;
    const r = intake(list, { room, cap: photoMax, technicalMax: DEFAULT_MAX_PHOTOS, videos: !!vcaps });
    let vroom = vcaps && gateV ? videoRoom({ wholeFile: vcaps.whole.wholeFile, gateOpen: gateV.open, gateReason: gateV.open ? undefined : gateV.reason, clipRoom, room }) : 0, blockedVideos = false;   // R315: with whole files the day's clips do not hold a video back
    const ids: string[] = [], next: Record<string, string> = {};
    let np = 0, nv = 0;
    for (const p of r.picks) {
      if (p.kind === "photo") {
        const k = photos.queue.add([p.file])[0];
        const u = URL.createObjectURL(p.file); urls.current.push(u); next[k] = u;
        ids.push(`p:${k}`); np++;
      } else if (vroom > 0) { ids.push(prep.add([p.file])[0]); vroom--; nv++; } else blockedVideos = true;
    }
    if (Object.keys(next).length) setPreviews((q) => ({ ...q, ...next }));
    if (ids.length) { setOrder((o) => [...o, ...ids]); setAnnounce(t("cx.added.a11y", { counter: [np ? t("cx.count.photos", { n: np }) : "", nv ? t("cx.count.videos", { n: nv }) : ""].filter(Boolean).join(", ") })); }
    if (r.note) {
      const plan = (wallet?.plans ?? c.plans)?.plan?.name ?? "";
      setHint({ text: r.note.kind === "plan" ? t("cx.cap.plan", { plan, max: r.note.cap }) : t("cx.cap.added", { added: r.note.added, max: r.note.cap }), soft: true, calm: true });
    } else if (blockedVideos && gateV && !gateV.open) setHint({ text: t(gateV.reason === "paused" ? "create.clip_locked_paused" : gateV.reason === "quota" ? "create.clip_locked_quota" : "create.clip_locked_plan", { plan: nameOfPlan(gateV.plan) ?? gateV.plan ?? "" }), soft: true });
    else if (blockedVideos) setHint({ text: t("create.clip_locked_quota", { plan: "" }), soft: true });
  }
  const addRef = useRef(addFiles); addRef.current = addFiles;
  const addNowRef = useRef(addFilesNow); addNowRef.current = addFilesNow;
  /** A My media item leaves this video (a video's prepared cut stops being asked for). */
  function removeLib(id: string) { lib.preparer?.forget(id); setLibPicks((x) => x.filter((y) => y.id !== id)); }
  function removePhoto(key: string) { photos.queue.remove(key); const u = previews[key]; if (u) { URL.revokeObjectURL(u); setPreviews((p) => { const { [key]: _x, ...rest } = p; return rest; }); } }
  /** A picked My media video is made ready by the server at once, with its first seconds and the sound switch as it is now. */
  function prepareLib(p: LibPick) { if (p.kind === "video" && !p.legacy && !ridesWhole(p)) lib.preparer?.prepare(p.id, libChoice(p), p.duration); }
  function useLibrary(picked: Photo[]) {
    setPicker(false);
    const fresh = picked.filter((p) => !libPicks.some((x) => x.id === p.id)).slice(0, room);
    const adds = fresh.map((p): LibPick => ({ id: p.id, thumb_url: p.thumb_url, ...(isVideo(p) ? { kind: "video" as const, duration: p.duration, ...(typeof p.hasAudio === "boolean" ? { hasAudio: p.hasAudio } : {}), ...(!p.original ? { legacy: true } : {}) } : {}) }));
    setLibPicks((x) => [...x, ...adds]); setOrder((o) => [...o, ...adds.map((p) => `l:${p.id}`)]);
    adds.forEach(prepareLib);
    if (fresh.length < picked.length) setHint({ text: t("cx.cap.added", { added: fresh.length, max: photoMax }), soft: true, calm: true });
  }
  function changeSound(on: boolean) {
    setSoundOn(on); soundRef.current = on;
    clips.uploader?.setSound(on);   // clips already added are sent again with the other choice
    libPicks.forEach((p) => { if (p.kind === "video" && !p.legacy && !ridesWhole(p)) lib.preparer?.prepare(p.id, libChoice(p, on), p.duration); });   // a whole video carries its sound choice in the request: nothing to send again
  }
  /** Try again: every item that failed and can be tried again. */
  function retryAll() {
    photos.queue.retryFailed();
    for (const k of prep.keys()) { const ck = prep.clipKeyOf(k), wk = prep.wholeKeyOf(k); if (wk) whole.retry(wk); else if (ck) clips.uploader?.retry(ck); else prep.retry(k); }   // a whole video carries on from its next missing part
    libPicks.forEach((p) => lib.preparer?.retry(p.id));
  }
  useEffect(() => {   // My media videos that came from "Make a video" in My media start preparing as soon as the server's address is known
    if (!lib.preparer) return;
    libPicks.forEach((p) => { if (p.kind === "video" && !p.legacy && !lib.clips[p.id]) prepareLib(p); });
  }, [lib.preparer, libPicks]); // eslint-disable-line react-hooks/exhaustive-deps

  // a drop anywhere on the page, a paste of pictures (from anywhere on the page)
  useEffect(() => {
    let depth = 0;
    const on = (e: DragEvent) => dragHasFiles(e.dataTransfer);
    const enter = (e: DragEvent) => { if (!on(e)) return; depth++; setDragging(true); };
    const over = (e: DragEvent) => { if (on(e)) e.preventDefault(); };
    const leave = (e: DragEvent) => { if (!on(e)) return; depth = Math.max(0, depth - 1); if (depth === 0) setDragging(false); };
    const drop = (e: DragEvent) => { if (!on(e)) return; e.preventDefault(); depth = 0; setDragging(false); void filesFromDrop(e.dataTransfer, 1000).then((l) => addRef.current(l)); };
    const paste = (e: ClipboardEvent) => { const l = pastedFiles(e.clipboardData); if (l.length) { e.preventDefault(); addRef.current(l); } };
    window.addEventListener("dragenter", enter); window.addEventListener("dragover", over); window.addEventListener("dragleave", leave); window.addEventListener("drop", drop); window.addEventListener("paste", paste);
    return () => { window.removeEventListener("dragenter", enter); window.removeEventListener("dragover", over); window.removeEventListener("dragleave", leave); window.removeEventListener("drop", drop); window.removeEventListener("paste", paste); };
  }, []);

  // the tab asks before it closes only while something is going up or a Create is in flight (never otherwise, and never a question about uploading itself)
  const busyTab = flying || queued || sending;
  // R368: the server may have started the video even when this page did not move on: after 45 s of "Starting…" say so and offer the list
  const [slowStart, setSlowStart] = useState(false);
  useEffect(() => {
    if (!sending) { setSlowStart(false); return; }
    const h = setTimeout(() => setSlowStart(true), START_SLOW_MS);
    return () => clearTimeout(h);
  }, [sending]);
  useEffect(() => {
    if (!busyTab) return;
    return addLeaveGuard();
  }, [busyTab]);
  // R315: a whole video that cannot be used says why in ONE plain line under the prompt, once (its size or length and the most we take, or the server's own sentence); a lost connection says nothing: the tile and Try again do
  const wholeSaid = useRef(new Set<string>());
  useEffect(() => {
    for (const w of wholeShown) {
      if (w.stage !== "failed") { wholeSaid.current.delete(w.key); continue; }
      if (wholeSaid.current.has(w.key)) continue;
      wholeSaid.current.add(w.key);
      const line = vcaps ? wholeFailureLine(w.failure, { bytes: w.bytes, duration: w.duration }, vcaps.whole, t) : null;
      if (line) setHint({ text: line });
    }
  }, [whole.list]); // eslint-disable-line react-hooks/exhaustive-deps
  const [online, setOnline] = useState(() => typeof navigator === "undefined" || navigator.onLine !== false);
  useEffect(() => { const up = () => setOnline(true), down = () => setOnline(false); window.addEventListener("online", up); window.addEventListener("offline", down); return () => { window.removeEventListener("online", up); window.removeEventListener("offline", down); }; }, []);

  // ---- dictation (only where the browser has it)
  const canDictate = useMemo(() => dictationSupported(), []);
  const useBetter = better && betterAvailable(caps?.dictation) && recordingSupported();
  const buzz = (ms: number) => { try { navigator.vibrate?.(ms); } catch { /* not on this device */ } };   // a subtle tick where the browser has haptics
  function cancelVoice() {
    if (voice === "better") bh.current?.cancel();
    else { dict.current?.stop(); setForm((x) => (x ? { ...x, text: voiceBase.current } : x)); }
    setListening(false); setWorking(false); fbDispatch({ type: "cancel" }); setAnnounce(t("create.voice_cancelled_a11y")); area.current?.focus();
  }
  async function toggleDictation() {
    if (working) return;
    if (listening) { dict.current?.stop(); return; }
    setMicError(null); setMicNote(null);
    if (asking.current) return;
    const wantBetter = useBetter && (aiConsent.isGranted || (await askConsent()));   // R269: Better dictation sends the recording to a speech provider: ask first (once). Not now: the browser's own dictation is used
    voiceBase.current = textNow.current; fbDispatch({ type: "request" }); meter.current.reset();
    if (wantBetter && caps?.dictation) {
      const dc = caps.dictation, limitS = effectiveLimitS(dc.maxClipSeconds, dc.secondsLeft);
      setListening(true); setVoice("better");
      const h = await startBetter({
        lang: speechLang(locale), languages: [locale === "es" ? "es" : "en"], getText: () => textNow.current,
        setText: (text) => setForm((x) => (x ? { ...x, text } : x)), maxLength: promptMax, maxSeconds: limitS || dc.maxClipSeconds, maxBytes: dc.maxClipBytes,
        onLevel: (l) => meter.current.push(l),
        onWorking: () => { setListening(false); setWorking(true); fbDispatch({ type: "stop", nowMs: Date.now() }); fbDispatch({ type: "retry", nowMs: Date.now() }); },
        onRetryable: (kind) => { fbDispatch({ type: "fail", kind }); buzz(20); },
        onResult: (r) => {
          setWorking(false); setListening(false); dict.current = null; bh.current = null;
          if (r.kind === "consent") aiConsentRefused();   // R269: the server wants the consent: the next use asks (the words the browser heard stay)
          if (r.denied) { setMicError("denied"); fbDispatch({ type: "denied" }); }
          else if (r.cancelled) fbDispatch({ type: "cancel" });
          else if (r.id) { dictIds.current.add(r.id); fbDispatch({ type: "ok" }); setInserted(true); setTimeout(() => setInserted(false), 1300); buzz(10); if (r.limit) setMicNote(t("create.better_limit")); }
          else { fbDispatch({ type: "cancel" }); const k = r.kind ? betterErrorKey(r.kind) : null; setMicNote(r.limit ? t("create.better_limit") : k ? t(k) : null); }
          area.current?.focus();
          if (r.kind === "quota" || r.kind === "plan" || r.kind === "paused") void getCapabilities().then((x) => { if (x) gotFresh(x); });
        },
      });
      if (h) { dict.current = h; bh.current = h; fbDispatch({ type: "granted", nowMs: Date.now(), limitS: limitS || dc.maxClipSeconds }); buzz(10); } else { setListening(false); fbDispatch({ type: "denied" }); }
      return;
    }
    setVoice("native");
    const d = startDictation({
      lang: speechLang(locale),
      getText: () => textNow.current,
      setText: (text) => setForm((x) => (x ? { ...x, text } : x)),
      maxLength: promptMax,
      onEnd: (why) => { setListening(false); fbDispatch({ type: "cancel" }); if (why === "denied") setMicError("denied"); else if (why === "language") setMicError("language"); area.current?.focus(); },
    });
    if (d) { dict.current = d; setListening(true); fbDispatch({ type: "granted", nowMs: Date.now(), limitS: 300 }); buzz(10); } else { setMicError("denied"); fbDispatch({ type: "denied" }); }
  }

  // ---- price, time and fit: the server's quote when it offers one (debounced, the last good value stays, a silent fallback to the local rule unless the server requires the quote)
  const quoteOn = !!c.quote && live && !ready && tplBlock?.kind !== "slot";   // R398: a template still missing its recording or photos asks nothing yet ("Nothing is charged until then")
  const autoOn = autoSelected(autoOffered(c, quoteOn), autoPick, attachedN);   // R283: Auto is the default once something is attached, where the server offers it
  const askedText = f?.text ?? "";
  useEffect(() => { setScriptAnswer("auto"); }, [askedText]);   // slice 7: an answer belongs to the text it was given for
  const scriptField = scriptAnswer !== "auto" ? { script_mode: scriptAnswer } : {};   // sent with the review, the quote and Create only once answered
  const baseMinutes = f ? (ready ? deckMinutes(ready, picked) : f.minutes) : 1;
  const minutes = autoMinutes(autoOn, qs.quote, baseMinutes);   // Auto: the server's number (the last good one stays while a new one is on its way)
  const localCredits = f ? (ready ? deckCredits(ready, picked, f.resolution, c) : creditsFor(minutes, f.resolution, c)) : 1;
  const declaredPhotos = shown.filter((i) => i.kind === "photo" && i.status !== "ready" && i.status !== "failed").length;
  const declaredVideos = shown.filter((i) => i.kind === "video" && i.source === "device" && i.status !== "ready" && i.status !== "failed").map((i) => i.duration ?? vcaps?.usedSeconds ?? 15);
  const xr: ExtraRequest = v2 ? extraRequest(extra, { hasVideo: hasVideos, sketch: sketchOn }) : {};
  const polishCtx = { hasVideo: hasVideos, soundOn, available: caps?.voice_polish?.available === true, tightenAvailable: caps?.voice_polish?.tighten?.available === true };   // R378: "Polish my voice": free, own recording with its sound only
  const polishOffered = polishShown(polishCtx);
  const tightenOffered = tightenShown(extra.polish === true, polishCtx);   // R388: the sub-switch, only while Polish is on and the server lists it
  const polishField = { ...polishRequest(extra.polish === true, polishCtx), ...tightenRequest(extra.polish === true, extra.tighten === true, polishCtx) };   // `voice_polish: "on"` only when chosen; the same in the current Create and in the v2 sheet
  // R476 / R477 (docs/VOICE_MUSIC_PICKER.md): the Voice and Mood rows of the sheet. The voice list is for the narration language chosen in the form, else for the language the app is shown in
  const soundLang = voiceLanguage(f?.language, locale);
  const soundCtx = { caps: v2 ? caps?.sound : undefined, language: soundLang, musicOff: extra.music === "off" };
  const soundField = soundRequest(extra, soundCtx);   // `voice`, `music_mood`, `music_track`: only a choice that is not the default, never while Music is Off
  const softenCtx = { hasVideo: hasVideos, available: caps?.soften?.available === true };   // R392: "Soften skin": Experimental, free, own recording only
  const softenOffered = softenShown(softenCtx);
  const softenField = softenRequest(extra.soften === true, softenCtx);   // `soften: "on"` only when chosen
  const motionOffered = v2 && caps?.motion_style?.available === true;   // R341: `Motion: Calm / Dynamic`, only where the server offers it; the device's reduced-motion setting sends `reduced_motion` (a calm video)
  const motionField = motionRequest(extra, { available: motionOffered });
  const styleOffered = v2 && caps?.visual_style?.available === true;   // R426: `Style: Auto / Editorial / Documentary / Social`, only where the server offers it; a named style is sent (and bound into the price token), the device's reduced motion goes along
  const styleField = styleRequest(extra, { available: styleOffered });
  const editFields: { cutout?: "key" | "person"; layout?: "split"; voice_polish?: "on"; voice_polish_tighten?: "on"; soften?: "on"; motion_style?: "dynamic"; visual_style?: string; reduced_motion?: true } = { ...(xr.cutout ? { cutout: xr.cutout } : {}), ...(xr.layout ? { layout: xr.layout } : {}), ...polishField, ...softenField, ...motionField, ...styleField };   // R364: the typed `cutout` / `layout` (only what the person chose); R378: `voice_polish`
  const quoteInput = () => ({ minutes: baseMinutes, resolution: f!.resolution, auto: autoOn, prompt: askedText, media: readyPhotoIds, library: libraryAll(), clips: readyClipIds, declaredPhotos, declaredVideos, ...editFields, ...docDocs });   // R408: the attached text rides in the quote as the typed `documents` field   // a whole video still on its way is declared with its REAL length (it is in `shown` with it)
  const quoteBodyNow = (): Record<string, unknown> => ({ ...quoteBodyBase(), ...backdropRequest(bg, c.backdrop), ...scriptField });   // R485: a creator's own background picture is priced as one attached picture: the price check must see it
  const quoteBodyBase = (): Record<string, unknown> => (tplItem && tpl ? shape({ ...touchedFields(options(), tplItem, tpl.touched), ...quoteBody(quoteInput()) }) : quoteBody(quoteInput()));   // R398: a template quote carries the touched settings (aspect, subtitles ...) like Create, so the price token matches
  const qKey = [backdropKey(bg, c.backdrop), activeDoc ? `doc:${activeDoc.id}:${docMode}:${askedText.trim()}` : "", autoOn ? `auto:${askedText.trim()}` : baseMinutes, f?.resolution, readyPhotoIds.join(","), libraryAll().map((e) => JSON.stringify(e)).join(","), readyClipIds.join(","), declaredPhotos, declaredVideos.join(","), editFields.cutout ?? "", editFields.layout ?? "", editFields.voice_polish ?? "", editFields.voice_polish_tighten ?? "", editFields.soften ?? "", editFields.motion_style ?? "", editFields.visual_style ?? "", scriptAnswer, ...(tplItem && tpl ? [JSON.stringify(templateObject(tplItem, tpl.touched))] : [])].join("|");
  useEffect(() => {
    if (!quoteOn || !f) return;
    qc.ask(quoteBodyNow());
  }, [quoteOn, qKey]); // eslint-disable-line react-hooks/exhaustive-deps
  // R340: no number is shown or sent before the first review. `credits` below is only the DECK's own known price; a normal video gets its credits from the review (stage "confirm").
  const credits = localCredits;
  const quote = quoteOn ? qs.quote : null;
  const enough = ready ? (wallet ? wallet.unlimited || wallet.balance >= credits : true) : true;   // R340: the review decides for a normal video (needs_credits)
  const advice = f ? fourKAdvice(f, c) : null;
  const limit = f ? overPlatformLimit({ ...f, minutes }, c) : null;
  const platform = f ? platformOf(c, f.platform) : undefined;
  const capacity = photoCapacity(minutes);
  const looks = c.looks;
  const lh = f && looks && !ready ? lookHints(f.pick, looks, minutes * 60, f.aspect) : null;
  const lookName = looks ? optionOf(looks, pick.look)?.label ?? "" : "";
  const longer = lh ? presetFor(Math.max(lh.minSeconds ?? 0, lh.conversationSeconds ?? 0), c.lengths.presets, c.limits?.planMaxSeconds) : null;
  const gate = walletRead ? createLock(wallet, c.plans) : null;
  const nameOfPlan = (id: string | null) => planName(wallet?.plans ?? c.plans, id);
  const planMaxMin = c.limits?.planMaxSeconds != null ? c.limits.planMaxSeconds / 60 : null;
  // more attached than fits the chosen length: ONE calm line with the length that holds it all (the server's capacity; without a quote only the photos' own rule)
  const fit = ready ? null : quote ? fitLine(quote.capacity, c.lengths.presets, planMaxMin) : videoCount === 0 && totalPhotos > capacity ? { suggested: minutesForPhotos(totalPhotos, c) } : null;
  const etaLine = quote ? etaWords(quote.etaHigh, t) : null;   // from the upper end of the estimate, nothing under 3 minutes (spec 3.9)
  const issue = quote && quote.issues.length ? quote.issues[0] : null;   // a plan limit, in the server's own words (spec 3.11)

  // Create sits at the end of the tool row. When the row cannot hold the tools and Create (large text, zoom, a narrow window) Create moves to a row of its own, full width:
  // the layout the brief keeps as the fallback. Measured, not guessed: class off, does Create wrap? class on if so. Synchronous, so nothing flashes.
  useLayoutEffect(() => {
    const row = toolRow.current; if (!row) return;
    const measure = () => {
      const go = row.querySelector<HTMLElement>(".compose-go"), cl = row.querySelector<HTMLElement>(".tool-cluster"); if (!go || !cl) return;
      row.classList.remove("is-stacked");
      const say = row.querySelector<HTMLElement>(".tool-listening");
      row.classList.toggle("is-stacked", go.getBoundingClientRect().top > cl.getBoundingClientRect().top + 8 || (!!say && say.scrollWidth > say.clientWidth + 1));
    };
    measure();
    if (typeof ResizeObserver === "undefined") return;
    const ro = new ResizeObserver(measure); ro.observe(row.parentElement ?? row);
    return () => ro.disconnect();
  }, [!!f && !!caps, locale, listening, credits, totalPhotos, deckActive, lockedNow]); // eslint-disable-line react-hooks/exhaustive-deps

  // ---- sending
  const options = (): Record<string, unknown> => ({ ...buildOptions(f!, c, live, lookCtx), ...(v2 ? extraRequest(extra, { hasVideo: hasVideos, sketch: sketchOn }) : {}), ...polishField, ...softenField, ...soundField, ...motionField, ...styleField, ...backdropRequest(bg, c.backdrop), ...scriptField });
  const optionsForCheck = () => shapeOptions(autoOn ? { ...options(), target_minutes: minutes } : options());   // the request check wants a number: Auto's, as the quote gave it
  /** The READY clips of the draft, as the request check and generate both carry them (`video_assets`). */
  const clipExtra = () => (ready ? {} : videoAssetsExtra(readyClipIds, DEFAULT_MAX_PHOTOS));
  async function generate(brief?: Record<string, string>, attempt = 0, reviewToken: string | null = null) {
    if (!f) return;
    setSending(true); setHint(null); setStage({ k: "form" });
    settleUndo();   // what was removed is gone for good the moment Create starts
    const text = f.text.trim();
    const { target_minutes: _len, ...rest } = options();
    const base = ready ? { ...rest, ...deckGenerateExtras(ready.id, picked) } : autoOn ? { ...rest, target_minutes: "auto" } : options();   // R283: Auto is resolved by the server, with the same function as the quote the token belongs to
    const token = reviewToken;   // R340: only the token of the review the person just saw ("This video will use N credits"); a price from before the review is never sent
    const sent = { ...shape({ ...base, ...(ready ? {} : { ...mediaExtras(readyPhotoIds, libraryAll(), photos.queue.metaById()), ...prepareAfterCreate(vcaps?.prepareAfterCreate === true, libraryAll()), ...clipExtra() }), ...dictIds.current.extra(), ...docDocs, ...(token ? { price_token: token } : {}) }), ...scriptField };   // R398: with a template only the touched settings stay, plus `template`   // (slice 7: the answer to the question always goes, it is the creator's, not a setting)
    const key = requestKey(text, sent, brief);
    if (req.current.key !== key) req.current = { key, id: newRequestId() };   // same request, same id: a retry cannot bill twice
    try {
      const r = await startGeneration(text, req.current.id, { ...sent, ...(brief ? { brief } : {}) });
      if (!r.ok) {
        // 409 price_changed: nothing was charged or started (and no row exists). R340: review again by itself and show the new number in the same confirmation; never an error line, never a stuck button.
        if (r.kind === "price_changed" && r.credits != null) {
          setSending(false);
          if (rereviews.current < 2) { rereviews.current += 1; await rereview(); return; }
          setHint({ text: t("gen.start_error") });
          return;
        }
        // 409 video_preparing / video_not_prepared: a My media video's cut was not ready (or was never asked for). Ask for each cut again, wait until it is ready, send the same request once more.
        if (!ready && r.kind === "invalid" && (r.code === "video_preparing" || r.code === "video_not_prepared") && libShown.some((p) => p.kind === "video" && !p.legacy && !ridesWhole(p)) && lib.preparer && attempt < 2) {
          setHint({ text: t("create.lib_preparing"), soft: true });
          libShown.forEach(prepareLib);
          const fine = await lib.preparer.reprepare(libShown.filter((p) => p.kind === "video" && !p.legacy && !ridesWhole(p)).map((p) => p.id));
          if (fine) return generate(brief, attempt + 1, reviewToken);
          setSending(false); setHint({ text: t("create.lib_not_ready") });
          return;
        }
        setSending(false);
        if (r.kind === "invalid" && templateFailed(r.code ?? "", r.message)) return;   // R398: template_* (400): one plain line, inline
        if (r.kind === "consent") { aiConsentRefused(); setHint({ text: r.message }); return; }   // R269: 403 ai_consent_required: never a sign-out; the next Create shows the sheet
        if (ready && r.kind === "invalid" && r.code?.startsWith("deck_") && r.code !== "deck_not_ready") { deck.reportError(r.code, ready.name); return; }
        if (activeDoc && r.kind === "invalid" && r.code && (r.code.startsWith("doc_") || r.code === "deck_missing" || r.code === "deck_corrupt" || r.code === "deck_encrypted")) { docs.reportError(r.code, activeDoc.name); return; }   // R408: the text could not be used: its own chip says why, nothing was charged
        if (r.kind === "blocked" || r.kind === "paused") setStage({ k: "stop", kind: r.kind, message: r.message });
        else setHint({ text: r.message, credits: r.kind === "credits" });   // a plan refusal (403 plan_*, 429 free_budget_spent) is the server's own sentence, shown here; the draft stays as it is
        return;
      }
      dictIds.current.clear();   // those dictations now belong to this video
      if (!ready) saveChoices(f);
      rememberPrompt(r.videoId, text);   // the video page shows the sentence that made it
            try { sessionStorage.removeItem(MEDIA_SELECTION); } catch { /* private mode */ }   // the photos were used: My media starts clean
      allowLeave();   // R368: the video is started; no "Leave site?" guard may stand in the way of this move (a Cancel there left the card on "Starting your video…" for good)
      location.assign(`${APP_PATHS.videos}?started=1`);
    } catch (e) {
      console.error(e);
      setSending(false); setHint({ text: t("gen.start_error") });
    }
  }

  /** One consent question at a time from this page (a second tap while the sheet is coming up does nothing). */
  const asking = useRef(false);
  async function askConsent(): Promise<boolean> {
    if (asking.current) return false;
    asking.current = true;
    try { return await requestAiConsent(); } finally { asking.current = false; }
  }
  /** The tap on Create. With media and an empty prompt it makes a video (the server writes the neutral request). While uploads are still going it waits for them by itself (never a question), and the tab stays open. */
  async function submit(e?: React.FormEvent) {
    e?.preventDefault();
    if (!f || sending || queued || stage.k !== "form" || busyDeck || listening) return;
    if (tplItem && tplBlock) {   // R398: an unreplaced [placeholder] or a missing required slot stops Create with one inline line (never a modal) and moves to what is needed
      setHint({ text: blockLine(tplBlock, t), soft: true });
      if (tplBlock.kind === "placeholder") { area.current?.focus(); const r = nextBlank(f.text, tplItem.scaffold, 0); if (r) area.current?.setSelectionRange(r.start, r.end); }
      else setTimeout(() => document.querySelector<HTMLElement>(`[data-testid="tpl-slot-${tplBlock.slot.id}"]`)?.focus(), 0);
      return;
    }
    const text = f.text.trim();
    if (!ready && !activeDoc && !hasWords(text, shown)) { setHint({ text: t("create.need_text"), soft: true }); area.current?.focus(); return; }   // the inactive Create stays tappable: it says what is missing
    if (!ready && !activeDoc && attachedN === 0 && text.length < 15) { setHint({ text: t("gen.more_detail") }); area.current?.focus(); return; }
    if (!ready && wholeStops()) return;
    if (!aiConsent.isGranted && !(await askConsent())) return;   // R269: the first Create asks permission to send the request to AI services (once). Not now: nothing is sent, Create stays as it is and asks again next time
    if (flying) { setHint(null); setQueued(true); return; }
    await proceed();
  }
  /** R315: a whole video that did not upload stops Create with one plain line: the recording is never left out silently. The person tries again or removes it. */
  function wholeStops(): boolean {
    if (!blocksCreate(wholeShown)) return false;
    const bad = wholeShown.find((w) => w.stage === "failed")!;
    const line = !bad.failure?.retry && vcaps ? wholeFailureLine(bad.failure, { bytes: bad.bytes, duration: bad.duration }, vcaps.whole, t) : null;   // one that cannot be tried again says why, then what to do
    setQueued(false); setHint({ text: line ? `${line} ${t("cx.wf.take_out")}` : t("cx.wf.failed") });
    return true;
  }
  // ---- R340: the credits come from the first review. `credits_for` asks the review (the request check) to price the request with the same body the quote takes; the answer carries the final credits and
  // the token Create accepts. Nothing about credits is shown or sent before this. A server that predates it answers without `credits`: Create then simply goes on, as it always could.
  const rereviews = useRef(0);
  const answersRef = useRef<Answer[]>([]);
  const reviewExtra = () => ({ ...briefExtra(), ...(quoteOn ? { credits_for: quoteBodyNow() } : {}), ...(tplItem && tpl ? { template: templateObject(tplItem, tpl.touched) } : {}) });
  /** Credits known (or not): show the confirmation, or go straight on when the server gave none. */
  function goOn(brief: Record<string, string> | undefined, credits?: ReviewCredits | null) {
    if (!credits) { void generate(brief); return; }
    if (credits.enough === false && !credits.unlimited) { setStage({ k: "short", needed: credits.credits, balance: credits.balance ?? 0 }); return; }
    setStage({ k: "confirm", credits, brief });
  }
  /** A request with no words (media only) has no request check: the credits are the quote of the moment, asked fresh at the tap. */
  async function confirmFromQuote() {
    if (!quoteOn) { await generate(); return; }
    setHint(null); setStage({ k: "checking" });
    const run = ++checkRun.current;
    try { await qc.flush(); } catch { /* no quote: Create goes on without a token */ }
    if (run !== checkRun.current) return;
    const st = qc.snapshot(), q = st.quote, token = tokenFor(st);
    if (!q || !token) { await generate(); return; }
    goOn(undefined, { credits: q.credits, baseCredits: q.credits, extra: null, balance: q.balance, enough: q.enough, unlimited: q.unlimited, token });
  }
  /** After a 409 (an old or inconsistent token): review again with the same words and answers, quietly, and show the new number. */
  async function rereview() {
    if (!f) return;
    const text = f.text.trim();
    if (!live || c.intake === false || !text) { qc.refresh(quoteBodyNow()); await confirmFromQuote(); return; }
    setStage({ k: "checking" });
    const run = ++checkRun.current;
    const out = await checkRequest(text, optionsForCheck(), answersRef.current, reviewExtra(), photoCount());
    if (run !== checkRun.current) return;
    followBrief(out, answersRef.current);
  }
  async function proceed() {
    if (!f) return;
    rereviews.current = 0;
    const text = f.text.trim();
    if (!ready && wholeStops()) return;
    if (ready) {
      if (!enough) { setHint({ text: t("create.not_enough", { needed: credits, balance: wallet?.balance ?? 0 }), credits: true }); return; }
      await generate(); return;   // the prompt is optional with a deck; the deck is checked on the server
    }
    if (attachedN > 0 && readyPhotoIds.length + readyClipIds.length + libraryAll().length === 0 && !text) { setHint({ text: t("cx.up.failed", { n: failedCount(shown) }) }); return; }   // everything failed and there are no words: nothing to make from
    if (!live || c.intake === false || !text) { await confirmFromQuote(); return; }
    setHint(null); setStage({ k: "checking" });
    const run = ++checkRun.current;
    briefNote.current = undefined; setUnderstood([]);
    answersRef.current = [];
    const out = await checkRequest(text, optionsForCheck(), [], reviewExtra(), photoCount());
    if (run !== checkRun.current) return;   // cancelled meanwhile: the form is already back, untouched
    followBrief(out, []);
  }
  const proceedRef = useRef(proceed); proceedRef.current = proceed;
  useEffect(() => { if (queued && !flying && stage.k === "form") { setQueued(false); void proceedRef.current(); } }, [queued, flying, stage.k]);
  /** Cancel while the request is being checked or waiting for the uploads: nothing was sent to be made yet, so the form simply comes back as it was. */
  function cancelCheck() { if (sending) return; if (queued) { setQueued(false); setTimeout(() => area.current?.focus(), 20); return; } if (stage.k !== "checking") return; checkRun.current++; setStage({ k: "form" }); setTimeout(() => area.current?.focus(), 20); }
  function followBrief(out: Awaited<ReturnType<typeof checkRequest>>, answers: Answer[]) {
    if (out.status === "template_error") { templateFailed(out.code, out.message); return; }   // R398
    if (out.status === "ok") { briefNote.current = out.note; setTplNote(noteLine(out.template)); }
    const lines = out.status === "ok" && out.credits && f ? usableLines(out.understood, f, c) : [];   // shown only with the confirmation: without it Create goes straight on and there is nothing to read them against
    setUnderstood(lines); if (lines.length) setAnnounce(spokenUnderstood(lines, t));
    if (out.status === "questions") { setOther(""); setStage({ k: "questions", questions: out.questions, i: 0, answers }); }
    else if (out.status === "ok") goOn(out.brief, out.credits);
    else if (out.status === "needs_credits") setStage({ k: "short", needed: out.needed, balance: out.balance });
    else setStage({ k: "stop", kind: out.status, message: out.message, suggestion: out.status === "not_supported" ? out.suggestion : undefined, reason: out.status === "not_supported" ? out.reason : undefined });
  }
  async function answer(a: Answer) {
    if (stage.k !== "questions" || !f) return;
    const answers = [...stage.answers, a];
    if (stage.i + 1 < stage.questions.length) { setOther(""); setStage({ ...stage, i: stage.i + 1, answers }); return; }
    await finish(answers);
  }
  async function finish(answers: Answer[]) {
    if (!f) return;
    setStage({ k: "checking" });
    const run = ++checkRun.current;
    answersRef.current = answers;
    const out = await checkRequest(f.text.trim(), optionsForCheck(), answers, reviewExtra(), photoCount());
    if (run !== checkRun.current) return;
    if (out.status === "ok") { briefNote.current = out.note; setTplNote(noteLine(out.template)); }
    if (out.status === "questions") void confirmFromQuote(); else followBrief(out, answers);   // asked enough: make it
  }

  /** The one offer ("Make it for TikTok (9:16)?"): Use changes the form (platform and shape only) and reviews again, so the number the person confirms is the one for the new shape. */
  const [offerRun, setOfferRun] = useState(0);
  function takeOffer(line: UnderstoodLine) {
    if (!f) return;
    const next = applyOffer(f, c, line.apply);
    if (!next) { setUnderstood((x) => x.filter((l) => l !== line)); return; }
    checkRun.current++; setUnderstood([]); touch("aspect", "platform"); setForm(next); setStage({ k: "form" }); setOfferRun((n) => n + 1);
  }
  useLayoutEffect(() => { if (offerRun) void proceedRef.current(); }, [offerRun]);
  /** Slice 7, the one question ("Use your text as written?"). As written: the length and the price follow the text, so the request is reviewed again and the card comes back with
   *  the new number and the line "Your text, as written (1 min 40 s)". Make a video about it: nothing changes in the price; the question goes and the countdown starts. */
  function answerScript(id: AskAnswer["id"]) {
    setScriptAnswer(id);
    if (id === "about") { setUnderstood((x) => x.filter((l) => !l.answers?.length)); return; }
    checkRun.current++; setUnderstood([]); setStage({ k: "form" }); setOfferRun((n) => n + 1);
  }   // after the form holds the new shape, before the page is drawn: the bar never flashes back

  // ---- screens
  if (!f || !caps) return <section className="page compose"><p className="muted" role="status"><Spinner /> {t("gen.loading")}</p></section>;
  if (gate) return <CreateLocked lock={gate} credits={wallet} />;   // R443: the same clear screen for every way into Create (header button, Make another, templates, editor links)

  const pv = pillValues(f, c, t("create.other_platform"));
  const lookLabel = (l: string) => t(`create.look_${l}`);
  const aspects = c.aspects.filter((a) => a.ready);
  // For: the platforms the server lists, then the shapes no platform starts with (Square, Portrait): the Format row of the Options sheet moved here, so a shape is chosen in ONE place
  const extraShapes = aspects.filter((a) => !c.platforms.some((p) => p.id !== "other" && p.aspect === a.id));
  const onShape = f.platform === "other" && extraShapes.some((a) => a.id === f.aspect);
  const forItems = [
    ...c.platforms.map((p) => ({ id: p.id, label: p.id === "other" ? t("create.other_platform") : p.label, checked: f.platform === p.id && !onShape })),
    ...extraShapes.map((a) => ({ id: `shape:${a.id}`, label: a.label, checked: onShape && f.aspect === a.id })),
  ];
  const forLabel = onShape ? shapeName(f.aspect, c) : pv.for;
  const lenRows = lengthMenu(c, f);
  const pillAuto = autoPill(autoOn && !ready, qs.quote);
  const lengthItems = [
    ...(ready ? [{ id: "suggested", label: t("deck.suggested_chip", { length: lengthLabel(ready.suggested_minutes) }), checked: picked === null }] : []),
    ...(!ready && autoOffered(c, quoteOn) ? [{ id: "auto", label: t("create.length_auto"), detail: autoOn && qs.quote?.auto ? <span className="vm-menu-price">{t("create.length_auto_menu", { length: autoLengthLabel(qs.quote.auto.minutes) })}</span> : undefined, checked: autoOn }] : []),
    ...lenRows.filter((r) => !ready || r.minutes !== ready.suggested_minutes).map((r) => ({ id: String(r.minutes), label: lengthLabel(r.minutes), detail: r.locked ? <PlanTag plan={nameOfPlan(r.locked.requires)} t={t} /> : !ready ? undefined : <span className="vm-menu-price">{t("create.credits", { n: deckCredits({ ...ready, suggested_minutes: r.minutes }, r.minutes, f.resolution, c) })}</span>, checked: ready ? picked === r.minutes : !autoOn && f.minutes === r.minutes, disabled: r.over || !!r.locked })),
  ];
  const lookItems = LOOKS.map((l) => ({ id: l, label: <span className="look-item"><i className={`swatch swatch-${l}`} aria-hidden="true" />{lookLabel(l)}</span>, checked: f.look === l }));
  const wm = c.watermark;
  const quality = qualityChoices(c, f);
  // ---- Create v2: what the chip says and what the sheet draws (R362 spec 5.1, 5.2)
  const dupes = v2 ? photos.items.filter((i) => i.state === "duplicate" && !hidden.has(`p:${i.key}`)).length : 0;
  const tileNow = looks ? tileOf(pick, looks) : "auto";
  const styleLabel = looks?.sketchStyles && (tileNow === "sketch" || tileNow === "mix") && pick.sketch_style ? looks.sketchStyles.options.find((x) => x.id === pick.sketch_style)?.label ?? null : null;
  const moreCredits = (resolutionOf(c, f.resolution)?.credits_multiplier ?? 1) > 1;
  const changed = changedCount({ captions: f.captions, coldOpen: f.coldOpen === true, language: f.language, watermarkChanged: !!f.watermark, fourK: moreCredits, soundOff: hasVideos && !soundOn, music: extra.music, cutout: extra.cutout, split: extra.split, polish: polishOffered && extra.polish === true, soften: softenOffered && extra.soften === true, colorsChanged: f.look !== "auto", brandOff: c.brand?.exists === true && f.brand === false, sound: soundChanged(extra, soundCtx) });
  const chipLength = ready ? lengthLabel(minutes) : pillAuto ? t(pillAuto.key, { length: autoLengthLabel(pillAuto.minutes ?? 0) }) : pv.length;
  const chipIn = { format: forLabel, length: chipLength, look: tileNow === "auto" ? null : t(`cx2.look.${tileNow}`), style: styleLabel };
  const changedShown = tplItem && tpl ? tpl.touched.length : changed;   // R398: with a template "N changed" counts what the PERSON changed, not what the template set
  const chipBase = tplItem ? chipLabel(tplItem, t) : chipText(chipParts({ ...chipIn, changed: 0 }, () => ""));
  const chipSummary = tplItem ? chipText([chipLabel(tplItem, t), ...(changedShown > 0 ? [t("cx2.chip.changed", { n: changedShown })] : [])]) : chipText(chipParts({ ...chipIn, changed }, (n) => t("cx2.chip.changed", { n })));
  const resetAll = () => {
    const d = defaultForm(c, null);
    setForm((x) => (x ? normalize({ ...d, text: x.text }, c) : x)); setAutoPick(true); saveLook(AUTO); setExtra(DEFAULT_EXTRA); if (!soundOn) changeSound(true); setLookLine(null);
  };
  const questionTitle = stage.k === "questions" ? t("create.questions_title") : stage.k === "stop" ? t(stopTitleKey(stage.kind, stage.reason)) : "";   // R314: "Attach your recording" when the check says `reason: "needs_media"`
  const locked = sending || queued || stage.k === "checking" || stage.k === "confirm" || stage.k === "short";   // from the tap until the answer: nothing on the form can change, and it says what is happening
  const canSend = !sending && !queued && !busyDeck && stage.k === "form" && (ready ? true : activeDoc ? true : hasWords(f.text, shown));   // media (or an attached text) is enough: with an empty prompt Create makes the video from it
  const inactive = !canSend || listening || !!tplBlock;   // Create stays tappable: the tap says what is missing (opaque fill, no glow)
  const why = listening ? "create.state_listening" : busyDeck ? "create.state_wait" : tplBlock ? "tpl.state_blocked" : "create.state_need_text";
  // R398: the one suggestion line (the server's from the quote, else the page's own pure rules over what is attached and typed); never while a template is chosen, a setting was changed, or an upload is going
  const tplSuggestion = (() => {
    if (!tplOn || !tplCaps || tplItem) return null;
    const gate = { touched: changed > 0, uploading: flying || busyDeck, dismissed: tplDismissed };
    if (gate.touched || gate.uploading) return null;
    const ids = tplCaps.items.map((i) => i.id), nameOf = (id: string) => tplCaps.items.find((i) => i.id === id)?.name ?? id;
    const sv = quote && !qs.stale ? quote.templateSuggestion : undefined;
    if (sv && ids.includes(sv.template) && !tplDismissed.includes(sv.template)) return { template: sv.template, line: sv.line };
    const local = suggestTemplate(factsOf({ photos: totalPhotos, videos: shown.filter((i) => i.kind === "video").map((i) => ({ duration: i.duration })), deck: deckActive }), sugText, tplCaps.items, { available: ids, dismissed: tplDismissed });
    return local ? { template: local.template, line: suggestionLine(local, nameOf(local.template), t) } : null;
  })();
  const tplNoteText = tplItem ? noteLine(quote?.template) ?? tplNote : null;
  const empty = !f.text.trim() && !deckActive && attachedN === 0;
  // R340: no price before the review. The balance lives in the header chip and shows here only when it is nearly spent.
  const spendable = wallet && !wallet.unlimited;
  const caption = !spendable || locked || hint ? null : wallet!.balance <= 2 ? t("create.credits_left", { n: wallet!.balance }) : null;

  return (
    <section className="page compose">
      <div className="compose-aura" aria-hidden="true" />
      <div className="compose-head">
        <h1 className="compose-title">{t("create.heading")}</h1>
      </div>

      <form className={`composer-card ${locked ? "is-locked" : ""} ${v2 && kb ? "is-kb" : ""}`} aria-busy={locked && stage.k !== "confirm" && stage.k !== "short"} onSubmit={submit}>
        <div className="composer-top" ref={topEl}>
        {tplOn && !tpl && !deckActive && <StartFromLink t={t} onOpen={() => setTplOpen(true)} />}
        {tplItem && <TemplateStrip item={tplItem} t={t} fieldLabel={(fl) => t(`tpl.field.${fl}`)} onChange={(fl) => { setTplJump(sectionOf(fl)); setSheetOpen(true); }} onRemove={() => removeTemplate()} />}
        <label htmlFor="create-text" className="sr-only-vmk">{t("create.prompt_label")}</label>
        <textarea id="create-text" ref={area} data-autofocus autoFocus rows={3} className={`compose-text ${inserted ? "is-inserted" : ""}`} value={f.text} readOnly={listening} maxLength={promptMax} placeholder={ready ? t("deck.placeholder") : tplItem?.scaffold || t("create.placeholder")} aria-describedby="create-hint"
          onChange={(e) => { setHint(null); set({ text: e.target.value }); }}
          onPaste={onPasteText}
          onKeyDown={(e) => {
            if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) { e.preventDefault(); void submit(); }
            else if (e.key === "Tab" && !e.shiftKey && tplItem?.scaffold) {   // R398: Tab goes to the next [blank] while one is left after the cursor; with none left it moves on as usual
              const el = e.currentTarget, r = nextBlank(el.value, tplItem.scaffold, el.selectionEnd);
              if (r && r.start >= el.selectionEnd) { e.preventDefault(); el.setSelectionRange(r.start, r.end); }
            }
          }} />

        {/* media attached and the prompt empty: three ideas that type themselves into the prompt (never send) */}
        {!deckActive && showExamples(f.text, shown) && (
          <div className="chips compose-ideas" role="group" aria-label={t("create.try_one")}>
            {["cx.ex.1", "cx.ex.2", "cx.ex.3"].map((k) => <button key={k} type="button" className="chip" onClick={() => { setHint(null); set({ text: t(k) }); area.current?.focus(); }}><Icon name="sparkle" size={15} />{t(k)}</button>)}
          </div>
        )}

        {!stripEmpty && <AttachDock items={shown} cap={photoMax} t={t} onOpenGrid={() => setGridOpen(true)} onRetry={retryAll} onAdd={() => files.current?.click()} canAdd={room > 0 && !listening} keepOpen={flying} />}
        {tplItem && <SlotTiles slots={emptyAttachSlots(tplItem, tplCounts)} t={t} onAdd={() => files.current?.click()} />}
        {v2 && duplicatesLine(dupes, t) && <p className="v2-dupes" role="status" data-testid="dupes">{duplicatesLine(dupes, t)}</p>}
        {undo && !gridOpen && <UndoBar n={undo.ids.length} t={t} onUndo={undoRemoval} />}

        {mixed && (
          <div className="hint attach-mixed" role="group" aria-label={t("deck.one_mixed", { n: mixed.media.length })} data-testid="attach-mixed">
            <span>{t("deck.one_mixed", { n: mixed.media.length })}</span>{" "}
            <button type="button" className="btn btn-quiet btn-sm" onClick={() => resolveMixed(true)}>{t("deck.one_use_deck")}</button>{" "}
            <button type="button" className="btn btn-quiet btn-sm" onClick={() => resolveMixed(false)}>{t("deck.one_use_media")}</button>
          </div>
        )}

        {deckActive && c.deck && live && <DeckPicker caps={c.deck} deck={deck} />}

        {mixedDoc && docReady && (
          <div className="hint attach-mixed" role="group" aria-label={t("deck.one_mixed", { n: attachedN })} data-testid="attach-mixed-doc">
            <span>{t("deck.one_mixed", { n: attachedN })}</span>{" "}
            {docReady.doc?.has_text && <><button type="button" className="btn btn-primary btn-sm" onClick={() => resolveMixedDoc("script")}>{t("deck.doc.one_script")}</button>{" "}</>}
            <button type="button" className="btn btn-quiet btn-sm" onClick={() => resolveMixedDoc("deck")}>{t("deck.one_use_deck")}</button>{" "}
            <button type="button" className="btn btn-quiet btn-sm" onClick={() => resolveMixedDoc("media")}>{t("deck.one_use_media")}</button>
          </div>
        )}
        {docCaps && link && docState.k !== "idle" && <LinkChip state={docState} url={link.url} source={link.source} onRemove={removeDoc} onRetry={() => attachLink(link.url)} />}
        {docCaps && !link && docState.k !== "idle" && !(mixedDoc && docReady) && !(docReady && docReady.kind === "deck" && !docScript) && (
          <DocChip state={docState} pasted={pasted} preview={docPreview} mode={docMode} resolved={quote?.documents?.[0]?.mode ?? null} onMode={setDocMode}
            canSlides={!!docReady && docReady.slides > 0 && !!docReady.doc?.can_deck && attachedN === 0 && !deckActive} onSlides={docToSlides} onRemove={removeDoc}
            onRetry={docs.retry} onChooseOther={() => files.current?.click()} onKeepWaiting={docs.keepWaiting} onSaveText={(x) => attachPasted(x)} />
        )}

        {/* status: only what there is to say (nothing persistent: the placeholder says what to do) */}
        <div className="sr-only-vmk" role="status" aria-live="polite">{announce}</div>
        <SpokenCaps text={capsSpoken} />
        {notice && <CapsLine notice={notice} t={t} onTryAgain={() => setCapsTry((n) => n + 1)} />}
        <div className="compose-notes" aria-live="polite">
          {micNote && !micError && <p className="hint" role="status">{micNote}</p>}
          {micError && <p className="hint hint-bad" role="status">{t(micError === "language" ? "create.dictate_language" : "create.dictate_denied")}</p>}
          {hint && <p id="create-hint" className={`hint ${hint.calm ? "" : "hint-bad"}`} role="status">{hint.text}{hint.credits && <> <a href={APP_PATHS.credits}>{t("create.see_credits")}</a></>}</p>}
          {!hint && <p id="create-hint" className="sr-only-vmk" />}
          {!hint && wallet && !wallet.unlimited && !enough && <p className="hint">{t("cx.need_credits", { needed: credits, balance: wallet.balance })} <a href={APP_PATHS.credits}>{t("cx.get_credits")}</a></p>}
          {tplItem && tplBlock && !hint && <TemplateNote tone="block" text={blockLine(tplBlock, t)} />}
          {tplNoteText && <TemplateNote text={tplNoteText} />}
          {issue && <p className="hint">{issue.message}{issue.canUpgrade && <> <a href={APP_PATHS.credits}>{t("cx.see_plans")}</a></>}</p>}
          {limit != null && platform && <p className="hint">{t("create.max_length", { platform: platform.label, length: lengthLabel(limit) })}</p>}
          {fit && <p className="fit-line" data-testid="fit-line"><span>{t("cx.fit", { length: lengthLabel(minutes) })}</span>{fit.suggested != null && <button type="button" className="cost-link" onClick={() => set({ minutes: fit.suggested! })}>{t("cx.fit.use", { length: lengthLabel(fit.suggested) })}</button>}</p>}
          {autoOn && !ready && (() => { const n = autoNoteKey(qs.quote?.auto ?? null); const len = autoLengthLabel(n.key === "create.length_auto_asked" ? (qs.quote?.auto?.askedSeconds ?? 0) / 60 : n.key === "create.length_auto_plan" ? (planMaxMin ?? minutes) : minutes); return <p className="hint" data-testid="auto-note">{t(n.key, n.withLength ? { length: len } : undefined)}</p>; })()}
          {advice && <p className="hint">{advice}</p>}
          {lh?.minSeconds != null && <p className="hint">{t("create.pick_min", { look: lookName, length: lengthLabel(lh.minSeconds / 60) })}{longer != null && <> <button type="button" className="cost-link" onClick={() => set({ minutes: longer })}>{t("create.pick_use", { length: lengthLabel(longer) })}</button></>}</p>}
          {lh?.minSeconds == null && lh?.conversationSeconds != null && <p className="hint">{t("create.pick_talk_min", { length: lengthLabel(lh.conversationSeconds / 60) })}{longer != null && <> <button type="button" className="cost-link" onClick={() => set({ minutes: longer })}>{t("create.pick_use", { length: lengthLabel(longer) })}</button></>}</p>}
          {lh?.bestAspects && <p className="hint">{t("create.pick_best", { look: lookName, shape: shapeName(lh.bestAspects[0], c) })} <button type="button" className="cost-link" onClick={() => set({ aspect: lh.bestAspects![0] })}>{t("create.pick_use_shape", { shape: shapeName(lh.bestAspects[0], c) })}</button></p>}
          {ready && deckAspectWarning(f.aspect) && <p className="hint">{t("deck.vertical_warn")} <button type="button" className="cost-link" onClick={() => set({ aspect: DECK_ASPECT })}>{t("deck.use_landscape")}</button></p>}
        </div>

        {tplSuggestion && (() => { const it = findTemplate(tplCaps, tplSuggestion.template); return it ? <SuggestionLine line={tplSuggestion.line} t={t} onUse={() => chooseTemplate(it)} onNo={() => setTplDismissed(addDismissed(it.id))} /> : null; })()}
        {lookLine && <p className="look-reset" role="status">{lookLine}</p>}{/* right above the pill it explains; it goes with the next choice */}
        {LOOK_TAGS_SHOWN && looks && pick.look !== "auto" && (() => { const l = experimentalLine(pick.look, optionOf(looks, pick.look)?.label ?? pick.look, c.experimental, (name) => t("create.experimental_note", { look: name })); return l ? <p className="look-reset" data-testid="exp-line-create">{l}</p> : null; })()}{/* R275: one calm line while an experimental look is chosen; no dialog, no question */}
        {xrefLine && <p className="look-reset" data-testid="xref-line-create">{t("create.xref_used_line")}</p>}
        </div>

        {stage.k === "confirm" ? (
          <CreditConfirm credits={stage.credits.credits} extra={stage.credits.extra} seconds={confirmSeconds({ seconds: confirmSecondsWith(understood.length) })} t={t} waiting={waitsForAnswer(understood)}
            answers={cardAnswers(understood)} onAnswer={(id) => answerScript(id as AskAnswer["id"])}
            onStart={() => void generate(stage.brief, 0, stage.credits.token)} onCancel={() => { setStage({ k: "form" }); setTimeout(() => area.current?.focus(), 20); }}>
            <UnderstoodLines lines={understood} t={t} onUse={takeOffer} />
          </CreditConfirm>
        ) : stage.k === "short" ? (
          <CreditShort needed={stage.needed} balance={stage.balance} t={t} onEdit={() => { setStage({ k: "form" }); setTimeout(() => area.current?.focus(), 20); }} />
        ) : locked ? (
          <div className="create-capsule" role="status">
            <Spinner /><span>{sending ? t("create.starting") : queued ? t("cx.queued") : t("create.checking")}</span>
            {!sending && <button type="button" className="btn btn-line btn-sm" onClick={cancelCheck}>{t("create.cancel")}</button>}
            {sending && slowStart && <span data-testid="start-slow"> {t("create.start_slow")} <a href={APP_PATHS.videos} onClick={() => allowLeave()}>{t("create.check_videos")}</a></span>}
          </div>
        ) : voiceVisible ? (
          <DictationPanel phase={fb.phase as "recording" | "transcribing" | "failed"} engine={voice} meter={meter.current} elapsedS={elapsedS(fb)} remainingS={warningFor(fb).remainingS} warning={warningFor(fb).level} slow={waitState(fb) !== "normal"} t={t}
            onStop={() => dict.current?.stop()} onCancel={cancelVoice} onRetry={() => bh.current?.retry()} onDevice={() => bh.current?.dismiss()} />
        ) : (
          <div className="composer-bar">
            {etaLine && <p className="estimate-line" data-testid="estimate-line">{etaLine}</p>}
            {/* ONE row of pills (made for, length, look; the Characters pill only when the look has a cast). A fifth control never goes here: extras live in Options. */}
            {v2 ? (
              <div className="v2-bar">
                {coach && <p className="v2-coach" data-testid="coach"><span>{t("cx2.coach")}</span><button type="button" onClick={dismissCoach}>{t("cx2.coach.dismiss")}</button></p>}
                <button ref={chipRef} type="button" className="v2-chip" data-testid="summary-chip" aria-haspopup="dialog" aria-expanded={sheetOpen} disabled={listening}
                  aria-label={t("cx2.chip.a11y", { choices: chipSummary })} onClick={() => { dismissCoach(); setSheetOpen(true); }}>
                  <Icon name="sliders" size={20} />
                  <span className="v2-chip-text">{chipBase}</span>
                  {changedShown > 0 && <span className="v2-chip-badge">{t("cx2.chip.changed", { n: changedShown })}</span>}
                  <Icon name="chevdown" size={18} />
                </button>
              </div>
            ) : (
            <div className="composer-pills">
              {c.platforms.length > 0 && <Menu label={t("create.pill_for")} triggerClass="pill" trigger={<><Icon name={shapeGlyph(f.aspect)} size={16} className="pill-glyph" /><span className="pill-v">{forLabel}</span><Icon name="chevdown" size={16} /></>} items={forItems}
                onPick={(id) => (id.startsWith("shape:") ? setForm(normalize({ ...f, platform: "other", aspect: id.slice(6) }, c)) : setForm(selectPlatform(f, c, id)))} />}
              <Menu label={t("create.pill_length")} triggerClass="pill" trigger={<><Icon name="clock" size={16} className="pill-glyph" /><span className="pill-v">{ready ? lengthLabel(minutes) : pillAuto ? t(pillAuto.key, { length: autoLengthLabel(pillAuto.minutes ?? 0) }) : pv.length}</span><Icon name="chevdown" size={16} /></>} items={lengthItems}
                onPick={(id) => (ready ? setPicked(id === "suggested" ? null : Number(id)) : id === "auto" ? setAutoPick(true) : (setAutoPick(false), set({ minutes: Number(id) })))} />
              {looks ? <LookPicker caps={looks} choice={pick} ctx={lookCtx} planName={nameOfPlan} onChange={choosePick} experimental={c.experimental} /> : <Menu label={t("create.pill_look")} triggerClass="pill" trigger={<><Icon name="sparkle" size={16} className="pill-glyph" /><span className="pill-v">{lookLabel(f.look)}</span><Icon name="chevdown" size={16} /></>} items={lookItems} onPick={(id) => set({ look: id as Form["look"] })} />}
              {c.backdrop && <BackdropPicker caps={c.backdrop} choice={bg} aspect={f.aspect} look={pick.look} onChange={setBg} presenters={Array.isArray(pick.cast) ? pick.cast.flatMap((id) => looks?.cast?.members.find((m) => m.id === id) ?? []) : []} />}
            </div>
            )}

            {/* ONE tool row: photo, mic and Options on the left, Create (with its price) at the trailing end */}
            <div className="composer-tools" ref={toolRow}>
              <div className="tool-cluster">
                {!deckActive && (
                  <Menu variant="attach" label={t("cx.attach.a11y")} className="tool" triggerClass="icon-btn tool-btn" disabled={listening} trigger={<Icon name="addphoto" size={22} />} align="start"
                    items={[
                      { id: "device", icon: "upload", label: t(uploadLabelKey(!!vcaps, !!(live && c.deck) || !!docCaps)), disabled: room === 0, detail: room === 0 ? t("cx.menu.full", { n: attachedN, max: photoMax }) : t("cx.menu.upload_sub") },
                      { id: "media", icon: "library", label: t("cx.menu.library"), disabled: room === 0 || !online, detail: room === 0 ? t("cx.menu.full", { n: attachedN, max: photoMax }) : !online ? t("cx.menu.offline") : undefined },
                    ]}
                    onPick={(id) => { if (id === "device") files.current?.click(); else setPicker(true); }} />
                )}
                {(canDictate || useBetter) && <button type="button" className={`icon-btn tool-btn ${listening ? "is-live" : ""}`} aria-label={listening ? t("create.dictate_stop") : t("create.dictate")} title={listening ? t("create.dictate_stop") : t("create.dictate")} onClick={() => void toggleDictation()} disabled={working}><Icon name={listening ? "stop" : "mic"} size={22} /></button>}
                {live && !v2 && (
                  <Popover label={t("create.options")} className="opts-root" triggerClass="tool-btn tool-options" disabled={listening} trigger={<><Icon name="sliders" size={22} /><span className="tool-options-label">{t("create.options")}</span></>}>
                    {(close) => (
                      <div className="opts">
                        <div className="opts-head"><h2 className="h2">{t("create.options")}</h2><button type="button" className="btn btn-tonal btn-sm" onClick={close}>{t("create.done")}</button></div>
                        {quality.length > 1 && <div className="opt"><p className="label">{t("create.resolution")}</p><Segmented label={t("create.resolution")} value={f.resolution} options={quality.map((r) => ({ id: r.id, label: r.label, disabled: r.available === false, hint: r.available === false ? nameOfPlan(r.requires_plan ?? null) ?? undefined : r.credits_multiplier > 1 ? `${r.credits_multiplier}×` : undefined }))} onChange={(v) => set({ resolution: v })} />
                          {(resolutionOf(c, f.resolution)?.credits_multiplier ?? 1) > 1 && <p className="hint">{t("create.cost_4k", { n: resolutionOf(c, f.resolution)!.credits_multiplier })}</p>}</div>}
                        <label className="opt-row" htmlFor="o-captions"><span>{t("create.subtitles")}</span><input id="o-captions" type="checkbox" role="switch" className="vm-switch" checked={f.captions} onChange={(e) => set({ captions: e.target.checked })} /></label>
                        <div className="opt"><label className="opt-row" htmlFor="o-coldopen"><span>{t("create.cold_open")}</span><input id="o-coldopen" type="checkbox" role="switch" className="vm-switch" checked={f.coldOpen === true} onChange={(e) => set({ coldOpen: e.target.checked })} aria-describedby="o-coldopen-hint" /></label><p className="hint" id="o-coldopen-hint">{t("create.cold_open_hint")}</p></div>
                        {hasVideos && <div className="opt"><label className="opt-row" htmlFor="o-sound"><span>{t("cx.opt.sound")}</span><input id="o-sound" type="checkbox" role="switch" className="vm-switch" checked={soundOn} onChange={(e) => changeSound(e.target.checked)} /></label><p className="hint">{t("cx.opt.sound_help")}</p></div>}
                        {polishOffered && <div className="opt" data-testid="polish-row"><label className="opt-row" htmlFor="o-polish"><span>{t("cx.opt.polish")}<small className="vs-exp" data-testid="polish-exp">{t("cx2.look.experimental")}</small></span><input id="o-polish" type="checkbox" role="switch" className="vm-switch" checked={extra.polish === true} onChange={(e) => setExtra((x) => ({ ...x, polish: e.target.checked }))} aria-describedby="o-polish-h" /></label><p className="hint" id="o-polish-h">{t("cx.opt.polish_help")}</p>
                          {tightenOffered && <div data-testid="tighten-row"><label className="opt-row" htmlFor="o-tighten"><span>{t("cx.opt.tighten")}</span><input id="o-tighten" type="checkbox" role="switch" className="vm-switch" checked={extra.tighten === true} onChange={(e) => setExtra((x) => ({ ...x, tighten: e.target.checked }))} aria-describedby="o-tighten-h" /></label><p className="hint" id="o-tighten-h">{t("cx.opt.tighten_help")}</p></div>}</div>}
                        {softenOffered && <div className="opt" data-testid="soften-row"><label className="opt-row" htmlFor="o-soften"><span>{t("cx.opt.soften")} <em className="vs-tag">{t("create.experimental")}</em></span><input id="o-soften" type="checkbox" role="switch" className="vm-switch" checked={extra.soften === true} onChange={(e) => setExtra((x) => ({ ...x, soften: e.target.checked }))} aria-describedby="o-soften-h" /></label><p className="hint" id="o-soften-h">{t("cx.opt.soften_help")}</p></div>}
                        {c.languages.length > 0 && <label className="opt-row" htmlFor="o-lang"><span>{t("create.narration")}</span><select id="o-lang" className="field field-inline" value={f.language} onChange={(e) => set({ language: e.target.value })}><option value="auto">{t("create.lang_auto")}</option>{c.languages.map((l) => <option key={l.id} value={l.id}>{l.label}</option>)}</select></label>}
                        {looks && !colorsApply(pick, looks) && <p className="hint" data-testid="colors-note">{t("create.note_whiteboard")}</p>}{/* R197: Colors are not on the sheet for a look drawn on paper; one quiet line says why */}
                        {looks && colorsApply(pick, looks) && <div className="opt"><p className="label">{t("create.colors")}</p><Segmented label={t("create.colors")} value={f.look} options={LOOKS.map((l) => ({ id: l, label: lookLabel(l) }))} onChange={(v) => set({ look: v })} /></div>}
                        {SCENE_STYLE_ON && !looks && !ready && <div className="opt"><p className="label">{t("create.scenes_title")}</p><Segmented label={t("create.scenes_a11y")} value={f.scenes} options={[{ id: "auto", label: t("create.scenes_auto") }, { id: "cartoon", label: t("create.scenes_illustrated") }, { id: "real", label: t("create.scenes_real") }]} onChange={(v) => set({ scenes: v })} /><p className="hint">{t("create.scenes_hint")}</p></div>}
                        {c.brand?.exists && <div className="opt" data-testid="brand-row"><label className="opt-row" htmlFor="o-brand"><span>{t("create.brand_title")}</span><input id="o-brand" type="checkbox" role="switch" className="vm-switch" checked={f.brand !== false} onChange={(e) => set({ brand: e.target.checked })} aria-describedby="o-brand-hint" /></label><p className="hint" id="o-brand-hint">{t("create.brand_hint")}</p></div>}
                        {wm && <div className="opt"><p className="label">{t("create.wm_title")}</p>
                          <Segmented label={t("create.wm_title")} value={f.watermark ?? "saved"} options={[
                            ...(wm.forced ? [] : [{ id: "saved", label: t("create.wm_saved") }]),
                            ...wm.modes.map((m) => ({ id: m.id, label: t(m.id === "none" ? "create.wm_none" : m.id === "videomk" ? "create.wm_videomk" : m.available ? "create.wm_custom" : "create.wm_custom_locked"), disabled: !m.available })),
                          ]} onChange={(v) => set({ watermark: v === "saved" ? null : (v as Form["watermark"]) })} />
                          {wm.forced && <p className="hint">{t("create.wm_forced")}</p>}</div>}
                        {betterAvailable(c.dictation) && recordingSupported() && <div className="opt"><label className="opt-row" htmlFor="o-better"><span>{t("create.better_title")}</span><input id="o-better" type="checkbox" role="switch" className="vm-switch" checked={better} onChange={(e) => { setBetter(e.target.checked); setBetterPreferred(e.target.checked); }} /></label><p className="hint">{t("create.better_hint")}</p></div>}
                        {showUpgradeHint(c.dictation) && <p className="hint">{t("create.better_pro")}</p>}
                        <p className="hint">{t("create.options_note")}</p>
                      </div>
                    )}
                  </Popover>
                )}
                {working && <span className="tool-listening" role="status">{t("create.better_working")}</span>}
                {listening && <span className="tool-listening"><span className="live-dot" aria-hidden="true" />{t("create.dictating")}</span>}
              </div>

              <button type="submit" className={`btn btn-primary compose-go ${inactive ? "is-inactive" : ""}`} aria-disabled={inactive || undefined} aria-describedby="create-state" aria-label={t("create.cta_name")}>
                <span>{t("create.cta_word")}</span>
              </button>
              <span id="create-state" className="sr-only-vmk">{inactive ? t(why) : t("create.confirm_ready")}</span>
            </div>
            {caption && <p className="compose-balance">{caption}</p>}
          </div>
        )}
        <input ref={files} type="file" hidden tabIndex={-1} accept={attachAccept(!!vcaps, live ? c.deck : undefined, docCaps)} multiple onChange={(e) => { addFiles(Array.from(e.target.files ?? [])); e.target.value = ""; }} />
      </form>

      {/* the example chips are a first-run help: only while the field is empty and the account has no finished video */}
      {empty && finished === false && !firstRun && (
        <div className="chips compose-examples" role="group" aria-label={t("create.try_one")}>
          {EXAMPLES.map((k) => <button key={k} type="button" className="chip" onClick={() => { setHint(null); set({ text: t(k) }); area.current?.focus(); }}><Icon name="sparkle" size={15} />{t(k)}</button>)}
        </div>
      )}
      {/* R196: a person's first video: the five starter ideas in place of the examples (a click fills the field, Create is one more click) */}
      {empty && finished === false && firstRun && (
        <div className="chips compose-examples" role="group" aria-label={t("create.first_welcome")} data-testid="starters">
          {c.first_video!.starters.map((st) => <button key={st.id} type="button" className="chip" aria-label={st.tag ? `${st.title}, ${st.tag}` : st.title} onClick={() => { setHint(null); set({ text: st.prompt }); area.current?.focus(); }}><Icon name="sparkle" size={15} />{st.title}</button>)}
        </div>
      )}

      {picker && <MediaPicker max={room} taken={libPicks.map((p) => p.id)} initialQuery={f.text} onClose={() => setPicker(false)} onUse={useLibrary} />}
      {tplOpen && tplOn && tplCaps && <TemplateGallery items={tplCaps.items} t={t} aspectName={(id) => shapeName(id, c)} onUse={chooseTemplate} onClose={() => setTplOpen(false)} />}
      {gridOpen && <AttachGrid items={shown} cap={photoMax} t={t} onClose={() => setGridOpen(false)} onRemove={removeIds} onRetry={retryAll} undo={undo ? { n: undo.ids.length } : null} onUndo={undoRemoval} />}
      <DropOverlay show={dragging && !locked} t={t} />

      {(stage.k === "questions" || stage.k === "stop") && (
        <Sheet title={questionTitle} onClose={() => setStage({ k: "form" })}>
          {stage.k === "questions" ? (() => {
            const q = stage.questions[stage.i];
            return (
              <div className="mt-4">
                <div className="dots" aria-label={t("create.question_n", { n: stage.i + 1, total: stage.questions.length })}>{stage.questions.map((_, i) => <i key={i} className={i <= stage.i ? "on" : ""} />)}</div>
                <p className="q-title">{q.text}</p>
                <div className="chips mt-4">{q.options.map((o) => <button key={o.id} type="button" className="chip" onClick={() => void answer({ id: q.id, option: o.id })}>{o.label}</button>)}
                  <button type="button" className="chip" onClick={() => void answer({ id: q.id, skip: true })}><Icon name="sparkle" size={16} />{t("create.you_decide")}</button></div>
                {q.allow_other && (
                  <div className="mt-4 flex gap-2">
                    <input className="field" aria-label={t("create.type_answer")} placeholder={t("create.type_answer")} maxLength={200} value={other} onChange={(e) => setOther(e.target.value)} />
                    <button type="button" className="btn btn-tonal btn-sm shrink-0" disabled={!other.trim()} onClick={() => void answer({ id: q.id, text: other.trim() })}>{t("create.use_this")}</button>
                  </div>
                )}
                <div className="mt-6 flex justify-end"><button type="button" className="btn btn-line btn-sm" onClick={() => void finish(stage.answers)}>{t("create.make_it_now")}</button></div>
              </div>
            );
          })() : (
            <div className="mt-4 space-y-4">
              <p className={`notice ${stage.kind === "paused" ? "notice-warn" : "notice-info"}`} role="alert">{stage.message || (stage.kind === "paused" ? t("create.paused_fallback") : stage.kind === "blocked" ? t("create.blocked_fallback") : t("create.unsupported_fallback"))}</p>
              {stage.suggestion?.trim() && <p className="muted">{stage.suggestion}</p>}
              <p className="caption">{t("create.nothing_charged")}</p>
              {stage.kind !== "paused" && <button type="button" className="btn btn-primary btn-block" onClick={() => { setStage({ k: "form" }); setTimeout(() => area.current?.focus(), 20); }}>{t("create.edit_request")}</button>}
            </div>
          )}
        </Sheet>
      )}
      {v2 && sheetOpen && (
        <SettingsSheet t={t} onClose={closeSheet} summary={t("cx2.now.live", { choices: chipSummary })} ctx={lookCtx}
          background={c.backdrop ? <BackdropPicker caps={c.backdrop} choice={bg} aspect={f.aspect} look={pick.look} onChange={setBg} presenters={Array.isArray(pick.cast) ? pick.cast.flatMap((id) => looks?.cast?.members.find((m) => m.id === id) ?? []) : []} /> : null}
          looks={looks} choice={pick} onChoice={choosePickT} isExperimental={(l) => isExperimental(l, c.experimental)} cutoutExperimental={(id) => isCutoutExperimental(id, c.experimental)}
          lookWhy={(st) => t(st === "photos" ? "cx2.look.why_photos" : st === "deck" ? "cx2.look.why_deck" : "cx2.look.why_locked")}
          colors={!looks || colorsApply(pick, looks) ? { title: t("create.colors"), value: f.look, options: LOOKS.map((l) => ({ id: l, label: lookLabel(l) })), onChange: (v) => set({ look: v as Form["look"] }) } : null}
          hasVideo={hasVideos} soundOn={soundOn} onSound={changeSound} polishOffered={polishOffered} motionOffered={motionOffered} motionReduced={motionOffered && reducedMotion()} styleOffered={styleOffered} tightenOffered={tightenOffered} softenOffered={softenOffered} extra={extra} onExtra={(patch) => { if (tplItem) touch(...Object.keys(patch).flatMap((k) => ({ cutout: ["cutout"], split: ["layout"], polish: ["voice_polish"], music: ["music"] } as Record<string, string[]>)[k] ?? [])); setExtra((x) => ({ ...x, ...patch })); }}
          formats={[...c.platforms.map((pl) => ({ id: pl.id, label: pl.id === "other" ? t("create.other_platform") : shortName(pl.label), aspect: pl.aspect, checked: f.platform === pl.id && !onShape })), ...extraShapes.map((a) => ({ id: `shape:${a.id}`, label: a.label, aspect: a.id, checked: onShape && f.aspect === a.id }))]}
          onFormat={(id) => { touch("aspect"); id.startsWith("shape:") ? setForm(normalize({ ...f, platform: "other", aspect: id.slice(6) }, c)) : setForm(selectPlatform(f, c, id)); }}
          lengths={lengthItems.map((it) => ({ id: it.id, label: typeof it.label === "string" ? it.label : String(it.id), checked: !!it.checked, disabled: "disabled" in it ? it.disabled : undefined, detail: "detail" in it ? it.detail : undefined }))}
          onLength={(id) => { touch("length"); ready ? setPicked(id === "suggested" ? null : Number(id)) : id === "auto" ? setAutoPick(true) : (setAutoPick(false), set({ minutes: Number(id) })); }}
          sizeNote={limit != null && platform ? t("create.max_length", { platform: platform.label, length: lengthLabel(limit) }) : null}
          languages={c.languages} language={f.language} onLanguage={(v) => set({ language: v })}
          sound={c.sound ? { caps: c.sound, voices: voicesFor(c.sound, soundLang), languageName: c.languages.find((l) => l.id === soundLang)?.label ?? soundLang.toUpperCase(), exact: f.language !== "auto", choice: liveSound(extra, c.sound, soundLang),
            onVoice: (id) => setExtra((x) => ({ ...x, voice: id === "auto" ? undefined : id })), onMood: (id) => setExtra((x) => ({ ...x, ...chooseMood(x, id, c.sound) })), onTrack: (id) => setExtra((x) => ({ ...x, track: id === "auto" ? undefined : id })), onPace: (id) => setExtra((x) => ({ ...x, pace: id === "normal" ? undefined : id })) } : null}
          captions={f.captions} onCaptions={(v) => { touch("captions"); set({ captions: v }); }} coldOpen={f.coldOpen === true} onColdOpen={(v) => set({ coldOpen: v })} coldHint={t("create.cold_open_hint")}
          quality={quality.map((r) => ({ id: r.id, label: r.label, disabled: r.available === false, hint: r.available === false ? nameOfPlan(r.requires_plan ?? null) ?? undefined : undefined }))} resolution={f.resolution} onResolution={(v) => set({ resolution: v })} moreCredits={moreCredits}
          brand={c.brand?.exists ? { on: f.brand !== false, onChange: (v) => set({ brand: v }) } : null}
          watermark={wm ? <div className="opt"><p className="label">{t("create.wm_title")}</p>
            <Segmented label={t("create.wm_title")} value={f.watermark ?? "saved"} options={[
              ...(wm.forced ? [] : [{ id: "saved", label: t("create.wm_saved") }]),
              ...wm.modes.map((m) => ({ id: m.id, label: t(m.id === "none" ? "create.wm_none" : m.id === "videomk" ? "create.wm_videomk" : m.available ? "create.wm_custom" : "create.wm_custom_locked"), disabled: !m.available })),
            ]} onChange={(v) => set({ watermark: v === "saved" ? null : (v as Form["watermark"]) })} />
            {wm.forced && <p className="hint">{t("create.wm_forced")}</p>}</div> : null}
          onReset={tplItem ? resetToTemplate : resetAll} statusLine={lookLine} jumpTo={tplJump}
          top={tplItem ? <div className="tpl-top" data-testid="tpl-top"><span>{t("tpl.started_from", { name: tplItem.name })}</span><button type="button" className="tpl-reset" onClick={resetToTemplate}>{t("tpl.reset")}</button></div> : undefined} />
      )}
      <Shortcuts />
      <AiConsentHost />
      <PhotoMetaHost />
    </section>
  );
}
