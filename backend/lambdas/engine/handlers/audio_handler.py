"""Step 4b (parallel to rendering): narration + generated music + sfx -> one AAC track."""
import logging
import os
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, Optional

import numpy as np

from .. import audio, awsio, library, media, pipeline


def _load_wav(key: str, tmp: str):
    path = os.path.join(tmp, os.path.basename(key))
    awsio.download(key, path)
    samples, sr = audio.read_wav(path)
    return samples if sr == audio.SR else np.interp(np.linspace(0, samples.size - 1, int(samples.size * audio.SR / sr)), np.arange(samples.size), samples).astype(np.float32)


def _provider() -> Any:
    """Polly, the only speech provider (owner rule): the engine and region of every other video, 24 kHz."""
    from .. import tts
    return tts.get_provider("polly", cfg={"engine": os.environ.get("POLLY_ENGINE", "generative"), "region": os.environ.get("POLLY_REGION", "us-east-1"), "rate": int(os.environ.get("POLLY_SAMPLE_RATE", "24000"))})


def _hash(segs: Any) -> str:
    import hashlib
    import json
    return hashlib.sha256(json.dumps([[s.get("n"), s.get("t0"), s.get("t1"), s.get("text")] for s in segs], ensure_ascii=False).encode("utf-8")).hexdigest()[:20]


def _dub_failed(video_id: str, event: Dict[str, Any], why: str) -> None:
    """R365: the second voice was asked and charged but not made: its own credits go back (through the launcher, which holds the wallet: engine/edit_gate) and the row says why. Never raises."""
    logging.warning("DUB_NOT_MADE video=%s reason=%s", video_id, why)
    try:
        from .. import edit_gate
        r = edit_gate.call({"edit_op": "dub_refund", "user_id": str(event.get("user_id") or ""), "video_id": video_id})
        logging.warning("DUB_REFUND video=%s answer=%s", video_id, r)
    except Exception:   # noqa: BLE001 - money bookkeeping never loses the video
        logging.exception("DUB_REFUND_FAILED video=%s", video_id)


def _make_dub(tl: Dict[str, Any], video_id: str, event: Dict[str, Any], tmp: str, speaker: Any = None) -> Optional[Dict[str, Any]]:
    """R365 (engine/recording_dub.py): the plan's translated segments are voiced with Polly (sequential, characters paid), fitted to the original's timing, placed on one track. -> {wav, items, keep_original} or None.
    Only a FIRST render of the video makes it (an edit's re-render reads the same plan but a refund was already settled); `speaker` is for tests (a recorded fake)."""
    layer = (tl.get("recording") or {}).get("dub")
    if not isinstance(layer, dict) or not layer.get("segments"):
        return None
    from .. import recording_dub
    segs, duration = layer["segments"], float(tl["duration"])
    pfx = awsio.prefix(video_id)
    wav_key, meta_key = pfx + "audio/dub_track.wav", pfx + "audio/dub_track.json"
    if speaker is None:   # an edit's re-render (and a retried step) reuses the track already paid for: the same translated text, the same placement
        try:
            meta = awsio.get_json(meta_key)
            if meta.get("segments_hash") == _hash(segs) and abs(float(meta.get("duration", -1)) - duration) < 1e-3:
                wav = os.path.join(tmp, "dub_track.wav")
                awsio.download(wav_key, wav)
                return {"wav": wav, "items": meta["items"], "keep_original": layer.get("keep_original", True) is not False, "chars": 0}
        except Exception:   # noqa: BLE001 - no cached track: make it
            pass
    try:
        sp = speaker or _provider()
        voice = recording_dub.voice_for(str(layer["language"]))
        samples, secs = recording_dub.voice_segments(segs, sp, voice)
        plan = recording_dub.fit(segs, secs, duration)
        if not plan["ok"]:
            raise recording_dub.DubRejected("too_little")
        wav = os.path.join(tmp, "dub_track.wav")
        recording_dub.write_track(samples, plan["items"], duration, wav, tmp, media.ffmpeg_bin(), audio.SR)
    except Exception as e:   # noqa: BLE001 - never a lost video: the person's own voice, and the dub's credits come back
        _dub_failed(video_id, event, getattr(e, "code", type(e).__name__))
        return None
    chars = sum(len(s["text"]) for s in segs)
    if speaker is None:
        try:
            awsio.upload(wav, wav_key, "audio/wav", working=True)
            awsio.put_json(meta_key, {"segments_hash": _hash(segs), "duration": duration, "items": plan["items"]})
        except Exception:   # noqa: BLE001 - the cache is an economy, never a failure
            logging.warning("the dub track could not be cached for video %s", video_id)
    logging.warning("DUB video=%s language=%s segments=%s share=%s actions=%s chars=%s", video_id, layer.get("language"), len(segs), plan["share"], {a: sum(1 for i in plan["items"] if i["action"] == a) for a in ("place", "stretch", "trim", "skip")}, chars)
    return {"wav": wav, "items": plan["items"], "keep_original": layer.get("keep_original", True) is not False, "chars": chars}



