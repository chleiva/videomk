"""Contrast table for the tokens the long-video screens use (WCAG 2.2 relative luminance). Prints markdown rows. No dependencies."""
def lum(h):
    def f(v):
        c=v/255; return c/12.92 if c<=0.04045 else ((c+0.055)/1.055)**2.4
    return 0.2126*f(h>>16&255)+0.7152*f(h>>8&255)+0.0722*f(h&255)
def cr(a,b):
    x,y=lum(a),lum(b); return (max(x,y)+.05)/(min(x,y)+.05)
def blend(fg,bg,a):
    return sum((int(((fg>>s)&255)*a+((bg>>s)&255)*(1-a))&255)<<s for s in (16,8,0))
D=dict(bg=0x06070D,s=0x11131D,s2=0x1A1D2B,s3=0x242838,t=0xF4F5FA,t2=0xA2A8BC,t3=0x70768C,p=0xAAA8FF,pc=0x22224A,dg=0xFF6B5E,dgc=0x3A1512,ok=0x4ADE80,okc=0x12301F,wn=0xFBBF24,wnc=0x3A2B0C)
L=dict(bg=0xF7F7FA,s=0xFFFFFF,s2=0xEEEFF4,s3=0xE4E6EE,t=0x0B0C14,t2=0x5C6175,t3=0x8B90A3,p=0x4B45E0,pc=0xECEBFF,dg=0xD92D20,dgc=0xFDE7E5,ok=0x127035,okc=0xDDF3E4,wn=0x9A4A06,wnc=0xFDF0DA)
G1,G2,B1,B2=0x3B36C8,0x7A4BE6,0x2B2F9A,0x6A3FC4
rows=[]
def add(name,use,fg,bg,mn,theme): rows.append((name,use,fg,bg,mn,theme))
for th,T in (("dark",D),("light",L)):
    add("text / bg","titles, body",T['t'],T['bg'],4.5,th)
    add("text / surface","card titles, list rows",T['t'],T['s'],4.5,th)
    add("text / surface2","fields, tonal buttons",T['t'],T['s2'],4.5,th)
    add("text2 / bg","captions, ETA line",T['t2'],T['bg'],4.5,th)
    add("text2 / surface","card body, row subtitle",T['t2'],T['s'],4.5,th)
    add("text2 / surface2","helper under a field",T['t2'],T['s2'],4.5,th)
    add("primary / surface","links, stage 'now' label",T['p'],T['s'],4.5,th)
    add("primary / primaryContainer","status chip (Ready, Working)",T['p'],T['pc'],4.5,th)
    add("success / successContainer","chip 'Ready'",T['ok'],T['okc'],4.5,th)
    add("warning / warningContainer","chip 'Partly from pictures', limit note",T['wn'],T['wnc'],4.5,th)
    add("text / warningContainer","limit note, photos note",T['t'],T['wnc'],4.5,th)
    add("text / primaryContainer","info note (daily limit)",T['t'],T['pc'],4.5,th)
    add("text2 / bg (placeholder, counter)","brief placeholder, 0 / 600 counter",T['t2'],T['bg'],4.5,th)
    add("danger / surface","'Didn't finish' title icon+text",T['dg'],T['s'],4.5,th)
    add("text / dangerContainer","failure banner text",T['t'],T['dgc'],4.5,th)
    add("progress fill / track (non-text)","progress bar vs its track",T['p'],T['s3'],3.0,th)
    add("text3 / surface (large only)","timestamps, 'Today' (never essential)",T['t3'],T['s'],3.0,th)
add("white / action gradient start","primary button label",0xFFFFFF,G1,4.5,"both")
add("white / action gradient end","primary button label (lightest point)",0xFFFFFF,G2,4.5,"both")
add("white / brand gradient start","Making-style card text",0xFFFFFF,B1,4.5,"both")
add("white / brand gradient end","Making-style card text (lightest point)",0xFFFFFF,B2,4.5,"both")
badge=blend(0x000000,0xFFFFFF,0.66)
add("white / poster badge (66% black over WHITE, worst case)","duration badge on any frame",0xFFFFFF,badge,4.5,"both")
add("onPrimary / primary","tonal-on-primary label (dark)",D['bg'],D['p'],4.5,"dark")
print("| Pair | Used for | Theme | Ratio | Needs | Result |\n|---|---|---|---|---|---|")
bad=0
for n,u,f,b,m,t in rows:
    r=cr(f,b); ok=r>=m; bad+=not ok
    print(f"| {n} | {u} | {t} | {r:.2f}:1 | {m:g}:1 | {'pass' if ok else 'FAIL'} |")
import sys; print("failures:",bad,file=sys.stderr)
