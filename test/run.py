"""코스닥 업종 18/21: 메인·메인 복사본·v2 를 섞어 표본 늘리기. 묶음(구분값)마다 몇 개 오는지도."""
import subprocess, sys, json, os, random
from collections import Counter, defaultdict
subprocess.run("git fetch -q origin main:refs/remotes/origin/main claude/v2:refs/remotes/origin/claude/v2 && for t in a b; do git worktree add -q --detach /tmp/$t origin/main; done; git worktree add -q --detach /tmp/c origin/claude/v2; echo '## 다른 파일(kis, 업종 조회에 쓰는 것)'; git diff --stat origin/main origin/claude/v2 -- kis/client.py kis/sectorsnap.py kis/__init__.py", shell=True, check=True)
P = """
import kis, json
from kis import sectorsnap as S
c = kis.get_client(); g = c.get; L = []
def get(p, a, *x, **k):
    r = g(p, a, *x, **k); L.append((a['FID_BLNG_CLS_CODE'], len(r[0].get('output2') or []), sum(S.is_industry(z.get('bstp_cls_code') or '', z.get('hts_kor_isnm'), 'KOSDAQ') for z in r[0].get('output2') or []))); return r
c.get = get
for _ in range(5):
    L.clear(); q = c.sector_quotes('KOSDAQ'); print('Q', sum(S.is_industry(x['code'], x['name'], 'KOSDAQ') for x in q), L)
"""
N = {"a": "메인", "b": "메인복사", "c": "v2"}; order = list("abc") * 7; random.seed(1); random.shuffle(order); C = defaultdict(Counter); pat = Counter()
for t in order:
    o = subprocess.run([sys.executable, "-c", P], cwd=f"/tmp/{t}", env={**os.environ, "PYTHONPATH": f"/tmp/{t}"}, capture_output=True, text=True)
    if o.returncode: print("## 실패", N[t], o.stderr[-150:]); continue
    for l in o.stdout.splitlines():
        if l[:2] == "Q ": _, n, d = l.split(" ", 2); C[N[t]][n] += 1; pat[(n, d)] += 1
print("## 업종 수", {k: dict(v) for k, v in C.items()})
for k, v in pat.most_common(12): print("##", v, k)
