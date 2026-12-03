"""The creator's brand kit (docs/BRAND_KIT.md): one saved brand per account (a colour, a font, a closing card with the logo and one line), who may use what, and the rule
that turns a create request into the brand a video gets.

Stored privately next to the watermark settings, in the assets bucket: `watermark/<user>/brand.json`, and the logo at `watermark/<user>/logo.png`. The logo is THE
account's logo: the brand kit and a custom-logo watermark (docs/WATERMARK.md) use the same file, so it is never stored twice. Nothing is public; the only thing ever served
back is a 5 minute link to the person's own logo. Everything under `watermark/<user>/` is deleted with the account (common/deletion.py ASSET_USER_PREFIXES) and when the
person removes the brand.

Who may use it (owner rule, recorded as R474): the brand kit is for EVERY plan and costs no credits (it calls no model and adds no render seconds to the content). What
stays a plan right is the watermark: a Free video keeps the VideoMK mark and its 'Made with VideoMK' line (the branded closing card then carries that line too), and the
logo as a corner mark for the whole video is the custom-logo watermark, which only a plan with that right has (Max).
"""
import json
import os
from typing import Any, Dict, Optional

from botocore.exceptions import ClientError

from common import watermark_store as wm_store
from engine import brand_spec as bs

LOGO_UPLOADS_PER_DAY = 20     # the same daily counter as the watermark logo (`wmlogo:<user>`): it is the same file


class BrandError(Exception):
    """An error the API turns into a response: status, a message key (common/i18n) and a stable `code` for the apps."""

    def __init__(self, status: int, key: str, code: str = "", **params: Any):
        super().__init__(key)
        self.status, self.key, self.code, self.params = status, key, code, params


def enabled() -> bool:
    """On where the stack sets BRAND_KIT_ENABLED=1 (backend/watermark_feature.py: on wherever the watermark feature is, `-c brandKit=0` removes it). Unset: off, nothing changes."""
    return os.environ.get("BRAND_KIT_ENABLED", "0") == "1"


def profile_key(user: str) -> str:
    return f"watermark/{wm_store.check_user(user)}/brand.json"


def get_profile(user: str) -> Optional[Dict[str, Any]]:
    """The saved brand (validated again on the way out: a stored file is data, never trusted), or None."""
    try:
        raw = json.loads(wm_store.s3().get_object(Bucket=wm_store.bucket(), Key=profile_key(user))["Body"].read())
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") in ("NoSuchKey", "404", "NotFound", "AccessDenied"):   # AccessDenied: a function that may read the file but not list the prefix (capabilities) gets it for a MISSING file
            return None
        raise
    except ValueError:
        return None
    return bs.parse({k: v for k, v in raw.items() if k in bs.KEYS}, strict=False) if isinstance(raw, dict) else None


def put_profile(user: str, profile: Dict[str, Any]) -> None:
    wm_store.s3().put_object(Bucket=wm_store.bucket(), Key=profile_key(user), Body=json.dumps(profile, ensure_ascii=False).encode("utf-8"), ContentType="application/json")


def delete_profile(user: str) -> None:
    wm_store.s3().delete_object(Bucket=wm_store.bucket(), Key=profile_key(user))


def logo_in_use_by_watermark(user: str) -> bool:
    """Is the logo also the person's saved custom watermark? (Then removing the BRAND keeps the file: the watermark still needs it.)"""
    try:
        return wm_store.get_profile(user).get("mode") == "custom"
    except Exception:   # noqa: BLE001 - in doubt the logo is kept (removing the watermark's logo by accident is the worse mistake)
        return True


def corner_logo_allowed(user: str) -> bool:
    """May this account's logo sit in the corner for the whole video? Exactly the right to a custom-logo watermark (docs/WATERMARK.md): nothing new to sell or to police."""
    try:
        return bool(wm_store.enabled() and wm_store.rights(user)["premium"])
    except Exception:   # noqa: BLE001
        return False


def preview(profile: Dict[str, Any]) -> Dict[str, Any]:
    """What the brand colour becomes on each theme (the colours a video really draws), so the apps can show 'adjusted so it can be read' BEFORE a video is made."""
    from engine.theme import THEMES
    col = bs.parse_colour(profile["colour"])
    out = {}
    for name, th in THEMES.items():
        got = bs.theme_colours(col, bg_top=th.bg_top, bg_bottom=th.bg_bottom, card=th.card, text=th.text, accent=th.accent, accent2=th.accent2, caption_bg=th.caption_bg)
        out[name] = {"background": bs.hex_of(th.bg_top), "accent": bs.hex_of(got["accent"]), "title": bs.hex_of(got["title"]), "adjusted": bool(got["notes"])}
    return out


def public_profile(user: str) -> Dict[str, Any]:
    """What GET /brand returns: {exists, colour?, font?, closing_card?, line?, corner_logo?, has_logo, logo_url?, preview?}."""
    prof = get_profile(user)
    logo = wm_store.has_logo(user)
    base: Dict[str, Any] = {"exists": prof is not None, "has_logo": logo, **({"logo_url": wm_store.logo_link(user)} if logo else {})}
    if prof is None:
        return base
    return {**base, **prof, "preview": preview(prof)}


def capabilities(user: str, locale: Optional[str] = None, *, with_state: bool = True) -> Dict[str, Any]:
    """The `brand` block of GET /users/{user}/capabilities and of GET /brand: what may be chosen, the limits, and (for Create's switch) whether this account has a brand."""
    from common import i18n
    loc = i18n.normalize(locale) or i18n.DEFAULT
    out: Dict[str, Any] = {
        "fonts": [{"id": fid, "label": f["label"], "kind": f["kind"]} for fid, f in bs.FONTS.items()], "default_font": bs.DEFAULT_FONT,
        "line_max": bs.LINE_MAX, "closing_card_seconds": 2.4, "credits": 0,
        "logo": {"max_bytes": wm_store.MAX_LOGO_BYTES, "max_px": wm_store.MAX_LOGO_PX, "types": ["image/png", "image/jpeg", "image/svg+xml"]},
        "corner_logo": {"available": corner_logo_allowed(user), "requires_plan": None if corner_logo_allowed(user) else _corner_plan()},
        "note": i18n.t("wm.brand.note", loc),
    }
    if with_state:
        exists = get_profile(user) is not None
        out.update({"exists": exists, "default_on": exists})   # Create's switch: shown only when a brand exists, and then ON unless the person turns it off for this video
    return out


def _corner_plan() -> Optional[str]:
    try:
        return wm_store._plan_for_mode("custom")
    except Exception:   # noqa: BLE001
        return None


def for_video(user: str, requested: Optional[bool]) -> Optional[Dict[str, Any]]:
    """The brand a new video gets, or None. `requested`: the create request's `brand` switch (True, False, or None = not sent). Default ON when a brand exists: only an
    explicit False leaves it out. The result is what travels to the plan step: the validated profile plus `logo: true` when a logo is stored."""
    if requested is False or not enabled():
        return None
    prof = get_profile(user)
    if prof is None:
        return None
    out = dict(prof)
    if wm_store.has_logo(user):
        out["logo"] = True
    else:
        out["corner_logo"] = False
    if out.get("corner_logo") and not corner_logo_allowed(user):   # a plan that ended: the corner mark quietly goes, the rest of the brand stays
        out["corner_logo"] = False
    return out
