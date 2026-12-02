"""R370: static Transcribe vocabulary (lv/stt_vocab.py), its sync script, the call/IAM audit (AST), and the glossary post-fix (lv/stt_glossary.py). No AWS call: fakes only."""
import ast
import os
import re
import sys

import pytest

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "lambdas"))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
from lv import stt, stt_glossary as G, stt_vocab as V  # noqa: E402
import stt_vocab_sync as SYNC  # noqa: E402


class FakeTc:
    def __init__(self, vocabs=None, refuse_vocab=False):
        self.vocabs = dict(vocabs or {})   # name -> state
        self.started, self.calls, self.refuse_vocab = [], [], refuse_vocab

    def get_vocabulary(self, VocabularyName):
        self.calls.append("get")
        if VocabularyName not in self.vocabs:
            e = Exception("nf")
            e.response = {"Error": {"Code": "BadRequestException"}}
            raise e
        lang = re.match(r"vmk-([a-z]{2,3}-[A-Z]{2})-", VocabularyName).group(1)
        return {"VocabularyName": VocabularyName, "LanguageCode": lang, "VocabularyState": self.vocabs[VocabularyName]}

    def create_vocabulary(self, VocabularyName, LanguageCode, Phrases):
        self.vocabs[VocabularyName] = "PENDING"
        self.created = getattr(self, "created", []) + [(VocabularyName, LanguageCode, Phrases)]

    def delete_vocabulary(self, VocabularyName):
        del self.vocabs[VocabularyName]

    def start_transcription_job(self, **kw):
        if self.refuse_vocab and "VocabularyName" in (kw.get("Settings") or {}):
            raise Exception("BadRequestException: vocabulary")
        self.started.append(kw)

    def list_vocabularies(self, **kw):
        return {"Vocabularies": [{"VocabularyName": n} for n in self.vocabs]}


@pytest.fixture(autouse=True)
def _clear():
    V._cache.clear()
    yield
    V._cache.clear()


# ---- files and names
def test_every_vocab_file_is_valid_transcribe_list_format():
    langs = V.languages()
    assert {"en-US", "es-ES", "es-US", "fr-FR", "de-DE", "it-IT", "pt-BR", "nl-NL", "en-GB"} <= set(langs)
    for lang in langs:
        ph = V.load_phrases(lang)
        assert 10 <= len(ph) <= 300 and len(set(ph)) == len(ph)
        assert all(V.PHRASE_RE.match(p) and len(p) <= 256 for p in ph), lang
        assert {"Claude", "Anthropic", "ChatGPT", "A-W-S", "Amazon-Bedrock", "Video-M-K"} <= set(ph), lang
        assert re.match(r"^[0-9a-zA-Z._-]{1,200}$", V.vocab_name(lang))


def test_name_is_language_plus_content_hash(tmp_path):
    (tmp_path / "xx-YY.txt").write_text("# c\nClaude\n\nGemini\nClaude\n")
    a = V.vocab_name("xx-YY", str(tmp_path))
    assert a.startswith("vmk-xx-YY-") and V.load_phrases("xx-YY", str(tmp_path)) == ["Claude", "Gemini"]
    (tmp_path / "xx-YY.txt").write_text("Claude\nGemini\nOpenAI\n")
    assert V.vocab_name("xx-YY", str(tmp_path)) != a
    assert V.vocab_name("zz-ZZ", str(tmp_path)) is None and V.load_phrases("../etc") == []


# ---- use only when READY, never fail a job
def test_used_only_when_ready_and_cached_per_container():
    name = V.vocab_name("es-US")
    tc = FakeTc({name: "READY"})
    args = {"LanguageCode": "es-US", "Settings": {"ShowSpeakerLabels": True}}
    assert V.with_vocabulary(args, tc) == name and args["Settings"] == {"ShowSpeakerLabels": True, "VocabularyName": name}
    V.with_vocabulary({"LanguageCode": "es-US"}, tc)
    assert tc.calls == ["get"]                      # READY is cached
    assert V.without_vocabulary(args)["Settings"] == {"ShowSpeakerLabels": True} and "Settings" not in V.without_vocabulary({"Settings": {"VocabularyName": "x"}})


@pytest.mark.parametrize("state", [None, "PENDING", "FAILED"])
def test_missing_pending_failed_or_unknown_language_is_todays_call(state):
    name = V.vocab_name("es-US")
    tc = FakeTc({name: state} if state else {})
    args = {"LanguageCode": "es-US"}
    assert V.with_vocabulary(args, tc) is None and args == {"LanguageCode": "es-US"}
    assert V.with_vocabulary({"IdentifyLanguage": True}, tc) is None            # identification modes untouched
    assert V.with_vocabulary({"LanguageCode": "ko-KR"}, tc) is None            # no file for the language


