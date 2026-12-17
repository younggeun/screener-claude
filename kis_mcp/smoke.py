"""떠 있는 서버에 실제로 도구를 불러 본다. 결과는 요약만 출력 (Actions 로그 공개 대비).

  MCP_URL=http://127.0.0.1:8080/mcp MCP_TOKEN=... python -m kis_mcp.smoke
"""
from __future__ import annotations

import json
import os
import sys
import time

import requests

URL, TOKEN = os.environ["MCP_URL"], os.environ["MCP_TOKEN"]
H = {"accept": "application/json, text/event-stream", "content-type": "application/json",
     "authorization": f"Bearer {TOKEN}"}


def call(name, args):
    t0 = time.monotonic()
    r = requests.post(URL, headers=H, timeout=60, json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                                         "params": {"name": name, "arguments": args}})
    res = r.json().get("result", {})
    text = res.get("content", [{}])[0].get("text", "")
    return res.get("isError", False), text, time.monotonic() - t0


def main() -> int:
    fails = 0
    cases = [
        ("kis_report", {"code": "000660", "bars": 300}),          # "주식분석해줘" 한 번 (처음 보는 종목)
        ("kis_daily", {"code": "000660", "count": 300}),         # 위에서 받은 일봉 재사용 → 0초여야
        ("kis_price", {"code": "005930"}), ("kis_daily", {"code": "005930", "count": 5}),
        ("kis_index", {"index": "KOSDAQ", "count": 3}), ("kis_investor", {"code": "005930"}),
        ("kis_minute", {"code": "005930"}), ("kis_flow", {"code": "005930"}),
        ("kis_flow_rank", {"who": "inst", "market": "KOSDAQ", "limit": 3}),
        ("kis_fundamentals", {"code": "005930"}), ("kis_news", {"code": "005930", "limit": 3}),
        ("kis_market_calendar", {}), ("kis_global", {}), ("kis_sectors", {"live": True}), ("kis_sectors", {}), ("market_brief", {}),
        ("screener_today", {}), ("screener_stock", {"code": "204620"}), ("screener_changes", {}),
        ("screener_performance", {}), ("kis_analyze", {"code": "005930"}),
        ("kis_analyze", {"code": "247540"}), ("kis_us_price", {"symbol": "AAPL"}),
        ("kis_us_daily", {"symbol": "NVDA", "count": 3}), ("kis_us_analyze", {"symbol": "NVDA"}),
    ]
    for name, args in cases:
        err, text, sec = call(name, args)
        fails += err
        if name.endswith("analyze") and not err:
            j = json.loads(text)
            t = j["technical"]
            summary = (f"market={j['price'].get('market')} close={t.get('close')} tt={t.get('trend_template', {}).get('passed')}/7 "
                       f"atr%={t.get('atr14_pct')} vs={t.get('vs_index', {}).get('index')} "
                       f"flows={(j.get('flows') or {}).get('streak_days')}")
        elif text.startswith("{"):
            summary = "keys=" + ",".join(list(json.loads(text))[:6])
        else:
            lines = text.splitlines()
            summary = f"rows={max(len(lines) - 1, 0)} last={lines[-1][:60] if lines else ''}"
        print(f"{name} {args} ok={not err} sec={sec:.2f} {summary if not err else text[:120]}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
