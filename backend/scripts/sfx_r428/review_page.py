#!/usr/bin/env python3
"""R428: the listening page for the owner. A self-contained folder: index.html + data.js + audio/ (the very opus files the engine would ship, referenced relatively), nothing external.

  review_page.py ASSET_DIR REVIEW_DIR [--demo path/to/demo.mp4] [--stats path/to/filter_stats.json]

Mobile first, light and dark, text filter (every word must match name, description, event, mood, group), group / tier / intensity filters, a play button per row (audio is created on the first press, never preloaded),
rows are drawn 60 at a time as you scroll so 2,000 clips stay light.
"""
import json
import os
import shutil
import sys

HTML = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Sound library</title>
<style>
:root{--bg:#f7f6f3;--panel:#fff;--ink:#1b1b1d;--mute:#666a73;--line:#e3e1db;--accent:#2f5d62;--chip:#eef1ef;--warn:#8a5a00}
@media (prefers-color-scheme:dark){:root:not([data-theme="light"]){--bg:#141516;--panel:#1d1f21;--ink:#ecebe8;--mute:#9aa0a8;--line:#303338;--accent:#7fb7bd;--chip:#26292c;--warn:#e0b050}}
:root[data-theme="dark"]{--bg:#141516;--panel:#1d1f21;--ink:#ecebe8;--mute:#9aa0a8;--line:#303338;--accent:#7fb7bd;--chip:#26292c;--warn:#e0b050}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.45 system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
.wrap{max-width:880px;margin:0 auto;padding:16px}
h1{font-size:1.35rem;margin:.2rem 0 .3rem}p.lead{color:var(--mute);margin:.2rem 0 1rem}
.bar{position:sticky;top:0;background:var(--bg);padding:10px 0;border-bottom:1px solid var(--line);z-index:5}
input,select{font:inherit;color:var(--ink);background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:10px 12px;min-height:44px}
input[type=search]{width:100%}.row2{display:flex;gap:8px;margin-top:8px;flex-wrap:wrap}.row2 select{flex:1 1 120px;min-width:0;max-width:100%}
.count{color:var(--mute);font-size:.9rem;margin-top:6px}
.clip{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:12px;margin:10px 0;display:flex;gap:12px;align-items:flex-start}
.play{flex:none;width:48px;height:48px;border-radius:50%;border:0;background:var(--accent);color:var(--bg);font-size:20px;cursor:pointer}
.play[aria-pressed=true]{outline:3px solid var(--accent);outline-offset:2px}
.clip>div{min-width:0;overflow-wrap:anywhere}html{-webkit-text-size-adjust:100%}.t{font-weight:600}.d{color:var(--ink);margin:.15rem 0}.ev{color:var(--mute);font-size:.92rem}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin-top:6px}.chip{background:var(--chip);border-radius:999px;padding:2px 10px;font-size:.8rem;color:var(--mute)}
.meta{color:var(--mute);font-size:.8rem;margin-top:6px;word-break:break-word}
.more{display:block;width:100%;margin:14px 0;padding:12px;border-radius:10px;border:1px solid var(--line);background:var(--panel);color:var(--ink);font:inherit}
video{width:100%;border-radius:12px;background:#000;margin:.4rem 0 1rem}details{margin:.6rem 0;color:var(--mute)}summary{cursor:pointer}
.warn{color:var(--warn)}
</style></head><body><div class="wrap">
<h1>Sound library, listening page</h1>
<p class="lead">__LEAD__</p>
__DEMO__
__STATS__
<div class="bar"><input id="q" type="search" placeholder="Search: soft tap, page turn, rain, door, whoosh..." autocomplete="off" aria-label="Search">
<div class="row2"><select id="g" aria-label="Category"><option value="">All categories</option></select>
<select id="tier" aria-label="Use"><option value="">Core and content</option><option value="core">Core (may play by default)</option><option value="content">Content (only when a scene asks)</option></select>
<select id="int" aria-label="Intensity"><option value="">Any intensity</option><option>soft</option><option>medium</option><option>firm</option></select></div>
<div class="count" id="count"></div></div>
<div id="list"></div><button class="more" id="more" hidden>Show more</button>
</div>
<script src="data.js"></script>
<script>
const $=id=>document.getElementById(id);let cur=null,curBtn=null,shown=0,rows=[];const STEP=60;
const groups=[...new Set(CLIPS.map(c=>c.group_name))].sort();groups.forEach(g=>{const o=document.createElement('option');o.value=g;o.textContent=g;$('g').appendChild(o)});
function hay(c){return(c.title+' '+c.description+' '+c.event+' '+c.mood.join(' ')+' '+c.group_name+' '+c.concept.replace(/_/g,' ')).toLowerCase()}
CLIPS.forEach(c=>c._h=hay(c));
function filt(){const w=$('q').value.toLowerCase().split(/\s+/).filter(Boolean),g=$('g').value,t=$('tier').value,i=$('int').value;
rows=CLIPS.filter(c=>(!g||c.group_name===g)&&(!t||c.tier===t)&&(!i||c.intensity===i)&&w.every(x=>c._h.includes(x)));shown=0;$('list').textContent='';draw();}
function el(tag,cls,txt){const e=document.createElement(tag);if(cls)e.className=cls;if(txt!=null)e.textContent=txt;return e}
function draw(){const end=Math.min(rows.length,shown+STEP);for(let k=shown;k<end;k++){const c=rows[k],r=el('div','clip');
const b=el('button','play','▶');b.setAttribute('aria-label','Play '+c.title);b.setAttribute('aria-pressed','false');b.onclick=()=>play(c,b);
const m=el('div');m.appendChild(el('div','t',c.title));m.appendChild(el('div','d',c.description));m.appendChild(el('div','ev','Event: '+c.event));
const ch=el('div','chips');[c.group_name,c.tier==='core'?'core':'content',c.intensity,...c.mood].forEach(x=>ch.appendChild(el('span','chip',x)));m.appendChild(ch);
m.appendChild(el('div','meta',c.seconds.toFixed(2)+' s | '+c.lufs+' LUFS | peak '+c.peak_db+' dB | '+c.source+' | '+c.licence_short+' | seed '+c.seed+' (batch '+c.batch_size+', #'+c.batch_index+') | '+c.id));
r.appendChild(b);r.appendChild(m);$('list').appendChild(r);}shown=end;$('more').hidden=shown>=rows.length;$('count').textContent=rows.length+' of '+CLIPS.length+' clips';}
function play(c,b){const same=curBtn===b&&cur&&!cur.paused;if(cur){cur.pause();if(curBtn)curBtn.setAttribute('aria-pressed','false')}
if(same){cur=null;curBtn=null;return}
const a=new Audio('audio/'+c.file);a.onended=()=>b.setAttribute('aria-pressed','false');cur=a;curBtn=b;b.setAttribute('aria-pressed','true');a.play().catch(()=>{});}
$('q').addEventListener('input',filt);['g','tier','int'].forEach(i=>$(i).addEventListener('change',filt));$('more').onclick=draw;
window.addEventListener('scroll',()=>{if(!$('more').hidden&&innerHeight+scrollY>document.body.offsetHeight-600)draw()},{passive:true});filt();
</script></body></html>
"""


def main() -> None:
    asset, out = sys.argv[1], sys.argv[2]
    demo = sys.argv[sys.argv.index("--demo") + 1] if "--demo" in sys.argv else None
    statsf = sys.argv[sys.argv.index("--stats") + 1] if "--stats" in sys.argv else None
    man = json.load(open(os.path.join(asset, "manifest.json")))
    os.makedirs(os.path.join(out, "audio"), exist_ok=True)
    clips = []
    total = 0
    for c in man["clips"]:
        shutil.copy(os.path.join(asset, c["file"]), os.path.join(out, "audio", c["file"]))
        total += c["bytes"]
        clips.append({k: c[k] for k in ("id", "concept", "group_name", "group", "tier", "title", "description", "event", "intensity", "mood", "seconds", "lufs", "peak_db", "source", "seed", "batch_size", "batch_index", "file")} | {"licence_short": "own output, Stability Community Licence"})
    open(os.path.join(out, "data.js"), "w").write("const CLIPS=" + json.dumps(clips, ensure_ascii=False, separators=(",", ":")) + ";")
    d = ""
    if demo and os.path.exists(demo):
        shutil.copy(demo, os.path.join(out, "demo.mp4"))
        d = '<h2 style="font-size:1.05rem">30 second demo, as it would play (sparse: Social style, knob on)</h2><video controls preload="metadata" playsinline src="demo.mp4"></video>'
        sh = os.path.join(os.path.dirname(demo), "demo_showcase.mp4")
        if os.path.exists(sh):
            shutil.copy(sh, os.path.join(out, "demo_showcase.mp4"))
            d += '<h2 style="font-size:1.05rem">Same 30 seconds, showcase (restraint lifted: an effect on every visible event, FOR LISTENING ONLY, not how a video plays)</h2><video controls preload="metadata" playsinline src="demo_showcase.mp4"></video>'
    st = ""
    if statsf and os.path.exists(statsf):
        s = json.load(open(statsf))
        rej = "".join(f"<li>{k.replace('_', ' ')}: {v}</li>" for k, v in s["rejected_by"].items())
        st = (f'<details><summary>How the clips were chosen ({s["candidates"]} candidates, {s["kept"]} kept)</summary><p>Every clip had to be clean, recognisable and pleasant. Dropped: <ul>{rej}</ul>'
              f'duplicates dropped: {s["duplicates_dropped"]}. A concept with no clean clip has none.</p></details>')
    lead = f"{len(clips)} clips, {len(set(c['concept'] for c in clips))} sound concepts, {total / 1e6:.1f} MB of audio. The library is large so the right sound can be found; the default use is very sparse (about one effect per 12 s, never in the first 2 s, quiet, ducked under speech) and OFF until you have listened."
    html = HTML.replace("__LEAD__", lead).replace("__DEMO__", d).replace("__STATS__", st)
    open(os.path.join(out, "index.html"), "w").write(html)
    print("review page", out, "clips", len(clips), "audio MB", round(total / 1e6, 2))


if __name__ == "__main__":
    main()
