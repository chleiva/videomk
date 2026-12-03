"""R417: does the drawing the director named belong to the label written beside it? Offline, deterministic, no model call.

A board item is a drawing plus a label ("draw": "bread" with the label "Tostar semillas" beside it). The drawing is named by the model in plain English; the label is the speaker's own
words. An exact name ("bread" is a library id) never goes through the meaning search, so nothing checked that the two agree: a loaf of bread was drawn for "Tostar semillas" (toast seeds),
a tooth for "Diente de ajo" (garlic clove). A wrong drawing is worse than none, so a drawing that shares nothing with its own label is not drawn: the label is written in a box instead.

The rule (`check`), on the label's content words:
  1. a VERB is not an object: "Tostar semillas" is about seeds, "Cocinar la pasta" about pasta (or the pot: a drawing known by the verb itself, 'cocinar' for the pot, is fine);
  2. the drawing must be known by at least one label word, in any of es/en/de/fr/pt/it (its own id, titles, synonyms and tags, plus the ALIASES table below); a label with no word the
     library or the table knows at all (an abstract word, a number) is left alone: a symbolic drawing for it is the planner's choice;
  3. "X de Y" (X of Y): when only X is the drawing's word and Y is another known thing, the drawing is of X alone and is wrong ("Diente de ajo" is not a tooth).
No label beside the drawing, or no content word in it: nothing to compare, the drawing stays.

Knob: WB_LABEL_GUARD (default on; 0/off/false restores the old behaviour byte for byte).
"""
import os
import re
from typing import Any, Dict, List, Optional, Set, Tuple

from . import retrieval

