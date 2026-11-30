#!/usr/bin/env python3
"""R261 mockups: Credits and Usage screens (412x915 phone, 1280x860 web). Drawn text only, no real people, no real titles. Run: python3 gen.py then ./shoot.sh
Numbers are in the x10 credit ledger of R258 (a 1 minute 1080p video = 10 credits). The Free account is today's real customer; the 'Pro' account is preview data."""
import os
HERE = os.path.dirname(os.path.abspath(__file__)); OUT = os.path.join(HERE, "html"); os.makedirs(OUT, exist_ok=True)
open(os.path.join(OUT, "phone.txt"), "w").close()
M = "−"  # minus sign, so the sign is a character and never only a colour
IC = {
 "x": '<path d="M6 6l12 12M18 6L6 18"/>', "chev": '<path d="M9 5l7 7-7 7"/>', "back": '<path d="M15 5l-7 7 7 7"/>', "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
 "bolt": '<path d="M13.2 2.5 5 13.5h5.6l-1 8 8.4-11.3h-5.7z"/>', "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5M12 7.8v.1"/>',
 "plus": '<path d="M12 5v14M5 12h14"/>', "dl": '<path d="M12 4v12M7 11l5 5 5-5M5 20h14"/>', "pen": '<path d="M4 20l1-4L16 5l3 3L8 19z"/>',
 "film": '<rect x="4" y="5" width="16" height="14" rx="3"/><path d="M10 9.5v5l4.5-2.5z"/>', "eye": '<path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>',
 "undo": '<path d="M9 7L4 12l5 5"/><path d="M4 12h10a6 6 0 0 1 0 8"/>', "hour": '<path d="M7 3h10M7 21h10"/><path d="M8 3v3.5L12 12l-4 5.5V21M16 3v3.5L12 12l4 5.5V21"/>',
 "stop": '<rect x="7" y="7" width="10" height="10" rx="2"/>', "bell": '<path d="M6 16v-5a6 6 0 0 1 12 0v5l2 2H4z"/><path d="M10 21h4"/>', "mail": '<rect x="3" y="5" width="18" height="14" rx="3"/><path d="M3.5 7l8.5 6 8.5-6"/>',
 "cal": '<rect x="4" y="5" width="16" height="15" rx="3"/><path d="M4 10h16M8 3v4M16 3v4"/>', "spin": '<path d="M12 3a9 9 0 1 0 9 9"/>', "rcpt": '<path d="M6 3h12v18l-3-2-3 2-3-2-3 2z"/><path d="M9 8h6M9 12h6"/>',
 "down": '<path d="M6 9l6 6 6-6"/>', "bars": '<path d="M5 20V10M12 20V4M19 20v-7"/>', "list": '<path d="M5 7h14M5 12h14M5 17h14"/>', "user": '<circle cx="12" cy="8" r="4"/><path d="M4 20c1-4 4-6 8-6s7 2 8 6"/>',
 "wifi": '<path d="M2.5 9a15 15 0 0 1 19 0M5.8 12.6a10 10 0 0 1 12.4 0M9.2 16.2a5 5 0 0 1 5.6 0"/><path d="M12 19.6v.1"/>', "home": '<path d="M4 11l8-7 8 7v9H4z"/>',
 "gift": '<rect x="4" y="9" width="16" height="11" rx="2"/><path d="M12 9v11M4 13h16"/><path d="M12 9c-3.5 0-4-4.5-1.5-4.5S12 9 12 9zM12 9c3.5 0 4-4.5 1.5-4.5S12 9 12 9z"/>', "set": '<circle cx="12" cy="12" r="3"/><path d="M12 3v3M12 18v3M3 12h3M18 12h3M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1M18.4 5.6l-2.1 2.1M7.7 16.3l-2.1 2.1"/>',
 "table": '<rect x="4" y="5" width="16" height="14" rx="2"/><path d="M4 10h16M4 14.5h16M10 5v14"/>', "print": '<path d="M7 9V4h10v5M7 17H5v-6h14v6h-2"/><rect x="7" y="14" width="10" height="6"/>',
}
def ic(n, cls="", fill=False): return f'<svg class="i {"f" if fill else ""} {cls}" viewBox="0 0 24 24">{IC[n]}</svg>'
def stat(): return f'<div class="sb"><span>9:41</span><span class="r">{ic("wifi")}</span></div>'

