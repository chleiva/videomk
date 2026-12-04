#!/usr/bin/env python3
"""R299: the reviewer account for a store (Google Play, later Apple). One idempotent command per store and stage. Needs AWS credentials for the stage's account.

  AWS_PROFILE=qa python backend/scripts/review_account.py ensure --stage qa --store google [--with-samples]
  AWS_PROFILE=qa python backend/scripts/review_account.py status --stage qa --store google
  AWS_PROFILE=qa python backend/scripts/review_account.py topup  --stage qa --store google          # balance SET to BALANCE (never added to)
  AWS_PROFILE=qa python backend/scripts/review_account.py reset-password --stage qa --store google   # new password into the file, then into Cognito
  AWS_PROFILE=qa python backend/scripts/review_account.py delete --stage qa --store google [--now] [--forget-password]

What `ensure` does, and may be run any number of times:
  * the Cognito user `review-<store>@videomk.com`: created if missing (also when a reviewer used "Delete account"), with the email marked verified, a PERMANENT password, no MFA, no
    forced password change; an existing user is put back into the same state;
  * a NORMAL paid plan (PLAN, default Max: every plan feature) and a balance SET to BALANCE (default 20) credits, held in the plan's own credit buckets; the plan's monthly
    releases are marked as already given for the life of the plan record, so the balance cannot climb by itself between two runs (`status`: next release: none);
  * no staff, test or unlimited flag of any kind (`status` asserts it; `ensure` removes the two admin flags if somebody set them);
  * one real sign-in through the SAME door the apps use (Cognito hosted page, authorization code + PKCE, the mobile app client), proving the email and password work;
  * with --with-samples and only when the account has no video yet: two 30 second sample videos made through the normal customer API as that account, one at a time.

The password is generated once and kept ONLY in PASSWORD_FILE (outside the repo, mode 600, JSON, one entry per stage and store). It is never printed, never logged. The email is
marked verified by an admin, so a password reset by email does not work for these accounts (no mailbox): `reset-password` is the way.
Prod works unchanged once the stage `prod` is deployed (stack videomk-prod); before that every command stops with a plain sentence. Prod asks you to type prod before it changes anything.
"""
import argparse
import base64
import hashlib
import html
import http.client
import json
import os
import re
import secrets
import stat
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser
from typing import Any, Dict, List, Optional, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))

# ----------------------------------------------------------------------------- settings (the owner's defaults, 30 Nov 2026)
PLAN = "max"                       # the TOP plan, so the sign-in "gives full access to all features" (Play Console declaration); a normal paid plan, never an unlimited flag. `--plan pro|max` overrides
BALANCE = 100                      # credits (owner, 1 Dec 2026: a Google test user may do whatever it wants) (ledger units / credit_scale): `ensure` and `topup` SET the balance to this
PLAN_DAYS = 90                     # the plan record ends after this many days; `ensure` renews it when fewer than RENEW_MARGIN_DAYS are left
RENEW_MARGIN_DAYS = 14
EMAILS = {"google": "review-google@videomk.com", "apple": "review-apple@videomk.com", "owner": "review-owner@videomk.com"}
PASSWORD_FILE = "/Users/chleiva/.videomk-review-accounts"   # outside the repo; JSON; mode 600
SAMPLE_PROMPTS = ["A short video about how rainbows form", "How a forest breathes"]
SAMPLE_MINUTES = 0.5               # 30 seconds
SAMPLE_LOOK = "real"               # photos and footage with our titles: the cheapest look that is not cartoon (render 0.035 USD/min against cartoon 0.089; whiteboard needs a board review, docs/COSTS.md)
SAMPLE_RESOLUTION = "1080p"
SAMPLE_COST_CAP_USD = 0.50         # per sample video: cancel when cost_usd + c_render passes this (the job's hard cap is USD 1.00 in all)
SAMPLE_MAX_WAIT_S = 1500
WORST_USD_PER_CREDIT = 0.30        # the dearest credit measured: a 1-minute video at 1080p, cost 0.160 mean, 0.243 p90, 0.298 max (docs/CREDITS_VS_COST_AUDIT_2026-11-30.md row 1); a longer video costs less per credit
PASSWORD_LENGTH = 22
REDIRECT_URI = "com.videomk.app://auth/callback"   # the Android and iPhone apps' redirect (the Cognito MobileClient's callback URL)
STORES = ("google", "apple", "owner")
KNOWN_ADMIN_FLAGS = ("unlimited", "watermark_custom")   # keys of the account-flags table that raise an account above a normal customer (`ensure` removes these two)


class Stop(SystemExit):
    """A plain sentence for the person running the script."""


# ----------------------------------------------------------------------------- password file (pure)
LOWER, UPPER, DIGITS, SYMBOLS = "abcdefghijkmnpqrstuvwxyz", "ABCDEFGHJKLMNPQRSTUVWXYZ", "23456789", "-.!?"   # no l, o, I, O, 0, 1; symbols that are on a phone keyboard's first screens


def generate_password(length: int = PASSWORD_LENGTH, rng: Optional[Any] = None) -> str:
    """Letters and digits without the ambiguous ones, plus a few symbols that are easy to type on a phone; at least 3 of each class, 2 symbols, never a symbol at either end."""
    rng = rng or secrets.SystemRandom()
    if length < 20:
        raise ValueError("a review password has at least 20 characters")
    chars = [rng.choice(LOWER) for _ in range(3)] + [rng.choice(UPPER) for _ in range(3)] + [rng.choice(DIGITS) for _ in range(3)] + [rng.choice(SYMBOLS) for _ in range(2)]
    chars += [rng.choice(LOWER + UPPER + DIGITS) for _ in range(length - len(chars))]
    while True:
        rng.shuffle(chars)
        if chars[0] not in SYMBOLS and chars[-1] not in SYMBOLS:
            return "".join(chars)


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def load_passwords(path: str) -> Dict[str, Any]:
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, dict):
        raise Stop(f"{path} is not the JSON object this script writes; fix or move it")
    return data


def save_passwords(path: str, data: Dict[str, Any]) -> None:
    """Atomic write, mode 600 from the first byte (the temporary file is created 600, then renamed over the old one)."""
    d = os.path.dirname(path) or "."
    fd, tmp = tempfile.mkstemp(prefix=".review-accounts-", dir=d)
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=1, sort_keys=True)
            f.write("\n")
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
    os.chmod(path, 0o600)


def file_mode(path: str) -> Optional[str]:
    return oct(stat.S_IMODE(os.stat(path).st_mode))[2:] if os.path.exists(path) else None


