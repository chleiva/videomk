"""Step 4b (parallel to rendering): narration + generated music + sfx -> one AAC track."""
import logging
import os
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict

import numpy as np

from .. import audio, awsio, library, media, pipeline


def _load_wav(key: str, tmp: str):
    path = os.path.join(tmp, os.path.basename(key))
    awsio.download(key, path)
    samples, sr = audio.read_wav(path)
    return samples if sr == audio.SR else np.interp(np.linspace(0, samples.size - 1, int(samples.size * audio.SR / sr)), np.arange(samples.size), samples).astype(np.float32)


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
            pipeline.make_audio(tl, [], out, recording_source=lambda src: recording_render.source_url(src, video_id), music_path=music_path)
            key = f"{pfx}audio/mix_r{rev}_{event.get('mode', 'final')}.m4a"
            awsio.upload(out, key, "audio/mp4", working=True)
        return {"key": key}
    prefix_audio = pfx + "audio/"
    keys = [sc.get("audio_key") for sc in tl["scenes"]]
    spoken = [k for k in keys if k is not None]   # silent beats have none
    if len(spoken) != sum(1 for sc in tl["scenes"] if not sc.get("silent")) or not all(isinstance(k, str) and k.startswith(prefix_audio) and ".." not in k for k in spoken):
        raise ValueError("timeline references audio outside this video")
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
