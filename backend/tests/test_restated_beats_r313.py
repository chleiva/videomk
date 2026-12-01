"""R313: the same hand-off said twice at a section boundary (QA video 433ca549, an 8-minute Spanish whiteboard; docs/RESTATED_BEATS_2026-12-01.md).
Sections of a long video are written side by side, each told only the outline, so the section that ends and the section that starts both wrote the hand-off, each with a board of the same picture.
No model: an invented script (tides) with the same shape, plus every saved plan in the repository as a check that nothing else is ever dropped."""
import copy
import glob
import json
import logging
import os

from engine import dup_beats as db
from engine.v3 import prompts as P, stages

HERE = os.path.dirname(__file__)

END_OF_TWO = "Pero hay un problema: si la Luna solo está en el cielo, ¿cómo mueve el agua del mar? Falta ver la fuerza que las une."
START_OF_THREE = "Pero hay un problema: el agua no tiene manos para empujar. Solo una fuerza invisible puede moverla. Entonces, ¿cómo tira la Luna del mar?"


def beat(text, **kw):
    return {"narration": text, **kw}


SCRIPT = [
    beat("Cada día el mar sube y baja dos veces, y nadie lo empuja. Es una de las máquinas más puntuales del planeta.", chapter="Qué son las mareas"),
    beat("Un marinero de cualquier puerto lo sabe: la hora de la pleamar cambia un poco cada día."),
    beat("La Luna da una vuelta a la Tierra en casi un mes, y esa vuelta marca el ritmo del agua."),
    beat(END_OF_TWO),
    beat(START_OF_THREE, chapter="La fuerza de la gravedad"),
    beat("La solución se llama gravedad. Toda masa atrae a las demás, y la Luna atrae al océano."),
    beat("El lado del mar más cercano a la Luna recibe el tirón más fuerte, y se levanta."),
]


def texts(beats):
    return [b["narration"] for b in beats]


def test_the_closing_hand_off_goes_and_the_opening_one_stays_with_its_chapter():
    out, drops = db.drop_restated_openers(copy.deepcopy(SCRIPT))
    assert len(out) == len(SCRIPT) - 1
    assert END_OF_TWO not in texts(out) and START_OF_THREE in texts(out)
    assert [d["index"] for d in drops] == [3] and drops[0]["of"] == 4 and drops[0]["boundary"] is True and drops[0]["kept"] == "second"
    assert [b.get("chapter") for b in out].count(None) == len(out) - 2                            # both chapter titles are still there
    assert out[3]["chapter"] == "La fuerza de la gravedad"


def test_inside_a_section_the_second_goes():
    beats = [beat("Primero mira el cielo despejado: la Luna sale por el este cada noche, un poco más tarde."),
             beat("Primero mira el cielo despejado: la Luna tarda casi una hora más en salir cada noche, siempre por el este."),
             beat("Con esa regla ya puedes calcular cuándo habrá marea alta en tu playa.")]
    out, drops = db.drop_restated_openers(beats)
    assert len(out) == 2 and out[0] is beats[0] and out[1] is beats[2]
    assert drops[0]["kept"] == "first" and drops[0]["boundary"] is False


def test_when_the_earlier_section_would_be_left_empty_the_second_goes():
    beats = [beat(END_OF_TWO, chapter="Qué son las mareas"), beat(START_OF_THREE, chapter="La fuerza de la gravedad"), beat("La solución se llama gravedad. Toda masa atrae a las demás.")]
    out, drops = db.drop_restated_openers(beats)
    assert len(out) == 2 and out[0]["narration"] == END_OF_TWO and out[0]["chapter"] == "Qué son las mareas"
    assert drops[0]["kept"] == "first"
    assert out[1]["narration"].startswith("La solución")


def test_a_parallel_list_is_not_a_repeat():
    beats = [beat("Esta es la primera regla. Si la luna es llena, las mareas son más fuertes y se llaman vivas."),
             beat("Comprueba el calendario lunar de tu ciudad antes de salir a pescar o a pasear por la orilla."),
             beat("Esta es la segunda regla. Si la luna es nueva, las mareas también son más fuertes y se llaman vivas.")]
    assert db.drop_restated_openers(beats)[1] == []


def test_a_short_opener_or_other_content_is_left_alone():
    assert db.drop_restated_openers([beat("Por ejemplo, el puerto de Bilbao sube más de cuatro metros en una marea viva."),
                                     beat("Por ejemplo, en el Mediterráneo apenas se nota la diferencia entre la marea alta y la baja.")])[1] == []
    assert db.drop_restated_openers([beat("Pero hay un problema: la sal. El agua de mar corroe casi todos los metales con rapidez."),
                                     beat("Pero hay un problema: las olas. Los ingenieros tienen que medir la altura de cada temporal cuidadosamente.")])[1] == []


def test_two_speakers_answering_each_other_are_never_touched():
    a = beat(END_OF_TWO, speaker="fox")
    b = beat(START_OF_THREE, speaker="owl", chapter="La fuerza de la gravedad")
    assert db.drop_restated_openers([beat("Hola a todos y bienvenidos al programa de hoy sobre el mar.", speaker="fox"), a, b])[1] == []


def test_a_pause_between_does_not_hide_the_repeat_and_four_beats_back_is_too_far():
    pause = {"narration": "", "silent": True}
    out, drops = db.drop_restated_openers([beat(END_OF_TWO), pause, beat(START_OF_THREE, chapter="Capítulo")])
    assert len(drops) == 1
    far = [beat(END_OF_TWO)] + [beat(f"Una frase distinta número {n} que habla de algo completamente diferente al principio.") for n in range(4)] + [beat(START_OF_THREE, chapter="X")]
    assert db.drop_restated_openers(far)[1] == []


def test_assemble_drops_it_logs_it_and_counts_it(caplog):
    caplog.set_level(logging.WARNING)
    run = stages.Run(calls=stages.Calls(None, stages.Ledger()), case=P.Case(), minutes=3.0)
    raw = [{**b, "scene": {"type": "title", "props": {"title": "Mareas"}}} for b in copy.deepcopy(SCRIPT)]
    plan, warns, _ = stages.assemble(run, {"title": "T", "voices": {"narrator": {}}}, raw, 3.0)
    assert len(plan["beats"]) == len(SCRIPT) - 1 and END_OF_TWO not in [b["narration"] for b in plan["beats"]]
    assert any("V3_RESTATED_BEAT_DROPPED beat=4 restates beat=5" in r.getMessage() for r in caplog.records)
    assert run.calls.ledger.events == {"v3_restated_beat_dropped": 1}
    assert any("opens like beat 5" in w for w in warns)


def _saved_plans():
    out = []
    for path in glob.glob(os.path.join(HERE, "fixtures", "**", "*.json"), recursive=True):
        try:
            with open(path, encoding="utf-8") as f:
                o = json.load(f)
        except Exception:   # noqa: BLE001
            continue
        beats = o.get("beats") if isinstance(o, dict) else None
        if isinstance(beats, list) and beats and isinstance(beats[0], dict) and "narration" in beats[0]:
            out.append((os.path.relpath(path, HERE), beats))
    return out


def test_no_saved_plan_in_the_repository_loses_a_beat():
    plans = _saved_plans()
    assert len(plans) >= 15
    assert [(n, d) for n, b in plans for d in [db.drop_restated_openers(b)[1]] if d] == []
