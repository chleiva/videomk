#!/usr/bin/env python3
"""R223: static HTML boards for the long-video screens (390x844 phone frames, dark first). Run: python3 gen.py  then  ./shoot.sh
Posters are frames of the CC0 NASA coverage used in the 2-hour run (docs/lv_2h_run_2026-11-29/contact_sheet_cuts.jpg). No model, no network."""
import os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "html")
os.makedirs(OUT, exist_ok=True)

IC = {
    "back": '<path d="M15 5l-7 7 7 7"/>',
    "x": '<path d="M6 6l12 12M18 6L6 18"/>',
    "chev": '<path d="M9 5l7 7-7 7"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    "bolt": '<path d="M13.2 2.5 5 13.5h5.6l-1 8 8.4-11.3h-5.7z"/>',
    "play": '<path d="M7 5.2v13.6a.8.8 0 0 0 1.2.7l11-6.8a.8.8 0 0 0 0-1.4l-11-6.8a.8.8 0 0 0-1.2.7z"/>',
    "film": '<rect x="3" y="5" width="18" height="14" rx="3.5"/><path d="M7.5 5v14M16.5 5v14M3 9.5h4.5M3 14.5h4.5M16.5 9.5H21M16.5 14.5H21"/>',
    "spark": '<path d="M12 2.5c.7 5.2 3 7.6 8.5 8.5-5.5.9-7.8 3.3-8.5 8.5-.7-5.2-3-7.6-8.5-8.5 5.5-.9 7.8-3.3 8.5-8.5z"/>',
    "up": '<path d="M12 16V4M7 9l5-5 5 5M5 20h14"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/>',
    "share": '<path d="M12 15V3M7 8l5-5 5 5M5 13v6a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-6"/>',
    "dl": '<path d="M12 4v12M7 11l5 5 5-5M5 20h14"/>',
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5M12 7.8v.2"/>',
    "wifi": '<path d="M2.5 9a15 15 0 0 1 19 0M5.8 12.6a10 10 0 0 1 12.4 0M9.2 16.2a5 5 0 0 1 5.6 0"/><path d="M12 19.6v.1"/>',
    "warn": '<path d="M12 3.5 2.8 19.5h18.4z"/><path d="M12 10v4.5M12 17.2v.1"/>',
    "pause": '<path d="M9 5v14M15 5v14"/>',
    "bell": '<path d="M6 16V11a6 6 0 0 1 12 0v5l1.5 2h-15zM10 20.5a2.2 2.2 0 0 0 4 0"/>',
    "photo": '<rect x="3.5" y="5" width="17" height="14" rx="3"/><circle cx="9" cy="10" r="1.6"/><path d="m4 17 5-4.5 3.5 3 3-2.5 4.5 4"/>',
    "mic": '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21"/>',
    "sliders": '<path d="M4 8h9M17 8h3M4 16h3M11 16h9"/><circle cx="15" cy="8" r="2"/><circle cx="9" cy="16" r="2"/>',
    "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18"/>',
    "trash": '<path d="M5 7h14M9.5 7V4.5h5V7M7 7l.8 12.5h8.4L17 7"/>',
    "list": '<path d="M8 6.5h12M8 12h12M8 17.5h12"/><path d="M4 6.5v.1M4 12v.1M4 17.5v.1"/>',
}


def ic(n, cls="", style="", fill=False):
    f = " f" if fill else ""
    return f'<svg class="i{f} {cls}" viewBox="0 0 24 24" style="{style}" aria-hidden="true">{IC[n]}</svg>'


def status_bar(android=False):
    if android:
        return '<div class="abs" style="top:14px;left:50%;width:14px;height:14px;border-radius:7px;background:#000;transform:translateX(-50%);z-index:6"></div><div class="sb" style="padding:0 28px 9px;font-weight:500"><span>9:41</span><span class="r"><i class="sig"></i><i class="bat"></i></span></div>'
    return '<div class="island"></div><div class="sb"><span>9:41</span><span class="r"><i class="sig"></i><i class="bat"></i></span></div>'