def test_negative_answer_expires_and_errors_never_raise(monkeypatch):
    name = V.vocab_name("en-US")
    tc = FakeTc({})
    assert V.ready_vocabulary(tc, "en-US", now=1000.0) is None
    tc.vocabs[name] = "READY"
    assert V.ready_vocabulary(tc, "en-US", now=1100.0) is None                 # still cached
    assert V.ready_vocabulary(tc, "en-US", now=1000.0 + V.NEGATIVE_TTL_S + 1) == name

    class Boom:
        def get_vocabulary(self, **k):
            raise RuntimeError("AccessDenied")
    V._cache.clear()
    assert V.ready_vocabulary(Boom(), "en-US") is None
    monkeypatch.setenv("STT_VOCAB", "0")
    assert V.ready_vocabulary(FakeTc({name: "READY"}), "en-US") is None


class _S3:
    def __init__(self):
        self.objects = {}

    def upload_file(self, p, b, k):
        self.objects[k] = 1

    def get_object(self, Bucket, Key):
        import io
        import json
        return {"Body": io.BytesIO(json.dumps({"results": {"items": [], "language_code": "es-US"}}).encode())}

    def delete_object(self, Bucket, Key):
        self.objects.pop(Key, None)


class _Tc(FakeTc):
    def get_transcription_job(self, TranscriptionJobName):
        return {"TranscriptionJob": {"TranscriptionJobStatus": "COMPLETED"}}

    def delete_transcription_job(self, TranscriptionJobName):
        pass


def test_adapter_uses_vocabulary_and_retries_without_it_when_refused(tmp_path):
    audio = tmp_path / "a.flac"
    audio.write_bytes(b"x")
    name = V.vocab_name("es-US")
    tc = _Tc({name: "READY"})
    stt.TranscribeBatch(bucket="b", transcribe_client=tc, s3_client=_S3(), poll_s=0.0).transcribe(str(audio), language="es-US")
    assert tc.started[0]["Settings"]["VocabularyName"] == name
    V._cache.clear()
    tc2 = _Tc({name: "READY"}, refuse_vocab=True)
    stt.TranscribeBatch(bucket="b", transcribe_client=tc2, s3_client=_S3(), poll_s=0.0).transcribe(str(audio), language="es-US")
    assert "VocabularyName" not in tc2.started[0]["Settings"] and tc2.started[0]["LanguageCode"] == "es-US"
    V._cache.clear()
    tc3 = _Tc({})
    stt.TranscribeBatch(bucket="b", transcribe_client=tc3, s3_client=_S3(), poll_s=0.0).transcribe(str(audio), language="es-US")
    assert "VocabularyName" not in tc3.started[0]["Settings"]


# ---- AST audit: every Transcribe call of the lv code has its IAM action, every job start goes through the vocabulary helper
IAM_FOR = {"start_transcription_job": "transcribe:StartTranscriptionJob", "get_transcription_job": "transcribe:GetTranscriptionJob", "delete_transcription_job": "transcribe:DeleteTranscriptionJob",
           "get_vocabulary": "transcribe:GetVocabulary"}


def _calls(path):
    tree = ast.parse(open(path).read())
    return tree, {n.func.attr for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in IAM_FOR}


def test_ast_transcribe_calls_and_vocabulary_helper():
    used = set()
    for rel in ("lambdas/lv_handlers.py", "lambdas/lv/stt.py", "lambdas/lv/stt_vocab.py"):
        tree, calls = _calls(os.path.join(ROOT, rel))
        used |= calls
        for fn in [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]:
            starts = [c for c in ast.walk(fn) if isinstance(c, ast.Call) and isinstance(c.func, ast.Attribute) and c.func.attr == "start_transcription_job"]
            if starts:
                assert "with_vocabulary" in ast.unparse(fn), (rel, fn.name)       # every job start asks for the vocabulary (and falls back)
    assert used == set(IAM_FOR)                                                    # no Transcribe call without a row here (a new one must be added with its IAM action and CDK test)
    for stack in ("lv_stack.py", "lv_digest_stack.py"):
        src = open(os.path.join(ROOT, stack)).read()
        for action in IAM_FOR.values():
            assert action in src, (stack, action)
        assert 'vocabulary/vmk-*' in src and "transcribe:GetVocabulary" in src
    # only the function that starts jobs gets GetVocabulary
    for stack in ("lv_stack.py", "lv_digest_stack.py"):
        line = [l for l in open(os.path.join(ROOT, stack)).read().splitlines() if "transcribe:GetVocabulary" in l]
        assert len(line) == 1 and "self.stt_start_fn" in line[0]


# ---- sync script
def test_sync_plan_dry_run_makes_no_aws_call(capsys, monkeypatch):
    import boto3
    monkeypatch.setattr(boto3, "Session", lambda *a, **k: (_ for _ in ()).throw(AssertionError("AWS called in dry run")))
    assert SYNC.main(["--stage", "qa"]) == 0
    out = capsys.readouterr().out
    assert "vmk-es-US-" in out and "dry run" in out