def password_for(path: str, stage: str, store: str, email: str, *, rng: Optional[Any] = None, new: bool = False) -> Tuple[str, bool]:
    """(the password of this stage and store, whether a new one was written). An existing entry is kept, so the password is stable across runs; `new=True` replaces it (reset-password)."""
    data = load_passwords(path)
    entry = (data.get(stage) or {}).get(store)
    if entry and entry.get("password") and entry.get("email") == email and not new:
        if file_mode(path) != "600":
            os.chmod(path, 0o600)
        return entry["password"], False
    pw = generate_password(rng=rng)
    data.setdefault(stage, {})[store] = {"email": email, "password": pw, "created_at": (entry or {}).get("created_at") or _now_iso(), "changed_at": _now_iso()}
    save_passwords(path, data)
    return pw, True


def forget_password(path: str, stage: str, store: str) -> bool:
    data = load_passwords(path)
    if store in (data.get(stage) or {}):
        del data[stage][store]
        save_passwords(path, data)
        return True
    return False


def has_entry(path: str, stage: str, store: str) -> bool:
    return bool(((load_passwords(path).get(stage) or {}).get(store) or {}).get("password"))


# ----------------------------------------------------------------------------- the wanted state and the flags check (pure)
def wanted_state(stage: str, store: str) -> Dict[str, Any]:
    if store not in EMAILS:
        raise Stop(f"unknown store {store}; use one of {', '.join(STORES)}")
    return {"stage": stage, "store": store, "email": EMAILS[store], "plan": PLAN, "balance": BALANCE, "mfa": "none", "email_verified": True, "cognito_status": "CONFIRMED", "unlimited": False}


def flags_problems(flags_row: Optional[Dict[str, Any]], ent: Dict[str, Any], wallet_unlimited: bool, groups: List[str], attrs: Dict[str, str], balance_total: int,
                   unlimited_display: int = 999) -> List[str]:
    """Everything the code knows that lifts an account above a normal customer. An empty list means none applies. `flags_row`: the account-flags table row (None when absent);
    `ent`: entitlements.evaluate(...); `groups`: Cognito groups; `attrs`: the Cognito user's attributes."""
    out: List[str] = []
    row = {k: v for k, v in (flags_row or {}).items() if k != "user_id"}
    if row.get("unlimited") is True:
        out.append("flags table: unlimited is set (no charges, Max rights)")
    if row.get("watermark_custom"):
        out.append("flags table: watermark_custom is set (premium watermark override)")
    for k in sorted(set(row) - set(KNOWN_ADMIN_FLAGS) - {"set_at"}):
        out.append(f"flags table: unexpected key {k!r}")
    if ent.get("unlimited"):
        out.append("entitlement: unlimited / test account (Max rights without a plan)")
    if wallet_unlimited:
        out.append("wallet: is_unlimited is true")
    if int(balance_total) >= unlimited_display:
        out.append(f"balance reads {balance_total} (the unlimited display value)")
    if groups:
        out.append(f"Cognito groups: {', '.join(groups)}")
    custom = sorted(k for k in attrs if k.startswith("custom:"))
    if custom:
        out.append(f"Cognito custom attributes: {', '.join(custom)}")
    return out


def plan_problems(ent: Dict[str, Any], wanted_plan: str) -> List[str]:
    out = []
    if ent.get("record_plan") != wanted_plan or ent.get("plan") != wanted_plan:
        out.append(f"plan is {ent.get('plan')} (record {ent.get('record_plan')}), wanted {wanted_plan}")
    if ent.get("state") != "active":
        out.append(f"plan state is {ent.get('state')}")
    if ent.get("source") != "admin":
        out.append(f"plan source is {ent.get('source')}, wanted admin")
    if ent.get("renews"):
        out.append("plan renews by itself (a store subscription)")
    return out


