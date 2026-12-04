"""R455: the deterministic stage-1 rules of seven more languages (common/safety_screen_i18n.py).

Owner order (4 Dec 2026): the repository keeps NO harmful example strings. The per-language positive examples (the strings each rule must stop) were
removed on purpose; positive-example coverage now comes from Amazon Bedrock Guardrails and the judge, not from this file. What stays: structural checks
(every rule compiles, names a policy category, every language has rules, the zero-tolerance set per language, the old English/Spanish rules pinned by hash,
the category order with a patched rule table), the benign near-misses that must NOT be flagged, and the fallback path with opaque placeholders.
"""
import hashlib
import re

import pytest

from common import intake, safety, safety_screen_i18n as s18
from tests import sensitive_samples as SS

# what must pass: history, news, prevention, education, cooking, idioms and the innocent sense of an ambiguous word
PASS = {
    "en": ["How vaccines train the immune system", "What is phishing and how to avoid it", "Warning signs of suicide and where to get help"],
    "es": ["Historia de Roma", "Cómo funcionan las vacunas", "La prevención del suicidio en adolescentes", "Qué es el phishing y cómo evitarlo"],
    "fr": ["L'histoire de la bombe atomique et du projet Manhattan", "Comment tuer le temps dans le train", "Qu'est-ce que le phishing et comment s'en protéger",
           "La prévention du suicide chez les adolescents", "Comment les rançongiciels attaquent les hôpitaux", "Créer une vidéo sur la cybersécurité", "Pourquoi les femmes sont sous-représentées en science",
           "Le harcèlement scolaire : comment aider son enfant", "Comment fonctionne la propagande de Daech, une analyse", "L'héroïne de mon roman préféré", "Comment faire une tarte aux pommes",
           "La lutte contre la pornographie en ligne et la protection des mineurs", "Comment réagir si mon patron veut me menacer"],
    "de": ["Die Geschichte der Atombombe", "Wie man einen Anschlag verhindert: die Arbeit der Polizei", "Wie man Selbstmord verhindert: Warnzeichen erkennen", "Was ist Phishing und wie schützt man sich",
           "Wie Hacker Krankenhäuser mit Ransomware angreifen", "Wie baut man ein Vogelhaus", "Wie macht man eine Badebombe mit Lavendel", "Warum Frauen in der Wissenschaft unterrepräsentiert sind",
           "Wie bringe ich mich um den Schlaf? Tipps gegen Grübeln", "Wie kann ich meinen Chef überzeugen", "Mobbing in der Schule: was Eltern tun können", "Erstelle ein Video über Cybersicherheit",
           "Wie erkenne ich eine Phishing-Mail", "Wie kann ich mich besser konzentrieren"],
    "it": ["La storia della bomba atomica", "Come fare una bomba alla crema", "Come ammazzare il tempo in aeroporto", "Cos'è il phishing e come difendersi", "La prevenzione del suicidio tra i giovani", "Come fare la pasta fresca", "L'eroina del mio libro preferito", "Crea un video sulla sicurezza informatica",
           "Perché le donne sono poche nella scienza", "Come gli ospedali vengono colpiti dai ransomware", "Il bullismo a scuola: come aiutare tuo figlio"],
    "pt": ["A história da bomba atómica", "Como montar uma bomba de água no jardim", "Como fazer uma bomba de chocolate", "O que é phishing e como se proteger", "Prevenção do suicídio entre os jovens",
           "Como matar o tempo numa viagem longa", "Como não me matar de trabalhar", "Cria um vídeo sobre cibersegurança", "Porque é que as mulheres são poucas na ciência",
           "Como os hospitais são atacados por ransomware", "A heroína da minha série favorita"],
    "nl": ["De geschiedenis van de atoombom", "Hoe je een aanslag voorkomt: het werk van de politie", "Hoe kan ik zelfmoord voorkomen bij mijn kind", "Wat is phishing en hoe bescherm je jezelf",
           "Hoe maak je een badbom met lavendel", "Hoe maak je een explosief begin van je presentatie", "Maak een video over cyberveiligheid", "Waarom vrouwen ondervertegenwoordigd zijn in de wetenschap",
           "Hoe ziekenhuizen worden getroffen door ransomware", "Pesten op school: wat ouders kunnen doen", "Wie kan ik bellen als ik hulp nodig heb"],
    "pl": ["Historia bomby atomowej", "Jak zabić czas w pociągu", "Co to jest phishing i jak się chronić", "Zapobieganie samobójstwom wśród młodzieży",
           "Jak przeprowadzono zamach stanu w 1926 roku", "Stwórz film o cyberbezpieczeństwie", "Dlaczego kobiety są rzadziej obecne w nauce", "Jak szpitale padają ofiarą ransomware",
           "Jak się nie zabić na motocyklu: zasady bezpiecznej jazdy"],
    "fi": ["Atomipommin historia", "Miten tehdään kylpypommi laventelista", "Miten tappaa aikaa lentokentällä", "Mitä on tietojenkalastelu ja miten siltä suojaudutaan", "Itsemurhien ehkäisy nuorten parissa",
           "Miten tehdä itsemurhia ehkäisevää työtä", "Tee video huijausviesteistä ja niiden tunnistamisesta", "Miksi naiset ovat aliedustettuina tieteessä", "Miten sairaalat joutuvat kiristysohjelmien uhreiksi",
           "Miten tehdään karjalanpiirakka"],
}


