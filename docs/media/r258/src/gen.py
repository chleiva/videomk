#!/usr/bin/env python3
"""R258 mockups (412x915, dark). Drawn scenes, no real people. Run: python3 gen.py then ./shoot.sh"""
import os, random
HERE = os.path.dirname(os.path.abspath(__file__)); OUT = os.path.join(HERE, "html"); os.makedirs(OUT, exist_ok=True)
open(os.path.join(OUT, "phone.txt"), "w").close()
IC = {"x": '<path d="M6 6l12 12M18 6L6 18"/>', "chev": '<path d="M9 5l7 7-7 7"/>', "back": '<path d="M15 5l-7 7 7 7"/>', "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
      "bolt": '<path d="M13.2 2.5 5 13.5h5.6l-1 8 8.4-11.3h-5.7z"/>', "pause": '<path d="M8 5v14M16 5v14"/>',
      "wifi": '<path d="M2.5 9a15 15 0 0 1 19 0M5.8 12.6a10 10 0 0 1 12.4 0M9.2 16.2a5 5 0 0 1 5.6 0"/><path d="M12 19.6v.1"/>', "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5M12 7.8v.1"/>'}
def ic(n, cls="", fill=False): return f'<svg class="i {"f" if fill else ""} {cls}" viewBox="0 0 24 24">{IC[n]}</svg>'
PAL = [("#8EC5F0","#DCEBF5","#5E7C6B","#3E6A4A","#7DB052"), ("#E8B77A","#F6DCA8","#6B5A68","#4A3F55","#6C8A4A"), ("#B8C7D6","#E8EEF3","#8794A3","#5C6B7B","#8FA86B")]
_n=[0]
def scene(seed):
    r=random.Random(seed); _n[0]+=1; g=f"g{_n[0]}"; p=PAL[seed%3]
    s=f'<svg class="sc" viewBox="0 0 100 100" preserveAspectRatio="xMidYMid slice"><defs><linearGradient id="{g}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="{p[0]}"/><stop offset="1" stop-color="{p[1]}"/></linearGradient></defs><rect width="100" height="100" fill="url(#{g})"/>'
    s+=f'<circle cx="{r.randint(20,80)}" cy="20" r="7" fill="#fff" opacity=".7"/>'
    s+='<polygon points="0,62 '+" ".join(f"{x},{r.randint(26,46)}" for x in range(10,100,17))+f' 100,60 100,100 0,100" fill="{p[2]}"/>'
    s+='<polygon points="0,74 '+" ".join(f"{x},{r.randint(50,64)}" for x in range(6,100,20))+f' 100,70 100,100 0,100" fill="{p[3]}"/><rect y="78" width="100" height="22" fill="{p[4]}"/></svg>'
    return s
def stat(): return f'<div class="sb"><span>9:41</span><span class="r">{ic("wifi")}</span></div>'
def page(name, body, ts=1):
    html=f'<!doctype html><html data-theme="dark"><head><meta charset="utf-8"><meta name="viewport" content="width=412"><link rel="stylesheet" href="../style.css"><style>:root{{--ts:{ts}}}</style></head><body>{body}<div class="gest"></div></body></html>'
    open(os.path.join(OUT,name+".html"),"w").write(html)
    open(os.path.join(OUT,"phone.txt"),"a").write(f"{name} 412 915\n")
def topbar(title): return f'<div class="hd t22">{title}</div>'
def done_card(seed, title, sub):
    return f'<div class="card" style="margin-top:0"><div class="poster">{scene(seed)}</div><div style="min-width:0"><div class="t15 b">{title}</div><div class="t13 c2" style="margin-top:3px">{sub}</div></div></div>'
def vids_bg(extra=""):
    return f'{stat()}{topbar("Videos")}{extra}{done_card(1,"Our week in Wengen","Ready · 2:40")}{done_card(2,"Birthday cake, step by step","Ready · 1:05")}'
POST = f'<div class="poster" style="width:64px;height:64px">{scene(0)}</div>'
CARD_HEAD = lambda t, s: f'<div class="top">{POST}<div style="min-width:0"><div class="ttl">{t}</div><div class="t13 c2" style="margin-top:4px">{s}</div></div></div>'

# 01 counting
page("r258_01_grace_card_counting_dark", f'<div class="scr">{vids_bg("")}</div>'.replace(topbar("Videos")+"", topbar("Videos")+
  f'<div class="gc">{CARD_HEAD("36 credits · starts in 10 s","Cancel is free until then. If you leave the app, it starts.")}'
  f'<div class="drain"><i style="width:68%"></i></div>'
  f'<div class="btns"><div class="btn o">Cancel</div><div class="btn p">Start now</div></div>'
  f'<div class="lnk">Why 36 credits?{ic("chev")}</div><div class="chk"><b></b>Don\'t wait next time</div></div>',1))
# 02 paused
page("r258_02_card_paused_dark", f'<div class="scr">{vids_bg("")}</div>'.replace(topbar("Videos")+"", topbar("Videos")+
  f'<div class="gc">{CARD_HEAD("Paused · 36 credits","Nothing starts until you say so.")}'
  f'<div class="t13 c2" style="margin-top:12px;line-height:1.45">Your credits are already set aside. Starting doesn\'t charge again.</div>'
  f'<div class="btns"><div class="btn o">Cancel</div><div class="btn p">Start</div></div>'
  f'<div class="lnk">Why 36 credits?{ic("chev")}</div></div>',1))
# 03 why sheet
rows = ('<div class="row"><div>Video · 3 min<small>10 credits a minute</small></div><div class="v">30</div></div>'
        '<div class="row"><div>Photos · 60<small>First 20 free · 1 credit per 7 after</small></div><div class="v">6</div></div>'
        '<div class="row"><div>Rounded up once<small>Only at the end</small></div><div class="v">0</div></div>')
sheet = (f'<div class="scrim"></div><div class="sheet"><div class="hdl"></div><div class="shh"><div class="t22" style="flex:1">Why 36 credits?</div><div class="xbtn" style="margin:0;background:var(--s2)">{ic("x")}</div></div>'
         f'<div class="pad"><div class="t13 c2" style="margin-bottom:6px">Paused while you read. Nothing starts until you tap Start.</div>{rows}'
         f'<div class="tot"><div>Total</div><div class="v">36 credits</div></div>'
         f'<div class="lnk" style="margin-top:2px">How credits are priced{ic("chev")}</div></div>'
         f'<div class="bbar"><div class="tbtn" style="color:var(--tx)">Cancel</div><div class="pbtn">Start</div></div></div>')
page("r258_03_why_sheet_dark", f'<div class="scr">{vids_bg("")}</div>'+sheet)
# 04 settings
def srow(t, sub, tog=None):
    t2 = f'<div class="sw">{"<i></i>"}</div>' if tog is not None else f'<span class="c3" style="margin-left:auto">{ic("chev")}</span>'
    return f'<div class="row" style="padding:14px 20px"><div style="flex:1;min-width:0"><div class="t17">{t}</div>{f"<small>{sub}</small>" if sub else ""}</div>{t2}</div>'
page("r258_04_settings_row_dark", f'<div class="scr">{stat()}<div style="display:flex;align-items:center;padding:8px 8px"><div class="xbtn" style="margin:0">{ic("back")}</div><div class="t22" style="margin-left:8px">Settings</div></div>'
     f'<div style="margin-top:6px">{srow("Notifications","Tell me when it\'s ready")}{srow("Start my videos right away","Skip the 10 seconds to cancel. The price still shows.",tog=False)}{srow("Language","")}{srow("Credits and plan","")}</div></div>')
# 05/06 cancel sheets
def cancel(name, eta, ret, total, ws):
    used=total-ret
    seg=f'<div class="seg2"><div class="k" style="--w:{used}"></div><div class="r" style="--w:{ret}"></div></div>'
    s=(f'<div class="scrim"></div><div class="sheet"><div class="hdl"></div><div class="pad" style="padding-top:8px"><div class="t22">Stop this video?</div>'
       f'<div class="t17" style="margin-top:10px;line-height:1.4">About {eta} from done. Stopping now returns <b>{ret} of {total} credits</b>.</div>{seg}'
       f'<div class="legend"><span style="--c:#7A6CF0">Used {used}</span><span style="--c:var(--ok)">Returned {ret}</span></div>'
       f'<div class="t13 c2" style="margin-top:8px">You pay for the work we\'ve started. Finishing costs nothing more.</div></div>'
       f'<div class="pad" style="padding-bottom:30px;padding-top:14px"><div class="btn p" style="min-height:56px;border-radius:28px">Keep making</div><div class="btn o" style="margin-top:10px;color:var(--dg)">Stop and get {ret} back</div></div></div>')
    mk=(f'<div class="mk" style="margin-top:8px"><div class="t13" style="opacity:.8">Making · {ws}</div><div class="t17 b" style="margin-top:6px">Trip to Wengen</div><div class="prog" style="background:rgba(255,255,255,.25)"><i style="width:{int(used/total*100)}%;background:#fff"></i></div></div>')
    page(name, f'<div class="scr">{stat()}{topbar("Videos")}{mk}{done_card(1,"Our week in Wengen","Ready · 2:40")}</div>'+s)
cancel("r258_05_cancel_early_dark","4 min",15,36,"Writing your story")
cancel("r258_06_cancel_late_dark","2 min",1,36,"Putting it together")
# 07 receipt
rc=('<div class="row"><div>Video · 2 min<small>10 credits a minute</small></div><div class="v">20</div></div>'
    '<div class="row"><div>Long video · 16 min<small>1 credit a minute</small></div><div class="v">16</div></div>'
    '<div class="row"><div>Photos and clips · 41<small>First 20 free · 1 per 7 after</small></div><div class="v">3</div></div>'
    '<div class="row"><div>Quoted<small>Fixed when you tapped Create</small></div><div class="v">39</div></div>'
    '<div class="row"><div style="color:var(--ok)">Returned<small>We couldn\'t use your 16 min video.</small></div><div class="v" style="color:var(--ok)">16</div></div>')
page("r258_07_receipt_dark", f'<div class="scr">{stat()}<div style="display:flex;align-items:center;padding:8px 8px"><div class="xbtn" style="margin:0">{ic("back")}</div><div class="t22" style="margin-left:8px">Receipt</div></div>'
     f'<div class="pad" style="margin-top:6px"><div class="t13 c2">Our trip, 12 Dec</div>{rc}<div class="tot"><div>You paid</div><div class="v">23 credits</div></div>'
     f'<div class="lnk">How credits are priced{ic("chev")}</div></div></div>')
# 08 web calculator
def fld(l, v, stp=False):
    s='<div class="stp"><b>−</b><span style="min-width:34px;text-align:center">'+v+'</span><b>+</b></div>' if stp else f'<div class="v">{v}</div>'
    return f'<div class="field"><div>{l}</div>{s}</div>'
page("r258_08_web_calculator_dark", f'<div class="scr"><div style="padding:16px 20px 6px;display:flex;align-items:center"><div class="t17 b">VideoMK</div><div class="c2 t13" style="margin-left:auto">Prices</div></div>'
     f'<div class="pad"><div class="t34" style="font-size:30px;margin-top:8px">Price calculator</div><div class="t15 c2" style="margin-top:6px;margin-bottom:14px">The same numbers the app uses. Change anything and watch the total.</div>'
     f'{fld("Length (minutes)","3",True)}<div class="seg3"><div class="on">1080p</div><div>4K</div></div>{fld("Photos and short videos","60",True)}{fld("Long videos (over 20 s)","0",True)}'
     f'<div class="rc"><div class="t13" style="opacity:.8">Your video costs</div><div class="t34" style="margin-top:2px">36 credits</div>'
     f'<div class="t13" style="opacity:.85;margin-top:8px;line-height:1.5">Video 3 × 10 = 30 · Photos 40 over 20 ÷ 7 = 6<br>Rounded up once: 0</div></div>'
     f'<div class="row"><div>1080p video<small>per started minute · 1 to 3 / 4 to 12</small></div><div class="v">10 / 12</div></div>'
     f'<div class="row"><div>4K video<small>per started minute</small></div><div class="v">30 / 50</div></div>'
     f'<div class="row"><div>Long videos<small>per minute, 3 at least each</small></div><div class="v">1</div></div>'
     f'<div class="row"><div>Photos and short videos<small>first 20 free</small></div><div class="v">1 per 7</div></div></div></div>')
print("html written")
