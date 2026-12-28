"""Diagnóstico (28-dic-2026, 2.ª vuelta): dónde publica TPEx las tasas de referencia diarias de los bonos del gobierno."""
import os, re, requests
UA = {"User-Agent": "Mozilla/5.0 (brujula-de-mercado)"}
os.makedirs("diagnostico", exist_ok=True)
out = []
def p(*a):
    s = " ".join(str(x) for x in a); print(s); out.append(s)
def ver(u, n=500):
    try:
        r = requests.get(u, headers=UA, timeout=40)
        p("URL", u, r.status_code, r.headers.get("content-type"), len(r.content))
        return r
    except Exception as e:
        p("URL", u, e)
for pag in ["https://www.tpex.org.tw/web/bond/tradeinfo/govbond/GovBondMonthly.php?l=en-us",
            "https://www.tpex.org.tw/en-us/bond/info/statistics/benchmark.html",
            "https://www.tpex.org.tw/zh-tw/bond/info/statistics/benchmark.html",
            "https://www.tpex.org.tw/en-us/bond/info/market/ebts-cb/quote.html"]:
    r = ver(pag)
    if r is not None and r.ok:
        for h in sorted(set(re.findall(r'(?:href|src|url)\s*[:=]\s*["\']([^"\']+)["\']', r.text)))[:80]:
            if re.search(r"(?i)bench|govbond|yield|rate|殖利|指標|\.js|api|result|download|xls|csv", h):
                p("   LINK", h)
        for m in re.findall(r"(?i)[\"'](/[\w/.-]*(?:bench|yield|rate|result)[\w/.?=&-]*)[\"']", r.text)[:30]:
            p("   RUTA", m)
for u in ["https://www.tpex.org.tw/www/zh-tw/bond/benchmarkRate?date=2026/12/24&response=json",
          "https://www.tpex.org.tw/www/en-us/bond/benchmarkRate?date=2026/12/24&response=json",
          "https://www.tpex.org.tw/www/zh-tw/bond/govBondBenchmark?date=2026/12/24&response=json",
          "https://www.tpex.org.tw/web/bond/tradeinfo/govbond/GovBondBenchmark_result.php?l=en-us&d=115/12/24",
          "https://www.tpex.org.tw/storage/bond_zone/tradeinfo/govbond/2026/202612/GovBond.20261224.xls"]:
    r = ver(u)
    if r is not None:
        p("   ", r.text[:400].replace("\n", " "))
open("diagnostico/taiwan.txt", "w").write("\n".join(out))
