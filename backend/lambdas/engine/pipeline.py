"""The unit operations of the pipeline, free of any AWS code. Lambda handlers wrap these with S3 I/O;
scripts/local_render.py runs the very same functions on a laptop."""
import os
import tempfile
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

import numpy as np
from PIL import Image

from . import media
from . import music as music_mod
from . import music_pick
from . import sfx_library
from .audio import MIX_SR, SFX_KINDS, SR, build_clip_audio_track, build_narration, build_sfx_track, level_speech, write_wav
from .renderer import Renderer
from .timeline import GOP_SECONDS

# Scenes that "build up" get a soft pop per reveal; calm scenes stay quiet.
POP_SCENES = {"bullets", "diagram", "timeline", "chart"}


def render_chunk(
    timeline: Dict[str, Any],
    f0: int,
    f1: int,
    out_path: str,
    image_loader: Optional[Callable[[str], Optional[Image.Image]]] = None,
    *,
    draft: bool = False,
    clip_loader: Optional[Callable[[str], Any]] = None,
    recording_source: Optional[Callable[[Dict[str, Any]], str]] = None,
) -> Dict[str, Any]:
    """Render frames [f0, f1) of `timeline` into a TS segment whose timestamps start at 0.

    Every segment starts on an IDR frame (fresh encoder), so segments of any length concatenate with `-c copy`.
    A recording chunk (R314, `timeline["kind"] == "recording"`) is cut from the original by one ffmpeg command instead of being drawn here (engine/recording_render.py):
    `recording_source(source)` says where ffmpeg reads the original (a signed link; a local path on a laptop).
    """
    if timeline.get("kind") == "recording":
        from . import recording_render

        if recording_source is None:
            raise ValueError("a recording chunk needs recording_source")
        return recording_render.render_chunk(timeline, f0, f1, out_path, source=recording_source(recording_render.scene_source(timeline, timeline["scenes"][0])), draft=draft)
    r = Renderer(timeline, image_loader, draft=draft, clip_loader=clip_loader)
    gop = r.fps * GOP_SECONDS
    enc = media.encode_settings(r.out_w, r.out_h, draft)   # 720p/1080p: CRF 20 veryfast (draft: CRF 28 ultrafast), as always; 4K: docs/FOUR_K.md
    n = media.encode_segment(
        r.frames(f0, f1), out_path,
        width=r.out_w, height=r.out_h, fps=r.fps, start_time=0.0, gop=gop,
        crf=enc["crf"], preset=enc["preset"], extra=enc["extra"],
    )
    return {"frames": n}


def sfx_events(timeline: Dict[str, Any]) -> List[Tuple[float, str, float]]:
    ev: List[Tuple[float, str, float]] = []
    for i, sc in enumerate(timeline["scenes"]):
        start = float(sc["start"])
        chosen = sc.get("sfx")
        if chosen and chosen != "none":  # the director's own effect replaces the default transition whoosh; a removed tonal effect (bell, ding, chime...) in an old plan is silence
            if chosen in SFX_KINDS:
                ev.append((start + (0.0 if chosen in ("impact", "shutter") else 0.12), chosen, 0.34))
        elif chosen == "none":
            pass
        elif i > 0:
            ev.append((max(0.0, start - 0.12), "whoosh", 0.28))
    return ev


TARGET_LUFS = float(os.environ.get("TARGET_LUFS", "-14"))   # what YouTube plays at; set TARGET_LUFS=-16 for quieter platforms


