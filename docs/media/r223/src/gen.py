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
    "scissors": '<circle cx="6" cy="6.5" r="2.6"/><circle cx="6" cy="17.5" r="2.6"/><path d="M8.2 8 20 18M8.2 16 20 6"/>',
    "minus": '<path d="M5 12h14"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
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

# ------------------------------------------------------------------ Create with a video attached (the entry point: the attach button)
def footage_chip(name, meta, imgn, dur, trimmed=None, checking=False, bad=False):
    if checking:
        return f"""<div class="surf footage" role="group" aria-label="{name}, checking your video"><div class="fp shim"></div><div class="ft"><div class="fname">{name}</div>
 <div class="row g8 fmeta" style="margin-top:6px"><div class="spin" style="width:16px;height:16px;border-width:2px;border-color:var(--surface3);border-top-color:var(--primary)"></div>Checking your video…</div></div></div>"""
    tr = f'<div class="status st-work" style="margin-top:6px">{ic("scissors")}Trimmed</div>' if trimmed else ""
    metal = trimmed or meta
    return f"""<div class="surf footage" role="group" aria-label="{name}, {metal}"><div class="fp"><img src="{img(imgn)}" alt=""><div class="dur" style="font-size:11px;height:20px;line-height:20px;padding:0 6px;right:6px;bottom:6px">{dur}</div></div>
 <div class="ft"><div class="fname">{name}</div><div class="fmeta">{metal}</div>{tr}
  <div class="row g8" style="margin-top:8px"><div class="pill" style="height:44px;padding:0 16px;background:var(--primaryC);color:var(--primary)">{ic("scissors", style="width:18px;height:18px;color:var(--primary)")}Trim</div></div></div>
 <div class="ib s" style="align-self:flex-start;flex:none" aria-label="Remove video">{ic("x")}</div></div>"""


def create_body(brief=None, count=None, examples=False, chips="", photos=False, live=None, note=None, cta=None, caption="", length="Auto · 5 min", android=False, attach_badge="1", hint=False, hint_over=False):
    ph = '<div class="lt" style="color:var(--text2);border-left:3px solid var(--primary);padding-left:4px">What should we look for?</div>'
    txt = ph if brief is None else f'<div class="lt" style="border-left:3px solid var(--primary);padding-left:4px">{brief}</div>'
    cnt = ""
    if count is not None:
        cnt = f'<div class="fn row" style="justify-content:space-between;margin-top:8px"><span>{"Anything to focus on? Optional." if brief is None else ("The first 300 characters matter most." if hint_over else "")}</span><span>{count} / 600</span></div>'
    ex = ""
    if examples:
        ex = '<div class="row g8" style="margin-top:18px;flex-wrap:wrap">' + "".join(f'<div class="chip">{ic("spark")}{t}</div>' for t in ("The key decisions", "Only the goals", "The funniest moments")) + '</div>'
    ph_html = ""
    if photos:
        ph_html = (f'<div style="margin-top:12px;opacity:.45;filter:saturate(.7)" class="row g8"><div style="width:52px;height:52px;border-radius:12px;overflow:hidden"><img class="cover" src="{img("forest")}" alt=""></div>'
                   f'<div style="width:52px;height:52px;border-radius:12px;overflow:hidden"><img class="cover" src="{img("honey")}" alt=""></div><div class="fn" style="margin-left:4px">2 photos</div></div>'
                   f'<div class="note wn" style="margin-top:10px;padding:12px 14px">{ic("info")}<div style="flex:1">Photos are not used when you summarize a video.<div style="color:var(--primary);font-weight:600;margin-top:4px">Remove photos</div></div></div>')
    liveh = f'<div style="margin-top:14px">{live}</div>' if live else ""
    noteh = f'<div style="margin-top:14px">{note}</div>' if note else ""
    hintb = ""
    if hint:
        hintb = f'<div class="abs" style="left:20px;right:96px;bottom:238px;z-index:7"><div class="surf" style="padding:14px 16px;border-radius:18px;box-shadow:var(--shadow2),inset 0 0 0 1px var(--primary)"><div class="hl" style="font-size:15px">Attach a long video</div><div class="sh" style="margin-top:2px">We will summarize it: you choose what to look for.</div><div style="color:var(--primary);font:600 15px/44px var(--font)">Got it</div></div></div>'
    clabel, ccred, cstyle = cta or ("Create", None, "p")
    btn = (f'<div class="btn p split"><span>{clabel}</span><span class="bolt">{ic("bolt", fill=True)}{ccred}</span></div>' if cstyle == "p" and ccred is not None
           else (f'<div class="btn p">{clabel}</div>' if cstyle == "p" else f'<div class="btn dis" aria-disabled="true">{clabel}</div>'))
    badge = f'<span class="abs" style="right:-2px;top:-2px;min-width:20px;height:20px;border-radius:10px;background:var(--primary);color:var(--bg);font:700 12px/20px var(--font);text-align:center">{attach_badge}</span>' if attach_badge else ""
    top = f'<div class="pad" style="margin-top:8px"><div class="ib s">{ic("x")}</div></div>'
    return f"""{top}
<div class="pad" style="margin-top:22px">{txt}{cnt}{ex}<div style="margin-top:16px">{chips}</div>{ph_html}{liveh}{noteh}</div>
{hintb}
<div class="dock"><div class="row" style="justify-content:space-between"><div class="row g8"><div class="ib s" style="position:relative">{ic("photo")}{badge}</div><div class="ib s">{ic("mic")}</div></div><div class="ib s">{ic("sliders")}</div></div>
 <div class="row g8"><div class="pill">{length}{ic("chev", style="transform:rotate(90deg)")}</div></div>
 {btn}<div class="fn" style="text-align:center">{caption}</div></div>"""


