#!/usr/bin/env python3
"""Read-only preflight of a production-like stage (R265, docs/PRODUCTION_STAGE_PLAN_2026-11-30.md section 8).

    python scripts/prod_preflight.py --mode pre  [--stage prod] [--old-profile default]     before the first deploy: quotas, names free, certificates, parameters, SES, bootstrap
    python scripts/prod_preflight.py --mode post [--stage prod]                             after the deploy: stacks, flags, removal policies, protection, alarms, firewall, knobs

Prints a green/red table (PASS, WARN, FAIL, SKIP) and exits 1 when anything FAILs. It only READS: describe/list/get calls, never a write. It never reads the value of a secret:
SSM parameters and secrets are checked by NAME and type only (describe_parameters, describe_secret); the only parameter whose value it reads is the plans config, a plain String of
runtime knobs (no secret in it). The AWS credentials come from the stage's profile in stages.json (or --profile).
"""
import argparse
import json
import os
import sys
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
BACKEND = os.path.abspath(os.path.join(HERE, ".."))
sys.path.insert(0, BACKEND)
sys.path.insert(0, os.path.join(BACKEND, "lambdas"))

import stage_names  # noqa: E402
from social_auth import required_names  # noqa: E402

PASS, WARN, FAIL, SKIP = "PASS", "WARN", "FAIL", "SKIP"
STACKS = ("videomk-{s}", "videomk-{s}-vidup", "videomk-{s}-share", "videomk-{s}-lv", "videomk-{s}-lvd", "videomk-{s}-wb-tracer", "videomk-{s}-clips-obs", "videomk-admin-{s}", "videomk-{s}-guard")
BEDROCK_QUOTAS = {"L-94A31E46": "Sonnet 5.5 cross-region TPM", "L-31AB82D0": "Sonnet 5.5 global TPM", "L-47520EB7": "Haiku 5.5 cross-region TPM", "L-F26CA8D1": "Haiku 5.5 global TPM"}
MIN_BEDROCK_TPM = 1_000_000
# provider keys the engine reads (SecureString, shared by every stage of the account: /videomk/<name>); missing ones only reduce quality, so WARN, except the model-side ones
OPTIONAL_KEYS = ("/videomk/feedback_email_to", "/videomk/unsplash_access_key", "/videomk/tavily_api_key", "/videomk/pixabay_api_key", "/videomk/pexels_api_key", "/videomk/openai_api_key", "/videomk/catalog_demand_salt")
REQUIRED_KNOBS = {"pricing_model": "v2", "credit_scale": 10, "ledger_on": True, "usage_api_on": True, "enforce": True}
MUST_BE_SET = ("require_device_proof", "welcome_credits", "free_weekly_credits", "free_daily_budget_credits", "first_video_daily_budget", "vidup_global_daily_usd")


@dataclass
class Result:
    area: str
    name: str
    status: str
    detail: str = ""


