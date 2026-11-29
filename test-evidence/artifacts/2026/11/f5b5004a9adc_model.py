# cost model per source minute; all LLM/compute numbers are estimates, prices are list.
SON_IN, SON_OUT, HAI_IN, HAI_OUT = 2e-6, 10e-6, 0.1e-6, 0.5e-6
STT = 0.0045                 # gpt-transcribe per minute (list, repo)
TX_ALT = 0.006               # amazon transcribe batch (price list API)
LAM = 0.0000166667           # per GB-s
FG = (2*0.04048 + 4*0.004445)/3600    # 2 vCPU/4GB fargate $/s x86
PROFILES = {
 # name: scenes/min, speech fraction, lambda seconds per source minute @6GB (decode+detect+frames+audio), frames cap
 "A talking head / lecture, 1080p H.264": dict(spm=0.3, sp=0.85, lam_s=3.0, fr=2),
 "B phone vlog / event, 1080p H.264":     dict(spm=3.0, sp=0.40, lam_s=5.0, fr=8),
 "C fast-cut or 4K HEVC (worst case)":    dict(spm=8.0, sp=0.90, lam_s=14.0, fr=8),
}
TOK_FRAME = 60   # tokens per frame in a 36-frame mosaic (51 image + ~9 text list)
def cost(minutes, p, stt=STT):
    win = 30.0
    nwin = max(1, -(-minutes // win))
    tx_tok = 130*p["sp"]*1.4*minutes
    stt_c = stt*minutes*p["sp"]*1.0 if False else stt*minutes     # speech-skipping only a lever, not assumed
    audio = 0.00003*minutes
    # pass 1: transcript boundaries, sonnet low
    out1 = (minutes/3.0)*50*3      # one boundary / 3 min, 50 tok, thinking x3
    p1 = tx_tok*SON_IN + out1*SON_OUT + nwin*800*SON_IN
    comp = minutes*p["lam_s"]*6*LAM
    frames = minutes*p["fr"]
    img_tok = frames*TOK_FRAME
    entries = min(3.0*minutes, max(minutes*p["spm"]*0.6, minutes/2.0))       # timeline entries (merge of scenes and speech topics)
    out2 = entries*90*2.5
    p2 = (img_tok + tx_tok + out1/3*0 + nwin*1500)*SON_IN + out2*SON_OUT
    red = 0.0
    if nwin > 1:
        tl_tok = entries*90
        red = (tl_tok+1500)*SON_IN + (tl_tok*0.5)*SON_OUT*2
    sel = (entries*90*0.6+1500)*SON_IN + 1500*SON_OUT*1.5 + 0.003
    mos = frames/36.0
    safety = mos*0.0003 + (tx_tok*HAI_IN + 300*HAI_OUT) + 0.0003
    sfn = (30 + 12*nwin)*0.000025
    tot = stt_c+audio+p1+comp+p2+red+sel+safety+sfn
    return dict(stt=stt_c, compute=comp+audio, llm_pass1=p1, llm_visual=p2, reduce=red, select=sel, safety=safety, sfn=sfn, total=tot)
for n,p in PROFILES.items():
    print(n)
    for m in (5,30,120):
        c=cost(m,p); print(f"  {m:4d} min total {c['total']:.3f} per-min {c['total']/m:.4f}  " + " ".join(f"{k}={v/m:.4f}" for k,v in c.items() if k!='total'))
