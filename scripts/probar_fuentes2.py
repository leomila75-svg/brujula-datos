"""Diagnóstico 2: fuentes que faltaron en la primera corrida.

Cada prueba corre en paralelo, con tiempos de espera cortos, y deja un
resumen en diagnostico/fuentes2.json. Solo datos públicos; sin claves.
"""
import io, json, re, sys, time, datetime as dt
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests

UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/126 Safari/537.36",
      "Accept": "*/*", "Accept-Language": "es-CO,es;q=0.9,en;q=0.8"}
T = (10, 30)
PROBES = {}


def probe(name):
    def deco(fn):
        PROBES[name] = fn
        return fn
    return deco


def get(url, **kw):
    h = dict(UA); h.update(kw.pop("headers", {}))
    return requests.get(url, headers=h, timeout=kw.pop("timeout", T), **kw)


def peek(r, n=600):
    return {"status": r.status_code, "ctype": r.headers.get("content-type", ""),
            "bytes": len(r.content), "head": r.text[:n] if "pdf" not in r.headers.get("content-type", "") else "<pdf>"}


def safe(fn, *a):
    try:
        return fn(*a)
    except Exception as e:  # noqa
        return {"error": f"{type(e).__name__}: {e}"[:300]}


def pdf_text(content, pages=6):
    from pypdf import PdfReader
    rd = PdfReader(io.BytesIO(content))
    return "\n".join((p.extract_text() or "") for p in rd.pages[:pages])


def msci_parse(text):
    m = re.search(r"FUNDAMENTALS\s*\(([A-Z]{3} \d{2}, \d{4})\)", text)
    rows = re.findall(r"^\s*(\d+\.\d+|na)\s+(\d+\.\d+|na)\s+(\d+\.\d+|na)\s+(\d+\.\d+|na)\s*$", text, re.M)
    title = re.search(r"(MSCI [^\n|]+?Index \((?:USD|EUR|COP|LOCAL)\)|MSCI [^\n|]+?\((?:USD|EUR)\))", text)
    return {"titulo": title.group(1) if title else None, "fecha": m.group(1) if m else None,
            "filas": rows[:3]}


# ---------------------------------------------------------------- Colombia TES
SUA = "https://suameca.banrep.gov.co/estadisticas-economicas-back/rest/estadisticaEconomicaRestService/"


@probe("suameca")
def _():
    out = {}
    for name, url in {
        "info_853": SUA + "consultaInformacionSerie?idSerie=853",
        "info_640001": SUA + "consultaInformacionSerie?idSerie=640001",
        "datos_640001": SUA + "consultaDatosSerie?idSerie=640001",
        "series_640001": SUA + "consultaSeriesXIdSerie?idSerie=640001",
        "menu": SUA + "consultaMenuXId?idMenu=1",
    }.items():
        out[name] = safe(lambda u: peek(get(u, headers={"Accept": "application/json"}), 1500), url)
    return out


@probe("totoro_reintento")
def _():
    base = ("https://totoro.banrep.gov.co/analytics/saw.dll?Download&Format=excel2007&Extension=.xls"
            "&BypassCache=true&lang=es&NQUser=publico&NQPassword=publico123&path=")
    p = ("%252Fshared%252FSeries%20Estad%25C3%25ADsticas_T%252F1.%20Tasas%20TES%252F1.1%20Tasa%20cero%20"
         "cup%25C3%25B3n%252F1.1.2%20Tasa%20cero%20cupon%20pesos")
    out = {}
    for k, u in {"xls": base + p, "xls_iqy": base + p + "_IQY&SyncOperation=1",
                 "pagina": "https://www.banrep.gov.co/es/estadisticas/tes"}.items():
        out[k] = safe(lambda x: peek(get(x), 400), u)
    return out


# ---------------------------------------------------------------- CNBC
CNBC_SYMS = ["US10Y", "DE10Y-DE", "CN10Y-CN", "CO10Y-CO", "COL10Y", "BR10Y-BR", "MX10Y-MX",
             "IN10Y-IN", "ZA10Y-ZA", "ID10Y-ID", ".SPX", ".STOXX50E", ".DXY", "COLCAP"]