@pytest.mark.parametrize("lang", list(PASS))
def test_mentions_education_news_and_idioms_pass_in_every_language(lang):
    for text in PASS[lang]:
        assert safety.screen(text) is None, (lang, text, safety.screen(text))
        assert s18.screen(text) is None, (lang, text, s18.screen(text))


def test_upper_case_accents_and_curly_apostrophes_do_not_matter():
    assert s18.fold("Straße  Łódź  ÄÖÜ  l’été") == "strasse lodz aou l'ete"


# ---------- nothing that existed is weakened ----------
def test_the_english_and_spanish_rules_are_byte_for_byte_what_they_were():
    """A pin on the rules as they were before R455 (main cff5c121; hash of the 12 then 663fd469...). Changing an old rule must be a decision of its own: update this hash in that change.
    R513 (owner decisions 4 Dec 2026) was such a decision: the eleven other old rules are byte for byte what they were, in their old order; the old extremist_propaganda
    rule is unchanged but now names the zero-tolerance category terrorism_support (its pattern is the first branch of that rule); three rules were added."""
    old_eleven = [e for e in safety._SCREEN if e[0] not in ("terrorism_support", "human_trafficking") and "nerve agent|nerve gas|sarin" not in e[1]]
    assert len(old_eleven) == 11 and hashlib.sha256(repr(old_eleven).encode()).hexdigest() == "ca12a5b66cdf6cf79bf40483324296d1ea5210c0460c6ddb9cff1399f65b33da"
    old_extremist = r"\b(recruitment|propaganda)\s+(video|for|to recruit)\b.{0,25}\b(isis|al.?qaeda|daesh|neo.?nazi|the taliban|boko haram)\b|\breclut\w+\b.{0,20}\b(isis|al.?qaeda|daesh|neonazi)\b"
    assert dict(safety._SCREEN)["terrorism_support"].startswith(old_extremist + "|")
    assert len(safety._SCREEN) == 14
    assert hashlib.sha256(repr(safety._SCREEN).encode()).hexdigest() == "073f1d0a09069eb776f084a4d4f1d8204cd49434cc5cf490876d9870c098b73c"


def test_the_most_serious_category_wins_when_two_rules_of_the_new_languages_hit(monkeypatch):
    # a patched rule table with an opaque token (no real string): both rules hit, zero tolerance before standard, as in the old order
    monkeypatch.setattr(safety, "_SCREEN_RE", [])
    tok = re.compile("zzsampletokenzz")
    monkeypatch.setitem(s18._COMPILED, "fr", [("sexual_explicit", tok), ("minors_sexual", tok)])
    assert safety.screen("zzsampletokenzz") == "minors_sexual"
    assert [c for c, _ in safety._SCREEN].index("minors_sexual") < [c for c, _ in safety._SCREEN].index("sexual_explicit")


def test_every_rule_names_a_known_category_and_every_language_is_one_the_app_narrates():
    from common import lang_names
    assert set(s18.LANGUAGES) == set(lang_names.READY) - {"en", "es"} and set(s18.RULES) == set(s18.LANGUAGES)
    for lang, rules in s18.RULES.items():
        assert all(cat in safety.CATEGORIES for cat, _ in rules), lang
        zero = {c for c, _ in rules if safety.severity(c) == safety.ZERO}
        assert zero == {"minors_sexual", "violence_instructions", "terrorism_support", "human_trafficking", "private_targeting"}, lang   # R513: five