def page(name, body, theme="dark", ts=1, web=False):
    w, h = (1280, 860) if web else (412, 915)
    cls = ' class="web"' if web else ""
    html = (f'<!doctype html><html data-theme="{theme}"{cls}><head><meta charset="utf-8"><meta name="viewport" content="width={w}"><link rel="stylesheet" href="../style.css"><link rel="stylesheet" href="../extra.css">'
            f'<style>:root{{--ts:{ts}}}</style></head><body{cls}>{body}{"" if web else "<div class=gest></div>"}</body></html>')
    open(os.path.join(OUT, name + ".html"), "w").write(html)
    open(os.path.join(OUT, "phone.txt"), "a").write(f"{name} {w} {h}\n")

def appbar(title, right=""): return f'<div class="ab"><div class="xbtn">{ic("back")}</div><div class="ttl">{title}</div>{right}</div>'
def ib(n): return f'<div class="ib">{ic(n)}</div>'
def chip(kind, text, icon):
    return f'<span class="chp {kind}">{ic(icon)}{text}</span>'
CH = {"done": ("ok", "Done", "check"), "making": ("pr", "Making", "spin"), "stopped": ("wn", "Stopped", "stop"), "ret": ("ok", "Returned", "undo"), "edit": ("", "Edit", "pen"),
      "sum": ("", "Summary", "eye"), "added": ("ok", "Added", "plus"), "ended": ("", "Ended", "hour"), "free": ("", "Not charged", "check")}
def ch(k): a = CH[k]; return chip(*a)
def arow(icon, title, sub, amt, chipk):
    return (f'<div class="ar"><div class="ic">{ic(icon)}</div><div class="m"><div class="a">{title}</div><div class="b">{sub}</div></div>'
            f'<div class="e"><div class="amt">{amt}</div>{ch(chipk)}</div></div>')
def grow(t, sub="", val="", chev=False, dis=False):
    return (f'<div class="row{" dis" if dis else ""}"><div style="flex:1;min-width:0"><div class="t">{t}</div>{f"<small>{sub}</small>" if sub else ""}</div>'
            f'{f"<div class=v>{val}</div>" if val else ""}{f"<span class=ch>{ic('chev')}</span>" if chev else ""}</div>')
def hero(n, w="credits"): return f'<div class="hero">{ic("bolt", fill=True)}<span class="n">{n}</span><span class="w">{w}</span></div>'

# ---------------------------------------------------------------- 01/02/11: Credits screen, Free account (today's real customer)
def credits_free(name, theme="dark", ts=1):
    body = (f'<div class="scr">{stat()}{appbar("Credits")}<div class="body">{hero("50")}'
            f'<div class="calm">Next to end: 20 welcome credits, on Dec 24.</div>'
            f'<div class="grp">{grow("Weekly credits", "Ends Fri, Dec 4 · 40 more arrive then", "30")}{grow("Welcome credits", "End Thu, Dec 24", "20")}</div>'
            f'<div class="foot" style="margin-top:-6px">The ones that end first are used first. Bought credits never end.</div>'
            f'<div class="grp">{grow("Plan", "Videos up to 30 seconds · 1080p", "Free", chev=True)}</div>'
            f'<div class="sec">Activity<span class="more">See all</span></div>'
            f'{arow("film", "Birthday cake, step by step", "Yesterday · 30 s", M + "10", "done")}'
            f'{arow("gift", "Weekly credits", "Fri, Nov 27", "+40", "added")}'
            f'<div class="grp" style="margin-top:6px">{grow("This month", "30 credits used · 3 videos", "", chev=True)}{grow("How credits are priced", "A 1 minute video is 10 credits", "", chev=True)}</div>'
            f'<div class="grp">{grow("Buy credits or a plan", "Not available yet. It will appear here when it opens.", "", dis=True)}</div>'
            f'</div></div>')
    page(name, body, theme, ts)