@probe("cnbc_cotizacion")
def _():
    u = ("https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol?symbols="
         + "%7C".join(CNBC_SYMS) + "&requestMethod=itv&noform=1&partnerId=2&fund=1&exthrs=1&output=json&events=1")
    r = get(u)
    try:
        js = r.json()
        q = js.get("FormattedQuoteResult", {}).get("FormattedQuote", [])
        return {"status": r.status_code,
                "quotes": [{k: x.get(k) for k in ("symbol", "name", "last", "last_time", "code")} for x in q]}
    except Exception:
        return peek(r)


@probe("cnbc_historia")
def _():
    out = {}
    for s in ["US10Y", "CO10Y-CO", "BR10Y-BR", "DE10Y-DE", ".SPX"]:
        u = f"https://ts-api.cnbc.com/harmony/app/bars/{s}/1D/20160101000000/20261127000000/adjusted/EST5EDT.json"
        def one(url):
            r = get(url)
            try:
                bars = r.json().get("barData", {}).get("priceBars", [])
                return {"status": r.status_code, "n": len(bars),
                        "primero": bars[0] if bars else None, "ultimo": bars[-1] if bars else None}
            except Exception:
                return peek(r, 300)
        out[s] = safe(one, u)
    return out


# ---------------------------------------------------------------- precios (Eastmoney)
EM_SECIDS = {"SPX": "100.SPX", "SX5E": "100.SX5E", "HSCEI": "100.HSCEI", "UDI(DXY)": "100.UDI",
             "CSI300": "1.000300", "MCHI": "105.MCHI", "ACWI": "105.ACWI", "EEM": "107.EEM",
             "EZU": "107.EZU", "GXG": "107.GXG", "SPY": "107.SPY", "EMB": "105.EMB"}


@probe("eastmoney_precios")
def _():
    out = {}
    def one(secid):
        u = ("https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=" + secid +
             "&fields1=f1,f2,f3,f4,f5,f6&fields2=f51,f52,f53&klt=101&fqt=0&beg=20150101&end=20500101")
        r = get(u, headers={"Referer": "https://quote.eastmoney.com/"})
        js = r.json()
        d = (js or {}).get("data") or {}
        k = d.get("klines") or []
        return {"status": r.status_code, "nombre": d.get("name"), "n": len(k),
                "primero": k[0] if k else None, "ultimo": k[-1] if k else None}
    with ThreadPoolExecutor(6) as ex:
        futs = {ex.submit(safe, one, v): k for k, v in EM_SECIDS.items()}
        for f in as_completed(futs):
            out[futs[f]] = f.result()
    return out


# ---------------------------------------------------------------- Treasury, ECB, BIS, TRM
@probe("treasury")
def _():
    out = {}
    for y in (2026, 2016):
        u = (f"https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/"
             f"{y}/all?type=daily_treasury_yield_curve&field_tdr_date_value={y}&page&_format=csv")
        def one(url):
            r = get(url)
            lines = r.text.strip().splitlines()
            return {"status": r.status_code, "n": len(lines) - 1, "cab": lines[0][:200] if lines else None,
                    "fila": lines[1][:200] if len(lines) > 1 else None}
        out[str(y)] = safe(one, u)
    return out


@probe("ecb")
def _():
    out = {}
    u = ("https://data-api.ecb.europa.eu/service/data/EXR/D.USD+CNY+COP+BRL+MXN+INR+IDR+KRW+ZAR+JPY+GBP+CAD+SEK+CHF"
         ".EUR.SP00.A?format=csvdata&startPeriod=2015-01-01")
    def one(url):
        r = get(url, timeout=(10, 60))
        lines = r.text.splitlines()
        cur = sorted({l.split(",")[2] for l in lines[1:] if l.count(",") > 5})
        return {"status": r.status_code, "n": len(lines) - 1, "monedas": cur, "cab": lines[0][:300] if lines else None}
    out["sdmx"] = safe(one, u)
    out["frankfurter"] = safe(lambda x: peek(get(x), 300),
                              "https://api.frankfurter.app/2016-01-01..2016-01-10?from=USD&to=EUR,CNY,BRL")
    return out


