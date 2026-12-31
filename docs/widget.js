/* 아이폰 큰 위젯 (Scriptable). 폰에는 widget.html 의 짧은 코드만 붙여 넣고, 그 코드가 이 파일을 받아 돌린다: 여기를 고치면 폰에서 할 일 없이 바뀐다.
   BASE = 이 파일을 받은 사이트 주소. 공개 자료만 읽는다 (오늘 수급·스캔 결과·공모주 일정). MY 는 안 넣는다.
   색: 빨강·파랑은 오름·내림(산 것·판 것)에만, 국면은 네 칸 눈금과 초록(공격)·주황(주의·방어), 나머지는 먹색·회색. 밝게·어둡게는 아이폰 설정을 따른다. */
const REAL = 'https://screener-claude.pages.dev', TEST = BASE !== REAL;
const MARKET = TEST ? BASE + '/live/flow.json' : 'https://screener-alert.screener-83c803.workers.dev/v1/market';
const two = (a, b, x = 1, y = 1) => Color.dynamic(new Color(a, x), new Color(b, y));
const BG = two('#FFFFFF', '#1C1D22'), INK = two('#191F28', '#F2F4F6'), MUTE = two('#4E5968', '#B0B8C1'), FAINT = two('#8B95A1', '#7E8794'), RULE = two('#191F28', '#FFFFFF', 0.11, 0.17);
const STATE = { 공격: ['#1F7A43', '#5CC587'], 주의: ['#C26A00', '#F0A645'], 방어: ['#C26A00', '#F0A645'] };   // 사이트 첫 화면과 같은 색: 들어가도 됨 초록, 조심·쉬기 주황
const UP = two('#F04452', '#F6626B'), DN = two('#3182F6', '#4D94FF'), PIC = { up: '#F04452', dn: '#3182F6' };   // 그림은 밝기에 따라 못 바꿔서 두 화면에 다 맞는 색 하나로
const BIG = 22, MID = 13, SM = 11, bold = (n) => Font.semiboldSystemFont(n), med = (n) => Font.mediumSystemFont(n), reg = (n) => Font.systemFont(n);
const tone = (x) => (x < 0 ? DN : x > 0 ? UP : INK), sg = (x) => (x < 0 ? '−' : x > 0 ? '+' : '');
const nf = (x, d = 0) => { const [a, b] = Math.abs(x).toFixed(d).split('.'); return (x < 0 ? '−' : '') + a.replace(/\B(?=(\d{3})+$)/g, ',') + (b ? '.' + b : ''); };
const pct = (x) => sg(+x.toFixed(1)) + Math.abs(x).toFixed(1) + '%', eok = (v) => { const a = Math.abs(v); return sg(v) + (a >= 1e4 ? (a / 1e4).toFixed(2) + '조' : nf(a)); };
const md = (s) => `${+s.slice(5, 7)}/${+s.slice(8, 10)}`, seoul = new Date(Date.now() + 9 * 36e5).toISOString(), today = seoul.slice(0, 10), mins = (t) => +t.slice(0, 2) * 60 + +t.slice(3, 5);

/* 못 받으면 지난번에 받아 둔 것을 쓴다 (기준 시각이 함께 보여서 오래된 것인지 알 수 있다) */
const fm = FileManager.local(), keep = (n) => fm.joinPath(fm.documentsDirectory(), `gukjang-${TEST ? 'test-' : ''}${n}.json`);
async function get(name, url, slim) {
  try {
    const r = new Request(url); r.timeoutInterval = 12; r.headers = { Origin: BASE };
    const x = await r.loadJSON(); if (r.response && r.response.statusCode >= 400) throw 0;
    const v = slim(x); if (!v) throw 0; fm.writeString(keep(name), JSON.stringify(v)); return v;
  } catch (e) { try { return JSON.parse(fm.readString(keep(name))); } catch (e2) { return null; } }
}
const [M, P, I] = await Promise.all([
  get('market', MARKET, (x) => x.m && x.t.length > 1 && x),
  (async () => { const d = await get('dates', BASE + '/dates.json', (x) => x.length && x.slice(0, 1)); return d && get('report', `${BASE}/reports/${d[0]}.json`, (x) => ({ date: x.date, regime: x.regime, picks: x.picks.map((p) => [p.name, p.code, p.close, p.change_pct]) })); })(),
  get('ipo', BASE + '/cal/latest.json', (x) => ({ ipo: x.ipo || [] })),
]);