credits_free("r261_01_credits_dark")
credits_free("r261_02_credits_light", "light")
credits_free("r261_11_credits_text200_dark", "dark", 2)

# ---------------------------------------------------------------- 03: unlimited (staff / test) account, truthfully
body = (f'<div class="scr">{stat()}{appbar("Credits")}<div class="body">'
        f'<div class="hero">{ic("bolt", fill=True)}<span class="n" style="font-size:44px">Unlimited</span></div>'
        f'<div class="calm">Test account. Your videos don\'t use credits.</div>'
        f'<div class="grp">{grow("Account", "Up to 12 minutes · 4K · 50 videos a day", "Test", chev=True)}</div>'
        f'<div class="sec">Activity<span class="more">See all</span></div>'
        f'{arow("film", "Trip to Wengen", "Today · 3 min · 1080p", "0", "free")}'
        f'<div class="b" style="padding:0 20px 8px 72px;font-size:13px;color:var(--t2);margin-top:-8px">Would cost 36 credits</div>'
        f'{arow("pen", "Our week in Wengen", "Today · 3 scenes re-made", "0", "free")}'
        f'<div class="b" style="padding:0 20px 8px 72px;font-size:13px;color:var(--t2);margin-top:-8px">Would cost 8 credits</div>'
        f'<div class="grp" style="margin-top:6px">{grow("This month", "14 videos · would have cost 412 credits", "", chev=True)}{grow("How credits are priced", "A 1 minute video is 10 credits", "", chev=True)}</div>'
        f'<div class="foot">Test accounts exist only on test systems. Nothing here is a bill.</div>'
        f'</div></div>')
page("r261_03_credits_unlimited_dark", body)

# ---------------------------------------------------------------- 04/05: Activity (Pro preview data)
def activity(name, theme):
    seg = f'<div class="seg4"><div class="on">Activity</div><div>Summary</div></div>'
    fl = '<div class="fl"><span class="on">All</span><span>Videos</span><span>Edits</span><span>Returned</span></div>'
    rows = (f'<div class="day">Today · Mon, Nov 30</div>'
            f'{arow("gift", "Plan credits", "Weekly release", "+75", "added")}'
            f'{arow("film", "Trip to Wengen", "3 min · 1080p · 60 photos", M + "36", "making")}'
            f'{arow("pen", "Our week in Wengen", "3 scenes re-made", M + "8", "edit")}'
            f'<div class="day">Yesterday</div>'
            f'{arow("film", "Birthday cake, step by step", "1 min · 1080p", M + "10", "done")}'
            f'{arow("stop", "Weekend market", "36 set aside · 15 returned", M + "21", "stopped")}'
            f'<div class="day">Fri, Nov 27</div>'
            f'{arow("undo", "Garden tour", "We couldn\'t finish it · 10 returned", "0", "ret")}'
            f'{arow("eye", "Conference talk", "Summary of a 20 min video", M + "40", "sum")}'
            f'<div class="day">Sat, Nov 14</div>'
            f'{arow("hour", "Plan credits ended", "Not used before the plan date", M + "12", "ended")}')
    page(name, f'<div class="scr">{stat()}{appbar("Usage", ib("dl"))}{seg}{fl}<div class="body">{rows}</div></div>', theme)
activity("r261_04_activity_dark", "dark")
activity("r261_05_activity_light", "light")

# ---------------------------------------------------------------- 06: receipt (a stopped video: lines, what came back, paid from)
rc = ('<div class="row"><div>Video, 3 min<small>10 credits a minute · 1080p</small></div><div class="v">30</div></div>'
      '<div class="row"><div>Photos, 60<small>First 20 free · 1 credit per 7 after</small></div><div class="v">6</div></div>'
      '<div class="row"><div>Rounded up once<small>Only at the end</small></div><div class="v">0</div></div>'
      '<div class="row"><div><b>Price when you tapped Create</b><small>Fixed. It could not go up.</small></div><div class="v">36</div></div>'
      '<div class="row"><div style="color:var(--ok)"><b>Returned</b><small>You stopped it while we were writing the story. Work we hadn\'t started comes back. Nov 29, 14:07</small></div><div class="v" style="color:var(--ok)">15</div></div>')
