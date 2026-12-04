"""Report a shared video from its public page (R269, docs/AI_CONSENT_AND_REPORT_2026-11-30.md): the only route of the share stack that needs no sign-in.

  GET  /report?t=<share token>&l=<en|es>   the short form (plain HTML, no JavaScript: the share page has none and its content security policy allows none)
  POST /report                             t, reason, text (optional), website (a trap field: a person never fills it) -> an HTML thank-you page

Both are reached on the share host itself (a CloudFront behavior `/report*` in front of this function's HTTP API), so the form posts to its own address.

The report is written to the SAME feedback table the apps' feedback goes to (docs/FEEDBACK.md): `kind` content_report, `video_id` `share:<token>`, `share_token`, `reason`, `app` share,
`status` new, `pending` 1, so the daily feedback email lists it first. The owner finds the video with: scan the videos table for `share_token = <token>`; the share is taken down with the
owner's tools, or the person's own DELETE .../share.

Abuse limits, all server side, all before anything is written (counters in this stack's own small table, `ttl` of a day):
  per viewer   5 reports an hour and 15 a day. The viewer is a keyed-by-day hash of the address (the address itself is never stored; the day's salt is in the table and is gone with its TTL);
               the address comes from CloudFront's own `CloudFront-Viewer-Address` header (a viewer cannot set it), else the API's source address
  per share    20 a day
  everybody    300 a day
  size         the body is at most 8 KB, the text at most 1000 characters; a body with the trap field filled is answered like a success and stored nowhere (a bot learns nothing); a share that
               does not exist (no page in the bucket: never shared, or taken back) is answered "no longer shared" and stored nowhere
The text is never logged. Log lines carry the share token's first 6 characters, the reason and the length.
"""
import base64
import hashlib
import html
import json
import logging
import os
import re
import secrets
import time
import unicodedata
from typing import Any, Dict, Optional, Tuple
from urllib.parse import parse_qs

import boto3
from botocore.exceptions import ClientError

logger = logging.getLogger()

TOKEN_RE = re.compile(r"^[A-Za-z0-9_-]{22}$")
REASONS = ("harmful", "misleading", "privacy", "other")
TEXT_MAX = 1000
BODY_MAX = 8 * 1024
RETENTION_DAYS = 730   # R353 (docs/gdpr/03_RETENTION_SCHEDULE.md row 20): every row of the feedback table expires 24 months after it was written. The same number as common/feedback.RETENTION_DAYS (this bundle has no `common`; tests/test_report_r269.py holds them equal)
LIMITS ={"ip_hour": 5, "ip_day": 15, "share_day": 20, "all_day": 300}
_B32 = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"

STRINGS: Dict[str, Dict[str, str]] = {
    "en": {"title": "Report this video", "intro": "Tell us what is wrong. We review every report within 2 working days.", "why": "What is the problem?",
           "harmful": "Offensive or harmful", "misleading": "Wrong or misleading", "privacy": "Someone's privacy", "other": "Something else",
           "text": "More detail (optional)", "send": "Send report", "back": "Back to the video", "thanks": "Thank you", "thanks_body": "We received your report and will review it within 2 working days.",
           "pick": "Please choose what the problem is.", "limit": "Too many reports just now. Please try again later.", "bad": "That report could not be sent. Please check it and try again.",
           "gone": "This video is no longer shared."},
    "es": {"title": "Denunciar este video", "intro": "Cuéntanos qué está mal. Revisamos cada denuncia en un plazo de 2 días hábiles.", "why": "¿Cuál es el problema?",
           "harmful": "Ofensivo o dañino", "misleading": "Incorrecto o engañoso", "privacy": "La privacidad de alguien", "other": "Otra cosa",
           "text": "Más detalles (opcional)", "send": "Enviar denuncia", "back": "Volver al video", "thanks": "Gracias", "thanks_body": "Recibimos tu denuncia y la revisaremos en un plazo de 2 días hábiles.",
           "pick": "Elige cuál es el problema.", "limit": "Hay demasiadas denuncias en este momento. Inténtalo más tarde.", "bad": "No pudimos enviar la denuncia. Revísala e inténtalo de nuevo.",
           "gone": "Este video ya no se comparte."},
    # ko, ja (4 Dec 2026, docs/I18N_KO_JA_GLOSSARY.md): machine-translated, not yet reviewed by a native speaker
    "ko": {"title": "이 동영상 신고", "intro": "무엇이 문제인지 알려 주세요. 모든 신고는 영업일 기준 2일 이내에 검토해요.", "why": "어떤 문제인가요?",
           "harmful": "불쾌하거나 해로운 내용", "misleading": "잘못되었거나 오해의 소지가 있는 내용", "privacy": "누군가의 개인정보", "other": "기타",
           "text": "자세한 내용(선택)", "send": "신고 보내기", "back": "동영상으로 돌아가기", "thanks": "감사합니다", "thanks_body": "신고가 접수되었어요. 영업일 기준 2일 이내에 검토할게요.",
           "pick": "어떤 문제인지 선택해 주세요.", "limit": "지금은 신고가 너무 많아요. 나중에 다시 시도해 주세요.", "bad": "신고를 보내지 못했어요. 내용을 확인하고 다시 시도해 주세요.",
           "gone": "이 동영상은 더 이상 공유되지 않아요."},
    "ja": {"title": "この動画を報告", "intro": "問題の内容をお知らせください。すべての報告を2営業日以内に確認します。", "why": "どのような問題ですか？",
           "harmful": "不快または有害", "misleading": "誤りまたは誤解を招く内容", "privacy": "誰かのプライバシー", "other": "その他",
           "text": "詳細（任意）", "send": "報告を送信", "back": "動画に戻る", "thanks": "ありがとうございます", "thanks_body": "報告を受け付けました。2営業日以内に確認します。",
           "pick": "問題の種類を選択してください。", "limit": "現在、報告が集中しています。しばらくしてからもう一度お試しください。", "bad": "報告を送信できませんでした。内容を確認して、もう一度お試しください。",
           "gone": "この動画は現在共有されていません。"},
}

