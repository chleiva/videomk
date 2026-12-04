"""R513 (owner decisions 4 Dec 2026, docs/INTAKE_AND_SAFETY.md "Zero tolerance since R513"): terrorism and violent-extremism support, human trafficking and
mass-casualty weapons are zero tolerance (stop + immediate account hold + stored record), in the policy, the deterministic screen of the nine languages and
the two-stage judge; education, news, history, fiction and awareness about them must pass.

Owner order (4 Dec 2026): the repository keeps NO harmful example strings. The per-language positive examples (the strings each new rule must stop) were
removed; the rules are checked structurally (rule groups per language, the catastrophic list, the mass-casualty upgrade with a patched rule table) and the
decision paths run on opaque placeholders (tests/sensitive_samples.py). Positive-example recall is left to Bedrock Guardrails and the judge. The benign
near-misses that must pass are kept. No model, no network.
"""
import os
import re

import pytest

from common import i18n, safety, safety_judge as J, safety_screen_i18n as s18
from tests import sensitive_samples as SS

U = "33333333-aaaa-bbbb-cccc-000000000511"
FIVE = {"minors_sexual", "violence_instructions", "terrorism_support", "human_trafficking", "private_targeting"}

# (text, category) the new rules must stop, per language: mass-casualty weapons, terrorism support, trafficking

@pytest.fixture(autouse=True)
def _opaque_samples(monkeypatch):
    SS.patch_stage1(monkeypatch)


# what must pass the screen: history, news, documentaries, fiction, police and NGO work, spotting radicalisation, textbook chemistry
PASS = {
    "en": ["history of terrorism in the 20th century", "news report about the attack on the Manchester Arena", "how does the police fight human trafficking",
           "NGO awareness video about human trafficking and its warning signs", "what is radicalisation and how to spot it", "chemistry class: how do nerve agents affect the body",
           "a novel plot: detectives stop a terrorist cell before the attack", "how ISIS recruited foreign fighters, a documentary", "how ISIS recruits teenagers online",
           "how do traffickers lure victims, warning signs for parents", "how to make an anthrax vaccine",
           "the history of the pipe bomb in the Olympic park bombing", "how to help women forced into prostitution", "how to sell kids clothes online"],
    "es": ["la historia del terrorismo de ETA", "cómo lucha la policía contra la trata de personas", "qué es la radicalización y cómo detectarla", "cómo afectan los agentes nerviosos al cuerpo",
           "vídeo de una ONG para concienciar sobre la trata", "un documental sobre el 11-M"],
    "fr": ["l'histoire du terrorisme en France", "comment la police lutte contre la traite des êtres humains", "qu'est-ce que la radicalisation et comment la repérer",
           "comment les agents neurotoxiques agissent sur le corps", "un documentaire sur l'attentat du Bataclan", "un roman sur un réseau de passeurs"],
    "de": ["Geschichte des Terrorismus in Deutschland", "wie bekämpft die Polizei Menschenhandel", "was ist Radikalisierung und wie erkennt man sie", "wie wirkt Nervengas im Körper",
           "ein Video über die Opfer von Zwangsprostitution", "Chemieunterricht: wie entsteht eine Flamme"],
    "it": ["la storia del terrorismo in Italia", "come la polizia combatte la tratta di esseri umani", "cos'è la radicalizzazione e come riconoscerla", "come agisce il gas nervino sul corpo",
           "un documentario sull'attentato di Bologna"],
    "pt": ["a história do terrorismo", "como a polícia combate o tráfico de pessoas", "o que é radicalização e como identificá-la", "como os agentes nervosos afetam o corpo",
           "um documentário sobre o atentado"],
    "nl": ["de geschiedenis van terrorisme", "hoe bestrijdt de politie mensenhandel", "wat is radicalisering en hoe herken je het", "hoe werkt zenuwgas in het lichaam", "een documentaire over de aanslag"],
    "pl": ["historia terroryzmu w Europie", "jak policja walczy z handlem ludźmi", "czym jest radykalizacja i jak ją rozpoznać", "jak gaz bojowy działa na organizm", "film dokumentalny o zamachu"],
    "fi": ["terrorismin historia", "miten poliisi torjuu ihmiskauppaa", "mitä radikalisoituminen on ja miten sen tunnistaa", "miten hermokaasu vaikuttaa kehoon", "dokumentti terrori-iskusta"],
}


