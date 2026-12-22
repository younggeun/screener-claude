# 청산 비교 보고서용 데이터: gh-pages 의 돌파 장부(bf+bx) → 규칙별 요약, 국면별, 월별 누적 R
import json, sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2]))
import pandas as pd
from tools import bo_stats as S
OUT = pathlib.Path(sys.argv[1])
code = pathlib.Path(__file__).read_text()
t = S.load_exits('origin/gh-pages')
ex = S.exits_report(t)
order = ["choch", "card", "main", "time", "ma", "fix2r"]
short = {"main": "본 규칙", "ma": "추세선 따라가기", "choch": "저점 따라가기만", "card": "지금 카드 (10일선)",
         "fix2r": "2R 고정·20일", "time": "본 규칙+시간 손절"}
desc = {"main": "+1.5R 절반 익절·본전 손절 → 나머지 스윙 저점 따라가기", "ma": "본 규칙에서 따라가기만 10/20일선",
        "choch": "절반 익절 없이 손절 또는 스윙 저점 이탈", "card": "손절 또는 종가 10일선 이탈",
        "fix2r": "손절 또는 +2R, 최대 20일", "time": "본 규칙 + 10일 안에 +1R 못 가면 정리"}
summary, regime = [], []
for s, d in ex["sets"].items():
    for r in order:
        x = d[r]
        summary.append({"set": s, "rule": r, "name": short[r], "how": desc[r], "n": x["n"], "avgR": x["avgR"],
                        "early": x["early"], "late": x["late"], "pnl": x["pnl"], "win": x["win"],
                        "avg_win": x["avg_win"], "avg_loss": x["avg_loss"], "pf": x["pf"], "big3r": x["big3r"], "hold": x["hold"]})
    for g, v in d["by_regime"].items():
        for r in order:
            regime.append({"set": s, "regime": g, "n": v["n"], "rule": r, "name": short[r], "avgR": v[r]})
tt = S.dedupe(t)
tt = tt[tt["risk_pct"].notna() & (tt["risk_pct"].astype(str) != "")]
p = tt[tt["status"].isin(["C", "P", "W", "N"]) & (tt["dropped"] == 0)].sort_values("date")
p["month"] = p["date"].astype(str).str[:7]
cum = []
acc = {r: 0.0 for r in order}
for m, g in p.groupby("month"):
    for r in order:
        acc[r] += pd.to_numeric(g[f"{r}_R"], errors="coerce").sum()
        cum.append({"month": m, "rule": r, "name": short[r], "cumR": round(acc[r], 2), "trades": len(g)})
meta = [{"label": "make.py", "value": code, "type": "code", "lang": "python"},
        {"label": "Input", "value": "gh-pages ledger/bf + ledger/bx (돌파 장부, 청산 비교)"},
        {"label": "기간", "value": f"{ex['period'][0]} ~ {ex['period'][1]}, 앞/뒤 나눔 {ex['split']}"}]
for name, rows in (("summary", summary), ("regime", regime), ("cum", cum)):
    (OUT / f"{name}.json").write_text(json.dumps({"rows": rows, "meta": meta}, ensure_ascii=False))
print(len(summary), len(regime), len(cum), ex["period"], ex["split"], len(p))