# Concepts: one line = one thing, its name in es / en / de / fr / pt / it (folded: no accents, lower case). Cooking, food, finance, health and travel nouns boards use. A drawing whose own words
# touch a line is also known by every other word of the line. Words only: the drawing library decides what can be drawn (a concept without a drawing is a library gap, see the miss log).
ALIASES: Tuple[str, ...] = (
    "pan bread brot pain paes pane baguette hogaza loaf",
    "olla pot topf marmite casserole panela pentola cacerola saucepan",
    "sarten frying skillet poele pfanne frigideira padella",
    "queso cheese kase fromage queijo formaggio parmesano parmesan parmigiano",
    "pasta noodles nudeln pates macarrao espagueti spaghetti fideos tallarines",
    "semilla semillas seed seeds samen kern graine graines semente sementes seme semi pinon pinones pinenut sesamo sesame",
    "ajo garlic knoblauch ail alho aglio",
    "cebolla onion zwiebel oignon cebola cipolla",
    "tomate tomato tomaten tomates pomodoro",
    "aceite oil ole huile oleo olio",
    "sal salt salz sel sale",
    "pimienta pepper pfeffer poivre pimenta pepe",
    "azucar sugar zucker sucre acucar zucchero",
    "harina flour mehl farine farinha farina",
    "huevo huevos egg eggs ei eier oeuf oeufs ovo ovos uovo uova",
    "leche milk milch lait leite latte",
    "mantequilla butter butterbrot beurre manteiga burro",
    "carne meat fleisch viande came carne",
    "pescado fish fisch poisson peixe pesce",
    "arroz rice reis riz risotto",
    "fruta fruit obst fruits frutas frutta manzana apple apfel pomme maca mela",
    "verdura verduras vegetable vegetables gemuse legume legumes verdure",
    "albahaca basil basilikum basilic manjericao basilico",
    "agua water wasser eau aqua acqua",
    "vino wine wein vin",
    "cafe coffee kaffee caffe taza cup mug tasse tazza xicara",
    "te tea tee the cha",
    "cocinar cocina cook cooking kochen cuisiner cozinhar cucinare kitchen kuche cuisine",
    "horno oven ofen four forno hornear bake backen",
    "cuchillo knife messer couteau faca coltello",
    "tenedor fork gabel fourchette garfo forchetta cubiertos",
    "plato plate dish teller assiette prato piatto",
    "mortero mortar morser mortier almofariz mortaio",
    "nevera frigorifico fridge refrigerator kuhlschrank frigo geladeira frigorifero",
    "dinero money geld argent dinheiro denaro soldi cash efectivo",
    "moneda coin munze monnaie moeda moneta",
    "billete banknote bill geldschein billet nota banconota",
    "banco bank banque banca",
    "ahorro ahorrar saving savings savings sparen epargne poupanca risparmio hucha piggy",
    "tarjeta card kreditkarte carte cartao carta credit credito",
    "impuesto impuestos tax taxes steuer steuern impot imposto imposta tasse",
    "inversion invertir invest investment investieren investissement investimento",
    "interes interest zins zinsen interet juros interesse porcentaje percent percentage prozent",
    "deuda debt schulden dette divida debito prestamo loan kredit pret emprestimo prestito",
    "factura invoice bill rechnung facture fatura fattura recibo receipt",
    "corazon heart herz coeur coracao cuore",
    "diente tooth zahn dent dente molar dental dentista dentist",
    "medicina medicine medikament medicament medicamento farmaco pastilla pill tablet pildora",
    "medico doctor arzt medecin dottore",
    "hospital hospital krankenhaus hopital ospedale",
    "ejercicio exercise training sport deporte gym pesas dumbbell",
    "sueno sleep schlaf sommeil sonho sonno cama bed bett lit letto dormir",
    "cerebro brain gehirn cerveau cerebro",
    "vacuna vaccine impfstoff vaccin vacina vaccino jeringa syringe spritze seringue seringa siringa",
    "avion airplane plane flugzeug aviao aereo vuelo flight flug vol voo volo",
    "tren train zug treno",
    "coche car auto voiture carro macchina automovil",
    "barco ship boat schiff bateau navio nave",
    "maleta suitcase luggage koffer valise mala valigia equipaje backpack mochila",
    "mapa map karte carte mappa",
    "hotel hotel unterkunft hebergement alojamiento albergo",
    "playa beach strand plage praia spiaggia mar sea meer mer ocean oceano",
    "montana mountain berg montagne montanha montagna",
    "pasaporte passport reisepass passeport passaporto",
    "billete ticket fahrkarte billet bilhete biglietto",
    "reloj clock uhr horloge relogio orologio tiempo time zeit temps tempo",
    "calendario calendar kalender calendrier calendario fecha date",
    "casa house haus maison casa home hogar",
    "libro book buch livre livro",
    "cubo bucket eimer seau balde secchio pail",
    "botella bottle flasche bouteille garrafa bottiglia",
    "cuchara spoon loffel cuillere colher cucchiaio",
    "patata patatas papa papas potato kartoffel pomme terre batata patate",
    "pollo chicken huhn poulet frango",
    "bowl schussel bol tigela ciotola cuenco",
)
_STOPS = set("""de del la las el los al y a en un una unos unas lo e o u
 of the an and or to in on for with at by
 der die das und oder von zu im am ein eine
 le les du des et ou au aux dans pour sur avec
 da do dos das em no na nos nas com para
 di il lo gli dei delle nella nel con per""".split())