body = (f'<div class="scr">{stat()}{appbar("Receipt")}<div class="body">'
        f'<div style="padding:0 20px 4px"><div class="t22" style="font-size:22px">Weekend market</div><div class="t13 c2" style="margin-top:4px">Sun, Nov 29 · 14:02 · No. 4F7A-92</div><div style="margin-top:10px">{ch("stopped")}</div></div>'
        f'<div class="rec">{rc}</div>'
        f'<div class="paid">You paid<span>21 credits</span></div>'
        f'<div class="grp">{grow("Paid from", "Plan credits 21", "")}</div>'
        f'<div class="grp">{grow("Open the video", "It wasn\'t made.", "", dis=True)}{grow("How credits are priced", "", "", chev=True)}{grow("Ask about this charge", "We reply by email", "", chev=True)}</div>'
        f'<div class="foot">Prices are saved when you tap Create. A later price change never changes this receipt.</div>'
        f'</div></div>')
page("r261_06_receipt_dark", body)

# ---------------------------------------------------------------- 07: Summary (period, chart, categories, what is left, limits near)
cols = [("Nov 1–7", 22), ("8–14", 33), ("15–21", 26), ("22–28", 58), ("29–30", 75)]
mx = 75; bars = ""
for i, (l, v) in enumerate(cols):
    bars += f'<div class="c{" cur" if i == 4 else ""}"><b>{v}</b><i style="height:{int(v/mx*72)}px"></i></div>'
xl = "".join(f'<div>{l}{"<br>so far" if i == 4 else ""}</div>' for i, (l, v) in enumerate(cols))
cats = [("New videos", 120, ""), ("Video summaries", 40, ""), ("Edits", 24, ""), ("Long videos we watched", 22, ""), ("Photos and clips", 8, "")]
cat_html = "".join(f'<div class="cat"><div class="t">{n}<b>{v}</b></div><div class="bar"><i style="width:{int(v/120*100)}%"></i></div></div>' for n, v, _ in cats)
body = (f'<div class="scr">{stat()}{appbar("Usage", ib("dl"))}<div class="seg4"><div>Activity</div><div class="on">Summary</div></div>'
        f'<div class="per"><div class="a">{ic("back")}</div><div class="f">November 2026{ic("down")}</div><div class="a">{ic("chev")}</div></div><div class="body">'
        f'<div style="padding:6px 20px 0"><div class="big">214</div><div class="t15 c2" style="margin-top:2px">credits used · 31 returned</div></div>'
        f'<div class="kp"><div><b>9</b><span>videos made</span></div><div><b>14 min</b><span>of video</span></div></div>'
        f'<div class="sec" style="padding-top:12px">Credits used each week<span class="more">View as table</span></div>'
        f'<div class="chart">{bars}</div><div class="xl">{xl}</div>'
        f'<div class="sec" style="padding-top:14px">What they were used for</div><div class="grp">{cat_html}</div>'
        f'<div class="lim"><div class="t15 b">Edits today: 52 of 60</div><div class="bar"><i style="width:87%"></i></div><div class="t13">Resets at midnight, your time.</div></div>'
        f'<div class="grp">{grow("143 credits left", "118 plan credits end Dec 14 · 25 bought credits never end", "", chev=True)}</div>'
        f'</div></div>')
page("r261_07_summary_dark", body)