CSP = "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; frame-ancestors 'none'; base-uri 'none'"
HEADERS = {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store", "Content-Security-Policy": CSP, "X-Robots-Tag": "noindex, nofollow", "Referrer-Policy": "no-referrer"}

_ddb = _s3 = None


def set_clients(ddb: Any = None, s3: Any = None) -> None:   # tests
    global _ddb, _s3
    _ddb, _s3 = ddb, s3


def _resource():
    global _ddb
    if _ddb is None:
        _ddb = boto3.resource("dynamodb")
    return _ddb


def _s3c():
    global _s3
    if _s3 is None:
        _s3 = boto3.client("s3")
    return _s3


def new_id(now_ms: Optional[int] = None) -> str:
    """ULID, the same as common/feedback.new_id (the feedback table sorts by it)."""
    ms = int(time.time() * 1000) if now_ms is None else now_ms
    n = (ms << 80) | secrets.randbits(80)
    return "".join(_B32[(n >> (5 * i)) & 31] for i in range(25, -1, -1))


def clean(value: str) -> str:
    """The same cleaning as common/feedback.clean(keep_newlines=True): no control or invisible formatting characters, \\n line ends."""
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    return "".join(ch for ch in value if ch == "\n" or ch == "\t" or unicodedata.category(ch) not in ("Cc", "Cf", "Cs", "Co", "Cn", "Zl", "Zp"))


# ----------------------------------------------------------------------------- who is asking (never stored as an address)
def viewer_ip(event: Dict[str, Any]) -> str:
    """The viewer's address: CloudFront's own header (set by CloudFront, a viewer cannot send it), else the API's source address. IPv6 is cut to its /64."""
    headers = {str(k).lower(): str(v) for k, v in ((event or {}).get("headers") or {}).items()}
    raw = headers.get("cloudfront-viewer-address", "")
    if raw:
        ip = raw.rsplit(":", 1)[0].strip("[]") if raw.count(":") <= 1 or raw.startswith("[") else raw
    else:
        ip = str((((event or {}).get("requestContext") or {}).get("http") or {}).get("sourceIp") or "")
    if ":" in ip:
        ip = ":".join(ip.split(":")[:4])
    return ip or "unknown"


def _salt(table, day: str, now: int) -> str:
    key = {"pk": f"salt:{day}"}
    item = table.get_item(Key=key, ConsistentRead=True).get("Item")
    if item:
        return str(item["salt"])
    fresh = secrets.token_hex(16)
    try:
        table.put_item(Item={**key, "salt": fresh, "ttl": now + 2 * 86400}, ConditionExpression="attribute_not_exists(pk)")
        return fresh
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
            raise
        return str(table.get_item(Key=key, ConsistentRead=True)["Item"]["salt"])


def _take(table, pk: str, limit: int, ttl_s: int, now: int) -> bool:
    try:
        table.update_item(Key={"pk": pk}, UpdateExpression="ADD #c :one SET #t = :t", ConditionExpression="attribute_not_exists(#c) OR #c < :l",
                          ExpressionAttributeNames={"#c": "count", "#t": "ttl"}, ExpressionAttributeValues={":one": 1, ":l": limit, ":t": now + ttl_s})
        return True
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") == "ConditionalCheckFailedException":
            return False
        raise


def _give_back(table, pk: str) -> None:
    try:
        table.update_item(Key={"pk": pk}, UpdateExpression="ADD #c :n", ConditionExpression="#c > :z", ExpressionAttributeNames={"#c": "count"}, ExpressionAttributeValues={":n": -1, ":z": 0})
    except ClientError:
        pass


def take_slots(ip: str, token: str, now: Optional[float] = None) -> bool:
    """True when this report may go on (every counter taken); False when any limit is reached (the ones already taken are given back)."""
    now = time.time() if now is None else now
    table = _resource().Table(os.environ["LIMITS_TABLE"])
    t = time.gmtime(now)
    day, hour = time.strftime("%Y-%m-%d", t), time.strftime("%Y-%m-%dT%H", t)
    who = hashlib.sha256(f"{_salt(table, day, int(now))}\0{ip}".encode()).hexdigest()[:24]
    steps = [(f"ip:{who}:{hour}", LIMITS["ip_hour"], 2 * 3600), (f"ip:{who}:{day}", LIMITS["ip_day"], 26 * 3600), (f"share:{token}:{day}", LIMITS["share_day"], 26 * 3600), (f"all:{day}", LIMITS["all_day"], 26 * 3600)]
    taken = []
    for pk, limit, ttl in steps:
        if not _take(table, pk, limit, ttl, int(now)):
            for done in taken:
                _give_back(table, done)
            return False
        taken.append(pk)
    return True


# ----------------------------------------------------------------------------- the pages
def _lang(value: Any, event: Optional[Dict[str, Any]] = None) -> str:
    v = str(value or "").strip().lower()[:2]
    if v in STRINGS:
        return v
    accept = str(((event or {}).get("headers") or {}).get("accept-language") or "").lower()
    return next((l for l in ("es", "ko", "ja") if accept.startswith(l)), "en")


def _page(lang: str, body: str, status: int = 200) -> Dict[str, Any]:
    st = STRINGS[lang]
    css = ("html{color-scheme:light dark}body{margin:0;font:16px/1.5 system-ui,-apple-system,Segoe UI,Roboto,sans-serif;background:#fff;color:#11142b}"
           "main{max-width:520px;margin:0 auto;padding:24px 16px}h1{font-size:1.5rem;line-height:1.25;margin:0 0 8px}p{margin:0 0 16px}"
           "fieldset{border:0;margin:0 0 16px;padding:0}legend{font-weight:600;margin-bottom:8px;padding:0}label.r{display:flex;align-items:center;gap:12px;min-height:44px;padding:0 4px}"
           "input[type=radio]{width:20px;height:20px;margin:0}textarea{width:100%;box-sizing:border-box;min-height:96px;font:inherit;padding:12px;border:1px solid #6b6f8a;border-radius:8px;background:transparent;color:inherit}"
           "button{font:inherit;font-weight:600;min-height:48px;padding:0 24px;border:0;border-radius:24px;background:#4f46e5;color:#fff;cursor:pointer}"
           "a{color:inherit}.hp{position:absolute;left:-9999px;height:0;overflow:hidden}.e{font-weight:600}"
           "@media(prefers-color-scheme:dark){body{background:#06070d;color:#f4f4f8}button{background:#8b85ff;color:#06070d}textarea{border-color:#a0a4c0}}")
    doc = (f'<!doctype html>\n<html lang="{lang}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
           f'<meta name="robots" content="noindex, nofollow"><meta name="referrer" content="no-referrer"><title>{html.escape(st["title"])}</title><style>{css}</style></head><body><main>{body}</main></body></html>\n')
    return {"statusCode": status, "headers": dict(HEADERS), "isBase64Encoded": False, "body": doc}


def form(token: str, lang: str, error: str = "") -> Dict[str, Any]:
    st = STRINGS[lang]
    e = lambda v: html.escape(str(v), quote=True)   # noqa: E731
    radios = "".join(f'<label class="r"><input type="radio" name="reason" value="{r}" required> {e(st[r])}</label>' for r in REASONS)
    err = f'<p class="e" role="alert">{e(st[error])}</p>' if error else ""
    body = (f'<h1>{e(st["title"])}</h1><p>{e(st["intro"])}</p>{err}'
            f'<form method="post" action="/report"><input type="hidden" name="t" value="{e(token)}"><input type="hidden" name="l" value="{lang}">'
            f'<fieldset><legend>{e(st["why"])}</legend>{radios}</fieldset>'
            f'<p><label for="x">{e(st["text"])}</label><textarea id="x" name="text" maxlength="{TEXT_MAX}"></textarea></p>'
            f'<div class="hp" aria-hidden="true"><label>Website<input name="website" tabindex="-1" autocomplete="off"></label></div>'
            f'<button type="submit">{e(st["send"])}</button></form><p><a href="/{e(token)}">{e(st["back"])}</a></p>')
    return _page(lang, body)


def thanks(token: str, lang: str) -> Dict[str, Any]:
    st = STRINGS[lang]
    return _page(lang, f'<h1>{html.escape(st["thanks"])}</h1><p>{html.escape(st["thanks_body"])}</p><p><a href="/{html.escape(token)}">{html.escape(st["back"])}</a></p>')


def notice(lang: str, key: str, status: int) -> Dict[str, Any]:
    st = STRINGS[lang]
    return _page(lang, f'<h1>{html.escape(st["title"])}</h1><p role="alert">{html.escape(st[key])}</p>', status)


# ----------------------------------------------------------------------------- the store
def share_exists(token: str) -> bool:
    """A share is live while its link record is live (R349: the links table, read consistently; turning the link off marks it revoked). Any error counts as 'no'."""
    try:
        try:
            from share import share_links
        except ImportError:   # bundled flat
            import share_links  # type: ignore
        return share_links.is_active(share_links.get(token, _resource()))
    except Exception:   # noqa: BLE001
        return False


def store(token: str, reason: str, text: str, lang: str, now: Optional[float] = None) -> str:
    """One item in the feedback table, shaped like common/feedback.store (so the daily email and the account deletion treat it like any feedback)."""
    now = time.time() if now is None else now
    fid = new_id(int(now * 1000))
    item = {"feedbackId": fid, "userId": "anonymous", "createdAt": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now)), "text": text, "kind": "content_report", "app": "share", "version": "", "locale": lang,
            "context": "share_page", "category": "", "status": "new", "pending": "1", "video_id": f"share:{token}", "share_token": token, "reason": reason, "source": "from the public share page",
            "ttl": int(now) + RETENTION_DAYS * 86400}   # R353: a report's free text can hold personal data too; it had no end date here (only the apps' feedback got one)
    _resource().Table(os.environ["FEEDBACK_TABLE"]).put_item(Item=item, ConditionExpression="attribute_not_exists(feedbackId)")
    return fid