def worst_case(plans_table: Dict[str, Any], plan: str, balance: int, per_credit: float = WORST_USD_PER_CREDIT, held: bool = True) -> Dict[str, Any]:
    """The most the account can cost if every credit is used at the dearest allowed setting. `held`: the plan's releases are marked as given for the life of the record, so the balance
    cannot grow and the worst case is the balance itself. Not held: the plan releases `credits_per_month` in four weekly parts up to its cap, so the balance can climb to the cap and keep coming back."""
    p = plans_table[plan]
    per_month, cap = int(p["credits_per_month"]), int(p["credits_cap"])
    weekly = -(-per_month // 4)
    return {"plan": plan, "resolutions": list(p["resolutions"]), "max_seconds": int(p["max_seconds"]), "balance": balance, "cap": cap, "credits_per_month": per_month, "per_credit_usd": per_credit,
            "held": held, "usd_now": round(balance * per_credit, 2), "usd_at_cap": round(cap * per_credit, 2), "usd_per_month": round(per_month * per_credit, 2),
            "credits_per_week": weekly, "usd_per_week": round(weekly * per_credit, 2), "no_4k": "2160p" not in p["resolutions"]}


def worst_case_text(w: Dict[str, Any]) -> List[str]:
    top = (f"worst case: every credit used at the dearest allowed setting ({w['plan']}: {'/'.join(w['resolutions'])}, videos up to {w['max_seconds'] // 60} min, "
           f"{'no 4K' if w['no_4k'] else '4K allowed'}), USD {w['per_credit_usd']:.2f} per credit (the dearest measured credit is a 1 minute 1080p video; a 4K minute costs more but takes several credits)")
    if w["held"]:
        return [top, f"  the {w['balance']} credits held: USD {w['usd_now']:.2f} in all; no release is due while the plan record lasts, so the balance cannot grow",
                "  side paths with their own daily caps are small: dictation about USD 0.05 to 0.10 a day, clip reading up to about USD 0.30 to 0.75 a day"]
    return [top, f"  the {w['balance']} credits held now: USD {w['usd_now']:.2f}; the balance can climb to the plan's cap of {w['cap']}: USD {w['usd_at_cap']:.2f} at a time;",
            f"  releases are NOT held: {w['credits_per_week']} credits a week (USD {w['usd_per_week']:.2f}) and {w['credits_per_month']} a month (USD {w['usd_per_month']:.2f}) if every one is used"]


def rights_problems(limits: Dict[str, Any], plan: str, resolutions_top: Optional[List[Dict[str, Any]]] = None) -> List[str]:
    """What the plan must give: for Max every right the plan table lists (4K, 12 minute videos, premium looks, custom watermark, priority queue, nothing forced). `limits`: the plan's
    limits as the server states them (capabilities.plan.limits) or plans.rights()."""
    out: List[str] = []
    want = {"max": {"resolutions": ["720p", "1080p", "2160p"], "max_seconds": 720, "premium_looks": True, "priority_queue": True, "watermark_forced": False}}.get(plan)
    if want is None:
        return out
    for k in ("resolutions", "max_seconds", "premium_looks", "priority_queue", "watermark_forced"):
        if k == "max_seconds":
            if int(limits.get(k) or 0) < want[k]:
                out.append(f"right missing: videos up to {want[k] // 60} minutes (limit is {limits.get(k)} s)")
        elif k == "resolutions":
            if "2160p" not in (limits.get(k) or []):
                out.append("right missing: 4K (2160p) is not in the plan's resolutions")
        elif limits.get(k) != want[k]:
            out.append(f"right missing: {k} is {limits.get(k)}, wanted {want[k]}")
    if "custom" not in (limits.get("watermark_modes") or []):
        out.append("right missing: custom watermark")
    if resolutions_top is not None:
        k4 = next((r for r in resolutions_top if r.get("id") == "2160p"), None)
        if not k4 or not k4.get("available") or k4.get("requires_plan"):
            out.append("right missing: the Create screen does not offer 4K as available to this account")
    return out


# ----------------------------------------------------------------------------- the plan's credit releases
def release_refs(ent: Dict[str, Any], plan: str) -> List[str]:
    """The month markers (`PLAN#<plan>#<anchor>#<cycle>`) of every monthly cycle that starts before the plan record ends: the keys common/wallet.ensure_plan_grants uses as its once-only
    marker. A month whose marker exists is never released again (the function skips it, whether its credits were one bundle or four weekly parts)."""
    from common import entitlements

    anchor = int(ent.get("anchor") or ent.get("period_start") or 0)
    end = ent.get("period_end")
    if not anchor or end is None:
        raise Stop("the plan record has no anchor or no end date; run `ensure` to renew it")
    refs, k = [], 0
    while entitlements.add_months(anchor, k) < int(end):
        refs.append(f"PLAN#{plan}#{anchor}#{k:04d}")
        k += 1
    return refs


def _release_done(table: Any, sub: str, ref: str) -> bool:
    from boto3.dynamodb.conditions import Key

    done = {x["sk"] for x in table.query(KeyConditionExpression=Key("user_id").eq(sub) & Key("sk").begins_with(ref), ConsistentRead=True)["Items"]}
    return ref in done or all(f"{ref}#w{j}" in done for j in range(4))


def pending_releases(table: Any, sub: str, ent: Dict[str, Any], plan: str) -> List[str]:
    """The cycles of the plan record whose credits would still be released (none when every one is marked as given)."""
    return [r for r in release_refs(ent, plan) if not _release_done(table, sub, r)]


def hold_releases(table: Any, sub: str, ent: Dict[str, Any], plan: str, *, now: Optional[float] = None) -> int:
    """Mark every release up to the end of the plan record as already given: one zero-credit marker per cycle, written exactly as the grant function writes its own marker when the cap
    leaves nothing to give (`{user_id, sk: PLAN#..., credits: 0, at}`). Only data, only this account's rows; no product code. Returns how many markers were written."""
    from botocore.exceptions import ClientError

    now = time.time() if now is None else now
    n = 0
    for ref in pending_releases(table, sub, ent, plan):
        try:
            table.put_item(Item={"user_id": sub, "sk": ref, "credits": 0, "at": int(now), "held_by": "review_account"}, ConditionExpression="attribute_not_exists(user_id)")
            n += 1
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
                raise
    return n


# ----------------------------------------------------------------------------- the hosted-page sign-in (the apps' flow), by plain HTTP
class _Form(HTMLParser):
    """The first <form method=post> of the hosted page: its action and its hidden inputs."""

    def __init__(self) -> None:
        super().__init__()
        self.action: Optional[str] = None
        self.hidden: Dict[str, str] = {}
        self._in = False

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        a = dict(attrs)
        if tag == "form" and self.action is None and (a.get("method") or "").lower() == "post":
            self.action, self._in = a.get("action"), True
        elif tag == "input" and self._in and (a.get("type") or "").lower() == "hidden" and a.get("name"):
            self.hidden[a["name"]] = a.get("value") or ""

    def handle_endtag(self, tag: str) -> None:
        if tag == "form":
            self._in = False


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a: Any, **k: Any) -> None:
        return None


def parse_login_form(page: str) -> Tuple[str, Dict[str, str]]:
    p = _Form()
    p.feed(page)
    if not p.action:
        raise Stop("the hosted sign-in page has no form: its layout changed, or the client is not the mobile app client")
    return html.unescape(p.action), p.hidden


def jwt_claims(token: str) -> Dict[str, Any]:
    body = token.split(".")[1]
    return json.loads(base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)))


class SignInFailed(Exception):
    pass


def hosted_sign_in(auth_domain: str, client_id: str, email: str, password: str, *, redirect_uri: str = REDIRECT_URI, timeout: int = 30) -> Dict[str, Any]:
    """Sign in the way the apps do (core/Auth.kt, AuthService.swift): GET /oauth2/authorize (code + PKCE S256, scope openid email profile) on the hosted page, submit the email and password
    on its form, receive the redirect `<redirect_uri>?code=&state=` (not followed: it is the app's own scheme), exchange the code at /oauth2/token with the verifier.
    Returns {sub, email, id_token, access_token, expires_in}; raises SignInFailed. The tokens and the password are never printed."""
    base = auth_domain.rstrip("/")
    verifier = base64.urlsafe_b64encode(secrets.token_bytes(48)).rstrip(b"=").decode()
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    jar = urllib.request.HTTPCookieProcessor()
    follow = urllib.request.build_opener(jar)
    stop = urllib.request.build_opener(jar, _NoRedirect)
    q = urllib.parse.urlencode({"response_type": "code", "client_id": client_id, "redirect_uri": redirect_uri, "scope": "openid email profile", "state": state,
                                "code_challenge_method": "S256", "code_challenge": challenge, "lang": "en"})
    try:
        with follow.open(base + "/oauth2/authorize?" + q, timeout=timeout) as r:
            page, landed = r.read().decode("utf-8", "replace"), r.geturl()
    except urllib.error.URLError as e:
        raise SignInFailed(f"could not open the hosted sign-in page: {type(e).__name__}")
    action, hidden = parse_login_form(page)
    form = {**hidden, "username": email, "password": password}
    req = urllib.request.Request(urllib.parse.urljoin(landed, action), data=urllib.parse.urlencode(form).encode(), method="POST", headers={"Content-Type": "application/x-www-form-urlencoded"})
    location = None
    try:
        with stop.open(req, timeout=timeout) as r:   # a 200 here is the hosted page again: the sign-in was refused
            body = r.read().decode("utf-8", "replace")
        raise SignInFailed("the hosted page did not accept the email and password" + (" (it asks for another step)" if re.search(r"(?i)verification|new password|code", body) else ""))
    except urllib.error.HTTPError as e:
        if e.code not in (301, 302, 303):
            raise SignInFailed(f"the hosted page answered HTTP {e.code}")
        location = e.headers.get("Location") or ""
    if not location.startswith(redirect_uri):
        raise SignInFailed("the hosted page did not redirect to the app's address")
    qs = urllib.parse.parse_qs(urllib.parse.urlsplit(location).query)
    if qs.get("state", [""])[0] != state or not qs.get("code"):
        raise SignInFailed("the redirect carries no code, or a state that is not ours")
    body = urllib.parse.urlencode({"grant_type": "authorization_code", "client_id": client_id, "code": qs["code"][0], "redirect_uri": redirect_uri, "code_verifier": verifier}).encode()
    try:
        with follow.open(urllib.request.Request(base + "/oauth2/token", data=body, method="POST", headers={"Content-Type": "application/x-www-form-urlencoded"}), timeout=timeout) as r:
            tok = json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        raise SignInFailed(f"the token exchange answered HTTP {e.code}")
    claims = jwt_claims(tok["id_token"])
    if (claims.get("email") or "").lower() != email.lower():
        raise SignInFailed("the token is for another email")
    return {"sub": claims["sub"], "email": claims["email"], "id_token": tok["id_token"], "access_token": tok["access_token"], "expires_in": tok.get("expires_in")}


