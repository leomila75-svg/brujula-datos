"""Diagnóstico 3: historia de P/E adelantado (MSCI en Wayback, FactSet 2016-2017),
TES de Colombia (SUAMECA, datos.gov.co, CNBC) y bonos de emergentes."""
import io, json, re, time, datetime as dt, os
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests, urllib3

urllib3.disable_warnings()
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/126 Safari/537.36"}
T = (10, 40)
PROBES = {}


def probe(name):
    def deco(fn):
        PROBES[name] = fn
        return fn
    return deco


def get(url, **kw):
    h = dict(UA); h.update(kw.pop("headers", {}))
    return requests.get(url, headers=h, timeout=kw.pop("timeout", T), **kw)


def safe(fn, *a):
    try:
        return fn(*a)
    except Exception as e:  # noqa
        return {"error": f"{type(e).__name__}: {e}"[:300]}


def pdf_text(content, pages=3):
    from pypdf import PdfReader
    rd = PdfReader(io.BytesIO(content))
    return "\n".join((p.extract_text() or "") for p in rd.pages[:pages])


def cdx(url, extra=""):
    q = ("http://web.archive.org/cdx/search/cdx?url=" + url + "&fl=timestamp,original,statuscode,mimetype"
         "&output=json" + extra)
    r = get(q, timeout=(10, 90))
    return r.json()[1:] if r.status_code == 200 and r.text.strip() else []


def wb(ts, url):
    return get(f"https://web.archive.org/web/{ts}id_/{url}", timeout=(10, 60))


# ----------------------------------------------------------- MSCI: cobertura en Wayback
MSCI = {
    "EM": ["c0db0a48-01f2-4ba9-ad01-226fd5678111", "255599/msci-emerging-markets-index-usd-net.pdf",
           "255599/msci-emerging-markets-index-net.pdf"],
    "China": ["e67c4c7b-b016-4e59-a460-b42574cde2e6", "255599/msci-china-index-usd-net.pdf"],
    "Colombia": ["6386f1c9-ab47-4185-8196-4f0d0ab3d3cc"],
    "EMU": ["7395c222-b136-4372-baa7-a4480d7d003c", "df026570-503f-4787-963b-128ac34010b7",
            "255599/msci-emu-index-net.pdf", "255599/msci-emu-index.pdf"],
    "ACWI": ["a71b65b5-d0ea-4b5c-a709-24b1213bc3c5", "aad764ed-657c-4399-8be0-89320ad12547",
             "8d97d244-4685-4200-a24c-3e2942e3adeb", "255599/msci-acwi-net.pdf"],
    "USA": ["255599/msci-usa-index-net.pdf", "255599/msci-usa-net.pdf", "255599/msci-usa-index-usd-net.pdf"],
}


@probe("msci_wayback")
def _():
    out = {}
    jobs = []
    for idx, paths in MSCI.items():
        for p in paths:
            for host in ("msci.com", "support.msci.com", "app2.msci.com"):
                jobs.append((idx, host + "/documents/10199/" + p))
    res = {}
    with ThreadPoolExecutor(8) as ex:
        futs = {ex.submit(safe, cdx, u, "&filter=statuscode:200"): (i, u) for i, u in jobs}
        for f in as_completed(futs):
            res[futs[f]] = f.result()
    for idx in MSCI:
        months, by_url, firsts = set(), {}, {}
        for (i, u), rows in res.items():
            if i != idx or not isinstance(rows, list):
                continue
            mm = {r[0][:6] for r in rows if "pdf" in r[3] or r[3] in ("application/octet-stream", "unk")}
            if mm:
                by_url[u] = len(mm)
                firsts[u] = min(rows)[0]
            months |= mm
        sm = sorted(months)
        yrs = {}
        for m in sm:
            yrs[m[:4]] = yrs.get(m[:4], 0) + 1
        out[idx] = {"meses": len(sm), "desde": sm[0] if sm else None, "por_anio": yrs, "por_url": by_url,
                    "primeros": firsts}
    # leer la captura más antigua de EM y de EMU para validar el formato
    def leer(idx):
        cands = [(r[0], u) for (i, u), rows in res.items() if i == idx and isinstance(rows, list)
                 for r in rows if "pdf" in r[3]]
        if not cands:
            return None
        ts, u = min(cands)
        rr = wb(ts, "https://" + u if not u.startswith("http") else u)
        txt = pdf_text(rr.content, 2) if b"%PDF" in rr.content[:10] else ""
        m = re.search(r"FUNDAMENTALS\s*\(([A-Z]{3} \d{2}, \d{4})\)", txt)
        rows = re.findall(r"^\s*(\d+\.\d+|na)\s+(\d+\.\d+|na)\s+(\d+\.\d+|na)\s+(\d+\.\d+|na)\s*$", txt, re.M)
        i = txt.find("FUNDAMENTALS")
        return {"ts": ts, "url": u, "fecha": m.group(1) if m else None, "filas": rows[:3],
                "trozo": txt[i:i + 260] if i >= 0 else txt[:200]}
    for idx in ("EM", "EMU", "China", "Colombia"):
        out["muestra_" + idx] = safe(leer, idx)
    return out