class Preflight:
    def __init__(self, stage: str, session_factory: Callable[..., Any], cfg: Optional[Dict[str, Any]] = None, old_session_factory: Optional[Callable[..., Any]] = None):
        self.stage = stage
        self.cfg = cfg if cfg is not None else stage_names.stages()[stage]
        self.region, self.account = self.cfg["region"], self.cfg["account"]
        self._mk, self._old = session_factory, old_session_factory
        self.results: List[Result] = []

    def client(self, service: str, region: Optional[str] = None):
        return self._mk(service, region or self.region)

    def add(self, area: str, name: str, ok: Optional[bool], detail: str = "", warn: bool = False) -> None:
        self.results.append(Result(area, name, SKIP if ok is None else PASS if ok else WARN if warn else FAIL, detail))

    def guard(self, area: str, name: str, fn: Callable[[], None]) -> None:
        try:
            fn()
        except Exception as e:  # noqa: BLE001  (a check that cannot run is reported, never silently skipped)
            self.results.append(Result(area, name, SKIP, f"could not check: {type(e).__name__}: {str(e)[:120]}"))

    # ------------------------------------------------------------------ PRE: before the first deploy
    def account_matches(self) -> None:
        got = self.client("sts").get_caller_identity()["Account"]
        self.add("account", "credentials belong to the stage's account", got == self.account, f"stage {self.stage} expects {self.account}")

    def bootstrap(self) -> None:
        cf = self.client("cloudformation")
        s = cf.describe_stacks(StackName="CDKToolkit")["Stacks"][0]
        q = next((p["ParameterValue"] for p in s.get("Parameters", []) if p["ParameterKey"] == "Qualifier"), "?")
        self.add("bootstrap", "CDKToolkit stack complete", s["StackStatus"].endswith("_COMPLETE"), f"qualifier {q} (the default 'hnb659fds' is what every videomk stack uses; no new one is needed)")

    def quotas(self) -> None:
        sq = self.client("service-quotas")
        for code, label in BEDROCK_QUOTAS.items():
            v = sq.get_service_quota(ServiceCode="bedrock", QuotaCode=code)["Quota"]["Value"]
            self.add("quotas", f"Bedrock {label}", v >= MIN_BEDROCK_TPM, f"{v:,.0f} tokens per minute (needs at least {MIN_BEDROCK_TPM:,}; the old production account has 0)")
        lam = self.client("lambda").get_account_settings()["AccountLimit"]
        limit, unreserved = lam["ConcurrentExecutions"], lam["UnreservedConcurrentExecutions"]
        self.add("quotas", "Lambda concurrency left unreserved", unreserved >= 200, f"limit {limit}, unreserved now {unreserved}; prod reserves about 90 more (lv 50, lvd 35, vidup 10): ask for 1000 before launch traffic", warn=unreserved >= 150)

    def names_free(self) -> None:
        pre = f"videomk-{self.stage}-"
        lam = self.client("lambda")
        have = [f["FunctionName"] for p in lam.get_paginator("list_functions").paginate() for f in p["Functions"] if f["FunctionName"].startswith(pre)]
        self.add("names", f"no Lambda function named {pre}* yet", not have, f"{len(have)} found" + (f": {', '.join(sorted(have)[:4])}..." if have else ""), warn=True)
        if not stage_names.legacy(self.stage):
            unscoped = [n for n in ("VideoGenerationSFLauncher", "v2_plan", "plans_api") if _exists(lam.get_function, FunctionName=n)]
            self.add("names", "unscoped names belong to qa only", True, f"{', '.join(unscoped) or 'none'} exist: they are qa's; this stage never uses them")
        sfn = self.client("stepfunctions")
        machines = [m["name"] for p in sfn.get_paginator("list_state_machines").paginate() for m in p["stateMachines"] if m["name"].startswith(pre)]
        self.add("names", f"no state machine named {pre}* yet", not machines, f"{len(machines)} found", warn=True)
        s3 = self.client("s3")
        buckets = [b["Name"] for b in s3.list_buckets().get("Buckets", []) if b["Name"].startswith(pre)]
        self.add("names", f"no S3 bucket named {pre}* yet", not buckets, f"{len(buckets)} found", warn=True)
        idp = self.client("cognito-idp")
        prefix = f"videomk-{self.stage}-{self.account[-6:]}"
        dom = idp.describe_user_pool_domain(Domain=prefix).get("DomainDescription", {})
        self.add("names", f"Cognito domain prefix {prefix} free", not dom.get("UserPoolId"), "taken" if dom.get("UserPoolId") else "free", warn=True)
        cf = self.client("cloudformation")
        existing = [s.format(s=self.stage) for s in STACKS if _exists(cf.describe_stacks, StackName=s.format(s=self.stage))]
        self.add("names", "no stack of this stage exists yet (first deploy)", not existing, ", ".join(existing) or "none", warn=True)

    def certificates(self) -> None:
        for host, region in ((self.cfg.get("apiHost"), self.region), ("login.videomk.com", "us-east-1"), ("share.videomk.com", "us-east-1")):
            if not host:
                continue
            acm = self.client("acm", region)
            certs = [c for p in acm.get_paginator("list_certificates").paginate() for c in p["CertificateSummaryList"] if c["DomainName"] == host]
            issued = [c for c in certs if acm.describe_certificate(CertificateArn=c["CertificateArn"])["Certificate"]["Status"] == "ISSUED"]
            self.add("certificates", f"ACM certificate for {host} issued in {region}", bool(issued),
                     f"{len(certs)} found, {len(issued)} issued" + ("" if issued else f" (request it, add its validation CNAME in the DNS zone, wait: plan section 4)"), warn=host.startswith("share."))

    def parameters(self) -> None:
        ssm = self.client("ssm")
        known = {p["Name"]: p["Type"] for pg in ssm.get_paginator("describe_parameters").paginate() for p in pg["Parameters"]}
        need = required_names(True, True)
        for n in need["ssm"] + [f"/videomk/{self.stage}/alert_email"]:
            self.add("parameters", f"SSM {n}", n in known, known.get(n, "missing"))
        for n in OPTIONAL_KEYS:
            self.add("parameters", f"SSM {n}", n in known, known.get(n, "missing (optional: the feature degrades)"), warn=True)
        sm = self.client("secretsmanager")
        have = {s["Name"] for p in sm.get_paginator("list_secrets").paginate() for s in p["SecretList"]}
        for n in need["secrets"]:
            self.add("parameters", f"Secret {n}", n in have, "present" if n in have else "missing")
        if (self.cfg.get("context") or {}).get("deviceProof") in ("1", 1, True):
            for n in (f"videomk/{self.stage}/devicecheck", f"videomk/{self.stage}/play_integrity"):
                self.add("parameters", f"Secret {n} (only for DeviceCheck / Play Integrity)", n in have, "present" if n in have else "missing: those two proofs stay off until it exists", warn=True)

    def ses(self) -> None:
        from_addr = str(self.cfg.get("userPoolSesFrom") or "")
        if not from_addr:
            return self.add("ses", "sign-up e-mail goes through SES", False, "no userPoolSesFrom in stages.json: Cognito's built-in sender allows 50 e-mails a day for the whole account", warn=True)
        ses = self.client("sesv2", (self.cfg.get("context") or {}).get("userPoolSesRegion") or self.region)
        acct = ses.get_account()
        self.add("ses", "SES production access (not sandbox)", bool(acct.get("ProductionAccessEnabled")), f"daily quota {acct.get('SendQuota', {}).get('Max24HourSend')}: in the sandbox only verified recipients get the sign-up code")
        domain = from_addr.split("@")[1]
        ok = False
        for ident in (domain, from_addr):
            r = _try(ses.get_email_identity, EmailIdentity=ident)
            ok = ok or bool(r and r.get("VerifiedForSendingStatus"))
        self.add("ses", f"sender identity {domain} verified in {self.region}", ok, "DKIM records go in the DNS zone")

    def old_account(self) -> None:
        if not self._old:
            return self.add("cut-over", "old account read (--old-profile)", None, "not given: the Cognito custom-domain hand-over is not checked")
        old = self._old("cognito-idp", "us-west-2")
        for pool in old.list_user_pools(MaxResults=20)["UserPools"]:
            if pool["Name"] == "videomk-prod":
                d = old.describe_user_pool(UserPoolId=pool["Id"])["UserPool"]
                self.add("cut-over", "old pool still holds login.videomk.com", None if not d.get("CustomDomain") else False,
                         f"{d.get('EstimatedNumberOfUsers')} users; delete its domain right before the new pool takes the name (plan section 4)" if d.get("CustomDomain") else "released", warn=True)

    # ------------------------------------------------------------------ POST: after the deploy
    def stacks(self) -> None:
        cf = self.client("cloudformation")
        for s in STACKS:
            name = s.format(s=self.stage)
            r = _try(cf.describe_stacks, StackName=name)
            st = r["Stacks"][0]["StackStatus"] if r else "MISSING"
            optional = name.endswith(("-clips-obs", "-wb-tracer"))
            self.add("stacks", name, st in ("CREATE_COMPLETE", "UPDATE_COMPLETE"), st, warn=optional)

    def launcher_flags(self) -> None:
        env = self.client("lambda").get_function_configuration(FunctionName=stage_names.launcher(self.stage))["Environment"]["Variables"]
        expect = {"ALLOW_UNLIMITED_ACCOUNTS": "0", "VIDEO_RECOVERY": "1", "PLANS_ENABLED": "1", "PLANS_REQUIRE_DEVICE_PROOF_DEFAULT": "1", "STATE_MACHINE_ARN": None}
        for k, want in expect.items():
            got = env.get(k)
            self.add("flags", f"launcher {k}", (got is not None) if want is None else got == want, f"{got}")
        if (self.cfg.get("firstVideoPolicy")):
            self.add("flags", "launcher FIRST_VIDEO_POLICY", env.get("FIRST_VIDEO_POLICY") == "1", str(env.get("FIRST_VIDEO_POLICY")))
        self.add("flags", "state machine name carries the stage", f"videomk-{self.stage}-" in env.get("STATE_MACHINE_ARN", "") or stage_names.legacy(self.stage), env.get("STATE_MACHINE_ARN", "").rsplit(":", 1)[-1])

    def protection(self) -> None:
        cf, ddb = self.client("cloudformation"), self.client("dynamodb")
        tables, auto, pools = [], 0, []
        for s in STACKS:
            name = s.format(s=self.stage)
            r = _try(cf.list_stack_resources, StackName=name)
            for res in (r or {}).get("StackResourceSummaries", []):
                if res["ResourceType"] == "AWS::DynamoDB::Table":
                    tables.append(res["PhysicalResourceId"])
                elif res["ResourceType"] == "Custom::S3AutoDeleteObjects":
                    auto += 1
                elif res["ResourceType"] == "AWS::Cognito::UserPool":
                    pools.append(res["PhysicalResourceId"])
        self.add("protection", "no autoDeleteObjects custom resource", auto == 0, f"{auto} found (a stack deletion would empty a bucket)")
        bad = []
        for t in tables:
            d = ddb.describe_table(TableName=t)["Table"]
            if not d.get("DeletionProtectionEnabled"):
                bad.append(f"{t}: deletion protection off")
        self.add("protection", f"deletion protection on {len(tables)} tables", bool(tables) and not bad, "; ".join(bad[:3]) or "all on")
        no_pitr = [t for t in tables if not _pitr(ddb, t) and not t.endswith(("FreeClaims", "Usage")) and "FreeClaims" not in t and "Deletion" not in t and "Demand" not in t]
        self.add("protection", "point-in-time recovery on data tables", not no_pitr, ", ".join(no_pitr[:3]) or "on (claims, demand and deletion tombstones are off on purpose)", warn=True)
        idp = self.client("cognito-idp")
        for p in pools:
            d = idp.describe_user_pool(UserPoolId=p)["UserPool"]
            self.add("protection", f"user pool {d['Name']} deletion protection", d.get("DeletionProtection") == "ACTIVE", str(d.get("DeletionProtection")))

    def mobile_client(self) -> None:
        idp, cf = self.client("cognito-idp"), self.client("cloudformation")
        pool = next((r["PhysicalResourceId"] for r in cf.list_stack_resources(StackName=f"videomk-{self.stage}")["StackResourceSummaries"] if r["ResourceType"] == "AWS::Cognito::UserPool"), None)
        if not pool:
            return self.add("auth", "customer user pool found", False, "")
        for c in idp.list_user_pool_clients(UserPoolId=pool, MaxResults=20)["UserPoolClients"]:
            d = idp.describe_user_pool_client(UserPoolId=pool, ClientId=c["ClientId"])["UserPoolClient"]
            flows = d.get("ExplicitAuthFlows") or []
            self.add("auth", f"client {c['ClientName'][:30]}: no admin password flow, no localhost callback", "ALLOW_ADMIN_USER_PASSWORD_AUTH" not in flows and not any("localhost" in u for u in d.get("CallbackURLs", [])), ",".join(flows))
        dom = idp.describe_user_pool(UserPoolId=pool)["UserPool"].get("CustomDomain")
        self.add("auth", "sign-in on login.videomk.com", dom == "login.videomk.com", str(dom), warn=True)

    def alarms(self) -> None:
        cw = self.client("cloudwatch")
        names = [a for p in cw.get_paginator("describe_alarms").paginate(AlarmNamePrefix=f"videomk-{self.stage}-") for a in p["MetricAlarms"]]
        self.add("alarms", f"alarms named videomk-{self.stage}-*", len(names) >= 10, f"{len(names)} found (expected about 25 across the stacks)")
        for want in ("Api5xx", "GenerateFailed", "LedgerTxFailed", "LambdaConcurrency"):
            hit = [a for a in names if want in a["AlarmName"]]
            self.add("alarms", f"alarm {want} with an action", bool(hit) and bool(hit[0].get("AlarmActions")), "present" if hit else "missing")
        waf = self.client("wafv2")
        acls = [a["Name"] for a in waf.list_web_acls(Scope="REGIONAL")["WebACLs"] if a["Name"].startswith(f"videomk-{self.stage}-")]
        self.add("alarms", "API firewall (WAF web ACL) exists", bool(acls), ", ".join(acls) or "none")
        b = self.client("budgets", "us-east-1")
        have = [x["BudgetName"] for x in b.describe_budgets(AccountId=self.account).get("Budgets", [])]
        self.add("alarms", "monthly budget exists", f"videomk-{self.stage}-guard-monthly" in have, ", ".join(have) or "none")
        trails = self.client("cloudtrail").describe_trails().get("trailList", [])
        self.add("alarms", "CloudTrail trail exists", bool(trails), f"{len(trails)} trails", warn=True)

    def knobs(self) -> None:
        raw = self.client("ssm").get_parameter(Name=f"/videomk/{self.stage}/plans/config")["Parameter"]["Value"]   # a String of runtime knobs: no secret
        cfg = json.loads(raw)
        for k, want in REQUIRED_KNOBS.items():
            self.add("knobs", f"plans config {k} = {want}", cfg.get(k) == want, f"{cfg.get(k)!r}")
        for k in MUST_BE_SET:
            self.add("knobs", f"plans config {k} is set on purpose", k in cfg, f"{cfg.get(k, 'default')!r}", warn=True)

    # ------------------------------------------------------------------ run
    def run(self, mode: str) -> List[Result]:
        groups = {"pre": [self.account_matches, self.bootstrap, self.quotas, self.names_free, self.certificates, self.parameters, self.ses, self.old_account],
                  "post": [self.account_matches, self.stacks, self.launcher_flags, self.protection, self.mobile_client, self.alarms, self.knobs]}
        for fn in groups[mode]:
            self.guard(fn.__name__, fn.__name__, fn)
        return self.results


