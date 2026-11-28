// The segmented filter under the search bar: All | Photos | Videos, each with its count ("Videos 8"; "1.2k" above 999). A radiogroup of three buttons: one tab stop, the arrow keys
// move and select (Home and End too), the selected one says so to a screen reader. Sticky under the search bar while the grid scrolls (styles/app-b.css, .mkind).
import { useRef } from "react";
import { countOf, formatCount, KINDS, nextKind } from "../../lib/mediaVideos";
import type { KindCounts, KindFilter as Kind } from "../../lib/library";
import { useLocale } from "../../lib/useLocale";

const LABEL: Record<Kind, string> = { all: "media.v_all", photo: "media.v_photos", video: "media.v_videos" };

export default function KindFilter({ value, counts, onChange, className = "" }: { value: Kind; counts: KindCounts | undefined; onChange: (k: Kind) => void; className?: string }) {
  const { t, locale } = useLocale();
  const root = useRef<HTMLDivElement>(null);
  const onKey = (e: React.KeyboardEvent) => {
    const next = nextKind(value, e.key);
    if (!next) return;
    e.preventDefault();
    onChange(next);
    root.current?.querySelector<HTMLElement>(`[data-kind="${next}"]`)?.focus();
  };
  return (
    <div ref={root} className={`mkind ${className}`} role="radiogroup" aria-label={t("media.v_filter_label")} onKeyDown={onKey}>
      {KINDS.map((k) => {
        const n = counts ? countOf(counts, k) : null;
        const name = t(LABEL[k]);
        return (
          <button key={k} type="button" role="radio" data-kind={k} className="mkind-item" aria-checked={value === k} tabIndex={value === k ? 0 : -1}
            aria-label={n === null ? name : t("media.v_seg_a11y", { name, n })} onClick={() => onChange(k)}>
            <span className="mkind-name">{name}</span>
            {n !== null && <span className="mkind-n" aria-hidden="true">{formatCount(n, locale)}</span>}
          </button>
        );
      })}
    </div>
  );
}