# ----------------------------------------------------------------------------- the stage
class Stage:
    """The stage's resources, found the way wallet_admin.py finds them. `stack_name` is by stage; a stage that is not deployed stops with a sentence."""

    def __init__(self, name: str) -> None:
        import boto3
        from botocore.exceptions import ClientError

        cfgs = json.load(open(os.path.join(HERE, "..", "stages.json")))
        if name not in cfgs:
            raise Stop(f"unknown stage {name}; stages.json has {', '.join(cfgs)}")
        self.name, self.cfg = name, cfgs[name]
        self.session = boto3.Session(profile_name=self.cfg["profile"], region_name=self.cfg["region"])
        boto3.setup_default_session(profile_name=self.cfg["profile"], region_name=self.cfg["region"])
        self.stack_name = f"videomk-{name}"
        try:
            stack = self.session.client("cloudformation").describe_stacks(StackName=self.stack_name)["Stacks"][0]
        except ClientError as e:
            if "does not exist" in str(e):
                raise Stop(f"The stage {name} is not deployed: there is no stack {self.stack_name} in account {self.cfg['account']} ({self.cfg['region']}). Nothing was created.")
            raise
        self.out = {o["OutputKey"]: o["OutputValue"] for o in stack.get("Outputs", [])}
        for k in ("ApiUrl", "UserPoolId", "MobileClientId", "AuthDomain"):
            if k not in self.out:
                raise Stop(f"stack {self.stack_name} has no output {k}")
        self.api, self.pool, self.client_id, self.auth_domain = self.out["ApiUrl"].rstrip("/"), self.out["UserPoolId"], self.out["MobileClientId"], self.out["AuthDomain"]
        self.idp = self.session.client("cognito-idp")
        self.ddb = self.session.client("dynamodb")
        tables = [t for page in self.ddb.get_paginator("list_tables").paginate() for t in page["TableNames"]]
        self.tables = {}
        for key, part in (("wallet", "WalletTable"), ("flags", "AccountFlagsTable"), ("ent", "PlansEntitlementsTable"), ("claims", "PlansFreeClaimsTable"), ("usage", "UsageTable"), ("videos", "VideosTable")):
            mine = [t for t in tables if t.startswith(f"videomk-{name}-") and part in t]
            if len(mine) != 1:
                raise Stop(f"expected one {part} for stage {name}, found {len(mine)}" + (" (this stage has no plans: deploy it with plans on)" if key in ("ent", "claims") else ""))
            self.tables[key] = mine[0]
        deletion = [v for k, v in self.out.items() if "DeletionTableName" in k]
        self.tables["deletion"] = deletion[0] if deletion else None
        os.environ.update({"WALLET_TABLE": self.tables["wallet"], "FLAGS_TABLE": self.tables["flags"], "ENTITLEMENTS_TABLE": self.tables["ent"], "FREE_CLAIMS_TABLE": self.tables["claims"],
                           "USAGE_TABLE": self.tables["usage"], "PLANS_ENABLED": "1", "PLANS_CONFIG_PARAM": f"/videomk/{name}/plans/config",
                           "PLANS_REQUIRE_DEVICE_PROOF_DEFAULT": "1" if name == "prod" else "0", "ALLOW_UNLIMITED_ACCOUNTS": "0" if name == "prod" else "1", "AWS_DEFAULT_REGION": self.cfg["region"]})
        if self.tables["deletion"]:
            os.environ["DELETION_TABLE"] = self.tables["deletion"]

    def confirm_changes(self, yes: bool = False) -> None:
        if self.name == "prod" and not yes and input("This changes PRODUCTION accounts. Type 'prod': ") != "prod":
            raise Stop("cancelled")

    def attrs(self, user: Dict[str, Any]) -> Dict[str, str]:
        return {a["Name"]: a["Value"] for a in user.get("Attributes", user.get("UserAttributes", []))}

    def find_user(self, email: str) -> Optional[Dict[str, Any]]:
        users = self.idp.list_users(UserPoolId=self.pool, Filter=f'email = "{email}"')["Users"]
        if len(users) > 1:
            raise Stop(f"{len(users)} users share the email {email} in the pool; remove the extras by hand first")
        return users[0] if users else None


# ----------------------------------------------------------------------------- Cognito, plan and wallet steps
def deletion_running(st: Stage, sub: str) -> bool:
    if not st.tables.get("deletion"):
        return False
    from common import deletion

    try:
        return bool(deletion.get_job(sub))
    except Exception:   # noqa: BLE001 - an unreadable job table must not look like "no job"
        raise Stop("could not read the account-deletion table; try again")


def ensure_user(st: Stage, email: str, password: str) -> Tuple[str, str]:
    """Create or restore the Cognito user. Returns (sub, 'created'|'restored')."""
    mfa = st.idp.get_user_pool_mfa_config(UserPoolId=st.pool).get("MfaConfiguration")
    if mfa != "OFF":
        raise Stop(f"the customer pool has MFA {mfa}: a reviewer could not sign in with an email and password alone. Not changed.")
    u = st.find_user(email)
    how = "restored"
    if u is None:
        st.idp.admin_create_user(UserPoolId=st.pool, Username=email, MessageAction="SUPPRESS", UserAttributes=[{"Name": "email", "Value": email}, {"Name": "email_verified", "Value": "true"}])
        how = "created"
        u = st.find_user(email)
    sub = st.attrs(u)["sub"]
    if how == "restored" and deletion_running(st, sub):
        raise Stop("The account is being deleted right now (a reviewer used Delete account). Its sign-in is removed within about an hour or two. Run `ensure` again after that; "
                   "it will create the account again with the same email and password.")
    if how == "restored" and not u.get("Enabled", True):
        st.idp.admin_enable_user(UserPoolId=st.pool, Username=sub)
    st.idp.admin_update_user_attributes(UserPoolId=st.pool, Username=sub, UserAttributes=[{"Name": "email", "Value": email}, {"Name": "email_verified", "Value": "true"}])
    st.idp.admin_set_user_password(UserPoolId=st.pool, Username=sub, Password=password, Permanent=True)
    try:
        st.idp.admin_set_user_mfa_preference(UserPoolId=st.pool, Username=sub, SMSMfaSettings={"Enabled": False, "PreferredMfa": False}, SoftwareTokenMfaSettings={"Enabled": False, "PreferredMfa": False})
    except Exception:   # noqa: BLE001 - nothing to switch off on a user that never had a factor
        pass
    return sub, how