/* 7일 안의 청약·상장, 가까운 것부터 */
const left = (d) => Math.round((Date.parse(d) - Date.parse(today)) / 864e5), near = (d) => (left(d) === 0 ? '오늘' : left(d) === 1 ? '내일' : md(d));
const ipo = ((I && I.ipo) || []).flatMap((x) => {
  const won = x[4] ? nf(x[4]) + (x[5] && !x[6] ? '~' + nf(x[5]) : '') + '원' : '', out = [];
  if (left(x[1]) >= 0 && left(x[0]) <= 7) out.push([Math.max(0, left(x[0])), x[2], won, left(x[1]) === 0 ? '오늘 청약 마감' : left(x[0]) < 0 ? '오늘 청약' : near(x[0]) + ' 청약']);
  if (x[8] && left(x[8]) >= 0 && left(x[8]) <= 7) out.push([left(x[8]), x[2], won, near(x[8]) + ' 상장']);
  return out;
}).sort((a, b) => a[0] - b[0]);

const scr = Device.screenSize(), sw = Math.min(scr.width, scr.height), WW = parseInt(Device.systemVersion()) >= 26 ? Math.floor(Math.min(sw * 0.9, sw - 39)) : sw >= 428 ? 364 : sw >= 414 ? 360 : sw >= 390 ? 338 : sw >= 375 ? 329 : 292;   // iOS 26 부터 더 넓다 (393 폰에서 354, 12/31 캡처로 잼). 조금 틀려도 사이 간격이 늘 뿐 오른쪽 끝은 맞는다
const PAD = 16, W = WW - PAD * 2, GAP = 18, COL = (W - GAP) / 2, SPH = sw < 390 ? 22 : 28;
const w = new ListWidget(); w.backgroundColor = BG; w.setPadding(PAD, PAD, PAD, PAD); w.url = BASE + '/';
const row = (to, h, link) => { const s = to.addStack(); s.layoutHorizontally(); s.centerAlignContent(); if (h) s.size = new Size(0, h); if (link) s.url = BASE + '/' + link; return s; };
const say = (to, t, font, color) => { const x = to.addText(String(t)); x.font = font; x.textColor = color; x.lineLimit = 1; x.minimumScaleFactor = 0.8; return x; };
const cell = (to, wd, h) => { const s = to.addStack(); s.layoutHorizontally(); s.centerAlignContent(); s.size = new Size(wd, h); return s; };
const line = () => { w.addSpacer(); const s = row(w, 1); s.backgroundColor = RULE; s.addSpacer(); w.addSpacer(); };

function spark(m) {
  const v = m.ix, all = v.concat(m.pre), a = Math.min(...all), b = Math.max(...all), y = (x) => 2 + ((b - x) / (b - a || 1)) * (SPH - 4), x = (i) => (Math.min(930, mins(M.t[i])) - 540) / 390 * COL;
  const c = new DrawContext(); c.size = new Size(COL, SPH); c.opaque = false; c.respectScreenScale = true;
  const p0 = new Path(); for (let i = 0; i < COL; i += 6) { p0.move(new Point(i, y(m.pre))); p0.addLine(new Point(Math.min(COL, i + 3), y(m.pre))); }
  c.addPath(p0); c.setStrokeColor(new Color('#8B95A1', 0.6)); c.setLineWidth(1); c.strokePath();
  const p = new Path(); p.addLines(v.map((q, i) => new Point(x(i), y(q)))); c.addPath(p); c.setStrokeColor(new Color(v.at(-1) < m.pre ? PIC.dn : PIC.up)); c.setLineWidth(1.8); c.strokePath();
  return c.getImage();
}

const head = row(w, 14); say(head, '국장 스캔', bold(SM), FAINT); head.addSpacer();
const when = M ? `${md(M.date)} ${M.at >= '15:30' ? '마감' : M.at} 기준` : P ? `${md(P.date)} 마감 기준` : '';
say(head, (TEST ? '가상 자료 · ' : '') + when, bold(SM), FAINT); w.addSpacer(7);