def parse_form(event: Dict[str, Any]) -> Optional[Dict[str, str]]:
    """The posted fields, or None when the body is too big or not a form. HTTP APIs send form posts base64 encoded."""
    raw = event.get("body") or ""
    if event.get("isBase64Encoded"):
        try:
            raw = base64.b64decode(raw, validate=False).decode("utf-8", "replace")
        except Exception:   # noqa: BLE001
            return None
    if len(raw.encode("utf-8", "ignore")) > BODY_MAX:
        return None
    parsed = parse_qs(raw, keep_blank_values=True, max_num_fields=12)
    return {k: v[0] for k, v in parsed.items() if v}


def handler(event: Dict[str, Any], context: Any = None) -> Dict[str, Any]:
    method = str((((event or {}).get("requestContext") or {}).get("http") or {}).get("method") or (event or {}).get("httpMethod") or "").upper()
    if method == "GET":
        q = (event or {}).get("queryStringParameters") or {}
        lang, token = _lang(q.get("l"), event), str(q.get("t") or "")
        if not TOKEN_RE.match(token) or not share_exists(token):
            return notice(lang, "gone", 404)
        return form(token, lang)
    if method != "POST":
        return {"statusCode": 405, "headers": {"Content-Type": "text/plain", "Allow": "GET, POST"}, "isBase64Encoded": False, "body": "method not allowed"}
    fields = parse_form(event)
    if fields is None:
        return notice(_lang(None, event), "bad", 400)
    lang, token, reason = _lang(fields.get("l"), event), str(fields.get("t") or ""), str(fields.get("reason") or "")
    if not TOKEN_RE.match(token):
        return notice(lang, "bad", 400)
    if reason not in REASONS:
        return form(token, lang, "pick") if share_exists(token) else notice(lang, "gone", 404)
    text = clean(str(fields.get("text") or "")).strip()
    if len(text) > TEXT_MAX:
        return form(token, lang, "bad")
    try:
        if fields.get("website"):   # the trap field: answer like a success, store nothing
            return thanks(token, lang)
        if not take_slots(viewer_ip(event), token):
            logger.info("SHARE_REPORT_LIMITED token=%s", token[:6])
            return notice(lang, "limit", 429)
        if not share_exists(token):
            return notice(lang, "gone", 404)
        fid = store(token, reason, text, lang)
        logger.info("SHARE_REPORT_STORED id=%s token=%s reason=%s chars=%d", fid, token[:6], reason, len(text))   # never the text
        return thanks(token, lang)
    except Exception:   # noqa: BLE001
        logger.exception("SHARE_REPORT_FAILED")
        return notice(lang, "bad", 500)