# ---------------------------------------------------------------- 09: alerts (settings) with the notification a person would get
body = (f'<div class="push"><div class="app">{ic("bolt", fill=True)}</div><div><div class="a">VideoMK · now</div><div class="b">18 credits left</div><div class="c">A 1 minute video is 10 credits. Open Credits to see what ends when.</div></div></div>'
        f'<div class="scr" style="filter:none">{stat()}<div style="height:104px;flex:none"></div>{appbar("Credit alerts")}<div class="body">'
        f'<div class="grp"><div class="row" style="padding:14px 0"><div style="flex:1"><div class="t">Low balance</div><small>Tell me when I have this many or fewer</small></div><div class="sw on"><i></i></div></div>'
        f'<div class="stepr" style="padding-bottom:12px"><span>20</span><span class="on">30</span><span>50</span><span>100</span></div></div>'
        f'<div class="grp"><div class="row" style="padding:14px 0"><div style="flex:1"><div class="t">Big spending</div><small>Tell me when I use more than this in one day</small></div><div class="sw"><i></i></div></div></div>'
        f'<div class="grp"><div class="row" style="padding:14px 0"><div style="flex:1"><div class="t">Monthly summary</div><small>One short note on the 1st</small></div><div class="sw on"><i></i></div></div>'
        f'<div class="stepr" style="padding-bottom:12px"><span class="on">Notification</span><span>Email</span></div></div>'
        f'<div class="foot">Alerts only tell you. They never stop a video. You can change or turn them off any time.</div>'
        f'</div></div>')
page("r261_09_alerts_dark", body)

# ---------------------------------------------------------------- 10: export sheet
body = (f'<div class="scr" style="filter:brightness(.55)">{stat()}{appbar("Usage", ib("dl"))}<div class="seg4"><div class="on">Activity</div><div>Summary</div></div></div><div class="scrim"></div>'
        f'<div class="sheet"><div class="hdl"></div><div class="shh"><div class="t22" style="flex:1">Export activity</div><div class="xbtn" style="margin:0">{ic("x")}</div></div>'
        f'<div class="pad" style="padding-bottom:6px"><div class="per" style="margin:0 0 8px"><div class="f">{ic("cal")}November 2026{ic("down")}</div></div>'
        f'<div class="t13 c2" style="margin:2px 0 8px">One row for each video, edit, return and grant. A CSV file opens in any spreadsheet.</div>'
        f'<div class="row" style="padding:10px 0"><div style="flex:1"><div class="t17">Include video titles</div><small>Off keeps the file free of your own words.</small></div><div class="sw"><i></i></div></div>'
        f'<div class="t13 c2" style="margin:4px 0 4px">Need a PDF? Open Usage on videomk.com and choose Print.</div></div>'
        f'<div class="pad" style="padding-bottom:30px;padding-top:8px"><div class="btn p" style="min-height:56px;border-radius:28px">Save the file</div>'
        f'<div class="btn o" style="margin-top:10px">Email me a link</div></div></div>')
page("r261_10_export_dark", body)

# ---------------------------------------------------------------- 12: How credits are priced (in-app version of the R258 price list + a tiny calculator)
pr = ('<div class="row"><div>Video, 1080p<small>Minutes 1 to 3 · minutes 4 to 12</small></div><div class="v">10 · 12</div></div>'
      '<div class="row"><div>Video, 4K<small>Minutes 1 to 3 · minutes 4 to 12</small></div><div class="v">30 · 50</div></div>'
      '<div class="row"><div>Long videos we watch<small>Each minute of a video over 20 s</small></div><div class="v">1</div></div>'
      '<div class="row"><div>Photos and short videos<small>The first 20 are free · then 1 credit for every 7</small></div><div class="v">1 per 7</div></div>'
      '<div class="row"><div>Editing a finished video<small>Only the scenes you re-make, by the second. You see the price first.</small></div><div class="v">by the second</div></div>')