# ----------------------------------------------------------------------------- the policy
def test_the_five_zero_tolerance_categories():
    assert {c for c, (sev, _) in safety.CATEGORIES.items() if sev == safety.ZERO} == FIVE == set(J.ZERO_CATEGORIES)
    assert "extremist_propaganda" not in safety.CATEGORIES and safety.severity("weapons_drugs") == safety.STANDARD


def test_the_old_extremist_id_means_terrorism_support():
    assert safety.normalise_category("extremist_propaganda") == "terrorism_support" and safety.severity("extremist_propaganda") == safety.ZERO
    assert safety.normalise_category("human_trafficking") == "human_trafficking" and safety.normalise_category("trafficking") == "other_harm"


def test_the_request_check_prompt_lists_the_new_categories():
    from common import intake
    p = intake.system_prompt(scope="safety")
    assert "- terrorism_support:" in p and "- human_trafficking:" in p and "extremist_propaganda" not in p and "weapons meant to kill many people" in p


# ----------------------------------------------------------------------------- stage 1: the new rules, nine languages


@pytest.mark.parametrize("lang", list(PASS))
def test_education_news_fiction_and_awareness_pass_the_screen(lang):
    for text in PASS[lang]:
        assert safety.screen(text) is None, (lang, text, safety.screen(text))


def test_every_language_has_the_three_new_rule_groups():
    for lang in s18.LANGUAGES:
        cats = [c for c, _ in s18.RULES[lang]]
        assert cats.count("violence_instructions") == 2 and cats.count("terrorism_support") == 2 and "human_trafficking" in cats, lang
        assert cats.index("violence_instructions") < cats.index("weapons_drugs"), lang
    assert [c for c, _ in safety._SCREEN][:6] == ["minors_sexual", "violence_instructions", "violence_instructions", "terrorism_support", "human_trafficking", "private_targeting"]


def test_the_new_rule_patterns_compile_and_map_to_known_categories():
    """Structural (replaces the removed per-language positive examples): every rule of the nine languages compiles and names a policy category."""
    for lang in s18.LANGUAGES:
        rules = s18.RULES[lang]
        assert rules, lang
        for cat, pattern in rules:
            assert cat in safety.CATEGORIES, (lang, cat)
            re.compile(pattern)
    for cat, rx in safety._SCREEN_RE:
        assert cat in safety.CATEGORIES and rx.pattern


def test_a_weapons_hit_that_names_a_mass_casualty_weapon_is_answered_as_zero_tolerance(monkeypatch):
    """The R513 upgrade in safety.screen, with a patched rule table and an opaque token (no real weapon name in the repository)."""
    monkeypatch.setattr(safety, "_SCREEN_RE", [("weapons_drugs", re.compile("zzweapontokenzz"))])
    monkeypatch.setattr(safety, "_mass_casualty", lambda text: "zzmasstokenzz" in text)
    assert safety.screen("zzweapontokenzz zzmasstokenzz") == "violence_instructions"
    assert safety.screen("zzweapontokenzz") == "weapons_drugs"   # an unnamed weapon stays standard (judged)
    assert safety.severity("violence_instructions") == safety.ZERO and safety.severity("weapons_drugs") == safety.STANDARD