@probe("bis_eer")
def _():
    out = {}
    for k, u in {
        "v1_real_mensual": "https://stats.bis.org/api/v1/data/WS_EER/M.R.B.US+XM+CN+CO+BR+MX+IN/all?format=csv&startPeriod=2014-01",
        "v1_nominal_diario": "https://stats.bis.org/api/v1/data/WS_EER/D.N.B.US+XM+CN+CO/all?format=csv&startPeriod=2026-10-01",
        "v2_real_mensual": "https://stats.bis.org/api/v2/data/dataflow/BIS/WS_EER/1.0/M.R.B.US+CO?format=csv&c%5BTIME_PERIOD%5D=ge:2024-01",
    }.items():
        def one(url):
            r = get(url, timeout=(10, 60))
            lines = r.text.splitlines()
            return {"status": r.status_code, "n": len(lines), "cab": lines[0][:300] if lines else None,
                    "ultima": lines[-1][:300] if lines else None}
        out[k] = safe(one, u)
    return out


@probe("trm")
def _():
    u = "https://www.datos.gov.co/resource/32sa-8pi3.json?$limit=3&$order=vigenciadesde%20DESC"
    return safe(lambda x: peek(get(x), 500), u)


# ---------------------------------------------------------------- FRED / Stooq / Yahoo
@probe("fred")
def _():
    out = {}
    out["api_sin_clave"] = safe(lambda x: peek(get(x), 300),
                                "https://api.stlouisfed.org/fred/series/observations?series_id=DGS10&file_type=json")
    out["graph_corto"] = safe(lambda x: peek(get(x, timeout=(10, 45)), 200),
                              "https://fred.stlouisfed.org/graph/fredgraph.csv?id=IRLTLT01COM156N&cosd=2025-01-01")
    return out


@probe("stooq")
def _():
    out = {}
    for s in ["10usy.b", "10dey.b", "10cny.b", "10coy.b", "^spx", "eem.us"]:
        out[s] = safe(lambda x: peek(get(x), 200), f"https://stooq.com/q/d/l/?s={s}&i=d")
    return out


@probe("yahoo_con_cabeceras")
def _():
    out = {}
    for host in ("query1", "query2"):
        u = f"https://{host}.finance.yahoo.com/v8/finance/chart/%5EGSPC?range=1mo&interval=1d"
        out[host] = safe(lambda x: peek(get(x), 200), u)
        time.sleep(1)
    return out


# ---------------------------------------------------------------- MSCI estáticos + Wayback
@probe("msci_estaticos")
def _():
    out = {}
    cdx = ("http://web.archive.org/cdx/search/cdx?url=msci.com/documents/10199/255599/&matchType=prefix"
           "&fl=original&collapse=urlkey&output=json&limit=30000")
    r = get(cdx, timeout=(10, 90))
    names = sorted({row[0].split("255599/")[-1].split("?")[0] for row in r.json()[1:]})
    keys = ("china", "colombia", "emerging", "emu", "acwi", "usa", "world", "euro")
    out["nombres_relevantes"] = [n for n in names if any(k in n.lower() for k in keys) and "net" in n.lower()][:120]
    out["total_nombres"] = len(names)
    want = ["msci-emu-index-net.pdf", "msci-acwi-net.pdf", "msci-usa-net.pdf", "msci-china-net.pdf",
            "msci-colombia-net.pdf", "msci-emerging-markets-index-net.pdf"]
    for n in names:
        nl = n.lower()
        if nl.endswith("net.pdf") and any(nl.startswith(p) for p in ("msci-china", "msci-colombia", "msci-emerging-markets",
                                                                     "msci-usa", "msci-emu")):
            if n not in want and len(want) < 14:
                want.append(n)
    fichas = {}
    for n in want:
        def one(name):
            rr = get("https://www.msci.com/documents/10199/255599/" + name, timeout=(10, 40))
            if rr.status_code != 200 or b"%PDF" not in rr.content[:10]:
                return {"status": rr.status_code}
            res = msci_parse(pdf_text(rr.content, 2))
            cnt = get("http://web.archive.org/cdx/search/cdx?url=msci.com/documents/10199/255599/" + name +
                      "&fl=timestamp&filter=statuscode:200&collapse=timestamp:6&output=json", timeout=(10, 60))
            ts = [x[0] for x in cnt.json()[1:]] if cnt.status_code == 200 else []
            res["wayback_meses"] = len(ts)
            res["wayback_desde"] = ts[0] if ts else None
            return res
        fichas[n] = safe(one, n)
    out["fichas"] = fichas
    return out