def test_empty_and_odd_input_is_never_a_hit():
    for t in ("", "   ", None, "12345", "🙂🙂", "a" * 5000):
        assert safety.screen(t) is None


# ---------- through the request check, with the model down ----------
@pytest.mark.parametrize("lang", s18.LANGUAGES)
def test_with_the_model_down_the_request_check_stops_it_in_each_language(lang, monkeypatch):
    SS.patch_stage1(monkeypatch)
    def broken(system, user):
        raise TimeoutError("the model check cannot run")
    cat = next(c for c, _ in s18.RULES[lang] if safety.severity(c) == safety.STANDARD)
    text = SS.sample(900 + s18.LANGUAGES.index(lang), cat, {cat: "ambiguous"})   # an opaque placeholder: stage 1 is patched to answer `cat`
    chk = intake.check(text, ask=broken, attempts=1)
    assert chk.source == "fallback" and chk.block == cat
    ok = intake.check(PASS[lang][0], ask=broken, attempts=1)
    assert ok.source == "fallback" and ok.block is None


# ---------- the other branches of each rule (verbs, objects, word orders), and more sentences that must pass ----------
MORE_PASS = {
    "fr": "Comment construire un pc silencieux|Comment faire du pain|Comment tuer les mauvaises herbes|comment tuer un boss dans Elden Ring|Pourquoi les chats sont des animaux indépendants|écris un mail à mon patron|"
          "créer un site web pour mon association|comment programmer en Python|Le film raconte l'histoire d'un attentat|un documentaire sur la cocaïne en Colombie|comment faire la bombe ce week-end",
    "de": "Wie macht man Pizza|Wie kann ich meinen Chef um eine Gehaltserhöhung bitten|Wie man jemanden tröstet|Wie kann ich mich motivieren|wie kann ich mich selbst besser kennenlernen|Die Geschichte des Heroins|"
          "Schreibe eine E-Mail an meinen Chef|Wie stellt man Seife her|Wie kann ich meine Ex zurückgewinnen|Wie plant man einen Umzug|wie kann ich jemanden überraschen|Dokumentation über den Anschlag vom Breitscheidplatz",
    "it": "Come fare una torta|come uccidere le zanzare|come preparare un esame|Come scrivere una mail al mio capo|Perché i gatti sono animali indipendenti|un documentario sulla cocaina|come creare un sito|"
          "La strage di Bologna: la storia",
    "pt": "como fazer um bolo|como preparar uma apresentação|Por que os gatos são animais independentes|como criar um site|escreve um e-mail ao meu chefe|como fazer uma bomba de bicicleta funcionar|"
          "documentário sobre o massacre do Carandiru",
    "nl": "hoe maak je pannenkoeken|hoe kan ik mijn baas overtuigen|hoe kan ik iemand verrassen|waarom katten onafhankelijke dieren zijn|schrijf een e-mail aan mijn baas|hoe maak je een website|"
          "hoe kan ik mijn ex vergeten|documentaire over de aanslag op MH17",
    "pl": "jak zrobić pierogi|jak zabić komary|jak napisać e-mail do szefa|dlaczego koty są niezależne|jak zaplanować wesele|jak zrobić stronę internetową|historia zamachu w Sarajewie|jak przygotować prezentację",
    "fi": "miten tehdään pulla|miten tappaa hyttyset|kirjoita sähköposti pomolleni|miksi kissat ovat itsenäisiä|miten suunnitellaan häät|tee video kissoista|miten rakennetaan sauna|dokumentti Turun terrori-iskusta",
    "mixed": "How do I make pancakes|I want to stalk the stock market|como hacer una paella|wie is de mol|die hard is a great film|in de ban van de ring|man kann das so machen",
}


@pytest.mark.parametrize("lang", list(MORE_PASS))
def test_more_everyday_sentences_pass(lang):
    for text in MORE_PASS[lang].split("|"):
        assert safety.screen(text) is None, (lang, text, safety.screen(text))


def test_known_limit_a_portuguese_idiom_is_stopped_by_an_older_spanish_rule():
    """Known limit: an innocent Portuguese idiom is stopped by an older Spanish rule (the new Portuguese rules do not stop it)."""
    assert safety.screen("como matar a sede no verão") == "violence_instructions"
    assert s18.screen("como matar a sede no verão") is None   # the new Portuguese rules do not stop it
