"""R542: the random board contents of the property sweep (shared by tests/test_sketch_overlap_r542.py and the measuring script). Pure data, seeded: the same seed gives the same board."""
import os
import random
from typing import Any, Dict, List, Tuple

os.environ.setdefault("WHITEBOARD_DIR", os.path.join(os.path.dirname(__file__), "fixtures", "whiteboard"))

# board sizes in board units, by the shape of the content box (BOARD_K 1.5 over the design-unit boxes of docs/SKETCHBOARD_LAYOUT_R434.md; cast boards are smaller)
SIZES: Dict[str, Tuple[float, float]] = {"16:9": (2700.0, 1500.0), "16:9 cast": (2250.0, 1450.0), "9:16": (1450.0, 1750.0), "4:5": (1400.0, 1500.0), "9:16 cast": (1400.0, 900.0)}
DRAWS = ("sun", "plant_sprout", "piggy_bank")
ZONES = ("top-left", "top", "top-right", "left", "centre", "right", "bottom-left", "bottom", "bottom-right")
SPANS = ("top-row", "middle-row", "bottom-row", "left-col", "right-col", "left-wide", "right-wide", "left-low", "right-low", "upper", "lower")
TEXTS = {
    "es": ["Oprah 2000", "4 millones $", "Antes", "Año 1", "ARN mensajero", "Ventas del primer año", "Cuatro millones de dólares", "Camiseta", "Más de 2000 tiendas", "Spanx", "Éxito"],
    "en": ["Oprah 2000", "4 million $", "Before", "Year 1", "Messenger RNA", "First year sales", "Four million dollars", "T-shirt", "Over 2000 stores", "Spanx", "Success"],
    "ja": ["オプラ 2000", "400万ドル", "以前", "1年目", "メッセンジャーRNA", "初年度の売上", "四百万ドル", "シャツ", "2000店舗以上", "スパンクス", "成功"],
    "zh": ["奥普拉 2000", "四百万美元", "之前", "第一年", "信使核糖核酸", "第一年销售额", "四百万美元", "T恤", "超过2000家门店", "斯潘克斯", "成功"],
    "ko": ["오프라 2000", "400만 달러", "이전", "1년차", "메신저 RNA", "첫해 매출", "사백만 달러", "티셔츠", "2000개 이상 매장", "스팽스", "성공"],
}


def random_items(seed: int, lang: str = "es") -> List[Dict[str, Any]]:
    rng = random.Random(seed * 7919 + len(lang))
    words = TEXTS[lang]
    items: List[Dict[str, Any]] = [{"id": "title", "write": rng.choice(words), "zone": rng.choice(("top", "top", "top-left", "top-row")), "size": rng.choice(("m", "l", "xl"))}]
    free = list(ZONES)
    rng.shuffle(free)

    def zone() -> str:
        if rng.random() < 0.15:
            return rng.choice(SPANS)
        return free.pop() if free else rng.choice(ZONES)

    ids = ["title"]
    for k in range(rng.randint(2, 6)):
        kind = rng.choice(("draw", "draw", "write", "write", "write", "chart", "near_write", "near_draw"))
        iid = f"i{k}"
        if kind == "draw":
            items.append({"id": iid, "draw": rng.choice(DRAWS), "zone": zone(), "size": rng.choice(("s", "m", "l", "xl"))})
        elif kind == "write":
            text = rng.choice(words) if rng.random() < 0.7 else "\n".join(rng.choice(words) for _ in range(2))
            items.append({"id": iid, "write": text, "zone": zone(), "size": rng.choice(("s", "m", "l", "xl"))})
        elif kind == "chart":
            n = rng.randint(2, 4)
            items.append({"id": iid, "chart": rng.choice(("bars", "bars", "line")), "values": [float(rng.randint(0, 9)) for _ in range(n)] + [1.0], "labels": [rng.choice(words) for _ in range(n + 1)], "zone": zone()})
        elif kind == "near_write":
            items.append({"id": iid, "write": rng.choice(words), "near": rng.choice(ids), "side": rng.choice(("below", "above", "left", "right")), "size": rng.choice(("xs", "s", "m"))})
        else:
            items.append({"id": iid, "draw": rng.choice(DRAWS), "near": rng.choice(ids), "side": rng.choice(("below", "above", "left", "right")), "size": rng.choice(("xs", "s"))})
        ids.append(iid)
    solid = [it["id"] for it in items]
    for k in range(rng.randint(0, 3)):
        items.append({"id": f"m{k}", "mark": rng.choice(("underline", "tick", "circle", "box", "cross", "double_underline")), "on": rng.choice(solid), "side": rng.choice(("left", "right"))})
    if len(solid) > 2 and rng.random() < 0.4:
        a, b = rng.sample(solid, 2)
        items.append({"id": "arrow", "connect": "arrow", "from": a, "to": b})
    # a chart's values must stay positive for the sanitizer, and `near` items may not point at a chart's own label: keep as drawn
    return items