def make_audio(
    timeline: Dict[str, Any],
    beat_samples: Sequence[np.ndarray],
    out_path: str,
    *,
    music_path: Optional[str] = None,
    music_volume: Optional[float] = None,   # None: by mode (music_pick.music_volume_for: 0.2 calm, higher in the dynamic mode)
    track_loader: Optional[Callable[[str], Any]] = None,
    clip_audio_loader: Optional[Callable[[str], Any]] = None,
    recording_source: Optional[Callable[[Dict[str, Any]], str]] = None,
    dub: Optional[Dict[str, Any]] = None,   # R365: the second voice of a recording-led video ({wav, items, keep_original}: engine/recording_dub)
) -> Optional[Dict[str, Any]]:
    """Narration (placed per scene) + music (a library recording, if any) + sfx + the person's own clips' sound (ducked under the narration) -> AAC.
    A recording-led timeline (R314): the person's own sound, one continuous cut along the spine, levelled like this mix and nothing added (engine/recording_render.make_audio)."""
    if timeline.get("kind") == "recording":
        from . import recording_render

        if recording_source is None:
            raise ValueError("a recording timeline needs recording_source")
        return recording_render.make_audio(timeline, out_path, source_of=recording_source, lufs=TARGET_LUFS, music_wav=music_path, music=(timeline.get("recording") or {}).get("music"), dub=dub,
                                           voice_polish=(timeline.get("recording") or {}).get("voice_polish"))   # (R378: the info of the audio step is returned: the audio handler reports the voice polish in it)
    duration = float(timeline["duration"])
    with tempfile.TemporaryDirectory() as tmp:
        beats = [
            {"offset": float(sc["start"]) + float(sc.get("narration_offset", 0.0)), "samples": level_speech(s, SR)}   # every voice and every take at one speech level: the music is ducked by it
            for sc, s in zip(timeline["scenes"], beat_samples)
            if s is not None   # a silent beat has no narration
        ]
        swells = [(float(sc["start"]) + 0.3, float(sc["start"]) + float(sc["duration"]) - 0.2) for sc in timeline["scenes"] if sc.get("silent")]
        intro, outro = float(timeline.get("intro_s") or 0.0), float(timeline.get("outro_s") or 0.0)
        if intro >= 1.2:   # a music-only opening: the bed is up until the voice comes in
            swells.append((0.2, intro + 0.3))
        if outro >= 2.4:   # and a music-only ending, up while the last picture is held
            swells.append((duration - outro + 0.3, duration - 0.2))
        nar = os.path.join(tmp, "nar.wav")
        nar_samples = build_narration(beats, duration, SR)
        write_wav(nar, nar_samples, SR)
        if not music_path:
            samples = music_mod.render(timeline.get("music"), duration, track_loader)   # a library recording, or None: then there is no background music
            if samples is not None:
                music_path = os.path.join(tmp, "music.wav")
                write_wav(music_path, samples, MIX_SR, channels=2)
        sfx = os.path.join(tmp, "sfx.wav")
        if timeline.get("sfx_library"):   # R428 (knob `sfx_library_on`, OFF by default; docs/SFX_LIBRARY_R428.md): the sparse library effects replace the old per-scene whooshes; silence when the policy says so (editorial, reduced motion, effects off)
            lib_track = sfx_library.build_track(timeline, nar_samples, duration, MIX_SR, SR, media.ffmpeg_bin())
            if lib_track is None:
                sfx = None
            else:
                write_wav(sfx, lib_track, MIX_SR, channels=2)
        else:
            write_wav(sfx, build_sfx_track(sfx_events(timeline), duration), MIX_SR, channels=2)
        clip_wav = None
        if clip_audio_loader is not None:
            items = []
            for sc in timeline["scenes"]:
                key = (sc.get("props") or {}).get("clip_audio")
                s = clip_audio_loader(key) if key else None
                if s is not None:
                    items.append((float(sc["start"]), float(sc["duration"]), s))
            if items:
                clip_wav = os.path.join(tmp, "clipaudio.wav")
                write_wav(clip_wav, build_clip_audio_track(items, duration), MIX_SR, channels=2)
        media.mix_audio(nar, music_path, sfx, out_path, duration=duration, music_volume=music_pick.music_volume_for(timeline.get("motion_style") or timeline.get("mode")) if music_volume is None else music_volume, swells=swells, loudness_lufs=TARGET_LUFS, clip_wav=clip_wav)
        # never ship a silent mix as a success: narration went in, so the finished track must have sound (the levelling used to fall back to "anull" on a silent measurement and say nothing)
        if any(float(np.max(np.abs(b["samples"]))) > 1e-3 for b in beats if b["samples"].size):
            peak = media.peak_db(out_path)
            if peak is not None and peak <= -60.0:
                raise RuntimeError(f"audio mix is silent (peak {peak:.1f} dB) although the narration is not")


def preview_gif(video_path: str, out_gif: str, duration: float, width: int = 320) -> bool:
    """3-frame crossfading GIF (what the existing UI shows in the Generations grid)."""
    frames: List[Image.Image] = []
    with tempfile.TemporaryDirectory() as tmp:
        for k, frac in enumerate((0.2, 0.5, 0.8)):
            png = os.path.join(tmp, f"{k}.png")
            try:
                media.extract_frame(video_path, duration * frac, png)
                im = Image.open(png).convert("RGB")
                frames.append(im.resize((width, max(1, int(im.height * width / im.width))), Image.LANCZOS))
            except Exception:
                continue
    if not frames:
        return False
    seq: List[Image.Image] = []
    durs: List[int] = []
    for i, f in enumerate(frames):
        seq.append(f)
        durs.append(1200)
        if i < len(frames) - 1:
            for k in range(1, 6):
                seq.append(Image.blend(f, frames[i + 1], k / 6))
                durs.append(120)
    seq[0].save(out_gif, save_all=True, append_images=seq[1:], duration=durs, loop=0, optimize=True)
    return True