def ensure_plan(sub: str, now: Optional[float] = None) -> str:
    """The plan record: PLAN, active, source admin, no store renewal. Renewed only when it is missing, wrong or about to end (a new call starts a new anchor, so not on every run)."""
    from common import entitlements

    now = time.time() if now is None else now
    ent = entitlements.get(sub) or {}
    end = ent.get("period_end")
    ok = (ent.get("plan") == PLAN and ent.get("state") == "active" and ent.get("source") == "admin" and not ent.get("renews") and end is not None and int(end) - now > RENEW_MARGIN_DAYS * 86400)
    if ok:
        return "kept"
    entitlements.set_plan(sub, PLAN, until=int(now + PLAN_DAYS * 86400), source="admin", renews=False, by="review_account", now=now)
    return "set"


def live_buckets(table: Any, sub: str, now: float) -> List[Dict[str, Any]]:
    from boto3.dynamodb.conditions import Key

    items = table.query(KeyConditionExpression=Key("user_id").eq(sub) & Key("sk").begins_with("B#"), ConsistentRead=True)["Items"]
    return [b for b in sorted(items, key=lambda b: b["sk"]) if int(b["remaining"]) > 0 and int(b["expires_at"]) > now]


def _keep(b: Dict[str, Any], plan_id: str, valid_until: int) -> bool:
    """A bucket stays when it is this plan's credit that lasts as long as the plan record. Everything else (welcome, daily, paid, refund, another plan's credit, a credit that would end
    before the record does) is emptied and replaced, so the balance does not fall by itself when it ends."""
    return b.get("kind") == "plan" and b.get("plan") == plan_id and int(b["expires_at"]) >= int(valid_until) - 86400


def set_balance(table: Any, sub: str, target: int, *, plan_id: str, valid_until: int, now: Optional[float] = None) -> Dict[str, Any]:
    """SET the balance to `target` ledger units (never adds to what is there). Every credit lives in the plan's own buckets: other kinds (welcome, daily, paid, refund) are emptied, plan buckets
    are reduced from the latest expiry, and a shortfall is one new plan bucket (with its ledger row when the ledger is on), so the plan's cap counts all of it. Returns what was done."""
    from botocore.exceptions import ClientError
    from common import ledger

    now = time.time() if now is None else now
    done: Dict[str, Any] = {"emptied": 0, "reduced": 0, "added": 0}
    live = live_buckets(table, sub, now)
    for b in live:
        if not _keep(b, plan_id, valid_until):
            table.update_item(Key={"user_id": sub, "sk": b["sk"]}, UpdateExpression="SET remaining = :z, adjusted_by = :w", ExpressionAttributeValues={":z": 0, ":w": "review_account"})
            done["emptied"] += int(b["remaining"])
    live = [b for b in live if _keep(b, plan_id, valid_until)]
    plan_live = list(live)
    have = sum(int(b["remaining"]) for b in plan_live)
    if have > target:
        extra = have - target
        for b in reversed(plan_live):
            take = min(extra, int(b["remaining"]))
            if take:
                table.update_item(Key={"user_id": sub, "sk": b["sk"]}, UpdateExpression="SET remaining = remaining - :t, adjusted_by = :w", ConditionExpression="remaining >= :t", ExpressionAttributeValues={":t": take, ":w": "review_account"})
                extra -= take
                done["reduced"] += take
            if not extra:
                break
    elif have < target:
        add = target - have
        expires = int(max(now + 3600, valid_until))
        sk = f"B#{expires:010d}#plan#review-{int(now)}"
        while table.get_item(Key={"user_id": sub, "sk": sk}, ConsistentRead=True).get("Item"):
            sk += "x"
        from common import plans as _plans

        scale = _plans.credit_scale()
        bucket = {"user_id": sub, "sk": sk, "kind": "plan", "plan": plan_id, "remaining": add, "granted": add, "expires_at": expires, "created_at": int(now), "ttl": expires + 7 * 86400, "adjusted_by": "review_account",
                  **({"credit_scale": scale} if scale != 1 else {})}
        items = [{"Put": {"TableName": table.name, "Item": bucket}}, *ledger.grant_items(sub, kind="plan", subject="admin", credits=add, sk=sk, now=now, tz=None, extra={"plan": plan_id},
                                                                                         all_buckets=list(plan_live))]
        try:
            table.meta.client.transact_write_items(TransactItems=items)
        except ClientError as e:
            raise Stop(f"could not add the missing credits: {e.response.get('Error', {}).get('Code')}")
        done["added"] = add
    now_total = sum(int(b["remaining"]) for b in live_buckets(table, sub, now))
    if now_total != target:
        raise Stop(f"the balance reads {now_total} after setting it to {target}; look at the wallet rows by hand")
    done["balance"] = now_total
    return done


def mark_welcome_done(table: Any, sub: str) -> None:
    """The wallet grants a one-time welcome allowance to an account it sees first. This account's credits are SET by this script, so the allowance is marked as already used."""
    from botocore.exceptions import ClientError

    try:
        table.update_item(Key={"user_id": sub, "sk": "META"}, UpdateExpression="SET welcome_state = :g", ConditionExpression="attribute_exists(user_id) AND welcome_state <> :g", ExpressionAttributeValues={":g": "granted"})
    except ClientError as e:
        if e.response.get("Error", {}).get("Code") != "ConditionalCheckFailedException":
            raise


def apply_wallet(st: Stage, sub: str, target_credits: int) -> Dict[str, Any]:
    import boto3
    from common import entitlements, plans, wallet

    table = boto3.resource("dynamodb").Table(st.tables["wallet"])
    ent = entitlements.effective(sub, unlimited=False)
    held = hold_releases(table, sub, ent, PLAN)   # BEFORE the first wallet read: the read releases what is due, and nothing is due once the markers exist
    wallet.balance(sub)   # the same read the apps make: creates the wallet row (no free allowance: no request context)
    mark_welcome_done(table, sub)
    valid_until = int(ent["period_end"]) if ent.get("period_end") else int(time.time() + PLAN_DAYS * 86400)
    out = set_balance(table, sub, target_credits * plans.credit_scale(), plan_id=PLAN, valid_until=valid_until)
    out["release_markers_written"] = held
    return out


