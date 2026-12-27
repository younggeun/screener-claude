// 네이버 현재가 (키 없음). quote(코드들, 차례, 앞의 몇 개가 급한가) → Map(코드 → {day, open(장이 열렸나), o, h, l, c, prev(전일 종가)})
// 여러 종목을 쉼표로 한 번에 묻고, 답에 없는 종목만 하나씩 다시 묻는다. 모양이 이상한 답은 버린다 (틀린 값으로 울리지 않게).
const URL_ = "https://polling.finance.naver.com/api/realtime/domestic/stock/";
const BATCH = 20, ONES = 10, SLOW = 4;   // 하나씩은 한 번에 10개까지(급하지 않은 종목이 그중 4개): 무료 요금제는 한 번 돌 때 바깥 요청 50번

const num = (s) => (s === null || s === undefined || s === "" ? NaN : Number(String(s).replace(/,/g, "")));

export function parse(x) {
  const c = num(x.closePrice), o = num(x.openPrice), h = num(x.highPrice), l = num(x.lowPrice), rate = num(x.fluctuationsRatio), diff = Math.abs(num(x.compareToPreviousClosePrice));
  if (![c, o, h, l].every((v) => v > 0) || h < l || c > h || c < l || !(rate > -100)) return null;
  // 전일 종가: 오른 폭의 부호를 못 믿으므로 등락률과 맞는 쪽을 고른다
  const about = c / (1 + rate / 100), prev = Number.isFinite(diff) ? [c - diff, c + diff].find((p) => Math.abs(p / about - 1) < 0.0005) : Math.round(about);
  const day = String(x.localTradedAt || "").slice(0, 10);
  if (!(prev > 0) || !/^\d{4}-\d\d-\d\d$/.test(day)) return null;
  return { day, open: x.marketStatus === "OPEN", o, h, l, c, prev };
}

// 많이 남으면 n 개씩 돌아가며
function some(list, n, turn) {
  const at = list.length ? (turn * n) % list.length : 0;
  return [...list.slice(at), ...list.slice(0, at)].slice(0, n);
}

export async function quote(codes, turn = 0, first = codes.length, go = fetch) {
  const got = new Map();
  const ask = async (list) => {
    try {
      const r = await go(URL_ + list.join(","), { headers: { "user-agent": "Mozilla/5.0" }, signal: AbortSignal.timeout(8000) });
      if (!r.ok) return;
      for (const x of (await r.json()).datas || []) { const q = list.includes(x.itemCode) && parse(x); if (q) got.set(x.itemCode, q); }
    } catch { /* 못 받은 종목은 빈 채로 두면 watcher 가 안다 */ }
  };
  const parts = [];
  for (let i = 0; i < codes.length; i += BATCH) parts.push(codes.slice(i, i + BATCH));
  await Promise.all(parts.map(ask));
  if (codes.length > 1) {
    const left = (a, b) => codes.slice(a, b).filter((c) => !got.has(c)), fast = left(0, first), slow = left(first);
    const n = Math.min(slow.length, Math.max(SLOW, ONES - fast.length));
    await Promise.all([...some(fast, ONES - n, turn), ...some(slow, n, turn)].map((c) => ask([c])));
  }
  return got;
}
