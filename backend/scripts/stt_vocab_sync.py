#!/usr/bin/env python3
"""R370: create the static Amazon Transcribe vocabularies of a stage (free: custom vocabularies have no charge). Idempotent; DRY RUN by default (no AWS call at all: prints what would be done).

  python backend/scripts/stt_vocab_sync.py                         # dry run: names and phrase counts for qa
  AWS_PROFILE=... python backend/scripts/stt_vocab_sync.py --stage qa --apply      # asks you to type the stage name, then creates what is missing and waits for READY
  --only es-US,en-US   limit the languages

The name is vmk-<language>-<hash of lambdas/lv/vocab/<language>.txt>, the one the Lambdas compute (lv/stt_vocab.py): a changed file is a new vocabulary, an existing READY one is left alone, a FAILED one is deleted
and made again. Old versions are listed, never deleted. Run it once per stage (and region) after a change to a vocab file; until then jobs run exactly as before.
"""
import argparse
import json
import os
import sys
import time
from typing import Any, Callable, Dict, List, Optional

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "lambdas"))
from lv import stt_vocab  # noqa: E402


def plan(only: Optional[List[str]] = None) -> List[Dict[str, Any]]:
    langs = [l for l in stt_vocab.languages() if not only or l in only]
    return [{"language": l, "name": stt_vocab.vocab_name(l), "phrases": stt_vocab.load_phrases(l)} for l in langs]


def _code(e: Exception) -> str:
    return str(getattr(e, "response", {}).get("Error", {}).get("Code") or "")


def _state(tc: Any, name: str) -> Optional[Dict[str, Any]]:
    try:
        return tc.get_vocabulary(VocabularyName=name)
    except Exception as e:   # noqa: BLE001
        if _code(e) in ("BadRequestException", "NotFoundException") or "NotFound" in type(e).__name__:
            return None
        raise


def apply(tc: Any, items: List[Dict[str, Any]], wait_s: float = 600.0, poll_s: float = 5.0, sleep: Callable[[float], None] = time.sleep, out: Callable[[str], None] = print) -> Dict[str, str]:
    """Creates what is missing; returns {name: final state}. Raises RuntimeError when a vocabulary does not become READY."""
    result: Dict[str, str] = {}
    for it in items:
        name, lang = it["name"], it["language"]
        cur = _state(tc, name)
        if cur is not None and cur.get("VocabularyState") == "FAILED":
            out(f"{name}: FAILED earlier ({str(cur.get('FailureReason'))[:120]}), deleting and creating again")
            tc.delete_vocabulary(VocabularyName=name)
            cur = None
        if cur is None:
            tc.create_vocabulary(VocabularyName=name, LanguageCode=lang, Phrases=it["phrases"])
            out(f"{name}: created ({len(it['phrases'])} phrases)")
        else:
            out(f"{name}: exists ({cur.get('VocabularyState')})")
        t0, st = time.time(), ""
        while True:
            v = _state(tc, name) or {}
            st = v.get("VocabularyState", "")
            if st in ("READY", "FAILED") or time.time() - t0 > wait_s:
                break
            sleep(poll_s)
        result[name] = st
        if st != "READY":
            raise RuntimeError(f"{name} is {st or 'unknown'}: {str((_state(tc, name) or {}).get('FailureReason') or '')[:200]}")
        out(f"{name}: READY")
    return result


def stale(tc: Any, items: List[Dict[str, Any]]) -> List[str]:
    keep = {i["name"] for i in items}
    names: List[str] = []
    token: Optional[str] = None
    while True:
        r = tc.list_vocabularies(NameContains=stt_vocab.NAME_PREFIX, **({"NextToken": token} if token else {}))
        names += [v["VocabularyName"] for v in r.get("Vocabularies", []) if v["VocabularyName"].startswith(stt_vocab.NAME_PREFIX)]
        token = r.get("NextToken")
        if not token:
            return sorted(n for n in names if n not in keep)


def main(argv: Optional[List[str]] = None, ask: Callable[[str], str] = input) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--stage", default="qa")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--only", default="")
    a = ap.parse_args(argv)
    items = plan([x for x in a.only.split(",") if x] or None)
    cfg = json.load(open(os.path.join(HERE, "..", "stages.json"))).get(a.stage)
    if cfg is None:
        sys.exit(f"unknown stage {a.stage!r}")
    print(f"stage {a.stage} region {cfg['region']}: {len(items)} vocabularies")
    for it in items:
        print(f"  {it['name']}  {len(it['phrases'])} phrases")
    if not a.apply:
        print("dry run: nothing was called. Add --apply to create them (cost: none).")
        return 0
    if ask(f"This creates Transcribe vocabularies in stage {a.stage}. Type the stage name ({a.stage}): ").strip() != a.stage:
        sys.exit("cancelled")
    import boto3
    tc = boto3.Session(profile_name=cfg.get("profile"), region_name=cfg["region"]).client("transcribe")
    apply(tc, items)
    old = stale(tc, items)
    if old:
        print("older versions (not deleted): " + ", ".join(old))
    return 0


if __name__ == "__main__":
    sys.exit(main())
