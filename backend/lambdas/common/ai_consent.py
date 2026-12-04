"""AI data consent (R269, docs/AI_CONSENT_AND_REPORT_2026-11-30.md): before a person's content goes to an outside AI provider the apps say what is sent, to whom and why, and ask.

The record: ONE item per account in the usage table, `{user_id: "aiconsent:<sub>", day: "v", version, at, platform, app_version}` (no `ttl`: it stays until the person withdraws or
deletes the account; `common/deletion.USAGE_PREFIXES` lists the prefix, so the account deletion removes it). The usage table is used on purpose: every function that must read the record
(capabilities, the consent route on the wallet function, the launcher, dictation, the video-upload API) already reaches it, so the feature adds no table, no policy and no function.

Two runtime knobs (common/plans.KNOBS, `scripts/plans_admin.py config set`):
  ai_consent_version   the version the person must have agreed to (starts at 1; raise it when the provider list or the purposes change: everybody is asked again at their next action)
  ai_consent_required  OFF by default. ON: the Create launcher (generate, retry, resume), Better dictation and the video-upload analysis answer 403 `ai_consent_required` until the
                       person has agreed to the current version. OFF: nothing is refused, so released builds keep working; the apps ask anyway (the sheet does not depend on the knob).

The provider list lives HERE and nowhere else; it is returned with the status, so it changes without an app release. Facts come from the store audit (docs/STORE_COMPLIANCE_AUDIT_2026-11-30.md
A3/C1) and from the privacy page (frontend/src/data/legal/privacy.ts). Nothing here reads or sends a person's content.
"""
import hashlib
import logging
import os
import time
from typing import Any, Dict, List, Optional

import boto3
from botocore.exceptions import ClientError

from common import i18n, plans
from common.http import json_response

logger = logging.getLogger()

PREFIX = "aiconsent:"
DAY_KEY = "v"
PLATFORMS = ("ios", "android", "web")
APP_VERSION_MAX = 32
CODE = "ai_consent_required"
PRIVACY_URL = {"en": "https://videomk.com/privacy", "es": "https://videomk.com/es/privacy", "ko": "https://videomk.com/ko/privacy", "ja": "https://videomk.com/ja/privacy"}

# The ONE provider list (id, name, what it receives and does, per language). Keep it true to the code: a provider is listed when personal content (words, photos, frames, sound) can reach it.
# Google (generic clip prompts only), the stock libraries (search words about scenes) and the stores receive none of the person's content and are not listed.
PROVIDERS: List[Dict[str, Any]] = [
    {"id": "aws", "name": "Amazon Web Services",
     "what": {"en": "Amazon Bedrock (Anthropic Claude and Cohere models) writes and checks the script, describes and checks your photos and videos, and finds your media. Amazon Polly narrates.",
              "es": "Amazon Bedrock (modelos Claude de Anthropic y Cohere) escribe y revisa el guion, describe y revisa tus fotos y videos, y encuentra tu contenido. Amazon Polly narra.",
              "ko": "Amazon Bedrock(Anthropic의 Claude 모델과 Cohere 모델)이 대본을 작성하고 검토하며, 사진과 동영상을 설명하고 검토하고, 미디어를 찾아요. Amazon Polly가 내레이션을 해요.",
              "ja": "Amazon Bedrock（AnthropicのClaudeモデルとCohereのモデル）が台本を作成・確認し、写真や動画の説明と確認を行い、メディアを検索します。Amazon Pollyがナレーションを行います。"}},
    {"id": "openai", "name": "OpenAI",
     "what": {"en": "Turns speech into text (Better dictation and the sound of your videos) and checks photos and videos are safe.",
              "es": "Convierte la voz en texto (dictado mejorado y el sonido de tus videos) y revisa que las fotos y los videos sean seguros.",
              "ko": "음성을 텍스트로 변환하고(고급 받아쓰기와 동영상의 소리), 사진과 동영상이 안전한지 확인해요.",
              "ja": "音声をテキストに変換し（高精度の音声入力と動画の音声）、写真や動画が安全かどうかを確認します。"}},
    {"id": "tavily", "name": "Tavily",
     "what": {"en": "Searches the web for current facts, only when your topic needs them, with a short query from your topic and never your photos. It may use queries to improve its own service.",
              "es": "Busca datos actuales en la web, solo cuando tu tema los necesita, con una consulta corta de tu tema y nunca tus fotos. Puede usar las consultas para mejorar su propio servicio.",
              "ko": "주제에 필요한 경우에만, 주제에서 뽑은 짧은 검색어로 웹에서 최신 정보를 검색해요. 사진은 절대 보내지 않아요. 검색어를 자체 서비스 개선에 사용할 수 있어요.",
              "ja": "トピックに必要な場合に限り、トピックから作成した短い検索語でウェブ上の最新情報を検索します。写真が送られることはありません。検索語を自社サービスの改善に利用する場合があります。"}},
]

_ddb = None


def set_resource(r: Any) -> None:   # tests
    global _ddb
    _ddb = r


def _table():
    global _ddb
    if _ddb is None:
        _ddb = boto3.resource("dynamodb")
    return _ddb.Table(os.environ["USAGE_TABLE"])


def _key(user: str) -> Dict[str, str]:
    return {"user_id": f"{PREFIX}{user}", "day": DAY_KEY}


def user_tag(user: str) -> str:
    """Short one-way label for log lines (never the account id)."""
    return hashlib.sha256(f"videomk-consent\0{user}".encode()).hexdigest()[:8]