def _try(fn: Callable[..., Any], **kw: Any) -> Any:
    try:
        return fn(**kw)
    except Exception:  # noqa: BLE001
        return None


def _exists(fn: Callable[..., Any], **kw: Any) -> bool:
    return _try(fn, **kw) is not None


def _pitr(ddb: Any, table: str) -> bool:
    r = ddb.describe_continuous_backups(TableName=table)["ContinuousBackupsDescription"]
    return r.get("PointInTimeRecoveryDescription", {}).get("PointInTimeRecoveryStatus") == "ENABLED"


def render(results: List[Result]) -> str:
    col = {PASS: "\033[32m", WARN: "\033[33m", FAIL: "\033[31m", SKIP: "\033[90m"}
    tty = sys.stdout.isatty()
    rows = [f"{(col[r.status] if tty else '')}{r.status:<4}{('\033[0m' if tty else '')}  {r.area:<12} {r.name:<62} {r.detail}" for r in results]
    n = {s: sum(1 for r in results if r.status == s) for s in (PASS, WARN, FAIL, SKIP)}
    return "\n".join(rows + ["", f"{n[PASS]} pass, {n[WARN]} warn, {n[FAIL]} FAIL, {n[SKIP]} skipped"])


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--mode", choices=("pre", "post"), required=True)
    ap.add_argument("--stage", default="prod")
    ap.add_argument("--profile", help="AWS profile (default: the stage's profile in stages.json)")
    ap.add_argument("--old-profile", help="profile of the former production account, to check the login.videomk.com hand-over (read only)")
    a = ap.parse_args(argv)
    import boto3
    cfg = stage_names.stages()[a.stage]

    def make(profile: Optional[str]):
        def factory(service: str, region: str):
            return boto3.Session(profile_name=profile, region_name=region).client(service)
        return factory
    pf = Preflight(a.stage, make(a.profile or cfg["profile"]), cfg, make(a.old_profile) if a.old_profile else None)
    results = pf.run(a.mode)
    print(render(results))
    return 1 if any(r.status == FAIL for r in results) else 0


if __name__ == "__main__":
    sys.exit(main())
