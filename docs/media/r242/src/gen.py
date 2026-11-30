#!/usr/bin/env python3
"""R242: Create experience mockups (412x915, dark first). Run: python3 gen.py then ./shoot.sh. No model, no network: photos are drawn scenes (SVG), not real people."""
import os, random
HERE = os.path.dirname(os.path.abspath(__file__)); OUT = os.path.join(HERE, "html"); os.makedirs(OUT, exist_ok=True)

IC = {
 "x": '<path d="M6 6l12 12M18 6L6 18"/>', "chev": '<path d="M9 5l7 7-7 7"/>', "down": '<path d="M6 9l6 6 6-6"/>', "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
 "bolt": '<path d="M13.2 2.5 5 13.5h5.6l-1 8 8.4-11.3h-5.7z"/>', "play": '<path d="M7 5.2v13.6a.8.8 0 0 0 1.2.7l11-6.8a.8.8 0 0 0 0-1.4l-11-6.8a.8.8 0 0 0-1.2.7z"/>',
 "spark": '<path d="M12 2.5c.7 5.2 3 7.6 8.5 8.5-5.5.9-7.8 3.3-8.5 8.5-.7-5.2-3-7.6-8.5-8.5 5.5-.9 7.8-3.3 8.5-8.5z"/>',
 "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.5 2"/>', "wifi": '<path d="M2.5 9a15 15 0 0 1 19 0M5.8 12.6a10 10 0 0 1 12.4 0M9.2 16.2a5 5 0 0 1 5.6 0"/><path d="M12 19.6v.1"/>',
 "wifioff": '<path d="M2.5 9a15 15 0 0 1 19 0M5.8 12.6a10 10 0 0 1 12.4 0M9.2 16.2a5 5 0 0 1 5.6 0"/><path d="M12 19.6v.1M4 4l16 16"/>',
 "photo": '<rect x="3.5" y="5" width="17" height="14" rx="3"/><circle cx="9" cy="10" r="1.6"/><path d="m4 17 5-4.5 3.5 3 3-2.5 4.5 4"/>',
 "addphoto": '<path d="M13 4.5H7a3 3 0 0 0-3 3v9a3 3 0 0 0 3 3h10a3 3 0 0 0 3-3V11"/><path d="m4.5 17 4.5-4.5 3 2.5 3-2.5 4.5 4M18 3v6M15 6h6"/><circle cx="9" cy="9.5" r="1.4"/>',
 "mic": '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5.5 11a6.5 6.5 0 0 0 13 0M12 17.5V21"/>', "sliders": '<path d="M4 8h9M17 8h3M4 16h3M11 16h9"/><circle cx="15" cy="8" r="2"/><circle cx="9" cy="16" r="2"/>',
 "phone": '<rect x="6.5" y="2.5" width="11" height="19" rx="2.5"/><path d="M10.5 18.5h3"/>', "lib": '<rect x="7" y="3.5" width="13.5" height="13.5" rx="2.5"/><path d="M4 7.5v10A3 3 0 0 0 7 20.5h10M9 14l3-3 2.5 2 2-1.5 2 2.5"/><circle cx="12" cy="8" r="1"/>',
 "search": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m16 16 5 5"/>', "alert": '<circle cx="12" cy="12" r="9"/><path d="M12 7.5v5.5M12 16.2v.1"/>',
 "film": '<rect x="3" y="5" width="18" height="14" rx="3.5"/><path d="M7.5 5v14M16.5 5v14M3 9.5h4.5M3 14.5h4.5M16.5 9.5H21M16.5 14.5H21"/>', "play2": '<path d="M7 5.2v13.6l11-6.8z"/>',
 "back": '<path d="M15 5l-7 7 7 7"/>', "more": '<circle cx="12" cy="5.5" r="1.3"/><circle cx="12" cy="12" r="1.3"/><circle cx="12" cy="18.5" r="1.3"/>', "trash": '<path d="M5 7h14M9.5 7V4.5h5V7M7 7l.8 12.5h8.4L17 7"/>',
 "scissors": '<circle cx="6" cy="6.5" r="2.6"/><circle cx="6" cy="17.5" r="2.6"/><path d="M8.2 8 20 18M8.2 16 20 6"/>', "video": '<rect x="3" y="6" width="13" height="12" rx="3"/><path d="m16 10.5 5-3v9l-5-3"/>', "vid2": '<path d="M7 5.2v13.6l11-6.8z"/>',
}
def ic(n, cls="", fill=False, st=""):
    return f'<svg class="i {"f" if fill else ""} {cls}" viewBox="0 0 24 24" style="{st}">{IC[n]}</svg>'