def test_sync_apply_is_idempotent_and_waits_for_ready():
    items = SYNC.plan(["es-US", "en-US"])
    tc = FakeTc({items[0]["name"]: "READY"})            # en-US exists already
    state = {"n": 0}
    orig = tc.get_vocabulary

    def get(VocabularyName):
        r = orig(VocabularyName)
        if tc.vocabs[VocabularyName] == "PENDING":
            state["n"] += 1
            if state["n"] >= 2:
                tc.vocabs[VocabularyName] = "READY"
        return r
    tc.get_vocabulary = get
    logs = []
    res = SYNC.apply(tc, items, sleep=lambda s: None, out=logs.append)
    assert set(res.values()) == {"READY"} and [c[1] for c in tc.created] == ["es-US"] and tc.created[0][2] == items[1]["phrases"]
    tc.created = []
    SYNC.apply(tc, items, sleep=lambda s: None, out=logs.append)
    assert tc.created == []                              # second run creates nothing


def test_sync_failed_is_recreated_and_stuck_raises_and_apply_needs_the_typed_stage(monkeypatch):
    items = SYNC.plan(["en-US"])
    tc = FakeTc({items[0]["name"]: "FAILED"})
    orig = tc.create_vocabulary
    tc.create_vocabulary = lambda **k: (orig(**k), tc.vocabs.__setitem__(k["VocabularyName"], "READY"))
    assert SYNC.apply(tc, items, sleep=lambda s: None, out=lambda s: None) == {items[0]["name"]: "READY"}
    with pytest.raises(RuntimeError):
        SYNC.apply(FakeTc({items[0]["name"]: "PENDING"}), items, wait_s=-1, sleep=lambda s: None, out=lambda s: None)
    with pytest.raises(SystemExit):
        SYNC.main(["--stage", "qa", "--apply"], ask=lambda p: "nope")


# ---- glossary
def W(text, t=0.0):
    return [t, t + 0.3, text, "S1"]


def row(sentence):
    return [W(w, i * 0.4) for i, w in enumerate(sentence.split())]


def texts(rows):
    return " ".join(r[2] for r in rows)


def test_prompt_evidence_fixes_cloud_even_at_sentence_start(caplog):
    caplog.set_level("INFO")
    out, fx = G.glossary_fix(row("Empieza con Cloud. Usa Cloud, gracias"), "Un video sobre Claude, el modelo de Anthropic")
    assert texts(out) == "Empieza con Claude. Usa Claude, gracias" and fx == [("Cloud", "Claude")] * 2
    assert "STT_GLOSSARY_FIX word=Cloud->Claude" in caplog.text and "Empieza" not in caplog.text
    assert out[2][0] == 0.8 and out[2][1] == 1.1 and out[2][3] == "S1"   # times and speaker untouched


def test_speaker_evidence_fixes_when_same_term_spelled_elsewhere():
    out, fx = G.glossary_fix(row("Claude es genial y Cloud ayuda mucho"))
    assert texts(out) == "Claude es genial y Claude ayuda mucho" and len(fx) == 1


def test_no_evidence_no_change_and_real_clouds_stay():
    w = row("Hoy usa Cloud para todo")
    assert G.glossary_fix(w)[1] == [] and G.glossary_fix(w, "un video de cocina")[1] == []
    for s in ("Claude is a model but cloud computing is different", "Claude is fine and I store files in the cloud", "Claude habla de la nube y del cloud storage", "Claude y hoy el cloud server cae",
              "Claude and a grey cloud in the sky"):
        out, fx = G.glossary_fix(row(s))
        assert [x for x in fx if x[0].lower() == "cloud"] == [], s


def test_prompt_term_wins_over_cloud_context_and_other_words_untouched():
    out, fx = G.glossary_fix(row("Claude cloud computing y Cloud storage"), "Claude")
    assert texts(out) == "Claude Claude computing y Claude storage"
    out2, _ = G.glossary_fix(row("the clouds of cloudy days"), "Claude")
    assert texts(out2) == "the clouds of cloudy days"
    assert G.glossary_fix([], "Claude") == ([], []) and G.glossary_fix([["bad"]], "Claude")[1] == []


def test_input_rows_not_mutated_and_other_near_homophones():
    w = row("Antropic y Claude")
    out, fx = G.glossary_fix(w, "Anthropic")
    assert w[0][2] == "Antropic" and out[0][2] == "Anthropic"


def test_recording_pipeline_hook_keeps_document_when_nothing_to_fix():
    sys.path.insert(0, os.path.join(ROOT, "lambdas"))
    import understand_media as UM
    doc = {"words": row("Empieza con Cloud"), "language": "es-US"}
    new, fx = UM.glossary_words(doc, "Mi video sobre Claude")
    assert texts(new["words"]) == "Empieza con Claude" and new["language"] == "es-US" and fx and doc["words"][2][2] == "Cloud"
    same, fx2 = UM.glossary_words(doc, "")
    assert same is doc and fx2 == [] and UM.glossary_words(None, "x") == (None, [])
