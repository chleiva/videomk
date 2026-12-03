"""How many beats of the saved no-upload plans name a place that the bundled Natural Earth data resolves offline (country, first-level area or populated place), and how many of those got a map."""
import re
import sys
import collections

sys.path.insert(0, '/Users/chleiva/code/videomk/.claude/worktrees/agent-a77c5b773c5994d7f/backend/lambdas')
sys.path.insert(0, '/Users/chleiva/code/videomk/.claude/worktrees/agent-a77c5b773c5994d7f/backend/scripts')
sys.path.insert(0, '/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/visual_quality_r423/tools')
import audit_plans as A  # noqa: E402
from engine.scenes.elements import _resolve as R  # noqa: E402

STOP = {"The", "A", "An", "In", "On", "At", "It", "He", "She", "They", "This", "That", "These", "Those", "And", "But", "So", "Then", "When", "While", "After", "Before", "Its", "His", "Her", "We", "You", "I", "Of", "For", "With", "By", "As", "If", "From", "To"}
cache = {}


def place(tok):
    if tok in cache:
        return cache[tok]
    r = None
    for role in ("shape", "point"):
        try:
            e = R.resolve_offline(tok, role)
            r = (role, e.get("t") if isinstance(e, dict) else None)
            break
        except Exception:  # noqa: BLE001
            continue
    cache[tok] = r
    return r


def cands(text):
    words = re.findall(r"[A-Z][\w'\-]+(?:\s+(?:of\s+)?[A-Z][\w'\-]+){0,2}", text)
    out = []
    for w in words:
        parts = w.split()
        if parts[0] in STOP and len(parts) == 1:
            continue
        out.append(w)
        if len(parts) > 1:
            out.append(parts[0])
            out.append(parts[-1])
    return [w for w in out if w not in STOP]


def main():
    tot = 0
    with_place = 0
    with_place_map = 0
    maps = 0
    kinds = collections.Counter()
    ex = []
    for pid, f, p in A.load():
        if p.get('language', 'en') != 'en':
            continue
        for b in p['beats']:
            t = b['scene']['type']
            tot += 1
            if t == 'map':
                maps += 1
            found = []
            for w in cands(b.get('narration', '')):
                r = place(w)
                if r:
                    found.append((w, r))
            if found:
                with_place += 1
                kinds[t] += 1
                if t != 'map' and len(ex) < 12:
                    ex.append((pid, t, [x[0] for x in found][:3]))
    print('english plans only: beats', tot, 'beats naming a resolvable place', with_place, 'maps', maps)
    print('scene types of beats that name a place:', dict(kinds.most_common()))
    for e in ex:
        print(e)


main()