def speech_keys(tl: Dict[str, Any], prefix_audio: str) -> tuple:
    """(the audio key of every scene, None for a scene that speaks nothing; the keys that exist). A silent pause and (slice 8, docs/NARRATION_PACE.md) a scene of a video with
    no narration have none; every other scene must have one, inside this video's own audio folder. Raises ValueError otherwise."""
    keys = [sc.get("audio_key") for sc in tl["scenes"]]
    spoken = [k for k in keys if k is not None]   # silent beats have none
    if len(spoken) != sum(1 for sc in tl["scenes"] if not sc.get("silent") and not sc.get("voiceless")) or not all(isinstance(k, str) and k.startswith(prefix_audio) and ".." not in k for k in spoken):
        raise ValueError("timeline references audio outside this video")
    return keys, spoken

def handler(event: Dict[str, Any], context: Any) -> Dict[str, Any]:
    video_id, rev = str(event["video_id"]), int(event.get("rev", 1))
    pfx = awsio.prefix(video_id)
    tl = awsio.get_json(event["timeline_key"])
    if tl.get("kind") == "recording":   # R314: the person's own sound, one continuous cut of the original along the spine (engine/recording_render.make_audio); no narration, music or effects
        from .. import recording_render
        with tempfile.TemporaryDirectory() as tmp:
            out = os.path.join(tmp, "mix.m4a")
            music_path = None
            m = (tl.get("recording") or {}).get("music")
            if isinstance(m, dict) and m.get("track"):   # R333: the music bed of the edit director: ONE track of the existing library, levelled and fitted to the video; any trouble means no music (never a failed video)
                try:
                    raw = os.path.join(tmp, "bed.mp3")
                    awsio.download(library.track_key(str(m["track"])), raw)
                    music_path = os.path.join(tmp, "bed.wav")
                    audio.write_wav(music_path, library.segment_audio(library.decode(raw), float(tl["duration"])), audio.MIX_SR, channels=2)
                except Exception:   # noqa: BLE001
                    logging.warning("music bed track %s is unavailable: no music in this video", m.get("track"))
                    music_path = None
            dub = _make_dub(tl, video_id, event, tmp)   # R365: the second voice (None: no dub asked, or it could not be made: the person's own voice stays and its credits come back)
            info = pipeline.make_audio(tl, [], out, recording_source=lambda src: recording_render.source_url(src, video_id), music_path=music_path, dub=dub) or {}
            key = f"{pfx}audio/mix_r{rev}_{event.get('mode', 'final')}.m4a"
            awsio.upload(out, key, "audio/mp4", working=True)
        return {"key": key, **({"dub_chars": int(dub["chars"])} if dub else {}),
                **({k: info[k] for k in ("voice_polish", "voice_polish_reason", "voice_polish_denoiser", "voice_polish_seconds") if k in info})}   # R378: what the voice polish did (finalize keeps it on the video row)   # R365: the finalize step adds the voice's characters to the video's cost (this function has no table right)
    prefix_audio = pfx + "audio/"
    keys, spoken = speech_keys(tl, prefix_audio)
    with tempfile.TemporaryDirectory() as tmp:
        with ThreadPoolExecutor(max_workers=8) as ex:
            loaded = dict(zip(spoken, ex.map(lambda k: _load_wav(k, tmp), spoken)))
        beats = [loaded[k] if k is not None else None for k in keys]
        out = os.path.join(tmp, "mix.m4a")
        wanted = {s["track"] for s in (tl.get("music") or {}).get("segments", []) if s.get("track")}
        tracks: Dict[str, Any] = {}
        for tid in wanted:  # the library tracks this video uses (a missing or unreadable one falls back to the synth)
            try:
                path = os.path.join(tmp, f"track_{tid}.mp3")
                awsio.download(library.track_key(tid), path)
                tracks[tid] = library.decode(path)
            except Exception:
                logging.warning("music track %s is unavailable; the synth stands in", tid)
        clip_audio: Dict[str, Any] = {}
        for sc in tl["scenes"]:   # the person's own clips' sound (docs/VIDEO_UPLOAD_2026-11-28.md): only files of this video's own assets, a missing one is simply silent
            key = (sc.get("props") or {}).get("clip_audio")
            if not key or key in clip_audio:
                continue
            if not (isinstance(key, str) and key.startswith(pfx + "assets/uclip_") and ".." not in key):
                raise ValueError("timeline references clip audio outside this video")
            try:
                src, wav = os.path.join(tmp, "ca_in.m4a"), os.path.join(tmp, f"ca_{len(clip_audio)}.wav")
                awsio.download(key, src)
                subprocess.run([media.ffmpeg_bin(), "-y", "-hide_banner", "-loglevel", "error", "-nostdin", "-i", src, "-ac", "1", "-ar", str(audio.MIX_SR), "-c:a", "pcm_s16le", wav], check=True, timeout=60)
                clip_audio[key] = audio.read_wav(wav)[0]
            except Exception:   # noqa: BLE001
                logging.warning("clip audio %s is unavailable; that clip plays without its sound", key)
                clip_audio[key] = None
        pipeline.make_audio(tl, beats, out, track_loader=tracks.get, clip_audio_loader=clip_audio.get if clip_audio else None)
        key = f"{pfx}audio/mix_r{rev}_{event.get('mode', 'final')}.m4a"
        awsio.upload(out, key, "audio/mp4", working=True)
    return {"key": key}