_id = [0]
PAL = [("#8EC5F0","#DCEBF5","#5E7C6B","#3E6A4A","#7DB052"), ("#6FA8DC","#BFD9EC","#6B7C8F","#4A5E52","#5E9644"), ("#E8B77A","#F6DCA8","#6B5A68","#4A3F55","#6C8A4A"),
       ("#B8C7D6","#E8EEF3","#8794A3","#5C6B7B","#8FA86B"), ("#7FB6E0","#CFE6F5","#4F6F8F","#38557A","#5FA86A"), ("#A7BFD1","#E3ECF2","#6E8B7A","#3F6B52","#6FA05C"),
       ("#F0C9A0","#F9E8CF","#8C7A68","#5E4E42","#B58A5A"), ("#9DB8CC","#D8E4EC","#7C8C94","#51625E","#8DAA62")]
def scene(seed, kind=None):
    r = random.Random(seed); _id[0] += 1; g = f"g{_id[0]}"
    p = PAL[seed % len(PAL)]; k = kind if kind is not None else seed % 6
    s = f'<svg class="sc" viewBox="0 0 100 100" preserveAspectRatio="xMidYMid slice"><defs><linearGradient id="{g}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{p[0]}"/><stop offset="1" stop-color="{p[1]}"/></linearGradient></defs><rect width="100" height="100" fill="url(#{g})"/>'
    if k == 4:   # indoor: warm kitchen with round cakes
        s = f'<svg class="sc" viewBox="0 0 100 100" preserveAspectRatio="xMidYMid slice"><rect width="100" height="100" fill="#D9C7AE"/><rect y="58" width="100" height="42" fill="#B89B7A"/><rect x="0" y="52" width="100" height="8" fill="#E8DAC4"/>'
        for i in range(3): s += f'<circle cx="{22+i*28+r.randint(-3,3)}" cy="46" r="9" fill="#F4E3C1"/><circle cx="{22+i*28}" cy="40" r="6" fill="#D9774C"/>'
        s += f'<rect x="60" y="8" width="30" height="26" rx="3" fill="#B7A48A" opacity=".6"/></svg>'; return s
    s += f'<circle cx="{r.randint(15,85)}" cy="{r.randint(14,24)}" r="{r.randint(5,8)}" fill="#fff" opacity=".7"/>'
    pts = "0,62 " + " ".join(f"{x},{r.randint(26,46)}" for x in range(10, 100, 17)) + " 100,60 100,100 0,100"
    s += f'<polygon points="{pts}" fill="{p[2]}"/>'
    pts = "0,74 " + " ".join(f"{x},{r.randint(50,64)}" for x in range(6, 100, 20)) + " 100,70 100,100 0,100"
    s += f'<polygon points="{pts}" fill="{p[3]}"/>'
    s += f'<rect y="78" width="100" height="22" fill="{p[4]}"/>'
    if k == 1: s += f'<rect y="64" width="100" height="14" fill="#7FB4D8" opacity=".85"/>'
    if k == 2: s += f'<rect x="{r.randint(40,60)}" y="28" width="3" height="40" fill="#fff" opacity=".8"/>'
    if k == 3:
        x = r.randint(20, 60); s += f'<rect x="{x}" y="64" width="20" height="14" fill="#8B5E3C"/><polygon points="{x-2},64 {x+10},54 {x+22},64" fill="#5A3A24"/>'
    if k == 5: s += f'<polygon points="30,20 50,46 10,46" fill="#fff" opacity=".85"/>'
    return s + "</svg>"

def tile(seed, vid=None, state=None, pct=0, sel=None, kind=None, big=False, size=None):
    st = f' style="width:{size}px;height:{size}px"' if size else ""
    h = f'<div class="tile {"fail" if state=="fail" else ""}"{st}>{scene(seed, kind)}'
    if vid and big: h += f'<div class="play">{ic("play2", fill=True)}</div>'
    if vid: h += f'<div class="dur">{ic("play2", fill=True)}{vid}</div>'
    if state == "up": h += f'<div class="bar"><i style="width:{pct}%"></i></div>'
    if state == "wifi": h += f'<div class="ov">{ic("wifioff")}</div>'
    if state == "fail": h += '<div class="bad"><b>!</b></div>'
    if sel is not None: h += f'<div class="sel {"on" if sel else ""}">{ic("check") if sel else ""}</div>'
    return h + "</div>"