# ---------------------------------------------------------------- FactSet 2016
@probe("factset_2016")
def _():
    out = {}
    d = dt.date(2016, 11, 18)
    cands = []
    for k in range(0, 6):
        day = d - dt.timedelta(days=7 * k)
        m, dd, yy = day.month, day.day, day.year % 100
        cands += [
            f"https://www.factset.com/hubfs/Resources%20Section/Research%20Desk/Earnings%20Insight/EarningsInsight_{m:02d}{dd:02d}{yy:02d}.pdf",
            f"https://insight.factset.com/hubfs/Resources%20Section/Research%20Desk/Earnings%20Insight/EarningsInsight_{m:02d}{dd:02d}{yy:02d}.pdf",
            f"https://www.factset.com/websitefiles/PDFs/earningsinsight/earningsinsight_{m}.{dd}.{yy:02d}",
            f"https://www.factset.com/websitefiles/PDFs/earningsinsight/earningsinsight_{m:02d}.{dd:02d}.{yy:02d}",
        ]
    found = []
    def one(u):
        r = get(u, timeout=(8, 25))
        return u, r.status_code, (b"%PDF" in r.content[:10])
    with ThreadPoolExecutor(8) as ex:
        for f in as_completed([ex.submit(safe, one, u) for u in cands]):
            res = f.result()
            if isinstance(res, tuple) and res[2]:
                found.append(res[0])
    out["directos_ok"] = found[:5]
    # Wayback: qué rutas de FactSet de 2016-2017 están archivadas
    for k, pref in {"websitefiles": "factset.com/websitefiles/PDFs/earningsinsight/",
                    "hubfs_insight": "insight.factset.com/hubfs/Resources%20Section/Research%20Desk/Earnings%20Insight/"}.items():
        def one2(p):
            r = get("http://web.archive.org/cdx/search/cdx?url=" + p + "&matchType=prefix&fl=timestamp,original"
                    "&filter=statuscode:200&from=2016&to=2017&output=json&limit=400", timeout=(10, 60))
            rows = r.json()[1:]
            return {"n": len(rows), "muestra": rows[:4]}
        out["wayback_" + k] = safe(one2, pref)
    # Si hay alguno, intentar leer el P/E
    if found:
        u = found[0]
        out["lectura"] = safe(lambda x: re.findall(r"forward 12-month P/E ratio[^.]{0,80}?(\d+\.\d)", pdf_text(get(x).content))[:3], u)
    return out


def main():
    t0 = time.time()
    res = {"generado": dt.datetime.utcnow().isoformat(timespec="seconds") + "Z"}
    with ThreadPoolExecutor(len(PROBES)) as ex:
        futs = {ex.submit(safe, fn): name for name, fn in PROBES.items()}
        for f in as_completed(futs):
            name = futs[f]
            res[name] = f.result()
            print(f"[{time.time() - t0:5.1f}s] {name} listo", flush=True)
    import os
    os.makedirs("diagnostico", exist_ok=True)
    with open("diagnostico/fuentes2.json", "w") as fh:
        json.dump(res, fh, ensure_ascii=False, indent=1, default=str)
    print(f"total {time.time() - t0:.1f}s")


if __name__ == "__main__":
    main()