def live_line(cr, summary="about 5 min", eta="4 to 7 min", extra=""):
    return (f'<div class="row g12" style="font:500 15px/21px var(--font)"><div style="color:var(--primary);flex:none">{ic("bolt", fill=True, style="width:18px;height:18px")}</div>'
            f'<div><span style="font-weight:700">{cr}</span> · {summary} summary<div class="fn" style="margin-top:1px">Takes about {eta}. {extra}You can leave the app.</div></div></div>')


VID = dict(name="NASA_Crew2_Launch_Part2.mp4", meta="2 h 0 min · 695 MB", imgn="hosts", dur="2:00:00")


def s_create_hint():
    return phone(create_body(brief=None, hint=True, examples=False, chips="", length="1 min", attach_badge=None, cta=("Create", 1, "p"), caption="36 credits left").replace("What should we look for?", "A video about…"))


def s_create_checking():
    return phone(create_body(brief=None, count=0, examples=False, chips=footage_chip(VID["name"], "", "hosts", "", checking=True), cta=("Create", None, "d"), caption="36 credits left", length="Auto"))


def s_create_ready(theme="dark", android=False):
    body = create_body(brief="The key decisions", count=17, chips=footage_chip(**VID), live=live_line("24 credits"), cta=("Create", 24, "p"), caption="60 credits left", android=android)
    return phone(body, theme, android)


def s_create_photos():
    body = create_body(brief="The key decisions", count=17, chips=footage_chip(**VID), photos=True, live=live_line("24 credits"), cta=("Create", 24, "p"), caption="60 credits left", attach_badge="3")
    return phone(body)


def s_create_empty_brief():
    body = create_body(brief=None, count=0, examples=True, chips=footage_chip(**VID), live=live_line("24 credits"), cta=("Create", 24, "p"), caption="60 credits left")
    return phone(body)


def s_create_over():
    note = (f'<div class="note wn">{ic("warn")}<div><b>This video is 2 h 0 min.</b> Pro allows up to 31 min. Trim it to 31 min or less, or see Max (up to 2 h 3 min).'
            f'<div style="color:var(--primary);font-weight:600;margin-top:4px;line-height:44px">See plans</div></div></div>')
    body = create_body(brief="The key decisions", count=17, chips=footage_chip(**VID), note=note, cta=("Trim the video", None, "p"), caption="60 credits left")
    return phone(body)


def s_create_daily():
    note = f'<div class="note info">{ic("clock")}<div><b>That is today\'s limit.</b> You have started 30 long summaries today. You can start another after 01:00.</div></div>'
    body = create_body(brief="The key decisions", count=17, chips=footage_chip(**VID), live=live_line("24 credits"), note=note, cta=("Available after 01:00", None, "d"), caption="The limit resets every day at 01:00 your time.")
    return phone(body)