def stat(): return f'<div class="sb"><span>9:41</span><span class="r">{ic("wifi")}{ic("bolt", fill=True)}</span></div>'
def page(name, theme, body, ts=1, extra=""):
    html = f'<!doctype html><html data-theme="{theme}"><head><meta charset="utf-8"><meta name="viewport" content="width=412"><link rel="stylesheet" href="../style.css"><style>:root{{--ts:{ts}}}{extra}</style></head><body>{body}<div class="gest"></div></body></html>'
    open(os.path.join(OUT, name + ".html"), "w").write(html)
    with open(os.path.join(OUT, "phone.txt"), "a") as f: f.write(f"{name} 412 915\n")

# ---- shared pieces
def closebtn(): return f'<div class="xbtn">{ic("x")}</div>'
def chips(length="5 min", fmt="YouTube", look="Auto", auto=False):
    return (f'<div class="chips"><div class="chip">{ic("film" if False else "video")}{fmt}{ic("down","ch")}</div>'
            f'<div class="chip">{ic("clock")}{length}{ic("down","ch")}</div><div class="chip auto">{ic("spark",fill=True)}{look}{ic("down","ch")}</div></div>')
def actrow(credits=5, on=True, attach_on=False, wide=False, label="Create"):
    cr = f'{ic("bolt",fill=True)}{credits}'
    btn = f'<div class="create {"off" if not on else ""} {"wide" if wide else ""}">{label} {cr}</div>'
    return (f'<div class="act"><div class="cb {"on" if attach_on else ""}">{ic("addphoto")}</div><div class="cb">{ic("mic")}</div>'
            f'<div class="opt">{ic("sliders")}Options</div>{"" if wide else btn}</div>' + (f'<div class="pad" style="margin-top:10px">{btn}</div>' if wide else ""))
def counter(main, status="", action="", warn=False):
    st = f'<span class="st {"cd" if warn else ""}">· {status}</span>' if status else ""
    ac = f'<span class="act2">{action}</span>' if action else ""
    return f'<div class="cnt"><span class="main">{main}{ic("chev")}</span>{st}{ac}</div>'

def mixed_strip(states=None, n=9):
    seq = [("0:06",0),(None,1),(None,2),("0:17",3),(None,4),("0:14",5),(None,6),(None,7),("0:09",8),(None,9),("0:12",10)]
    out = ""
    for i,(v,sd) in enumerate(seq[:n]):
        s = (states or {}).get(i)
        out += tile(sd+3, v, s[0] if s else None, s[1] if (s and len(s)>1) else 0)
    return out
ADD = f'<div class="tile add">{ic("addphoto")}</div>'
OWNER = "Produce a single video about our trip to Wengen, in funny, lovely explanation"
EST = '<div class="est t13 c2">Takes about 12 min. You can leave the app.</div>'

# 01 empty
def create_empty(theme, name):
    page(name, theme, f'<div class="scr">{stat()}{closebtn()}<div class="pw"><div class="prompt pm ph">A video about…</div></div>{chips()}{actrow(5, on=False)}<div style="height:44px"></div></div>')
create_empty("dark", "r242_01_create_empty_dark")

# 02 owner's case
def owner_case(theme, name, ts=1):
    strip = mixed_strip({5:("up",100),6:("up",72),7:("up",35),8:("up",8)})
    states = f'<div class="strip">{strip}</div>'
    cnt = counter("75 photos · 22 videos", "Uploading 61%")
    body = (f'<div class="scr">{stat()}{closebtn()}<div class="pw"><div class="prompt pm">{OWNER}</div></div>{states}{cnt}{EST}'
            f'{chips("4 min")}{actrow(5, wide=(ts>1.5))}<div style="height:44px"></div></div>')
    page(name, theme, body, ts)
owner_case("dark", "r242_02_create_75p_22v_dark")
owner_case("light", "r242_13_create_75p_22v_light")

