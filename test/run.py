"""한투 공개 종목 파일(kospi/kosdaq_code.mst)에서 상장일 자리 찾기. 로그인·토큰 없음."""
import io, re, time, zipfile, requests
from collections import Counter
KNOW = {"005930": "19750611", "000660": "19961226", "035720": "19991111"}
for m, tail in (("kospi", 228), ("kosdaq", 222)):
    t = time.time(); b = requests.get(f"https://new.real.download.dws.co.kr/common/master/{m}_code.mst.zip", timeout=30).content
    z = zipfile.ZipFile(io.BytesIO(b)); L = [x.rstrip(b"\r") for x in z.read(z.namelist()[0]).split(b"\n") if x.strip()]
    print("##", m, len(b), len(L), Counter(len(x) for x in L), round(time.time() - t, 1), "초")
    R = {x[:9].decode().strip(): x[-tail:] for x in L}
    for c, d in KNOW.items():
        if c in R: print("##", c, "뒤쪽 위치", [i.start() for i in re.finditer(d.encode(), R[c])], R[c][:0])
    pos = Counter(i for r in R.values() for i in range(len(r) - 7) if re.fullmatch(rb"(19[5-9]\d|20[0-2]\d)(0[1-9]|1[0-2])([0-2]\d|3[01])", r[i:i + 8]))
    print("## 날짜로 보이는 자리", pos.most_common(4)); p = pos.most_common(1)[0][0]
    for c in ("005930", "0091L0", "476830", "035890", "068790", "004380", "271160", "0220W0", "0126Z0", "0158J0", "298000", "217590", "279570", "264450"):
        if c in R: print("##", c, R[c][p:p + 8])