def remove_admin_flags(st: Stage, sub: str) -> List[str]:
    import boto3

    table = boto3.resource("dynamodb").Table(st.tables["flags"])
    row = table.get_item(Key={"user_id": sub}, ConsistentRead=True).get("Item") or {}
    gone = [k for k in KNOWN_ADMIN_FLAGS if k in row]
    if gone:
        table.update_item(Key={"user_id": sub}, UpdateExpression="REMOVE " + ", ".join(gone) + ", set_at")
        row = table.get_item(Key={"user_id": sub}, ConsistentRead=True).get("Item") or {}
        if set(row) <= {"user_id"}:
            table.delete_item(Key={"user_id": sub})
    return gone


def video_count(st: Stage, sub: str) -> int:
    n, kw = 0, {}
    while True:
        r = st.ddb.query(TableName=st.tables["videos"], IndexName="GSI_UserVideos", KeyConditionExpression="user_id = :u", ExpressionAttributeValues={":u": {"S": sub}}, Select="COUNT", **kw)
        n += r["Count"]
        if "LastEvaluatedKey" not in r:
            return n
        kw = {"ExclusiveStartKey": r["LastEvaluatedKey"]}


# ----------------------------------------------------------------------------- the report
def gather(st: Stage, store: str, password_path: str, sign_in: bool = True) -> Dict[str, Any]:
    """Read everything `status` prints. Reads only (no grant, no write); the sign-in is the one real action."""
    import boto3
    from common import entitlements, plans, wallet

    email = EMAILS[store]
    r: Dict[str, Any] = {"stage": st.name, "store": store, "email": email, "password_file": password_path, "password_entry": has_entry(password_path, st.name, store), "password_file_mode": file_mode(password_path)}
    u = st.find_user(email)
    if u is None:
        r["exists"] = False
        return r
    r["exists"] = True
    attrs = st.attrs(u)
    sub = attrs["sub"]
    r.update({"sub": sub, "cognito_status": u.get("UserStatus"), "enabled": u.get("Enabled"), "email_verified": attrs.get("email_verified") == "true"})
    mfa = st.idp.admin_get_user(UserPoolId=st.pool, Username=sub)
    r["mfa_options"] = mfa.get("UserMFASettingList") or []
    groups = [g["GroupName"] for g in st.idp.admin_list_groups_for_user(UserPoolId=st.pool, Username=sub).get("Groups", [])]
    flags_row = boto3.resource("dynamodb").Table(st.tables["flags"]).get_item(Key={"user_id": sub}, ConsistentRead=True).get("Item")
    unl = bool((flags_row or {}).get("unlimited") is True)
    ent = entitlements.effective(sub, unlimited=unl)
    now = time.time()
    table = boto3.resource("dynamodb").Table(st.tables["wallet"])
    live = live_buckets(table, sub, now)
    total = sum(int(b["remaining"]) for b in live)
    r["pending_releases"] = len(pending_releases(table, sub, ent, PLAN)) if ent.get("record_plan") == PLAN and ent.get("period_end") else None
    r["plan"] = {"id": ent["plan"], "state": ent["state"], "source": ent["source"], "ends": None if ent["period_end"] is None else time.strftime("%Y-%m-%d", time.gmtime(int(ent["period_end"]))), "renews": ent["renews"]}
    scale = plans.credit_scale()
    r["balance"] = {"credits": total / scale, "buckets": [{"kind": b["kind"], "remaining": int(b["remaining"]), "ends": None if int(b["expires_at"]) >= wallet.NEVER else time.strftime("%Y-%m-%d", time.gmtime(int(b["expires_at"])))} for b in live],
                    "cap": plans.scaled(plans.PLANS[PLAN]["credits_cap"]) / scale, "non_plan_buckets": sum(1 for b in live if b["kind"] != "plan")}
    if r["pending_releases"]:
        r["problems"] = [f"{r['pending_releases']} monthly release(s) of the plan are not marked as given: the balance could grow by itself (run ensure)"]
    elif r["pending_releases"] is None:
        r["problems"] = ["no plan record with an end date: releases cannot be held"]
    else:
        r["problems"] = []
    if ent.get("period_end") and int(ent["period_end"]) - now < RENEW_MARGIN_DAYS * 86400:
        r["problems"].append(f"the plan record ends {r['plan']['ends']}: run ensure to renew it")
    r["problems"] += flags_problems(flags_row, ent, unl, groups, attrs, total, wallet.UNLIMITED_DISPLAY * scale) + plan_problems(ent, PLAN)
    if any(x["kind"] == "plan" and x.get("plan") not in (PLAN, None) for x in live):
        r["problems"].append("credits left from another plan's bucket (run topup)")
    if r["balance"]["non_plan_buckets"]:
        r["problems"].append("credits outside the plan's buckets (their cap would not bound them): run topup")
    if total > plans.scaled(plans.PLANS[PLAN]["credits_cap"]):
        r["problems"].append("balance is above the plan's cap")
    if r["cognito_status"] != "CONFIRMED" or not r["enabled"] or not r["email_verified"] or r["mfa_options"]:
        r["problems"].append("Cognito user is not confirmed, enabled, verified and without MFA")
    r["videos"] = video_count(st, sub)
    r["deletion_job"] = deletion_running(st, sub)
    r["worst_case"] = worst_case(plans.PLANS, PLAN, int(r["balance"]["credits"]), held=r["pending_releases"] == 0)
    r["sign_in"] = None
    r["rights_source"] = "the plan table in the code"
    r["rights"] = plans.rights(ent["plan"])
    r["rights_problems"] = rights_problems(r["rights"], PLAN)
    if sign_in:
        pw = ((load_passwords(password_path).get(st.name) or {}).get(store) or {}).get("password")
        if not pw:
            r["sign_in"] = "no password in the file"
        else:
            try:
                tok = hosted_sign_in(st.auth_domain, st.client_id, email, pw)
                r["sign_in"] = "ok"
                sc, caps = Api(st.api, tok["id_token"], sub).call("GET", f"/users/{sub}/capabilities")   # what the server tells the app this account may do
                if sc == 200 and isinstance(caps.get("plan"), dict):
                    pl = caps["plan"]
                    r["rights_source"] = "the server's capabilities for this account"
                    r["server_plan"] = {"id": pl.get("id"), "state": pl.get("state"), "test_account": pl.get("test_account"), "locked": len(pl.get("locked") or [])}
                    r["rights"] = pl.get("limits") or {}
                    r["rights_problems"] = rights_problems(r["rights"], PLAN, caps.get("resolutions"))
                    if pl.get("id") != PLAN or pl.get("test_account"):
                        r["rights_problems"].append(f"the server says plan {pl.get('id')}, test account {pl.get('test_account')}")
                    r["k4_multiplier"] = next((x.get("credits_multiplier") for x in caps.get("resolutions", []) if x.get("id") == "2160p"), None)
                else:
                    r["rights_problems"].append(f"capabilities answered HTTP {sc}")
            except SignInFailed as e:
                r["sign_in"] = f"FAILED: {e}"
    r["problems"] += r["rights_problems"]
    return r