# 03/04 attach menu
def menu_screen(theme, name, offline=False):
    lib_cls = "mi dis" if offline else "mi"; lib_sub = '<small>Needs a connection</small>' if offline else ""
    menu = (f'<div class="menu" style="left:20px;bottom:104px"><div class="mi">{ic("phone")}<div>From your phone</div></div>'
            f'<div class="{lib_cls}">{ic("lib")}<div>From VideoMK library{lib_sub}</div></div></div>')
    off = f'<div class="t13 c2" style="position:absolute;top:70px;right:20px;display:flex;gap:6px;align-items:center">{ic("wifioff","", False,"width:16px;height:16px")}You are offline</div>' if offline else ""
    body = (f'<div class="scr">{stat()}{closebtn()}<div class="pw"><div class="prompt pm ph">A video about…</div></div>{chips()}'
            f'{actrow(5, on=False, attach_on=True)}<div style="height:44px"></div></div>{off}<div class="scrim"></div>{menu}')
    # keep the pressed attach button and the action row above the scrim, like a real anchored menu
    page(name, theme, body, extra=".cb.on{z-index:35;position:relative}.act{position:relative}")
menu_screen("dark", "r242_03_attach_menu_dark")
menu_screen("light", "r242_03b_attach_menu_light")
menu_screen("dark", "r242_04_attach_menu_offline_dark", offline=True)

# 05 grid sheet (select mode)
def grid_sheet(theme, name):
    cells = ""
    spec = [("0:06",None),(None,None),(None,None),("0:17",None),(None,None),("0:14",None),(None,None),("0:09","up72"),(None,None),("0:12",None),(None,None),(None,None),
            ("0:08",None),(None,None),("0:31","wifi"),(None,None),(None,"fail"),("0:15",None),(None,None),("0:20","fail"),(None,None),("0:11",None),(None,None),(None,None)]
    selected = {1,4,5,9}
    for i,(v,s) in enumerate(spec):
        stt = None; pc = 0
        if s == "up72": stt, pc = "up", 72
        elif s: stt = s
        cells += tile(i+20, v, stt, pc, sel=(i in selected))
    sheet = (f'<div class="sheet" style="top:56px"><div class="hdl"></div><div class="shh"><div style="flex:1"><div class="t22">4 selected</div><div class="t13 c2">97 of 500</div></div>'
             f'<div class="tbtn" style="padding:0 12px">Done</div></div>'
             f'<div class="seg"><div class="on">All <small>97</small></div><div>Photos <small>75</small></div><div>Videos <small>22</small></div></div>'
             f'<div class="t15 cd" style="padding:0 20px 8px;display:flex;gap:10px;align-items:center">{ic("alert","",False,"width:18px;height:18px")}2 didn\'t upload<span class="cp b" style="margin-left:auto">Try again</span></div>'
             f'<div class="grid" style="grid-template-columns:repeat(4,1fr);flex:1">{cells}</div>'
             f'<div class="bbar"><span class="tbtn">Select all 97</span><span class="dbtn">Remove 4</span></div></div>')
    body = f'<div class="scr">{stat()}{closebtn()}<div class="prompt pm">{OWNER}</div></div><div class="scrim"></div>{sheet}'
    page(name, theme, body)
grid_sheet("dark", "r242_05_grid_sheet_dark")
grid_sheet("light", "r242_14_grid_sheet_light")

# 06 library picker
def library(theme, name):
    sel = {2,3,6,9,10}
    spec = [("0:08",0),("0:04",1),(None,2),("0:14",3),("0:09",4),(None,5),("0:17",6),(None,7),("0:02",8),("0:15",9),(None,10),(None,11),("0:20",12),(None,13),(None,14),("0:06",15),(None,16),(None,17)]
    cells = "".join(tile(i+40, v, sel=(i in sel), big=bool(v), kind=(k%6)) for i,(v,k) in enumerate(spec))
    body = (f'<div class="sheet" style="top:30px;height:885px"><div class="hdl"></div><div class="shh"><div class="t22" style="flex:1">VideoMK library</div><div class="cb" style="background:var(--s2)">{ic("x")}</div></div>'
            f'<div class="search">{ic("search")}Search photos and videos</div>'
            f'<div class="seg"><div class="on">All <small>195</small></div><div>Photos <small>170</small></div><div>Videos <small>25</small></div></div>'
            f'<div class="alb"><span class="on">All</span><span>Mattia Cupcakes</span><span>Switzerland</span><span>Wengen</span></div>'
            f'<div class="mon">May 2026</div><div class="grid" style="grid-template-columns:repeat(3,1fr);flex:1;gap:3px;padding:0">{cells}</div>'
            f'<div class="bbar" style="padding-bottom:30px"><span class="tbtn">Select all 195</span><span class="pbtn">Add 5</span></div></div>')
    page(name, theme, body)
