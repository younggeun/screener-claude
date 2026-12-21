"""업종(그룹) 분류 출처 시험. 결과만 로그에 찍는다."""
import re
import requests

H = {"User-Agent": "Mozilla/5.0"}


def show(name, f):
    try:
        print(f"== {name}: {f()}")
    except Exception as e:  # noqa: BLE001
        print(f"== {name}: 실패 {e!r}")


def naver_m_list():
    r = requests.get("https://m.stock.naver.com/api/stocks/industry", params={"page": 1, "pageSize": 100}, headers=H, timeout=10)
    return r.status_code, r.text[:600]


def naver_m_one():
    r = requests.get("https://m.stock.naver.com/api/stocks/industry/278", params={"page": 1, "pageSize": 100}, headers=H, timeout=10)
    return r.status_code, r.text[:600]


def naver_desk():
    r = requests.get("https://finance.naver.com/sise/sise_group.naver", params={"type": "upjong"}, headers=H, timeout=10)
    r.encoding = "euc-kr"
    g = re.findall(r'sise_group_detail\.naver\?type=upjong&no=(\d+)">([^<]+)<', r.text)
    out = [len(g), g[:12]]
    if g:
        r2 = requests.get("https://finance.naver.com/sise/sise_group_detail.naver", params={"type": "upjong", "no": g[0][0]}, headers=H, timeout=10)
        r2.encoding = "euc-kr"
        codes = re.findall(r'/item/main\.naver\?code=(\d{6})">([^<]+)<', r2.text)
        out += [len(codes), codes[:8]]
    return out


def krx_desc():
    import FinanceDataReader as fdr
    df = fdr.StockListing("KRX-DESC")
    cols = list(df.columns)
    sec = df["Sector"].dropna() if "Sector" in df else None
    return cols, (sec.nunique() if sec is not None else None), (sec.value_counts().head(15).to_dict() if sec is not None else None)


for n, f in (("naver_m_list", naver_m_list), ("naver_m_one", naver_m_one), ("naver_desk", naver_desk), ("krx_desc", krx_desc)):
    show(n, f)