if (!M && !P) { w.addSpacer(); say(w, '자료를 못 받았어요', bold(MID), INK); w.addSpacer(3); say(w, '잠시 뒤 저절로 다시 받아요', reg(SM), FAINT); w.addSpacer(); }
else {
  const K = [['KOSPI', '코스피'], ['KOSDAQ', '코스닥']], top = w.addStack(); top.layoutHorizontally(); top.topAlignContent();
  K.forEach(([k, name], n) => {
    if (n) top.addSpacer();
    const m = M && M.m[k], g = P && P.regime && P.regime[k], ix = m ? m.ix.at(-1) : g && g.close, b = top.addStack(); b.layoutVertically(); b.url = `${BASE}/#${k}`;
    const a = cell(b, COL, 16); say(a, name, bold(MID), INK); a.addSpacer();
    if (g) { const z = STATE[g.state] || ['#4E5968', '#B0B8C1'], on = two(...z), off = two(...z, 0.26, 0.34); for (let i = 1; i <= 4; i++) { const u = a.addStack(); u.size = new Size(7, 4); u.cornerRadius = 2; u.backgroundColor = g.size * 4 >= i - 0.01 ? on : off; a.addSpacer(i < 4 ? 2 : 5); } say(a, g.state, bold(SM), on); }
    const c = cell(b, COL, 28); say(c, ix ? nf(ix, ix < 1000 ? 2 : 0) : '-', bold(BIG), INK); c.addSpacer(); if (m) { const r = (ix / m.pre - 1) * 100; say(c, pct(r), bold(MID), tone(r)); }
    if (m) { b.addSpacer(2); const s = b.addImage(spark(m)); s.imageSize = new Size(COL, SPH); }
  });
  w.addSpacer(8);
  if (M) {
    const NW = 44, CW = (W - NW) / 3, tr = (h, link, first, cells) => { const r = row(w, h, link); const f = cell(r, NW, h); say(f, first[0], first[1], first[2]); f.addSpacer(); r.addSpacer(); cells.forEach(([t, font, color]) => { const q = cell(r, CW, h); q.addSpacer(); say(q, t, font, color); }); };
    tr(15, '', ['억원', reg(SM), FAINT], ['외국인', '기관', '개인'].map((t) => [t, reg(SM), FAINT]));
    K.forEach(([k, name]) => tr(22, '#' + k, [name, reg(MID), MUTE], ['f', 'o', 'p'].map((z) => { const v = M.m[k].spot[z].at(-1); return [eok(v), med(MID), tone(v)]; })));
  } else say(w, '오늘 수급은 장이 열리면 나와요', reg(SM), FAINT);
  line();
  const L = (P && P.picks) || [], h1 = row(w, 18, '#pick'); say(h1, `오늘 픽 ${L.length}`, bold(MID), INK); h1.addSpacer(); if (P) say(h1, `${md(P.date)} 저녁에 뽑음`, bold(SM), FAINT);
  const S = L.slice(0, 4), H = 25;
  if (!S.length) { const r = row(w, H); say(r, P ? '조건에 맞는 종목이 없어요' : '자료를 못 받았어요', reg(MID), MUTE); r.addSpacer(); }
  else if (ipo.length) for (let i = 0; i < S.length; i += 2) {
    const r = row(w, H); [S[i], S[i + 1]].forEach((p, n) => { if (n) r.addSpacer(); const q = cell(r, COL, H); if (!p) { q.addSpacer(); return; } q.url = `${BASE}/#pick-${p[1]}`; say(q, p[0], reg(MID), INK); q.addSpacer(); say(q, pct(p[3]), med(MID), tone(p[3])); });
  } else S.forEach((p) => { const r = row(w, H, '#pick-' + p[1]); say(r, p[0], reg(MID), INK); r.addSpacer(); say(r, nf(p[2]), med(MID), INK); const q = cell(r, 56, H); q.addSpacer(); say(q, pct(p[3]), med(MID), tone(p[3])); });
  if (ipo.length) {
    line();
    const h2 = row(w, 18, '#ipo'); say(h2, `공모주${ipo.length > 1 ? ' ' + ipo.length : ''}`, bold(MID), INK); h2.addSpacer(); say(h2, '7일 안', bold(SM), FAINT);
    const [, n, won, what] = ipo[0], r = row(w, 22, '#ipo'); say(r, n, reg(MID), INK); r.addSpacer(); r.addSpacer(6); say(r, won, reg(MID), FAINT); r.addSpacer(8); say(r, what, med(MID), INK);
  }
}
const day = new Date(Date.now() + 9 * 36e5).getUTCDay(), hm = mins(seoul.slice(11, 16)), live = day > 0 && day < 6 && hm >= 535 && hm < 960;
w.refreshAfterDate = new Date(Date.now() + (live ? 5 : 30) * 6e4);       // 부탁일 뿐, 실제로 언제 바꿀지는 아이폰이 정한다
if (config.runsInWidget && config.widgetFamily !== 'large') { const s = new ListWidget(); s.backgroundColor = BG; const t = s.addText('큰 크기로 추가해 주세요'); t.font = bold(MID); t.textColor = INK; Script.setWidget(s); }
else { Script.setWidget(w); if (!config.runsInWidget) await w.presentLarge(); }
