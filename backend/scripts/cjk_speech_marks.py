#!/usr/bin/env python3
"""Korean and Japanese: speech marks and speaking rate, measured once from Polly (owner order of 4 Dec 2026; docs/LANGUAGES.md "Korean and Japanese").

    AWS_PROFILE=qa python backend/scripts/cjk_speech_marks.py            # prints the characters and the expected US dollars, makes nothing
    AWS_PROFILE=qa python backend/scripts/cjk_speech_marks.py --yes      # PAID (about USD 0.02): one request per line below, one attempt each, no retry

For each language, THREE short benign sentences (one text):
  * the speech marks (word and sentence) and 8 kHz PCM of a NEURAL voice (the generative engine gives no speech marks): the test fixtures
    backend/tests/fixtures/speech/<lang>_<voice>3.json/.wav, in the format of the other fixtures there (text, voice, engine, rate, marks: word and start), plus the raw
    marks with their byte offsets (`raw`), which engine/speech_marks.py reads;
  * the same text said by every offered voice of the language with the engine the product uses for it (Korean generative, Japanese neural), 24 kHz MP3, to measure
    characters a second (`engine/cjk_text.count` units) with the silence at both ends trimmed as a beat is.
Nothing here is called by the product. Only the benign sentences below are ever sent.
"""
import argparse
import json
import os
import sys
import time
import wave

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "lambdas"))
FIX = os.path.join(ROOT, "tests", "fixtures", "speech")
USD_PER_CHAR = {"neural": 16e-6, "generative": 30e-6, "long-form": 100e-6}

TEXT = {
    "ja": "今日は朝から晴れていて、公園にはたくさんの家族が集まっています。このパンは、小麦粉と水と塩だけで、三時間かけて焼き上げます。駅の近くに新しい図書館ができ、毎日およそ500人が訪れています。",
    "ko": "오늘은 아침부터 날씨가 맑아서 공원에 많은 가족들이 모였습니다. 이 빵은 밀가루와 물과 소금만으로 세 시간 동안 구워 냅니다. 역 근처에 새 도서관이 생겨서 매일 약 500명이 방문합니다.",
}
MARKS_VOICE = {"ja": ("Kazuha", "ja-JP"), "ko": ("Seoyeon", "ko-KR")}                  # neural, with speech marks
RATE_VOICES = {"ja": [("Kazuha", "neural"), ("Takumi", "neural"), ("Tomoko", "neural")],   # the engine the product speaks each with
               "ko": [("Seoyeon", "generative"), ("Hyunduk", "generative")]}
LOCALE = {"ja": "ja-JP", "ko": "ko-KR"}


def jobs():
    out = []
    for lang, text in TEXT.items():
        v, loc = MARKS_VOICE[lang]
        out.append(("marks", lang, v, "neural", loc, text))
        out.append(("pcm", lang, v, "neural", loc, text))
        out += [("rate", lang, rv, eng, loc, text) for rv, eng in RATE_VOICES[lang]]
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--yes", action="store_true")
    ap.add_argument("--out", default="", help="where the measured MP3s go (default: a temporary folder, deleted)")
    a = ap.parse_args()
    js = jobs()
    usd = sum(len(t) * USD_PER_CHAR[e] for _, _, _, e, _, t in js)
    print(f"{len(js)} requests, {sum(len(t) for *_, t in js)} characters, expected USD {usd:.4f}")
    if not a.yes:
        print("nothing was made: pass --yes to spend it")
        return 0
    import boto3
    import numpy as np
    from engine import audio, cjk_text, tts

    polly = boto3.Session(profile_name=os.environ.get("AWS_PROFILE") or None).client("polly", region_name="us-east-1")
    billed, report = 0.0, {"latency_s": {}, "chars_per_s": {}}
    fixtures = {}
    for kind, lang, voice, engine, loc, text in js:   # one after the other, one attempt each
        t0 = time.monotonic()
        if kind == "marks":
            r = polly.synthesize_speech(Engine=engine, VoiceId=voice, LanguageCode=loc, OutputFormat="json", SpeechMarkTypes=["word", "sentence"], Text=text, TextType="text")
            raw = [json.loads(line) for line in r["AudioStream"].read().decode("utf-8").splitlines() if line.strip()]
            fixtures.setdefault(lang, {})["raw"] = raw
        elif kind == "pcm":
            r = polly.synthesize_speech(Engine=engine, VoiceId=voice, LanguageCode=loc, OutputFormat="pcm", SampleRate="8000", Text=text, TextType="text")
            fixtures.setdefault(lang, {})["pcm"] = r["AudioStream"].read()
        else:
            r = polly.synthesize_speech(Engine=engine, VoiceId=voice, LanguageCode=loc, OutputFormat="mp3", SampleRate="24000", Text=text, TextType="text")
            mp3 = r["AudioStream"].read()
            samples = audio.trim_silence(tts._decode(mp3, audio.SR), audio.SR)
            secs = samples.size / audio.SR
            report["chars_per_s"][f"{lang} {voice} ({engine})"] = {"seconds": round(secs, 2), "units": cjk_text.units(text),
                                                                   "units_per_s": round(cjk_text.units(text) / secs, 2), "chars_no_space_per_s": round(len(text.replace(" ", "")) / secs, 2)}
            if a.out:
                os.makedirs(a.out, exist_ok=True)
                with open(os.path.join(a.out, f"{lang}_{voice}.mp3"), "wb") as f:
                    f.write(mp3)
        report["latency_s"][f"{kind} {lang} {voice} {engine}"] = round(time.monotonic() - t0, 2)
        n = int(r.get("RequestCharacters") or len(text))
        billed += n * USD_PER_CHAR[engine]
    for lang, fx in fixtures.items():
        voice = MARKS_VOICE[lang][0]
        name = f"{lang}_{voice.lower()}3"
        words = [m for m in fx["raw"] if m.get("type") == "word"]
        meta = {"text": TEXT[lang], "voice": voice, "engine": "neural", "language": lang, "rate": 8000,
                "marks": [{"word": m["value"], "start": round(m["time"] / 1000.0, 3)} for m in words], "raw": fx["raw"]}
        with open(os.path.join(FIX, name + ".json"), "w", encoding="utf-8") as f:
            json.dump(meta, f, ensure_ascii=False, indent=1)
            f.write("\n")
        with wave.open(os.path.join(FIX, name + ".wav"), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(8000)
            w.writeframes(fx["pcm"])
        report.setdefault("fixtures", []).append(name)
        report.setdefault("mark_seconds", {})[name] = round(len(np.frombuffer(fx["pcm"], dtype="<i2")) / 8000.0, 2)
    print(json.dumps(report, ensure_ascii=False, indent=1))
    print(f"SPENT: USD {billed:.4f} (billed characters x list price)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