library("dark", "r242_06_library_picker_dark")

# 07 one 20 min video
def one_video(theme, name):
    strip = f'<div class="strip">{tile(7,"20:14","up",38,big=False)}{ADD}</div>'
    cnt = counter("1 video · 20 min", "Uploading 38%", "Trim")
    body = (f'<div class="scr">{stat()}{closebtn()}<div class="pw"><div class="prompt pm">The best moments of our day at the lake</div></div>{strip}{cnt}'
            f'<div class="est t13 c2">Takes about 15 min. You can leave the app.</div>{chips("5 min")}{actrow(9)}<div style="height:44px"></div></div>')
    page(name, theme, body)
one_video("dark", "r242_07_create_one_20min_video_dark")

# 08 videos list
def videos_list(theme, name):
    def row(seed, title, line1, prog=None, line2="", action="", ready=False, tone=""):
        pg = f'<div class="prog"><i style="width:{prog}%"></i></div>' if prog is not None else ""
        l2 = f'<div class="t13 c2">{line2}</div>' if line2 else ""
        ac = f'<div class="cp b t15" style="margin-top:4px;min-height:40px;display:flex;align-items:center">{action}</div>' if action else ""
        return (f'<div class="card"><div class="poster">{scene(seed)}</div><div style="flex:1;min-width:0"><div class="t17 b" style="white-space:nowrap;overflow:hidden;text-overflow:ellipsis">{title}</div>'
                f'<div class="t13 {tone or "c2"}" style="margin-top:2px">{line1}</div>{pg}{l2}{ac}</div></div>')
    body = (f'<div class="scr">{stat()}<div class="pad" style="display:flex;align-items:center;margin-top:6px"><div class="t34" style="flex:1">Videos</div>'
            f'<div class="chip" style="min-height:40px;padding:0 14px">{ic("bolt",fill=True)}36</div></div><div style="height:12px"></div>'
            + row(3, "Our trip to Wengen", "Uploading · 62%", 62, "3.4 GB · about 6 min left")
            + row(11, "Lake day with the kids", "Watching your videos · 6 of 22", 28, "About 12 min left")
            + row(8, "Birthday at the farm", "Waiting for Wi-Fi", 8, "4.1 GB to send", "Use mobile data")
            + row(14, "Making · 74%", "Making your video", 74, "About 3 min left").replace("Making · 74%", "Grandma's recipes")
            + f'<div style="margin:6px 20px 0"><div class="t13 c2" style="margin-bottom:8px">Ready</div><div style="border-radius:22px;overflow:hidden;position:relative;height:120px">{scene(7,0)}<div style="position:absolute;right:12px;bottom:10px;background:rgba(0,0,0,.6);color:#fff;border-radius:10px;padding:2px 8px;font-size:12px;font-weight:600">4:12</div></div><div class="t17 b" style="margin-top:8px">How a forest breathes</div></div>'
            + f'<div class="nav"><div class="pill2"><div class="on">{ic("play2")}Videos</div><div>{ic("photo")}Media</div></div><div class="fab">{ic("spark",fill=True)}</div></div></div>')
    page(name, theme, body)
videos_list("dark", "r242_08_videos_list_dark")

