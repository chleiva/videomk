"""R326(a): invented, neutral word lists for the cut tests. `bread_words()` places a neutral Spanish text (about bread dough) on the speech runs of the invented fixture clip rec_es_test.mp4
(64.12 s, 1080x1920, TTS-like voice): the runs are the stretches between the silences ffmpeg's silencedetect (-35 dB, 0.4 s) finds in it, so the gaps between the words are the clip's real pauses.
The word times inside a run are spread by letters (a stand-in for a transcript; the cut tests need pauses at the right places, not phonetics)."""
SCRIPT_ES = ("Hola. Hoy quiero explicar, de forma sencilla, por qué sube la masa del pan. Todo empieza con la levadura, que es un hongo muy pequeño y está vivo. Cuando mezclamos harina, agua, sal y "
             "levadura, la levadura empieza a comer los azúcares de la harina. Al hacerlo, produce un gas llamado dióxido de carbono. Ese gas queda atrapado dentro de la masa, en miles de burbujas "
             "diminutas. La masa puede guardar el gas gracias al gluten, una red elástica que se forma cuando amasamos. Por eso amasar bien es tan importante. Después hay que esperar. En un lugar "
             "templado, la masa dobla su tamaño en una hora, más o menos. Si hace frío, tarda mucho más, y si hace demasiado calor, la levadura muere. Cuando metemos el pan en el horno, el gas se "
             "expande con el calor y la masa crece un poco más. Luego la corteza se endurece, y el pan conserva su forma. Así, con paciencia, cuatro ingredientes se convierten en pan.")
DURATION = 64.12
SILENCES = [(0.0, 1.3615), (1.665, 2.344), (6.498, 7.170), (10.937, 11.609), (17.784, 18.445), (21.630, 22.314), (26.534, 27.220), (32.433, 33.091), (35.090, 35.752), (36.993, 37.698),
            (41.930, 42.602), (47.427, 48.108), (53.131, 53.783), (57.250, 57.923), (61.709, 64.12)]


def runs(duration=DURATION, silences=SILENCES):
    out, at = [], 0.0
    for a, b in silences:
        if a - at > 0.05:
            out.append((at, a))
        at = max(at, b)
    if duration - at > 0.05:
        out.append((at, duration))
    return out


def bread_words(text=SCRIPT_ES, rs=None):
    rs = rs or runs()
    toks = text.split()
    weights = [r[1] - r[0] for r in rs]
    counts = [max(1, round(len(toks) * w / sum(weights))) for w in weights]
    counts[-1] = max(1, len(toks) - sum(counts[:-1]))
    out, i = [], 0
    for (a, b), n in zip(rs, counts):
        chunk = toks[i:i + n]
        i += n
        if not chunk:
            continue
        letters = [len(t) + 1 for t in chunk]
        span = (b - a) - 0.04
        t = a + 0.02
        for tok, l in zip(chunk, letters):
            d = span * l / sum(letters)
            out.append([round(t, 3), round(t + d * 0.92, 3), tok, "spk_0"])
            t += d
    return out


def talk(pauses, lead=0.5, tail=1.0, per_word=0.3, text="one two three four five six", filler_at=None):
    """A synthetic talk: sentences of `text` separated by the given pauses (seconds); returns (words, duration). `filler_at`: indexes of sentences that start with the filler 'um' (0.4 s)."""
    words, t = [], lead
    for k, p in enumerate(list(pauses) + [None]):
        if filler_at and k in filler_at:
            words.append([round(t, 3), round(t + 0.4, 3), "um", "spk_0"])
            t += 0.5
        toks = text.split()
        for j, tok in enumerate(toks):
            end = tok + ("." if j == len(toks) - 1 else "")
            words.append([round(t, 3), round(t + per_word * 0.9, 3), end, "spk_0"])
            t += per_word
        if p is not None:
            t += p
    return words, round(t + tail, 3)
