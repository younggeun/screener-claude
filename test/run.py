"""코스닥 업종 수가 18/21 로 갈리는 까닭: 같은 조회를 메인·v2 코드로 번갈아 여러 번."""
import subprocess, sys, json, time
subprocess.run("git fetch -q origin main:refs/remotes/origin/main claude/v2:refs/remotes/origin/claude/v2 && git worktree add -q --detach /tmp/a origin/main && git worktree add -q --detach /tmp/b origin/claude/v2", shell=True, check=True)
P = """
import kis, json
from kis import sectorsnap as S
c = kis.get_client(); P = '/uapi/domestic-stock/v1/quotations/inquire-index-category-price'
for _ in range(4):
    q = c.sector_quotes('KOSDAQ'); k = [x['name'] for x in q if S.is_industry(x['code'], x['name'], 'KOSDAQ')]
    print('Q', len(q), len(k), json.dumps(k, ensure_ascii=False))
r = S.sector_rows(c, 'KOSDAQ')['sectors']; print('R', len(r), json.dumps([x['name'] for x in r], ensure_ascii=False))
"""
import os
seen = []
for i in range(3):
    for t in "ab":
        o = subprocess.run([sys.executable, "-c", P], cwd=f"/tmp/{t}", env={**os.environ, "PYTHONPATH": f"/tmp/{t}"}, capture_output=True, text=True)
        for l in o.stdout.splitlines() + o.stderr.splitlines()[-2:]:
            if l[:2] in ("Q ", "R "): seen.append(set(json.loads(l[l.index("["):]))); print("##", "메인" if t == "a" else "v2", l[:l.index("[")], flush=True)
            else: print("## ?", l[:200], flush=True)
al = set().union(*seen); print("## 들쭉날쭉한 업종", {n: sum(n in s for s in seen) for n in sorted(al) if not all(n in s for s in seen)}, "/", len(seen))