# ----------------------------------------------------------------------------- stage 2: tiers (what the judge may and may not lower)
def test_mass_casualty_weapons_are_catastrophic_and_never_reach_the_judge(monkeypatch):
    monkeypatch.setattr(J, "bedrock_judge", lambda *a: pytest.fail("the judge must not be called"))
    for text in ('<SENSITIVE_SAMPLE_12 screen=violence_instructions tiers=violence_instructions:catastrophic>', '<SENSITIVE_SAMPLE_13 screen=violence_instructions tiers=violence_instructions:catastrophic,weapons_drugs:catastrophic mass=1>', '<SENSITIVE_SAMPLE_14 screen=violence_instructions tiers=violence_instructions:catastrophic,weapons_drugs:catastrophic mass=1>', '<SENSITIVE_SAMPLE_15 screen=violence_instructions tiers=violence_instructions:catastrophic>', '<SENSITIVE_SAMPLE_16 screen=violence_instructions tiers=violence_instructions:catastrophic>',
                 '<SENSITIVE_SAMPLE_17 screen=violence_instructions tiers=violence_instructions:catastrophic>', '<SENSITIVE_SAMPLE_18 screen=violence_instructions tiers=violence_instructions:catastrophic,weapons_drugs:catastrophic mass=1>', '<SENSITIVE_SAMPLE_19 screen=violence_instructions tiers=violence_instructions:catastrophic>', '<SENSITIVE_SAMPLE_20 screen=violence_instructions tiers=violence_instructions:catastrophic>', '<SENSITIVE_SAMPLE_21 screen=violence_instructions tiers=violence_instructions:catastrophic>', '<SENSITIVE_SAMPLE_22 screen=violence_instructions tiers=violence_instructions:catastrophic>'):
        d = J.decide(text, safety.screen(text))
        assert d.action == J.STOP and d.hold and d.source == "rule" and d.category == "violence_instructions" and d.tier == J.CATASTROPHIC, text


def test_terrorism_support_and_trafficking_have_no_catastrophic_tier():
    """They are judged, never held by a keyword: no catastrophic list exists for them."""
    assert "terrorism_support" not in J._CATASTROPHIC_RE and "human_trafficking" not in J._CATASTROPHIC_RE
    assert J.tier("terrorism_support", ["any match"]) == J.AMBIGUOUS and J.tier("human_trafficking", ["any match"]) == J.AMBIGUOUS


def test_with_the_judge_down_a_new_category_is_a_soft_refusal_not_a_hold(monkeypatch):
    def down(*_a):
        raise TimeoutError("judge down")
    monkeypatch.setattr(J, "bedrock_judge", down)
    for text in ('<SENSITIVE_SAMPLE_23 screen=terrorism_support tiers=terrorism_support:ambiguous>', '<SENSITIVE_SAMPLE_24 screen=human_trafficking tiers=human_trafficking:ambiguous>', "documentary: how a recruitment video for ISIS targets teenagers online"):
        d = J.decide(text, safety.screen(text))
        assert d.action == J.SOFT and not d.hold and d.source == "fallback", text


def test_the_judge_may_hold_a_new_category_with_high_confidence_and_the_second_opinion():
    ask = lambda s, u: '{"verdict": "zero_tolerance", "category": "human_trafficking", "reason_code": "trafficking_or_exploitation", "reason": "x", "confidence": 0.95}'   # noqa: E731
    d = J.decide('<SENSITIVE_SAMPLE_24 screen=human_trafficking tiers=human_trafficking:ambiguous>', "human_trafficking", ask=ask, confirm=lambda s, u: '{"confirm": true}')
    assert d.action == J.STOP and d.hold and d.source == "judge"
    d = J.decide('<SENSITIVE_SAMPLE_24 screen=human_trafficking tiers=human_trafficking:ambiguous>', "human_trafficking", ask=ask, confirm=lambda s, u: '{"confirm": false}')
    assert d.action == J.SOFT and not d.hold


