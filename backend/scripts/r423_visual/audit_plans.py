"""Read-only audit of saved QA plans (numbers only). Cohort: planner v3, no user media, look applied real or mix."""
import collections
import glob
import json
import statistics as st

D = '/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/visual_quality_r423/plans/'
MEDIA = {'image', 'clip', 'gallery'}
TEXT = {'title', 'bullets', 'stat', 'quote', 'definition', 'kinetic_text', 'counter', 'checklist', 'steps', 'versus', 'icons', 'table', 'ranking', 'headline', 'dialogue', 'matrix', 'chapter_card', 'code', 'equation'}
DATA = {'chart', 'pie', 'area', 'bar_race', 'scatter', 'stacked', 'scale_compare', 'pictogram'}
FLOW = {'diagram', 'flowchart', 'sequence', 'timeline', 'funnel'}
MAP = {'map'}


def group(t):
    if t in MEDIA:
        return 'media'
    if t in MAP:
        return 'map'
    if t in DATA:
        return 'chart'
    if t in FLOW:
        return 'diagram/timeline/flow'
    if t in TEXT:
        return 'text/card'
    return 'other:' + t


def load(applied=('real', 'mix')):
    out = []
    for f in sorted(glob.glob(D + '*.json')):
        p = json.load(open(f))
        if p.get('planner') != 'v3' or p.get('media_items') or p.get('video_assets'):
            continue
        a = (p.get('look') or {}).get('applied')
        if a in applied:
            out.append((f.split('/')[-1][:8], f, p))
    return out


def stats(cohort, label):
    types = collections.Counter()
    groups = collections.Counter()
    gtime = collections.Counter()
    durs = []
    per_min = []
    for _, f, p in cohort:
        tot = 0
        for b in p['beats']:
            d = (b.get('media') or {}).get('duration') or 0
            t = b['scene']['type']
            if t in ('whiteboard', 'presenter', 'vector_scene'):
                continue
            types[t] += 1
            g = group(t)
            groups[g] += 1
            gtime[g] += d
            durs.append(d)
            tot += d
    n = sum(types.values())
    T = sum(gtime.values())
    print(f'== {label}: {len(cohort)} plans, {n} scenes, {T/60:.1f} min')
    print('scene types:', dict(types.most_common()))
    for g, c in groups.most_common():
        print(f'  {g:24s} {c:4d} scenes {100*c/n:5.1f}%   time {100*gtime[g]/T:5.1f}%')
    ds = sorted(durs)
    print(f'  scene length s: mean {st.mean(ds):.1f} median {st.median(ds):.1f} p10 {ds[len(ds)//10]:.1f} p90 {ds[9*len(ds)//10]:.1f} max {ds[-1]:.1f}; cuts/min {60/st.mean(ds):.1f}')
    # per plan: consecutive text scenes run length, title share
    runs = []
    for _, f, p in cohort:
        run = 0
        for b in p['beats']:
            g = group(b['scene']['type'])
            if g in ('text/card', 'diagram/timeline/flow', 'chart'):
                run += 1
            else:
                if run:
                    runs.append(run)
                run = 0
        if run:
            runs.append(run)
    print('  max consecutive non-media scenes per plan (list):', sorted(runs, reverse=True)[:10], 'mean run', round(st.mean(runs), 2) if runs else 0)
    bg = sum(1 for _, f, p in cohort if p.get('background'))
    print(f'  plans with animated background: {bg}/{len(cohort)}')
    mp = sum(1 for _, f, p in cohort for b in p['beats'] if b['scene']['type'] == 'map')
    print('  maps total', mp, 'plans with a map', sum(1 for _, f, p in cohort if any(b['scene']['type'] == 'map' for b in p['beats'])))
    # place nouns in narration without map: count narrations with a capitalised place word list? skip
    return types


if __name__ == '__main__':
    c = load()
    for pid, f, p in c:
        ts = collections.Counter(b['scene']['type'] for b in p['beats'])
        print(pid, p['frame']['aspect'], len(p['beats']), p.get('title', '')[:50], '| bg', bool(p.get('background')), '| music', (p.get('music') or {}).get('track'))
    stats(c, 'real+mix no-upload v3')
    stats([x for x in c if x[2]['look']['applied'] == 'real'], 'real only')
    stats([x for x in load(('whiteboard',))], 'whiteboard (for comparison)')