def print_report(r: Dict[str, Any]) -> None:
    print(f"Review account, stage {r['stage']}, store {r['store']}")
    print(f"  email: {r['email']}")
    print(f"  password file: {r['password_file']} (entry {'present' if r['password_entry'] else 'MISSING'}, mode {r['password_file_mode']}); the password is never printed")
    if not r.get("exists"):
        print("  the account does not exist in the pool: run `ensure`")
        return
    print(f"  user: sub {r['sub'][:8]}..., Cognito {r['cognito_status']}, {'enabled' if r['enabled'] else 'DISABLED'}, email {'verified' if r['email_verified'] else 'NOT verified'}, MFA {r['mfa_options'] or 'none'}")
    p, b = r["plan"], r["balance"]
    print(f"  plan: {p['id']} ({p['state']}, source {p['source']}, ends {p['ends']}, renews by itself: {p['renews']})")
    print(f"  balance: {b['credits']:g} credits (the plan's cap is {b['cap']:g}); buckets {[(x['kind'], x['remaining'], x['ends']) for x in b['buckets']]}")
    pr = r.get("pending_releases")
    print(f"  next release: {'none (every monthly release until ' + str(p['ends']) + ' is marked as given, so the balance cannot grow by itself)' if pr == 0 else 'DUE (' + str(pr) + ' cycle(s) not held)'}")
    lim = r["rights"]
    print(f"  rights ({r['rights_source']}): resolutions {'/'.join(lim.get('resolutions') or [])}, longest video {int(lim.get('max_seconds') or 0) // 60} min, premium looks {lim.get('premium_looks')}, "
          f"watermark modes {'/'.join(lim.get('watermark_modes') or [])}, priority queue {lim.get('priority_queue')}; " + ("all Max rights present" if not r["rights_problems"] and PLAN == "max" else "problems below" if r["rights_problems"] else "plan table matched"))
    if r.get("k4_multiplier") is not None:
        print(f"  4K costs {r['k4_multiplier']}x the credits of 1080p (credits_multiplier read from the server)")
    print(f"  flags: {'none applies (not unlimited, staff, test or owner; no watermark override; no group)' if not r['problems'] else 'PROBLEMS:'}")
    for x in r["problems"]:
        print(f"    - {x}")
    print(f"  sign-in with email and password through the apps' hosted page (code + PKCE): {r['sign_in']}")
    print(f"  videos in the account: {r['videos']}" + ("  (a deletion job exists for this sub)" if r.get("deletion_job") else ""))
    for line in worst_case_text(r["worst_case"]):
        print("  " + line)


# ----------------------------------------------------------------------------- sample videos (the normal customer API, as the account)
class Api:
    def __init__(self, base: str, token: str, sub: str) -> None:
        self.base, self.token, self.sub = base, token, sub

    def call(self, method: str, path: str, body: Optional[Dict[str, Any]] = None) -> Tuple[int, Any]:
        req = urllib.request.Request(self.base + path, data=json.dumps(body).encode() if body is not None else None, method=method,
                                     headers={"Content-Type": "application/json", "Authorization": "Bearer " + self.token, "X-Locale": "en", "X-Platform": "android", "X-App-Version": "review-account-script"})
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                t = r.read().decode()
                return r.status, (json.loads(t) if t else None)
        except urllib.error.HTTPError as e:
            t = e.read().decode()
            try:
                return e.code, json.loads(t)
            except ValueError:
                return e.code, {"raw": t[:200]}


def make_samples(st: Stage, store: str, password_path: str, sub: str) -> List[Dict[str, Any]]:
    """Two 30 second videos, one at a time, ONE request each (no retry of a paid call). The balance is put back to BALANCE after each. Returns [{video_id, minutes, cost_usd, status}]."""
    pw = ((load_passwords(password_path).get(st.name) or {}).get(store) or {})["password"]
    results: List[Dict[str, Any]] = []
    spent = 0.0
    for i, prompt in enumerate(SAMPLE_PROMPTS):
        tok = hosted_sign_in(st.auth_domain, st.client_id, EMAILS[store], pw)
        api = Api(st.api, tok["id_token"], sub)
        stc, caps = api.call("GET", f"/users/{sub}/capabilities")
        consent_given = False
        cons = (caps or {}).get("ai_consent") or {}
        if stc == 200 and cons.get("required") and not cons.get("consented"):   # the app asks the reviewer to agree at first use; for the sample the script agrees, then withdraws below
            api.call("PUT", f"/users/{sub}/ai-consent", {"version": cons.get("version"), "platform": "android", "app_version": "review-account-script"})
            consent_given = True
        body = {"prompt": prompt, "target_minutes": SAMPLE_MINUTES, "look": SAMPLE_LOOK, "aspect": "9:16", "resolution": SAMPLE_RESOLUTION, "language": "en", "client_request_id": f"r299-{store}-{i}-{int(time.time())}"}
        pricing = (caps or {}).get("pricing") or {}
        if pricing.get("quote_required"):
            sq, q = api.call("POST", f"/users/{sub}/{str(pricing.get('quote_path') or 'videos/quote').strip('/')}", {"target_minutes": SAMPLE_MINUTES, "resolution": SAMPLE_RESOLUTION, "prompt": prompt})
            if sq == 200 and q.get("price_token"):
                body["price_token"] = q["price_token"]
        t0 = time.time()
        s, ans = api.call("POST", f"/users/{sub}/videos/generate", body)
        if s != 202:
            results.append({"video_id": None, "status": f"start refused: HTTP {s} {str(ans)[:160]}"})
            break
        vid = ans["video_id"]
        cost, last_status, cancelled = 0.0, None, False
        while time.time() - t0 < SAMPLE_MAX_WAIT_S:
            s, j = api.call("GET", f"/users/{sub}/videos/{vid}")
            try:
                row = st.ddb.get_item(TableName=st.tables["videos"], Key={"video_id": {"S": vid}}).get("Item") or {}
                cost = float(row.get("cost_usd", {}).get("N", 0)) + float(row.get("c_render", {}).get("N", 0))
            except Exception:   # noqa: BLE001
                pass
            last_status = (j or {}).get("status")
            if cost > SAMPLE_COST_CAP_USD and not cancelled:
                api.call("POST", f"/users/{sub}/videos/{vid}/cancel")
                cancelled = True
            if s == 200 or last_status in ("FAILED", "CANCELLED", "REJECTED"):
                break
            time.sleep(15)
        minutes = round((time.time() - t0) / 60.0, 1)
        spent += cost
        results.append({"video_id": vid, "minutes": minutes, "cost_usd": round(cost, 4), "status": "READY" if s == 200 else (last_status or "TIMEOUT")})
        print(f"  sample {i + 1}: {vid} {results[-1]['status']} in {minutes} min, cost USD {cost:.3f}", flush=True)
        if consent_given:
            api.call("DELETE", f"/users/{sub}/ai-consent")
        apply_wallet(st, sub, BALANCE)
        if results[-1]["status"] != "READY":
            break   # no retry of a paid call
    print(f"  samples cost USD {spent:.3f} (cost_usd + c_render)")
    return results


