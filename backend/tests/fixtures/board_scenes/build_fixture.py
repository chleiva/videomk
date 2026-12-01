"""Builds mixed_tides_2min.json (R317): an invented, neutral request (how tides work) whose beat sheet chooses a hand-drawn board for beats 4-5 and 9 of 12. No model: written by hand.
Run from backend/: python tests/fixtures/board_scenes/build_fixture.py"""
import json
import os

N = [
    ("image", "hook: the sea leaves and comes back", "Twice a day the sea walks away from the beach and then comes back again, and almost nobody on the sand stops to ask why."),
    ("stat", "how big the change can be", "In some bays the water rises and falls by sixteen metres, which is taller than a house with five floors on it."),
    ("image", "the moon is the cause", "The answer hangs above us every night, because the moon is quietly pulling on every drop of water in the ocean."),
    ("whiteboard", "draw how the moon pulls the water", "Picture the earth with its ocean, and the moon beside it. Gravity pulls the water towards the moon, so a bulge of water rises on that side."),
    ("whiteboard", "the second bulge and the turning earth", "A second bulge rises on the far side, and as the earth turns once a day, every coast passes through both bulges, high tide then low tide."),
    ("image", "what a coast sees", "From the shore we never see the bulge itself, we only watch the water creep slowly up the harbour wall."),
    ("clip", "atmosphere: waves", "Wave after wave, the sea keeps a rhythm that sailors have trusted for thousands of years."),
    ("image", "the sun also pulls", "The sun plays the same game from much further away, with a pull that is less than half as strong as the moon."),
    ("whiteboard", "draw spring and neap tides", "When the sun, the moon and the earth stand in one line, their pulls add up and we get spring tides, the highest of the month."),
    ("stat", "how often", "That line-up happens about every fourteen days, at each new moon and again at each full moon."),
    ("image", "people who use tides", "Fishing boats, surfers and harbour pilots all plan their day around a small printed table of tides."),
    ("image", "takeaway", "So the next time the beach grows wider, remember that the moon is tugging at the sea, right on time."),
]
S2 = {1: {"image_query": "wide sandy beach at low tide", "alt": "A wide beach at low tide"}, 2: {"value": "16 m", "label": "The biggest tides on earth"},
      3: {"image_query": "full moon over the ocean", "alt": "The moon over the sea"}, 6: {"image_query": "harbour wall at high tide", "alt": "Water at a harbour wall"},
      7: {"clip_query": "ocean waves rolling", "alt": "waves breaking on a shore"}, 8: {"image_query": "sun over calm sea", "alt": "The sun over the sea"},
      10: {"value": "14 days", "label": "From one spring tide to the next"}, 11: {"image_query": "fishing boats in a harbour", "alt": "Fishing boats in a harbour"},
      12: {"image_query": "beach at sunset low tide", "alt": "A beach at sunset"}}
BOARD = {"beats": [
    {"beat": 4, "board": "new", "items": [
        {"id": "t", "write": "Why tides happen", "zone": "top-row", "size": "l", "say": "ocean"},
        {"id": "earth", "draw": "earth_globe", "zone": "left", "size": "l", "say": "moon"},
        {"id": "le", "write": "earth", "near": "earth", "side": "below", "size": "s", "tool": "pen", "say": "beside"},
        {"id": "moon", "draw": "moon", "zone": "right", "size": "l", "say": "Gravity"},
        {"id": "lm", "write": "moon", "near": "moon", "side": "below", "size": "s", "tool": "pen", "say": "pulls"},
        {"id": "pull", "connect": "arrow", "from": "earth", "to": "moon", "color": "blue", "say": "towards"},
        {"id": "bulge", "write": "bulge of water", "zone": "centre", "size": "m", "ink": "blue", "say": "bulge"},
        {"id": "u", "mark": "underline", "on": "bulge", "color": "red", "say": "rises"}]},
    {"beat": 5, "board": "same", "items": [
        {"id": "far", "write": "second bulge", "zone": "bottom-left", "size": "m", "ink": "blue", "say": "far"},
        {"id": "turn", "write": "1 turn = 1 day", "zone": "bottom", "size": "m", "say": "day"},
        {"id": "sea", "draw": "sea_waves", "zone": "bottom-right", "size": "m", "say": "coast"},
        {"id": "hl", "write": "high, then low", "near": "sea", "side": "above", "size": "s", "tool": "pen", "say": "low"},
        {"id": "c", "mark": "circle", "on": "turn", "color": "red", "say": "tide"}]},
    {"beat": 9, "board": "new", "items": [
        {"id": "t", "write": "Spring tides", "zone": "top-row", "size": "l", "say": "earth"},
        {"id": "sun", "draw": "sun", "zone": "left", "size": "l", "say": "line"},
        {"id": "moon", "draw": "moon", "zone": "centre", "size": "m", "say": "pulls"},
        {"id": "earth", "draw": "earth_globe", "zone": "right", "size": "l", "say": "add"},
        {"id": "a1", "connect": "arrow", "from": "sun", "to": "moon", "color": "orange", "say": "up"},
        {"id": "a2", "connect": "arrow", "from": "moon", "to": "earth", "color": "blue", "say": "get"},
        {"id": "hi", "write": "highest tides", "zone": "bottom-row", "size": "l", "ink": "blue", "say": "highest"},
        {"id": "u", "mark": "double_underline", "on": "hi", "color": "red", "say": "month"}]},
]}
VOICES = [{"id": "narrator"}]
s1 = {"legit": True, "title": "Why the sea comes and goes", "description": "How the moon and the sun move the oceans twice a day. A short explainer about tides.", "mood": "calm", "theme": "midnight",
      "voices": VOICES, "sources_used": [],
      "beats": [{"narration": n, "scene_type": t, "intent": i} for t, i, n in N]}
s2 = {"beats": [{"n": n, "scene_type": N[n - 1][0], "props": p} for n, p in sorted(S2.items())]}
fx = {"request": {"prompt": "How tides work", "minutes": 2.0, "options": {"aspect": "16:9"}},
      "notes": "Tides are the rise and fall of sea levels caused by the gravity of the moon and the sun and the rotation of the earth. The largest tidal range, about 16 metres, is in a bay. "
               "Spring tides happen about every 14 days, at new moon and full moon. The pull of the sun on the tides is a little less than half that of the moon.",
      "s1": [s1], "s2": [s2], "board": BOARD}
json.dump(fx, open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "mixed_tides_2min.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("words", sum(len(n.split()) for _, _, n in N), "beats", len(N))