def s_create_multi(theme="dark"):
    c2 = footage_chip("Interview, Marta.mov", "46 min · 3.1 GB", "admin", "46:12")
    chips = footage_chip(**VID) + '<div style="height:10px"></div>' + c2
    live = live_line("34 credits", summary="about 5 min each", eta="5 to 8 min", extra="2 videos, one summary each. ")
    body = create_body(brief="The key decisions", count=17, chips=chips, live=live, cta=("Create", 34, "p"), caption="60 credits left", attach_badge="2")
    return phone(body, theme)


def s_trim():
    thumbs = ["seats", "hosts", "dragon", "host", "rocket", "desk", "admin", "iss", "closeout", "seats"]
    strip = "".join(f'<div style="flex:1;height:64px;overflow:hidden"><img class="cover" src="{img(t)}" alt=""></div>' for t in thumbs)
    body = f"""
{nbar("Trim", "x", '<div class="hl" style="color:var(--primary);min-width:48px;text-align:right;line-height:44px">Reset</div>')}
<div class="pad" style="margin-top:6px"><div class="poster16" style="border-radius:22px"><img src="{img("hosts")}" alt=""><div class="dur" style="left:12px;right:auto;bottom:12px">Start frame · 20:00</div></div>
 <div style="position:relative;margin-top:26px;height:64px;border-radius:14px;overflow:hidden"><div class="row" style="height:64px;gap:0">{strip}</div>
  <div class="abs" style="left:0;top:0;width:17%;height:64px;background:rgba(6,7,13,.72)"></div><div class="abs" style="right:0;top:0;width:33%;height:64px;background:rgba(6,7,13,.72)"></div></div>
 <div class="abs" style="left:69px;top:327px;width:22px;height:76px;border-radius:8px;background:var(--primary);box-shadow:0 0 0 2px var(--bg)" role="slider" aria-label="Start"></div>
 <div class="abs" style="left:245px;top:327px;width:22px;height:76px;border-radius:8px;background:var(--primary);box-shadow:0 0 0 2px var(--bg)" role="slider" aria-label="End"></div>
 <div class="row" style="justify-content:space-between;margin-top:20px">
  <div class="surf col" style="padding:12px 16px;flex:1;margin-right:10px"><div class="fn">Start</div><div class="hl">20:00</div><div class="row g8" style="margin-top:6px"><div class="ib s" style="width:44px;height:44px">{ic("minus")}</div><div class="ib s" style="width:44px;height:44px">{ic("plus")}</div></div></div>
  <div class="surf col" style="padding:12px 16px;flex:1"><div class="fn">End</div><div class="hl">1:20:00</div><div class="row g8" style="margin-top:6px"><div class="ib s" style="width:44px;height:44px">{ic("minus")}</div><div class="ib s" style="width:44px;height:44px">{ic("plus")}</div></div></div></div>
 <div class="fn" style="margin-top:8px">The buttons move by 10 s; hold for 1 min. You can also drag the handles.</div>
 <div class="surf" style="margin-top:14px"><div class="listrow"><div class="lr-k">Length</div><div class="lr-v">1 h 0 min of 2 h 0 min</div></div><div class="listrow"><div class="lr-k">Price</div><div class="lr-v">12 credits <span class="t2c" style="font-weight:400">(24 for the whole video)</span></div></div></div>
</div>
<div class="cta"><div class="btn p">Done</div></div>"""
    return phone(body)


def s_upload_sheet_android():
    body = create_body(brief="The key decisions", count=17, chips=footage_chip("Team offsite.mp4", "1 h 12 min · 6.4 GB", "rocket", "1:12:30"), live=live_line("15 credits", eta="4 to 7 min"), cta=("Create", 15, "p"), caption="60 credits left") + '<div class="scrim"></div>' + f"""
<div class="sheet" role="dialog" aria-label="Upload this video?"><div class="grab"></div>
 <div class="t2">Upload this video?</div>
 <div class="bd" style="margin-top:6px;color:var(--text2)">6.4 GB · About 27 min on this connection</div>
 <div class="note info" style="margin-top:14px">{ic("wifi")}<div>You are on mobile data. This will use 6.4 GB.</div></div>
 <div class="btn p" style="margin-top:18px">Upload when on Wi-Fi</div><div class="btn tonal" style="margin-top:10px">Upload now</div><div class="btn txt" style="margin-top:4px">Cancel</div></div>"""
    return phone(body, android=True)