# ----------------------------------------------------------------------------- commands
def cmd_ensure(st: Stage, a: argparse.Namespace) -> int:
    st.confirm_changes(a.yes)
    w = wanted_state(st.name, a.store)
    pw, fresh = password_for(a.password_file, st.name, a.store, w["email"])
    print(f"password: {'new one written to' if fresh else 'kept in'} {a.password_file} (mode {file_mode(a.password_file)})")
    sub, how = ensure_user(st, w["email"], pw)
    print(f"user: {how} ({sub[:8]}...)")
    print(f"plan: {ensure_plan(sub)} ({PLAN})")
    gone = remove_admin_flags(st, sub)
    if gone:
        print(f"flags: removed {gone} (a normal customer has none)")
    d = apply_wallet(st, sub, BALANCE)
    print(f"balance: set to {d['balance']} (emptied {d['emptied']} that did not belong, reduced {d['reduced']}, added {d['added']}); release markers written: {d['release_markers_written']}")
    try:
        hosted_sign_in(st.auth_domain, st.client_id, w["email"], pw)
        print("sign-in: ok, through the hosted page with code + PKCE on the mobile app client (the apps' flow)")
    except SignInFailed as e:
        print(f"sign-in: FAILED: {e}")
        return 1
    if a.with_samples:
        n = video_count(st, sub)
        if n:
            print(f"samples: skipped, the account already has {n} video(s)")
        else:
            print("samples: making two 30 second videos, one at a time (about USD 0.1 each; credits go back to the balance afterwards)")
            res = make_samples(st, a.store, a.password_file, sub)
            if any(x["status"] != "READY" for x in res) or len(res) < len(SAMPLE_PROMPTS):
                print("samples: NOT all ready; see above. Nothing was retried.")
                return 1
    r = gather(st, a.store, a.password_file)
    print_report(r)
    return 1 if r["problems"] else 0


def cmd_status(st: Stage, a: argparse.Namespace) -> int:
    r = gather(st, a.store, a.password_file)
    print_report(r)
    return 0 if r.get("exists") and not r["problems"] and r["sign_in"] == "ok" else 1


def cmd_topup(st: Stage, a: argparse.Namespace) -> int:
    st.confirm_changes(a.yes)
    u = st.find_user(EMAILS[a.store])
    if u is None:
        raise Stop("the account does not exist: run `ensure`")
    sub = st.attrs(u)["sub"]
    print(f"plan: {ensure_plan(sub)} ({PLAN})")
    d = apply_wallet(st, sub, BALANCE)
    print(f"balance: set to {d['balance']} (emptied {d['emptied']}, reduced {d['reduced']}, added {d['added']}); it is SET, never added to")
    return 0


def cmd_reset_password(st: Stage, a: argparse.Namespace) -> int:
    st.confirm_changes(a.yes)
    email = EMAILS[a.store]
    u = st.find_user(email)
    if u is None:
        raise Stop("the account does not exist: run `ensure`")
    pw, _ = password_for(a.password_file, st.name, a.store, email, new=True)   # file first: if Cognito fails below, `ensure` applies the file's password
    st.idp.admin_set_user_password(UserPoolId=st.pool, Username=st.attrs(u)["sub"], Password=pw, Permanent=True)
    try:
        hosted_sign_in(st.auth_domain, st.client_id, email, pw)
        print(f"password: replaced in {a.password_file} and in Cognito; sign-in with it works. Paste the new one into the store console.")
    except SignInFailed as e:
        print(f"password: replaced, but the sign-in check FAILED: {e}")
        return 1
    return 0


def cmd_delete(st: Stage, a: argparse.Namespace) -> int:
    st.confirm_changes(a.yes)
    u = st.find_user(EMAILS[a.store])
    if u is None:
        print("the account does not exist; nothing to delete")
    else:
        sys.path.insert(0, HERE)
        import account_admin   # the same deletion the app's Delete account starts: all data, then the sign-in

        account_admin.setup(st.name)
        from common import deletion

        sub = st.attrs(u)["sub"]
        if deletion.create_job(sub, by="staff"):
            deletion.enqueue(sub)
            print("deletion started; the worker removes the data now and the sign-in within about an hour or two")
        else:
            print("a deletion job already exists for this account")
        if a.now:
            if deletion.get_job(sub).get("status") == "stuck":
                deletion.reopen(sub)
            while True:
                res = deletion.run(sub, skip_settle=True)
                print(f"  {res.status} {res.step}")
                if res.status == "done":
                    break
                if res.status in ("stuck", "absent"):
                    raise Stop(f"stopped: {res.status}; see docs/ACCOUNT_DELETION.md")
                time.sleep(min(res.delay, 30) if res.delay else 1)
    if a.forget_password and forget_password(a.password_file, st.name, a.store):
        print("password entry removed from the file")
    else:
        print("password entry kept: `ensure` creates the account again with the SAME email and password")
    return 0


def main(argv: Optional[List[str]] = None) -> int:
    global PLAN
    ap = argparse.ArgumentParser(description="Reviewer account for a store (R299)")
    ap.add_argument("command", choices=["ensure", "status", "topup", "reset-password", "delete"])
    ap.add_argument("--stage", default="qa")
    ap.add_argument("--store", required=True, choices=STORES)
    ap.add_argument("--with-samples", action="store_true", help="ensure: make the two sample videos when the account has no video")
    ap.add_argument("--now", action="store_true", help="delete: run the deletion steps here without waiting for old tokens")
    ap.add_argument("--forget-password", action="store_true", help="delete: also remove the password entry")
    ap.add_argument("--yes", action="store_true", help="prod: skip the typed confirmation")
    ap.add_argument("--password-file", default=PASSWORD_FILE)
    ap.add_argument("--plan", choices=["pro", "max"], default=PLAN, help="the account's plan (default max: every feature the store declaration says the sign-in gives access to)")
    a = ap.parse_args(argv)
    if a.with_samples and a.command != "ensure":
        raise Stop("--with-samples belongs to ensure")
    PLAN = a.plan
    st = Stage(a.stage)
    return {"ensure": cmd_ensure, "status": cmd_status, "topup": cmd_topup, "reset-password": cmd_reset_password, "delete": cmd_delete}[a.command](st, a)


if __name__ == "__main__":
    sys.exit(main())