# 09 progress detail
def progress(theme, name):
    def step(state, title, sub):
        d = {"ok": f'<div class="dot ok">{ic("check")}</div>', "now": f'<div class="dot now">{ic("spark",fill=True)}</div>', "later": '<div class="dot"></div>'}[state]
        c = "c3" if state == "later" else ""
        return f'<div class="step">{d}<div><div class="t17 b {c}">{title}</div><div class="t13 {"c3" if state=="later" else "c2"}">{sub}</div></div></div>'
    body = (f'<div class="scr">{stat()}<div style="display:flex;align-items:center;padding:6px 12px 0 20px;gap:12px"><div class="cb">{ic("back")}</div><div class="t17 b" style="flex:1">Our trip to Wengen</div><div class="cb">{ic("more")}</div></div>'
            f'<div class="mk"><div class="t13" style="opacity:.8">Now</div><div class="t22" style="margin-top:2px">Watching your videos</div><div class="prog" style="background:rgba(255,255,255,.28);margin:14px 0 10px"><i style="width:28%;background:#fff"></i></div><div class="t15" style="display:flex;justify-content:space-between"><span>About 12 min left</span><span>6 of 22</span></div></div>'
            f'<div class="steps">{step("ok","Uploaded","97 photos and videos")}{step("now","Watching your videos","6 of 22 watched")}{step("later","Writing your story","")}{step("later","Making your video","")}</div>'
            f'<div class="sp"></div><div class="pad t15 c2" style="text-align:center;padding-bottom:6px">You can leave the app. We will tell you when it is ready.</div>'
            f'<div class="pad" style="padding-bottom:40px;text-align:center"><span class="t15 b cd" style="min-height:48px;display:inline-flex;align-items:center;padding:0 20px">Cancel video</span></div></div>')
    page(name, theme, body)
progress("dark", "r242_09_progress_detail_dark")
progress("light", "r242_15_progress_detail_light")

# 10 too many for length
def toomany(theme, name):
    strip = "".join(tile(i+60, v) for i,v in enumerate([None,"0:14",None,None,"0:06",None,None,"0:20",None]))
    fit = f'<div class="fit"><div class="t15">That\'s a lot for 2 min.<br><span class="c2 t13">Some won\'t make it in.</span></div><div class="tb">Use 6 min</div></div>'
    body = (f'<div class="scr">{stat()}{closebtn()}<div class="pw"><div class="prompt pm">Our whole summer, the happy parts</div></div><div class="strip">{strip}</div>{counter("200 photos · 12 videos")}{fit}'
            f'<div class="est t13 c2">Takes about 9 min. You can leave the app.</div>{chips("2 min")}{actrow(4)}<div style="height:44px"></div></div>')
    page(name, theme, body)
toomany("dark", "r242_10_too_many_for_length_dark")

# 11 upload failed
def failed(theme, name):
    strip = mixed_strip({1:("fail",),4:("fail",),6:("up",90)}, n=8)
    cnt = counter("75 photos · 22 videos", "2 didn't upload", "Try again", warn=True)
    body = (f'<div class="scr">{stat()}{closebtn()}<div class="pw"><div class="prompt pm">{OWNER}</div></div><div class="strip">{strip}</div>{cnt}{EST}{chips("4 min")}{actrow(5)}<div style="height:44px"></div></div>')
    page(name, theme, body)
failed("dark", "r242_11_upload_failed_dark")

# 12 waiting for wifi
def wifi(theme, name):
    strip = mixed_strip({0:("wifi",),3:("wifi",),5:("wifi",)}, n=8)
    cnt = counter("75 photos · 22 videos", "Waiting for Wi-Fi", "Use mobile data")
    body = (f'<div class="scr">{stat()}{closebtn()}<div class="pw"><div class="prompt pm">{OWNER}</div></div><div class="strip">{strip}</div>{cnt}{EST}{chips("4 min")}{actrow(5)}<div style="height:44px"></div></div>')
    page(name, theme, body)
wifi("dark", "r242_12_waiting_for_wifi_dark")

# 16 text 200%
owner_case("dark", "r242_16_create_75p_22v_dark_text200", ts=2)

# 18 media attached, prompt still empty: the prompt keeps its normal role; three optional example prompts
def media_empty(theme, name):
    ex = "".join(f'<div class="chip" style="min-height:44px;margin:0 0 8px 0;white-space:normal">{ic("spark",fill=True)}{t}</div>' for t in ["Tell the story of our trip","Cartoon friends react to my videos","The best moments, with music"])
    strip = mixed_strip({5:("up",64),6:("up",30)})
    body = (f'<div class="scr">{stat()}{closebtn()}<div class="pw"><div class="prompt pm ph">A video about…</div><div style="padding:18px 20px 0;display:flex;flex-direction:column;align-items:flex-start">{ex}</div></div>'
            f'<div class="strip">{strip}</div>{counter("12 photos · 3 videos","Uploading 48%")}{EST.replace("12 min","3 min")}{chips("3 min")}{actrow(3, on=True)}<div style="height:44px"></div></div>')
    page(name, theme, body)
media_empty("dark", "r242_18_create_media_empty_prompt_dark")
print("html written")