def s_upload_sheet_ios():
    body = create_body(brief="The key decisions", count=17, chips=footage_chip("Team offsite.mp4", "1 h 12 min · 6.4 GB", "rocket", "1:12:30"), live=live_line("15 credits", eta="4 to 7 min"), cta=("Create", 15, "p"), caption="60 credits left") + f"""<div class="scrim"></div>
<div class="ios-sheet" role="dialog" aria-label="Upload this video?"><div class="grp"><div class="msg"><b style="color:var(--text);font-size:15px">Upload this video?</b><br>6.4 GB · About 27 min on this connection.<br>You are on mobile data. This will use 6.4 GB.</div>
 <div class="act b">Upload when on Wi-Fi</div><div class="act">Upload now</div></div><div class="grp"><div class="act b" style="box-shadow:none">Cancel</div></div></div>"""
    return phone(body)


def s_progress_multi():
    def vrow(imgn, name, step, pct, eta):
        return (f'<div class="surf" style="padding:12px;display:flex;gap:12px;align-items:center;margin-top:10px"><div style="width:96px;height:54px;border-radius:12px;overflow:hidden;flex:none"><img class="cover" src="{img(imgn)}" alt=""></div>'
                f'<div style="flex:1;min-width:0"><div class="hl" style="font-size:15px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{name}</div><div class="fn" style="margin:2px 0 8px">{step} · {pct}% · {eta}</div><div class="bar"><i style="width:{pct}%"></i></div></div></div>')
    body = f"""
{nbar("Long video summary", "x")}
<div class="pad" style="margin-top:8px"><div class="t2">2 summaries</div><div class="sh" style="margin-top:2px">34 credits · one summary for each video</div>
 {vrow("hosts", "NASA_Crew2_Launch_Part2.mp4", "Cutting", 88, "about 1 min left")}{vrow("admin", "Interview, Marta.mov", "Listening", 34, "about 3 min left")}</div>
<div class="pad abs" style="left:0;right:0;bottom:104px"><div class="surf row g12" style="min-height:64px;padding:0 16px"><div style="color:var(--primary)">{ic("bell")}</div><div class="lr-v" style="font-weight:500">Tell me when it's ready</div><div class="sw" role="switch" aria-checked="true"></div></div></div>
<div class="cta"><div class="btn txt" style="color:var(--text)">Stop all</div></div>"""
    return phone(body)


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
        board([("1a · Create: one-time hint", s_create_hint()), ("1b · Video attached: checking", s_create_checking()),
               ("1c · Video ready: brief + price", s_create_ready()), ("1d · Video and photos", s_create_photos())], name="r223_1_create_attach"),
        board([("2a · Trim, any length", s_trim()), ("2b · Over the plan limit (Pro)", s_create_over()),
               ("2c · Daily limit reached", s_create_daily())], name="r223_2_trim_limits"),
        board([("3a · Progress: Uploading", s_progress(0, 42, "Stop upload", "695 MB · about 1 min left", "hosts")),
               ("3b · Progress: Listening", s_progress(2, 34, "Stop this summary", "About 3 min left")),
               ("3c · Progress: Cutting", s_progress(4, 88, "Stop this summary", "About 1 min left")),
               ("3d · Two videos", s_progress_multi())], name="r223_3_progress"),
        board([("4a · Videos: running summary", s_videos_banner()), ("4b · Long videos: 3 items", s_list()), ("4c · Long videos: empty", s_empty())], name="r223_4_videos_list"),
        board([("5a · Result", s_result()), ("5b · Safety stop", s_fail_safety()), ("5c · Account paused", s_fail_paused()),
               ("5d · Failed: Continue", s_fail_continue())], name="r223_5_result_failures"),
        board([("6a · Android: upload size sheet", s_upload_sheet_android()), ("6b · iOS: upload size dialog", s_upload_sheet_ios()),
               ("6c · Android: stop dialog", s_cancel_android()), ("6d · iOS: stop action sheet", s_cancel_ios())], name="r223_6_platform"),
        board([("7a · Create, light theme", s_create_ready(theme="light")), ("7b · Create on Android (Material 3)", s_create_ready(android=True))], name="r223_7_light_android"),
        board([("8 · Brief examples (empty text)", s_create_empty_brief()), ("9 · Several videos (max 4)", s_create_multi())], name="r223_8_brief_multi"),
    ]
    with open(os.path.join(OUT, "phone.txt"), "w") as f:
        for n, w in boards:
            f.write(f"{n} {w} 960\n")
    print([b[0] for b in boards])