body = (f'<div class="scr" style="filter:brightness(.55)">{stat()}{appbar("Credits")}</div><div class="scrim"></div>'
        f'<div class="sheet" style="top:70px"><div class="hdl"></div><div class="shh"><div class="t22" style="flex:1">How credits are priced</div><div class="xbtn" style="margin:0">{ic("x")}</div></div>'
        f'<div class="pad"><div class="t13 c2" style="margin-bottom:2px">You always see the price before you start. It is added up once and rounded up once.</div>{pr}'
        f'<div class="sec" style="padding:8px 0 4px">Try it</div>'
        f'<div class="field"><span>Length</span><div class="stp"><b>−</b>3 min<b>+</b></div></div>'
        f'<div class="field"><span>Photos and clips</span><div class="stp"><b>−</b>60<b>+</b></div></div>'
        f'<div class="seg3"><div class="on">1080p</div><div>4K</div></div>'
        f'<div class="tot"><div>Price</div><div class="v">36 credits</div></div>'
        f'<div class="t13 c2" style="margin-top:4px">30 for the video + 6 for photos. Free: browsing My media, sharing, the price check, Try again after our failure.</div></div></div>')
page("r261_12_pricing_sheet_dark", body)

# ---------------------------------------------------------------- 08: web Usage page (desktop)
daily = [0,10,0,12,0,0,0, 0,0,10,0,13,10,0, 0,10,6,0,10,0,0, 10,0,0,0,8,40,0, 31,44]
mx = 44; dch = "".join(f'<i class="{"z" if v == 0 else ""}" style="height:{int(v/mx*215)}px"></i>' for v in daily)
def trow(d, title, cat, amt, chipk, ret=""):
    return f'<tr><td>{d}</td><td><b>{title}</b></td><td>{cat}</td><td class="n">{amt}</td><td>{ch(chipk)}</td><td>{ret}</td><td style="color:var(--pr);font-weight:600">Receipt</td></tr>'
rows = (trow("Nov 30", "Trip to Wengen", "New video", M + "36", "making") + trow("Nov 30", "Our week in Wengen", "Edit", M + "8", "edit") + trow("Nov 30", "Plan credits", "Added", "+75", "added")
        + trow("Nov 29", "Birthday cake, step by step", "New video", M + "10", "done") + trow("Nov 29", "Weekend market", "New video", M + "21", "stopped", "15")
        + trow("Nov 27", "Garden tour", "New video", "0", "ret", "10") + trow("Nov 27", "Conference talk", "Summary", M + "40", "sum"))
nav = ''.join(f'<div class="it{" on" if on else ""}">{ic(i)}{t}</div>' for i, t, on in [("home", "Videos", 0), ("film", "My media", 0), ("bolt", "Credits and usage", 1), ("set", "Settings", 0)])
body = (f'<div class="wnav"><div class="lg">VideoMK</div>{nav}</div><div class="wm">'
        f'<div class="wtop"><h1>Credits and usage</h1><span style="margin-left:auto"></span><div class="wbtn">{ic("cal")}November 2026{ic("down")}</div><div class="wbtn">{ic("print")}Print</div><div class="wbtn p">{ic("dl")}Export CSV</div></div>'
        f'<div class="wk"><div><b>143</b><span>credits left</span></div><div><b>214</b><span>used</span></div><div><b>31</b><span>returned</span></div><div><b>9</b><span>videos made</span></div><div><b>14 min</b><span>of video</span></div></div>'
        f'<div class="wc"><div><h3>Credits used each day<span class="lk">Show as table</span></h3><div class="dch">{dch}</div><div class="dxl"><span>Nov 1</span><span>Nov 8</span><span>Nov 15</span><span>Nov 22</span><span>Nov 30 · 75</span></div></div>'
        f'<div><h3>What they were used for</h3>{cat_html}<div class="t13 c2" style="margin-top:8px">Next to end: 118 plan credits, Dec 14</div></div></div>'
        f'<div class="wt"><h3>Activity<span style="margin-left:auto;font-weight:600;font-size:14px;color:var(--t2)">All · Videos · Edits · Returned · Added</span></h3>'
        f'<table class="tb"><tr><th>Date</th><th>Item</th><th>Kind</th><th class="n">Credits</th><th>Status</th><th>Returned</th><th></th></tr>{rows}</table></div></div>')
page("r261_08_web_usage_dark", body, "dark", 1, web=True)
print("ok")