_CONNECT = {"de", "del", "of", "di", "du", "von", "da", "do", "d"}
# Verbs boards name an action with (folded; infinitive and the forms a recording uses). A verb names what is DONE, never what to draw.
_VERB_TEXT = """
tostar tuesta tuestan tostado tostada tostados tostadas torrado torrada torrados tostato tostata gerostet toasted toast toasting rosten rotir griller torrar tostare
cocinar cocina cocinas cocinan cocinando cocinamos cook cooks cooking kochen kocht cuisiner cuisine cozinhar cucinare
hervir hierve hervimos boil boils boiling kochen bouillir ferver bollire
freir frie freimos fry frying braten frire fritar friggere
cortar corta cortamos cut cuts cutting schneiden couper cortar tagliare
mezclar mezcla mezclamos mix mixes mixing mischen melanger misturar mescolare
preparar prepara preparamos preparando prepare prepares preparing vorbereiten preparer preparare
hornear hornea hornean bake bakes baking backen cuire assar infornare
machacar machaca machacamos crush crushing mash zerdrucken ecraser esmagar schiacciare
batir bate batimos beat whisk whisking schlagen battre bater sbattere
servir sirve servimos serve serving servieren servir servire
anadir anade anadimos add adding hinzufugen ajouter adicionar aggiungere
pelar pela pelamos peel peeling schalen eplucher descascar sbucciare
lavar lava lavamos wash washing waschen laver lavare
calentar calienta calentamos heat heating warm erhitzen chauffer aquecer scaldare
enfriar enfria cool cooling kuhlen refroidir esfriar raffreddare
ahorrar ahorra ahorramos save saving sparen epargner poupar risparmiare
invertir invierte invertimos invest investing investieren investir
pagar paga pagamos pay paying bezahlen payer pagare
comprar compra compramos buy buying kaufen acheter comprare
vender vende vendemos sell selling verkaufen vendre vendere
gastar gasta gastamos spend spending ausgeben depenser gastare spendere
cobrar cobra charge charging kassieren encaisser cobrar incassare
dormir duerme dormimos sleep sleeping schlafen dormir dormire
correr corre corremos run running laufen courir correre
caminar camina caminamos walk walking gehen marcher caminhar camminare
viajar viaja viajamos travel traveling reisen voyager viaggiare
volar vuela volamos fly flying fliegen voler voar volare
reservar reserva reservamos book booking reserve buchen reserver prenotare
tomar toma tomamos take taking nehmen prendre
beber bebe bebemos drink drinking trinken boire bere
comer come comemos eat eating essen manger comer mangiare
hacer hace hacemos make making machen faire fazer fare
poner pone ponemos put putting setzen mettre pôr mettere
usar usa usamos use using benutzen utiliser usare
""".split()
VERBS: Set[str] = set(_VERB_TEXT)
_NOT_VERBS = {"mujer", "lugar", "azucar", "taller", "hogar", "pulgar", "collar", "cantar", "mar", "pilar", "bazar", "cheddar", "dinner", "diner", "panier", "fromager", "boulanger", "colher", "mulher",
              "mortar", "ginger", "oyster", "poster", "butter", "water", "paper", "pepper", "sugar", "dinner", "summer", "winter", "river", "number", "order", "driver", "teacher", "ladder", "silver", "cover"}
_INFINITIVE = re.compile(r"^[a-z]{3,}(ar|er|ir)$")        # es / pt / it(-are, -ere, -ire folded below) / fr: only for words that are no known noun
_INFINITIVE_IT = re.compile(r"^[a-z]{3,}(are|ere|ire)$")
_cache: Dict[str, Any] = {}


def enabled() -> bool:
    return os.environ.get("WB_LABEL_GUARD", "1").strip().lower() not in ("0", "off", "false", "no")


def _stem(t: str) -> str:
    return retrieval.stem(t)


def _groups() -> List[Set[str]]:
    if "groups" not in _cache:
        _cache["groups"] = [{_stem(w) for w in line.split()} | set(line.split()) for line in ALIASES]
    return _cache["groups"]


def _vocab() -> Set[str]:
    """Every word any drawing is known by (stemmed): what counts as a NOUN the library knows."""
    if "vocab" not in _cache:
        from . import library

        v: Set[str] = set()
        for it in library.index()["items"]:
            v.update(library.keywords(it["id"]))
        _cache["vocab"] = v
    return _cache["vocab"]


def reset() -> None:
    _cache.clear()


def words(label: str) -> List[str]:
    """The label's folded words in order (connectors kept)."""
    return retrieval.fold(label).split()


def is_verb(t: str) -> bool:
    if t in VERBS:
        return True
    if _stem(t) in _vocab() or any(_stem(t) in g for g in _groups()):
        return False                                                  # a word the library or the table knows as a thing
    if t in _NOT_VERBS or t.endswith(("ier", "her", "eur")):
        return False
    return bool(_INFINITIVE.match(t) or _INFINITIVE_IT.match(t)) and len(t) >= 5


def content(label: str) -> Tuple[List[str], List[str], bool]:
    """-> (nouns, verbs, has_connector): the label's content words, a verb kept apart from the things."""
    nouns: List[str] = []
    verbs: List[str] = []
    conn = False
    for t in words(label):
        if t in _CONNECT:
            conn = True
            continue
        if t in _STOPS or t in retrieval._STOP or len(t) < 3:
            continue
        (verbs if is_verb(t) else nouns).append(t)
    return nouns, verbs, conn