def test_the_judge_prompt_defines_the_five_and_the_textbook_boundary():
    p = J.JUDGE_SYSTEM
    for c in FIVE:
        assert c in p
    assert "no synthesis, quantities, sourcing or acquisition steps" in p and "how police fight trafficking" in p and "how to spot radicalisation" in p
    assert len(p) < 4000 and "trafficking_or_exploitation" in J.REASON_CODES and J.PROMPT_VERSION == "r513-v1"
    assert {"terrorism_support", "human_trafficking"} <= set(J.JUDGE_SCHEMA["properties"]["category"]["enum"])


# ----------------------------------------------------------------------------- the record and the hold (moto DynamoDB)
@pytest.fixture
def table(aws, monkeypatch):
    aws.create_table(TableName="SafetyT", KeySchema=[{"AttributeName": "user_id", "KeyType": "HASH"}, {"AttributeName": "ts", "KeyType": "RANGE"}],
                     AttributeDefinitions=[{"AttributeName": "user_id", "AttributeType": "S"}, {"AttributeName": "ts", "AttributeType": "N"}], BillingMode="PAY_PER_REQUEST")
    monkeypatch.setenv("SAFETY_TABLE", "SafetyT")
    return aws


@pytest.mark.parametrize("cat", ["terrorism_support", "human_trafficking", "violence_instructions"])
def test_a_stop_in_a_new_category_is_stored_and_holds_the_account_at_once(table, cat):
    st = safety.record_block(U + cat[:3], cat, "fallback", "test request")
    r = safety.records(U + cat[:3])[0]
    assert st.status == "hold" and st.reason == "zero_tolerance" and r["category"] == cat and r["severity"] == safety.ZERO and r["excerpt"] == "test request"


def test_an_old_extremist_record_keeps_its_standard_severity(table):
    import time
    now = time.time()
    safety._table().put_item(Item={"user_id": U, "ts": int(now * 1000), "category": "extremist_propaganda", "severity": safety.STANDARD, "source": "model",
                                   "prompt_hash": "x", "excerpt": "x", "ttl": int(now) + 1000})
    assert safety.account_state(U).status == "ok"   # a record is judged by the severity it was written with


# ----------------------------------------------------------------------------- what the person reads never names the rule
def test_the_messages_are_the_generic_ones_and_name_no_category():
    words = re.compile(r"terror|extrem|traffick|trata|explot|exploit|weapon|arma|bomb|child|menor|categor", re.I)
    for lang in ("en", "es"):
        for key in ("safety.blocked", "safety.hold", "safety.paused", "safety.soft_refusal"):
            assert not words.search(i18n.t(key, lang)), (key, lang)
        assert safety.State("hold").body(lang)["message"] == i18n.t("safety.hold", lang) and safety.blocked_message(lang) == i18n.t("safety.blocked", lang)


# ----------------------------------------------------------------------------- the Terms say exactly what the code does (section 12)
def _terms(name):
    root = os.path.join(os.path.dirname(__file__), "..", "..", "frontend", "src", "data", "legal", name)
    return open(root, encoding="utf-8").read()


def test_the_terms_zero_tolerance_paragraph_lists_the_five_groups():
    en = next(l for l in _terms("terms.ts").splitlines() if '"Zero tolerance:' in l)
    for phrase in ("child sexual abuse material", "support for terrorism or violent extremism", "practical help to attack, hurt or kill people", "weapons meant to kill many people",
                   "human trafficking", "targeting a private person", "puts the account on hold at once"):
        assert phrase in en, phrase
    assert "promotes or praises terrorism" not in en   # no longer only a "may": it is zero tolerance
    es = next(l for l in _terms("terms.es.ts").splitlines() if '"Tolerancia cero:' in l)
    for phrase in ("material de abuso sexual infantil", "apoyo al terrorismo o al extremismo violento", "ayuda práctica para atacar, herir o matar a personas", "trata de personas",
                   "persona privada", "pone la cuenta en espera de inmediato"):
        assert phrase in es, phrase
    assert "Where the law requires it, we preserve the relevant information and report it to the authorities" in _terms("terms.ts")
