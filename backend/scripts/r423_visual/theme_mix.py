import collections
import sys
sys.path.insert(0, '/private/tmp/claude-501/-Users-chleiva-code-videomk/d19b0e3e-ca88-5b4b-b8d2-dfc97f1d79f0/scratchpad/visual_quality_r423/tools')
import audit_plans as A

c = collections.Counter()
loops = collections.Counter()
for pid, f, p in A.load():
    bg = p.get('background') or {}
    c[(p.get('theme'), bg.get('style'), bg.get('palette'), bg.get('mode'))] += 1
    loops[bg.get('loop')] += 1
    print(pid, p.get('theme'), p.get('mood'), bg.get('style'), bg.get('palette'), bg.get('loop'), '|', p['title'][:40])
print(c.most_common())
print(loops)