def phone(body, theme="dark", android=False, extra=""):
    cls = "phone and" if android else "phone"
    home = '<div class="and-nav"></div>' if android else '<div class="homebar"></div>'
    return f'<div class="{cls}" data-theme="{theme}" {extra}>{status_bar(android)}{body}{home}</div>'


def board(items, theme="dark", name="board"):
    cells = "".join(f'<div><div class="lab">{lab}</div>{ph}</div>' for lab, ph in items)
    n = len(items)
    w = n * 390 + (n - 1) * 40 + 80
    html = (f'<!doctype html><meta charset="utf-8"><link rel="stylesheet" href="../base.css"><link rel="stylesheet" href="../lv.css">'
            f'<style>html,body{{background:{'#15161D' if theme == 'dark' else '#E7E8EE'}}}</style><body><div class="board {"dk" if theme == "dark" else ""}">{cells}</div>')
    with open(os.path.join(OUT, name + ".html"), "w") as f:
        f.write(html)
    return name, w


def img(n):
    return f'../img/{n}.jpg'


def nbar(title="", back="back", right=""):
    return (f'<div class="nbar"><div class="ib s" role="button" aria-label="Back">{ic(back)}</div><div class="tt">{title}</div>{right}</div>')


def credits_btn(label, n, disabled=False):
    return f'<div class="btn p split"><span>{label}</span><span class="bolt">{ic("bolt", fill=True)}{n}</span></div>'


def poster(imgn, dur, radius=20):
    return f'<div class="poster16" style="border-radius:{radius}px"><img src="{img(imgn)}" alt=""><div class="dur">{dur}</div></div>'


# ------------------------------------------------------------------ screens
def s_create_card(theme="dark"):
    chips = "".join(f'<div class="chip">{ic("spark")}{t}</div>' for t in ("How bees make honey", "3 focus tips"))
    body = f'''
<div class="pad" style="margin-top:8px"><div class="ib s">{ic("x")}</div></div>
<div class="pad" style="margin-top:30px"><div class="lt" style="color:var(--text2);border-left:3px solid var(--primary);padding-left:4px">A video about…</div></div>
<div class="pad row g8" style="margin-top:26px;flex-wrap:wrap">{chips}<div class="chip">{ic("spark")}Why forests matter</div></div>
<div class="pad abs" style="top:430px;left:0;right:0">
 <div class="surf row g16" style="padding:16px;min-height:88px;border-radius:22px" role="button" aria-label="Summarize a long video. Up to 2 hours in, 5 minutes out.">
  <div class="filmtile" style="width:52px;height:52px;border-radius:15px;flex:none;position:relative">{ic("film", style="width:26px;height:26px")}
   <svg class="i f" viewBox="0 0 24 24" style="position:absolute;right:3px;top:3px;width:15px;height:15px;color:#fff"><path d="M12 2.5c.7 5.2 3 7.6 8.5 8.5-5.5.9-7.8 3.3-8.5 8.5-.7-5.2-3-7.6-8.5-8.5 5.5-.9 7.8-3.3 8.5-8.5z"/></svg></div>
  <div style="flex:1"><div class="hl">Summarize a long video</div><div class="sh" style="margin-top:2px">Up to 2 h in. 5 min out.</div></div>
  <div style="color:var(--text2)">{ic("chev")}</div>
 </div>
</div>
<div class="pad row abs" style="top:600px;left:0;right:0;justify-content:space-between"><div class="row g8"><div class="ib s">{ic("photo")}</div><div class="ib s">{ic("mic")}</div></div><div class="ib s">{ic("sliders")}</div></div>
<div class="pad row g8 abs" style="top:664px;left:0"><div class="pill">YouTube</div><div class="pill">1 min</div><div class="pill">Auto look</div></div>
<div class="cta"><div class="btn p split"><span>Create</span><span class="bolt">{ic("bolt", fill=True)}1</span></div><div class="sub">36 credits left</div></div>'''
    return phone(body, theme)


def s_videos_banner(theme="dark"):
    body = f'''
<div class="pad" style="display:flex;justify-content:space-between;align-items:center;margin-top:10px"><div class="lt">Videos</div>
 <div class="row g8"><div class="pill" style="height:36px;padding:0 12px">{ic("bolt", fill=True, style="width:15px;height:15px;color:var(--primary)")}36</div></div></div>
<div class="pad" style="margin-top:18px"><div class="brandgrad onbrand" style="border-radius:26px;padding:18px 18px 20px;box-shadow:var(--shadow2)" role="group" aria-label="Long video summary, cutting, 88 percent, about 1 minute left">
  <div class="row" style="justify-content:space-between"><div class="hl">Long video summary</div><div class="sh" style="color:#fff;opacity:.92">About 1 min left</div></div>
  <div class="bar" style="margin-top:16px"><i style="width:88%"></i></div>
  <div class="row g8" style="margin-top:14px;font:400 15px/20px var(--font)">{ic("spark", fill=True, style="width:15px;height:15px;color:#fff")}Cutting the best moments · 88%</div></div></div>
<div class="pad" style="margin-top:14px"><div class="surf row g12" style="min-height:60px;padding:0 16px" role="button" aria-label="Long videos, 3">
  <div style="color:var(--primary)">{ic("film")}</div><div class="hl" style="flex:1">Long videos</div><div class="sh">3</div><div style="color:var(--text2)">{ic("chev")}</div></div></div>
<div class="pad" style="margin-top:18px"><div class="poster" style="height:178px;border-radius:24px"><img class="cover" src="{img("forest")}" alt=""><div class="dur">1:31</div></div>
 <div class="vt" style="font-size:17px">How a forest breathes</div><div class="sh" style="margin-top:2px">Today</div></div>
<div class="tabbar"><div class="tab on">{ic("play", style="width:22px;height:22px")}Videos</div><div class="tab">{ic("photo", style="width:22px;height:22px")}Media</div></div>
<div class="fab grad" aria-label="New video">{ic("play", fill=True)}</div>'''
    return phone(body, theme)


def s_picker():
    names = [("seats", "0:42"), ("hosts", "2:00:00"), ("dragon", "12:08"), ("host", "0:19"), ("rocket", "1:12:30"), ("desk", "46:12"),
             ("admin", "3:05"), ("iss", "0:58"), ("closeout", "24:40"), ("seats", "8:10"), ("host", "1:03"), ("dragon", "0:27")]
    cells = "".join(f'<div><img src="{img(n)}" alt=""><span>{d}</span></div>' for n, d in names)
    body = f'''
<div class="sysnote">System video picker: Android Photo Picker / iOS Photos.<br>Owned by the phone, not by our app. One video, videos only.</div>
<div class="abs" style="left:0;right:0;top:140px;bottom:0;background:var(--surface);border-radius:30px 30px 0 0;overflow:hidden;outline:2px dashed var(--text2);outline-offset:-10px">
 <div style="padding:18px 22px 10px;display:flex;justify-content:space-between;align-items:center"><div class="hl">Videos</div><div class="sh" style="color:var(--primary);font-weight:600">Cancel</div></div>
 <div class="pickgrid" style="margin-top:6px">{cells}</div></div>'''
    return phone(body)


def s_checking():
    body = f'''
{nbar("Summarize a long video", "x")}
<div class="pad" style="margin-top:14px"><div class="poster16" style="border-radius:22px"><img src="{img("hosts")}" alt=""><div class="dur">2:00:00</div></div>
 <div class="row g8" style="margin-top:14px;font:500 15px/20px var(--font);color:var(--text2)">2 h 0 min · 695 MB</div></div>
<div class="abs" style="left:20px;right:20px;bottom:96px"><div class="row g16" style="border-radius:32px;padding:14px 20px;background:var(--surface);box-shadow:inset 0 0 0 2px var(--primary)" role="status" aria-label="Checking your video. A few seconds.">
 <div style="color:var(--primary)">{ic("spark", fill=True)}</div><div style="flex:1"><div class="hl">Checking your video</div><div class="fn">A few seconds</div></div><div class="spin" style="border-color:var(--surface3);border-top-color:var(--primary)"></div></div>
 <div class="btn txt" style="margin-top:8px">Cancel</div></div>'''
    return phone(body)


def quote_rows(rows):
    return '<div class="surf" style="margin-top:14px">' + "".join(f'<div class="listrow"><div class="lr-k">{k}</div><div class="lr-v">{v}</div></div>' for k, v in rows) + '</div>'


def s_quote(theme="dark", android=False):
    top = (f'<div class="and-top"><div class="ib s" style="background:transparent">{ic("back")}</div><div class="tt">Summarize a long video</div></div>' if android else nbar("Summarize a long video"))
    body = f'''
{top}
<div class="pad" style="margin-top:6px">{poster("hosts", "2:00:00", 22)}
 <div class="row" style="justify-content:space-between;margin-top:18px;align-items:flex-end"><div><div class="big">24 credits</div><div class="sh" style="margin-top:2px">About 2 hours of video</div></div>
  <div class="fn" style="text-align:right">1 credit for every<br>5 minutes of video</div></div>
 {quote_rows([("Summary", "About 5 minutes"), ("Time", "About 4 to 7 minutes"), ("Upload", "695 MB · about 2 min"), ("Balance", "60 credits · 36 left after")])}
 <div class="surf row g12" style="margin-top:12px;min-height:56px;padding:0 16px" role="button" aria-label="Options: language and focus"><div style="color:var(--text2)">{ic("sliders")}</div><div class="lr-v">Options</div><div class="sh">Language, focus</div><div style="color:var(--text2)">{ic("chev")}</div></div>
</div>
<div class="cta">{credits_btn("Summarize", 24)}<div class="sub">Nothing is charged until the upload finishes.<br>You can leave the app: we tell you when it is ready.</div></div>'''
    return phone(body, theme, android)


def s_quote_over():
    body = f'''
{nbar("Summarize a long video")}
<div class="pad" style="margin-top:6px">{poster("hosts", "2:00:00", 22)}
 <div class="note wn" style="margin-top:18px">{ic("warn")}<div><b>This video is 2 h 0 min.</b> Pro allows up to 31 min. Max allows up to 2 h 3 min.</div></div>
 {quote_rows([("Your plan", "Pro · up to 31 min"), ("Max plan", "Up to 2 h 3 min"), ("Price", "24 credits on every plan")])}
 <div class="fn" style="margin-top:12px;padding:0 4px">You can also choose a shorter video. Cutting a part out of a long one is not in this version.</div>
</div>
<div class="cta"><div class="btn p">See plans</div><div class="btn txt" style="margin-top:4px">Choose another video</div></div>'''
    return phone(body)


def s_quote_daily():
    body = f'''
{nbar("Summarize a long video")}
<div class="pad" style="margin-top:6px">{poster("hosts", "2:00:00", 22)}
 <div class="note info" style="margin-top:18px">{ic("clock")}<div><b>That is today's limit.</b> You have started 10 long summaries today. You can start another after 01:00.</div></div>
 <div class="row" style="justify-content:space-between;margin-top:18px;align-items:flex-end"><div><div class="big">24 credits</div><div class="sh" style="margin-top:2px">About 2 hours of video</div></div></div>
 {quote_rows([("Summary", "About 5 minutes"), ("Time", "About 4 to 7 minutes"), ("Balance", "60 credits")])}
</div>
<div class="cta"><div class="btn dis" aria-disabled="true">Available after 01:00</div><div class="sub">The limit resets every day at 01:00 your time.</div></div>'''
    return phone(body)


STAGES = [
    ("Uploading", "Sending it. You can leave the app."),
    ("Checking", "Making sure we can read it."),
    ("Listening", "Reading what is said, part by part."),
    ("Finding the best moments", "Choosing what matters most."),
    ("Cutting", "Putting the moments together."),
    ("Finishing", "Getting your summary ready."),
]


def stepper(now):
    out = []
    for i, (n, ex) in enumerate(STAGES):
        st = "done" if i < now else ("now" if i == now else "todo")
        dot = f'<div class="dot done">{ic("check")}</div>' if st == "done" else f'<div class="dot {st}"></div>'
        exh = f'<div class="ex">{ex}</div>' if st == "now" else ""
        out.append(f'<div class="step {st}">{dot}<div><div class="nm">{n}</div>{exh}</div></div>')
    return "".join(out)


def s_progress(now, pct, eta, label, head_img="hosts", overlay=None):
    desc = f"{STAGES[now][0]}, {pct} percent, {label}"
    body = f'''
{nbar("Long video summary", "x")}
<div class="pad" style="margin-top:6px"><div class="poster16" style="border-radius:22px"><img src="{img(head_img)}" alt="" style="filter:brightness(.55) saturate(.8)"><div class="abs" style="left:0;right:0;bottom:0;padding:14px 16px 16px">
  <div class="onbrand"><div class="bar"><i style="width:{pct}%"></i></div></div>
  <div class="row" style="justify-content:space-between;margin-top:8px;font:600 15px/20px var(--font);color:#fff"><span>{STAGES[now][0]} · {pct}%</span><span style="font-weight:500">{label}</span></div></div></div></div>
<div class="pad" style="margin-top:22px" role="list" aria-label="{desc}">{stepper(now)}</div>
<div class="pad abs" style="left:0;right:0;bottom:104px"><div class="surf row g12" style="min-height:64px;padding:0 16px"><div style="color:var(--primary)">{ic("bell")}</div><div class="lr-v" style="font-weight:500">Tell me when it's ready</div><div class="sw" role="switch" aria-checked="true"></div></div></div>
<div class="cta"><div class="btn txt" style="color:var(--text)">{eta}</div></div>'''
    return phone(body)


def moments_list(rows, extra_hidden=0):
    out = []
    for n, (src, dur, title, orig) in enumerate(rows, 1):
        go = f'<div class="go" aria-label="Open in your original video at {src}">{ic("film")}</div>' if orig else ''
        out.append(f'<div class="moment" role="button" aria-label="Moment {n} of 14. {title}. At {src} in your video. {dur}. Double tap to play it in the summary."><div class="n">{n}</div><div class="tx"><div class="ti">{title}</div><div class="me">{src} in your video · {dur}</div></div>{go}</div>')
    return "".join(out)


def s_result():
    rows = [("2:32", "0:11", "Emotional final phone call and start of crew ingress", True),
            ("20:50", "0:20", "Formal comm checks completed with SpaceX", True),
            ("24:12", "0:21", "Seat rotation to launch position", True),
            ]
    body = f'''
{nbar("Your summary", "back", f'<div class="ib s" aria-label="More">{ic("list")}</div>')}
<div class="pad" style="margin-top:4px;height:760px;overflow:hidden"><div class="poster16" style="border-radius:22px"><img src="{img("seats")}" alt="">
  <div class="abs" style="inset:0;display:flex;align-items:center;justify-content:center"><div style="width:64px;height:64px;border-radius:32px;background:rgba(0,0,0,.6);display:flex;align-items:center;justify-content:center;color:#fff">{ic("play", fill=True, style="width:28px;height:28px")}</div></div><div class="dur">5:00</div></div>
 <div class="t2" style="margin-top:16px">Crew-2 launch, part 2</div>
 <div class="sh" style="margin-top:2px">5:00 · from a 2 h video · 14 moments</div>
 <div class="row g12" style="margin-top:16px"><div class="btn p" style="flex:1">{ic("share")}Share</div><div class="btn tonal" style="flex:1">{ic("dl")}Save</div></div>
 <div class="hl" style="margin-top:22px">Moments</div>
 <div class="surf" style="margin-top:10px;padding:2px 0">{moments_list(rows)}<div class="moment" style="min-height:52px;justify-content:center;color:var(--primary);font:600 15px/20px var(--font)">Show all 14</div></div>
 <div class="fn" style="margin-top:14px;padding:0 4px;line-height:20px">24 credits used · We keep this for 30 days. Save it to your phone to keep it for good.</div>
</div><div class="abs" style="left:0;right:0;bottom:0;height:110px;background:linear-gradient(transparent,var(--bg) 70%)"></div>'''
    return phone(body)


def s_fail_safety():
    body = f'''
{nbar("Long video summary", "back")}
<div class="pad" style="margin-top:64px;text-align:center"><div style="width:72px;height:72px;border-radius:36px;background:var(--surface2);margin:0 auto;display:flex;align-items:center;justify-content:center;color:var(--text)">{ic("info", style="width:34px;height:34px")}</div>
 <div class="t2" style="margin-top:22px">Summary not made</div>
 <div class="bd" style="margin-top:12px;color:var(--text2)">We can't make a summary of this video. If you had something else in mind, try a different request or video.</div>
 <div class="status st-ok" style="margin-top:20px">{ic("check")}24 credits returned</div></div>
<div class="cta"><div class="btn p">Choose another video</div><div class="btn txt" style="margin-top:4px">Back to long videos</div></div>'''
    return phone(body)


def s_fail_paused():
    body = f'''
{nbar("Summarize a long video", "back")}
<div class="pad" style="margin-top:64px;text-align:center"><div style="width:72px;height:72px;border-radius:36px;background:var(--surface2);margin:0 auto;display:flex;align-items:center;justify-content:center;color:var(--text)">{ic("pause", style="width:34px;height:34px")}</div>
 <div class="t2" style="margin-top:22px">Paused for now</div>
 <div class="bd" style="margin-top:12px;color:var(--text2)">Video creation is paused on your account for now. Please try again later.</div>
 <div class="status st-idle" style="margin-top:20px">Nothing was charged</div></div>
<div class="cta"><div class="btn tonal">OK</div></div>'''
    return phone(body)


def s_fail_continue():
    body = f'''
{nbar("Long video summary", "back")}
<div class="pad" style="margin-top:64px;text-align:center"><div style="width:72px;height:72px;border-radius:36px;background:var(--dangerC);margin:0 auto;display:flex;align-items:center;justify-content:center;color:var(--danger)">{ic("warn", style="width:34px;height:34px")}</div>
 <div class="t2" style="margin-top:22px">It didn't finish</div>
 <div class="bd" style="margin-top:12px;color:var(--text2)">Something went wrong on our side, not on your phone. We returned your 24 credits. Continuing takes them again and keeps the work already done.</div>
 <div class="status st-ok" style="margin-top:20px">{ic("check")}24 credits returned</div></div>
<div class="cta">{credits_btn("Continue", 24)}<div class="btn txt" style="margin-top:4px">Not now</div></div>'''
    return phone(body)


def item(imgn, title, meta, chip, tone, icon=None, tile=False):
    pst = (f'<div class="pst filmtile">{ic("film", style="width:28px;height:28px")}</div>' if tile else f'<div class="pst"><img src="{img(imgn)}" alt=""></div>')
    ico = ic(icon) if icon else ""
    return f'<div class="surf item" role="button">{pst}<div style="min-width:0"><div class="ti">{title}</div><div class="me">{meta}</div><div class="status {tone}">{ico}{chip}</div></div></div>'


def s_list():
    body = f'''
{nbar("Long videos")}
<div class="pad" style="margin-top:8px">
 {item(None, "Family trip, Lisbon", "1 h 12 min · 15 credits", "Cutting · 88%", "st-work", "clock", tile=True)}
 {item("admin", "Crew-2 launch, part 2", "5:00 from 2 h · 24 credits", "Ready", "st-ok", "check")}
 {item("host", "Wedding, ceremony", "46 min · 10 credits returned", "Didn't finish", "st-bad", "warn")}
</div>
<div class="tabbar"><div class="tab on">{ic("play", style="width:22px;height:22px")}Videos</div><div class="tab">{ic("photo", style="width:22px;height:22px")}Media</div></div>
<div class="fab grad" aria-label="New video">{ic("play", fill=True)}</div>'''
    return phone(body)


def s_empty():
    frames = ('<div class="abs filmtile" style="width:112px;height:150px;border-radius:22px;left:34px;top:34px;transform:rotate(-9deg);opacity:.55"></div>'
              '<div class="abs filmtile" style="width:112px;height:150px;border-radius:22px;left:88px;top:28px;transform:rotate(8deg);opacity:.8"></div>'
              f'<div class="abs filmtile" style="width:122px;height:162px;border-radius:24px;left:62px;top:24px;box-shadow:var(--shadow2)">{ic("film", style="width:46px;height:46px")}</div>')
    body = f'''
{nbar("Long videos")}
<div class="pad" style="margin-top:70px;text-align:center"><div style="position:relative;width:240px;height:210px;margin:0 auto">{frames}</div>
 <div class="t2" style="margin-top:20px">No long videos yet</div>
 <div class="bd" style="margin-top:10px;color:var(--text2)">Summarize a video of up to 2 hours into a 5&#8209;minute highlight video.</div></div>
<div class="cta"><div class="btn p">{ic("film")}Choose a video</div></div>'''
    return phone(body)


def s_upload_sheet_android():
    body = f'''
{s_quote_bg()}
<div class="scrim"></div>
<div class="sheet" role="dialog" aria-label="Upload this video?"><div class="grab"></div>
 <div class="t2">Upload this video?</div>
 <div class="bd" style="margin-top:6px;color:var(--text2)">6.4 GB · About 27 min on this connection</div>
 <div class="note info" style="margin-top:14px">{ic("wifi")}<div>You are on mobile data. This will use 6.4 GB.</div></div>
 <div class="btn p" style="margin-top:18px">Upload when on Wi-Fi</div><div class="btn tonal" style="margin-top:10px">Upload now</div><div class="btn txt" style="margin-top:4px">Cancel</div></div>'''
    return phone(body, android=True)


def s_quote_bg():
    return f'''<div class="and-top"><div class="ib s" style="background:transparent">{ic("back")}</div><div class="tt">Summarize a long video</div></div>
<div class="pad" style="margin-top:6px">{poster("rocket", "1:12:30", 22)}<div class="big" style="margin-top:18px">15 credits</div></div>'''


def s_upload_sheet_ios():
    body = f'''
{nbar("Summarize a long video")}
<div class="pad" style="margin-top:6px">{poster("rocket", "1:12:30", 22)}<div class="big" style="margin-top:18px">15 credits</div></div>
<div class="scrim"></div>
<div class="ios-sheet" role="dialog" aria-label="Upload this video?"><div class="grp"><div class="msg"><b style="color:var(--text);font-size:15px">Upload this video?</b><br>6.4 GB · About 27 min on this connection.<br>You are on mobile data. This will use 6.4 GB.</div>
 <div class="act b">Upload when on Wi-Fi</div><div class="act">Upload now</div></div><div class="grp"><div class="act b" style="box-shadow:none">Cancel</div></div></div>'''
    return phone(body)


def progress_bg(android=False):
    top = (f'<div class="and-top"><div class="ib s" style="background:transparent">{ic("x")}</div><div class="tt">Long video summary</div></div>' if android else nbar("Long video summary", "x"))
    return f'''{top}
<div class="pad" style="margin-top:6px"><div class="poster16" style="border-radius:22px"><img src="{img("hosts")}" alt="" style="filter:brightness(.55) saturate(.8)"><div class="abs" style="left:0;right:0;bottom:0;padding:14px 16px 16px"><div class="onbrand"><div class="bar"><i style="width:34%"></i></div></div><div class="row" style="justify-content:space-between;margin-top:8px;font:600 15px/20px var(--font);color:#fff"><span>Listening · 34%</span><span style="font-weight:500">About 3 min left</span></div></div></div></div>
<div class="pad" style="margin-top:22px">{stepper(2)}</div>'''


def s_cancel_android():
    body = f'''{progress_bg(True)}<div class="scrim"></div>
<div class="dlg" role="alertdialog" aria-label="Stop this summary?"><h3>Stop this summary?</h3>
 <p>You get all 24 credits back. The summary is not made.</p>
 <div class="row g12" style="margin-top:14px"><div class="sw" style="width:44px;height:28px"></div><div class="sh" style="color:var(--text)">Also delete the uploaded video</div></div>
 <div class="acts"><b>Keep going</b><b>Stop summary</b></div></div>'''
    return phone(body, android=True)


def s_cancel_ios():
    body = f'''{progress_bg(False)}<div class="scrim"></div>
<div class="ios-sheet" role="alertdialog" aria-label="Stop this summary?"><div class="grp"><div class="msg"><b style="color:var(--text);font-size:15px">Stop this summary?</b><br>You get all 24 credits back. The summary is not made.</div>
 <div class="act d">Stop and delete the uploaded video</div><div class="act d">Stop summary</div></div><div class="grp"><div class="act b" style="box-shadow:none">Keep going</div></div></div>'''
    return phone(body)


if __name__ == "__main__":
    boards = [
        board([("1 · Create, with the card", s_create_card()), ("2 · Videos: running summary", s_videos_banner()),
               ("3 · Handoff: the phone's own picker", s_picker()), ("4 · Checking your video", s_checking())], name="r223_1_entry"),
        board([("5a · Quote (Max, 2 h video)", s_quote()), ("5b · Quote: over plan limit", s_quote_over()),
               ("5c · Quote: daily limit", s_quote_daily())], name="r223_2_quote"),
        board([("5d · Quote, light theme", s_quote(theme="light")), ("5e · Quote on Android (Material 3)", s_quote(android=True))], name="r223_7_light_android"),
        board([("6a · Progress: Uploading", s_progress(0, 42, "Stop upload", "695 MB · about 1 min left", "hosts")),
               ("6b · Progress: Listening", s_progress(2, 34, "Stop this summary", "About 3 min left")),
               ("6c · Progress: Cutting", s_progress(4, 88, "Stop this summary", "About 1 min left"))], name="r223_3_progress"),
        board([("7 · Result", s_result()), ("8a · Long videos: 3 items", s_list()), ("8b · Long videos: empty", s_empty())], name="r223_4_result_list"),
        board([("9a · Safety stop", s_fail_safety()), ("9b · Account paused", s_fail_paused()),
               ("9c · Failed: Continue", s_fail_continue())], name="r223_5_failures"),
        board([("10a · Android: upload size sheet", s_upload_sheet_android()), ("10b · iOS: upload size dialog", s_upload_sheet_ios()),
               ("10c · Android: stop dialog", s_cancel_android()), ("10d · iOS: stop action sheet", s_cancel_ios())], name="r223_6_platform"),
    ]
    with open(os.path.join(OUT, "phone.txt"), "w") as f:
        for n, w in boards:
            f.write(f"{n} {w} 960\n")
    print([b[0] for b in boards])