@probe("msci_usa_nombres")
def _():
    rows = cdx("msci.com/documents/10199/255599/msci-usa", "&matchType=prefix&collapse=urlkey&limit=400")
    return sorted({r[1].split("255599/")[-1] for r in rows})[:60]


# ----------------------------------------------------------- FactSet 2016-2017
@probe("factset_archivo")
def _():
    out = {}
    rows = cdx("factset.com/websitefiles/PDFs/earningsinsight/earningsinsight_",
               "&matchType=prefix&filter=statuscode:200&from=2016&to=2017&collapse=urlkey&limit=2000")
    names = sorted({r[1].split("earningsinsight/")[-1] for r in rows})
    out["websitefiles_n"] = len(names)
    out["websitefiles_muestra"] = names[:6] + names[-6:]
    rows2 = cdx("insight.factset.com/hubfs/Resources%20Section/Research%20Desk/Earnings%20Insight/",
                "&matchType=prefix&filter=statuscode:200&from=2016&to=2019&collapse=urlkey&limit=2000")
    names2 = sorted({r[1].split("Insight/")[-1] for r in rows2})
    out["hubfs_n"] = len(names2)
    out["hubfs_muestra"] = names2[:6] + names2[-6:]
    # Leer un informe de noviembre de 2016
    pick = None
    for r in rows:
        if re.search(r"_11\.(1[0-9]|2[0-9])\.16", r[1]):
            pick = r; break
    if not pick and rows:
        pick = rows[len(rows) // 2]
    if pick:
        rr = wb(pick[0], pick[1])
        txt = pdf_text(rr.content, 8) if b"%PDF" in rr.content[:10] else rr.text[:300]
        i = txt.find("P/E ratio")
        out["lectura"] = {"url": pick[1], "ts": pick[0], "bytes": len(rr.content),
                          "pe": re.findall(r"forward 12-month P/E ratio[^.]{0,90}?(\d+\.\d)", txt)[:3],
                          "trozo": txt[max(0, i - 200):i + 250]}
    # ¿sirve el enlace directo de hubfs para 2017?
    for dd in ("070717", "111717"):
        u = ("https://insight.factset.com/hubfs/Resources%20Section/Research%20Desk/Earnings%20Insight/"
             f"EarningsInsight_{dd}.pdf")
        out["directo_" + dd] = safe(lambda x: get(x, timeout=(8, 25)).status_code, u)
    return out


# ----------------------------------------------------------- TES
SUA = "https://suameca.banrep.gov.co/estadisticas-economicas-back/rest/estadisticaEconomicaRestService/"


@probe("suameca_sin_verificar")
def _():
    out = {}
    for name, u in {
        "info_640001": SUA + "consultaInformacionSerie?idSerie=640001",
        "info_853": SUA + "consultaInformacionSerie?idSerie=853",
        "datos_640001": SUA + "consultaDatosSerie?idSerie=640001",
    }.items():
        def one(url):
            r = get(url, verify=False, headers={"Accept": "application/json"})
            txt = r.text
            info = {"status": r.status_code, "ctype": r.headers.get("content-type"), "bytes": len(r.content),
                    "head": txt[:1200]}
            try:
                js = r.json()
                info["tipo"] = type(js).__name__
                if isinstance(js, list) and js:
                    info["claves0"] = list(js[0].keys()) if isinstance(js[0], dict) else str(js[0])[:200]
                    info["n"] = len(js)
                elif isinstance(js, dict):
                    info["claves"] = list(js.keys())
            except Exception:
                pass
            return info
        out[name] = safe(one, u)
    # cadena de certificados
    out["cert"] = safe(lambda: str(requests.get("https://suameca.banrep.gov.co", timeout=T)).strip())
    return out


@probe("datos_gov_tes")
def _():
    out = {}
    for q in ("tasa cero cupon", "TES", "curva cero cupon", "títulos de tesorería"):
        u = ("https://api.us.socrata.com/api/catalog/v1?domains=www.datos.gov.co&limit=8&q=" +
             requests.utils.quote(q))
        def one(url):
            js = get(url).json()
            return [{"id": x["resource"]["id"], "nombre": x["resource"]["name"][:90],
                     "actualizado": x["resource"].get("data_updated_at")} for x in js.get("results", [])]
        out[q] = safe(one, u)
    return out


@probe("cnbc_buscar")
def _():
    out = {}
    for pref in ("colombia", "COLCAP", "CO10Y"):
        u = f"https://symlookup.cnbc.com/symservice/symlookup.do?prefix={pref}&partnerid=20064&pgok=1&pgsize=40"
        def one(url):
            r = get(url)
            try:
                return [{k: x.get(k) for k in ("symbolName", "companyName", "exchangeName", "symbolType")}
                        for x in r.json()][:40]
            except Exception:
                return {"status": r.status_code, "head": r.text[:300]}
        out[pref] = safe(one, u)
    syms = ["COL10Y-CO", "CO10YT", "CO10Y", "COLOM10Y", "KR10Y-KR", "TW10Y-TW", "IN10Y-IN", "MX10Y-MX",
            "ZA10Y-ZA", "ID10Y-ID", "CN10Y-CN", "BR10Y-BR", ".COLCAP", "COLCAP-CO", "MCHI", "COLO"]
    u = ("https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol?symbols=" + "%7C".join(syms) +
         "&requestMethod=itv&noform=1&partnerId=2&fund=1&exthrs=1&output=json&events=1")
    def q(url):
        js = get(url).json()
        return [{k: x.get(k) for k in ("symbol", "name", "last", "code")}
                for x in js["FormattedQuoteResult"]["FormattedQuote"]]
    out["cotizaciones"] = safe(q, u)
    hist = {}
    for s in ["IN10Y-IN", "MX10Y-MX", "ZA10Y-ZA", "ID10Y-ID", "CN10Y-CN", "KR10Y-KR", "TW10Y-TW", ".DXY"]:
        uu = f"https://ts-api.cnbc.com/harmony/app/bars/{s}/1D/20160101000000/20261127000000/adjusted/EST5EDT.json"
        def h(url):
            b = get(url).json().get("barData", {}).get("priceBars", [])
            return {"n": len(b), "desde": b[0]["tradeTime"][:8] if b else None,
                    "hasta": b[-1]["tradeTime"][:8] if b else None}
        hist[s] = safe(h, uu)
    out["historia"] = hist
    return out


@probe("eastmoney_colombia")
def _():
    out = {}
    for secid in ("105.COLO", "106.COLO", "107.COLO", "107.ICOL", "105.ICOL", "106.GXG", "105.GXG"):
        u = ("https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=" + secid +
             "&fields1=f1,f2,f3&fields2=f51,f52,f53&klt=101&fqt=0&beg=20150101&end=20500101")
        def one(url):
            d = (get(url, headers={"Referer": "https://quote.eastmoney.com/"}).json() or {}).get("data") or {}
            k = d.get("klines") or []
            return {"nombre": d.get("name"), "n": len(k), "primero": k[0] if k else None, "ultimo": k[-1] if k else None}
        out[secid] = safe(one, u)
    return out


def main():
    t0 = time.time()
    res = {"generado": dt.datetime.utcnow().isoformat(timespec="seconds") + "Z"}
    with ThreadPoolExecutor(len(PROBES)) as ex:
        futs = {ex.submit(safe, fn): name for name, fn in PROBES.items()}
        for f in as_completed(futs):
            res[futs[f]] = f.result()
            print(f"[{time.time() - t0:5.1f}s] {futs[f]} listo", flush=True)
    os.makedirs("diagnostico", exist_ok=True)
    with open("diagnostico/fuentes3.json", "w") as fh:
        json.dump(res, fh, ensure_ascii=False, indent=1, default=str)
    print(f"total {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