def known_by(oid: str, verbs: bool = False) -> Set[str]:
    """The drawing's words (stemmed) and, through ALIASES, the same word in the other languages. With `verbs`: for matching a VERB of the label, which may use the drawing's own words and the
    SOFT lines only ('cook' for the pot), never a thing's line ('toast' is the bread's word as a noun: toasting seeds is not bread)."""
    from . import library

    key = f"k:{oid}:{verbs}"
    if key not in _cache:
        own = set(library.keywords(oid))
        out = set(own)
        for g, line in zip(_groups(), ALIASES):
            if own & g and (not verbs or line.split()[0] in SOFT):
                out |= g
        _cache[key] = out
    return _cache[key]


def _hit(t: str, have: Set[str]) -> bool:
    return _stem(t) in have or t in have or (len(t) > 3 and t.rstrip("s") in have)


# Concepts that are ideas rather than things (a piggy bank for 'interest', a clock for 'time'): they help a drawing MATCH a label but never make a drawing WRONG. Named by the first word of their line.
SOFT = {"ahorro", "inversion", "interes", "deuda", "impuesto", "factura", "reloj", "calendario", "sueno", "ejercicio", "cocinar", "casa", "playa", "montana", "medicina", "dinero", "banco",
        "agua", "tarjeta", "avion", "tren", "coche", "barco", "hotel", "mapa", "billete", "pasaporte"}


def _hard() -> List[Set[str]]:
    if "hard" not in _cache:
        _cache["hard"] = [set(line.split()) for line in ALIASES if line.split()[0] not in SOFT]       # exact words only: a stem would make 'back' a bake (backen)
    return _cache["hard"]


def _thing(t: str) -> bool:
    """A word that names a concrete thing the table knows (a food, an ingredient, a utensil, a body part ...), as opposed to an abstract or unknown word ('rapido', 'nectar', 'vapor') or an idea (SOFT).
    Only such a word can make a drawing WRONG for its label."""
    forms = {t, t.rstrip("s")}
    return any(forms & g for g in _hard())


def check(label: str, oid: str) -> Dict[str, Any]:
    """-> {"ok": bool, "reason": str, "nouns": [...], "verbs": [...]} for a drawing `oid` beside `label`. Never raises (a failure keeps the drawing)."""
    try:
        nouns, verbs, conn = content(label)
        if not nouns and not verbs:
            return {"ok": True, "reason": "no content word", "nouns": nouns, "verbs": verbs}
        have = known_by(oid)
        m_nouns = [t for t in nouns if _hit(t, have)]
        hv = known_by(oid, verbs=True)
        m_verbs = [t for t in verbs if _hit(t, hv)]
        base = {"nouns": nouns, "verbs": verbs}
        if not m_nouns and not m_verbs:
            known = [t for t in nouns + verbs if _thing(t)]
            if known:       # the label names a thing the library or the table knows, and the drawing is none of them (bread for seeds)
                return {"ok": False, "reason": "label names " + ",".join(known) + ", the drawing is another thing", **base}
            return {"ok": True, "reason": "abstract label: a symbolic drawing is allowed", **base}
        if m_nouns and conn:
            lost = [t for t in nouns if t not in m_nouns and _thing(t)]
            ws = words(label)
            first_conn = next((i for i, t in enumerate(ws) if t in _CONNECT), len(ws))
            if lost and all(ws.index(t) < first_conn for t in m_nouns if t in ws) and all(t in ws and ws.index(t) > first_conn for t in lost):
                return {"ok": False, "reason": "only the head of 'X de Y' belongs to the drawing", **base}
        return {"ok": True, "reason": "shares " + ",".join(m_nouns + m_verbs), **base}
    except Exception:       # noqa: BLE001 - when the check cannot run the drawing stays
        return {"ok": True, "reason": "check failed", "nouns": [], "verbs": []}


def fits(label: str, oid: str) -> bool:
    return (not enabled()) or check(label, oid)["ok"]


def min_score() -> float:
    """DRAWING_MIN_SCORE: the lowest search score a drawing found by MEANING may have even when it shares a keyword with what was asked. Default 0.40: among the library's own
    drawings, unrelated pairs have a median cosine 0.33 and a 90th percentile 0.41 (docs/DRAWING_PICKS_R417.md). 0 switches the floor off."""
    try:
        return max(0.0, min(0.9, float(os.environ.get("DRAWING_MIN_SCORE", "0.40"))))
    except ValueError:
        return 0.40