def required_version(cfg: Optional[Dict[str, Any]] = None) -> int:
    return int((cfg if cfg is not None else plans.config())["ai_consent_version"])


def enforced(cfg: Optional[Dict[str, Any]] = None) -> bool:
    return bool((cfg if cfg is not None else plans.config())["ai_consent_required"])


def get(user: str) -> Optional[Dict[str, Any]]:
    """The stored record or None."""
    item = _table().get_item(Key=_key(user), ConsistentRead=True).get("Item")
    if not item:
        return None
    return {"version": int(item.get("version") or 0), "at": str(item.get("at") or ""), "platform": str(item.get("platform") or ""), "app_version": str(item.get("app_version") or "")}


def is_current(record: Optional[Dict[str, Any]], version: int) -> bool:
    return bool(record) and int(record["version"]) >= version


def _lang(loc: Any) -> str:
    """The language of the provider texts and the privacy page: en, es, ko or ja (anything else is English). ko and ja (4 Dec 2026): machine-translated, not yet reviewed."""
    return loc if loc in ("es", "ko", "ja") else "en"


def providers(loc: str) -> List[Dict[str, str]]:
    lang = _lang(loc)
    return [{"id": p["id"], "name": p["name"], "what": p["what"][lang]} for p in PROVIDERS]


def status(user: str, loc: str, cfg: Optional[Dict[str, Any]] = None, record: Optional[Dict[str, Any]] = None, *, read: bool = True) -> Dict[str, Any]:
    """The status block, the same in GET .../ai-consent and in `capabilities.ai_consent`:
    {required (the server refuses without consent), version (the current one), consented (the person agreed to the current version), consent: {version, at, platform, app_version} | null,
     providers: [{id, name, what}], privacy_url}."""
    cfg = cfg if cfg is not None else plans.config()
    version = required_version(cfg)
    if record is None and read:
        record = get(user)
    lang = _lang(loc)
    return {"required": enforced(cfg), "version": version, "consented": is_current(record, version), "consent": record, "providers": providers(loc), "privacy_url": PRIVACY_URL[lang]}


class ConsentError(Exception):
    def __init__(self, status_code: int, code: str, key: str, **extra: Any):
        super().__init__(code)
        self.status, self.code, self.key, self.extra = status_code, code, key, extra


def give(user: str, body: Any, loc: str, now: Optional[float] = None, cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Record the person's agreement. `body`: {version: the version the sheet showed, platform: ios|android|web, app_version?: <= 32 characters}. A version other than the current one is refused
    with 409 `ai_consent_version` (the app shows the sheet again with the current text); the same version again keeps the first date (idempotent)."""
    cfg = cfg if cfg is not None else plans.config()
    if not isinstance(body, dict):
        raise ConsentError(400, "bad_request", "consent.invalid")
    version, platform, app_version = body.get("version"), body.get("platform"), body.get("app_version", "")
    if isinstance(version, bool) or not isinstance(version, int) or platform not in PLATFORMS or not isinstance(app_version, str) or len(app_version) > APP_VERSION_MAX:
        raise ConsentError(400, "bad_request", "consent.invalid")
    current = required_version(cfg)
    if version != current:
        raise ConsentError(409, "ai_consent_version", "consent.version", version=current)
    existing = get(user)
    if is_current(existing, current):
        return status(user, loc, cfg, existing)
    now = time.time() if now is None else now
    rec = {"version": current, "at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)), "platform": platform, "app_version": "".join(c for c in app_version if c.isprintable())}
    _table().put_item(Item={**_key(user), **rec})
    logger.info("AI_CONSENT_GIVEN user=%s version=%d platform=%s", user_tag(user), current, platform)
    return status(user, loc, cfg, rec)


def withdraw(user: str, loc: str, cfg: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Remove the record: the sheet shows again at the next action. Deleting an absent record is not an error."""
    cfg = cfg if cfg is not None else plans.config()
    _table().delete_item(Key=_key(user))
    logger.info("AI_CONSENT_WITHDRAWN user=%s", user_tag(user))
    return status(user, loc, cfg, None, read=False)


def refusal(user: str, loc: str, cfg: Optional[Dict[str, Any]] = None) -> Optional[Dict[str, Any]]:
    """The API response that stops a request, or None to go on. None whenever the knob is off (the old behaviour, no read at all). A read problem with the knob ON stops the request
    with 503 `ai_consent_unavailable` (nothing is sent to a provider without a confirmed consent)."""
    try:
        cfg = cfg if cfg is not None else plans.config()
        if not enforced(cfg):
            return None
        version = required_version(cfg)
        if is_current(get(user), version):
            return None
    except (ClientError, KeyError):
        logger.exception("AI_CONSENT_READ_FAILED")
        return json_response(503, {"code": "ai_consent_unavailable", "message": i18n.t("err.generic", loc)}, {"Retry-After": "5"})
    logger.info("AI_CONSENT_REFUSED user=%s version=%d", user_tag(user), version)
    return json_response(403, {"code": CODE, "message": i18n.t("consent.required", loc), "version": version}, {"Content-Language": loc})


def refusal_for_event(event: Dict[str, Any], loc: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """`refusal` for a request that came through API Gateway: only when the caller is the verified account of the path (any other request is left to the function's own 401 / 403)."""
    from common.identity import extract_cognito_sub

    user = extract_cognito_sub(event)
    path_user = ((event or {}).get("pathParameters") or {}).get("user_id")
    if not user or path_user != user:
        return None
    return refusal(user, loc or i18n.pick_locale(event))
