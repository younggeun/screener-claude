"""시험: 네이버 새 매매동향 페이지가 부르는 자료 주소 보기. 조회만."""
import subprocess, sys
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "playwright"], check=True)
from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    b = pw.chromium.launch(channel="chrome"); p = b.new_page(); seen = set()
    def got(r):
        u = r.url
        if "naver.com" in u and "json" in r.headers.get("content-type", "") and u not in seen:
            seen.add(u)
            try: t = r.text()
            except Exception: t = ""
            if any(w in u.lower() for w in ("trend", "invest", "trader", "deal")): print("##", r.status, u[:230], len(t), t[:350].replace("\n", " "))
    p.on("response", got)
    p.goto("https://stock.naver.com/market/stock/kr/trend/trader", wait_until="domcontentloaded", timeout=30000); p.wait_for_timeout(4000)
    print("## 글", " ".join(p.inner_text("body").split())[:900])
    for w in ("시간별", "시간대별", "일별", "선물"):
        l = p.get_by_text(w, exact=True)
        if l.count():
            print("## 누름", w)
            try: l.first.click(timeout=3000); p.wait_for_timeout(2500)
            except Exception as e: print("## 못 누름", type(e).__name__)
    print("## 글2", " ".join(p.inner_text("body").split())[300:1300]); b.close()
