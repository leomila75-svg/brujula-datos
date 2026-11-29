"""Diagnóstico de fuentes para la valoración de Brújula de Mercado.

Prueba cada fuente pública desde el servidor de GitHub Actions y guarda un resumen
en diagnostico/fuentes.json: si responde, tamaño, fechas y una muestra de valores.
"""
import datetime as dt
import io
import json
import re
import traceback

import requests

UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"}
OUT = {}
PROBES = []


def probe(name):
    def deco(fn):
        def run():
            try:
                OUT[name] = {"ok": True, **(fn() or {})}
            except Exception as e:  # noqa: BLE001
                OUT[name] = {"ok": False, "error": f"{type(e).__name__}: {e}", "trace": traceback.format_exc()[-1500:]}
            print(name, json.dumps(OUT[name], ensure_ascii=False)[:600])
        PROBES.append(run)
        return run
    return deco


def get(url, **kw):
    r = requests.get(url, headers=UA, timeout=60, **kw)
    return r


def pdf_text(content):
    from pypdf import PdfReader
    rd = PdfReader(io.BytesIO(content))
    return "\n".join((p.extract_text() or "") for p in rd.pages[:6])


@probe("bundesbank_bund10")
def _():
    r = get("https://api.statistiken.bundesbank.de/rest/data/BBSSY/D.REN.EUR.A630.000000WT1010.A?format=csv&lang=en")
    lines = r.text.splitlines()
    data = [l for l in lines if re.match(r"^\d{4}-\d{2}-\d{2}", l)]
    return {"status": r.status_code, "bytes": len(r.content), "head": lines[:6], "first": data[:2], "last": data[-3:], "n": len(data)}


BANREP = [
    "https://totoro.banrep.gov.co/analytics/saw.dll?Download&Format=excel2007&Extension=.xls&BypassCache=true&lang=es&NQUser=publico&NQPassword=publico123&path=%252Fshared%252FSeries%20Estad%25C3%25ADsticas_T%252F1.%20Tasas%20TES%252F1.1%20Tasa%20cero%20cup%25C3%25B3n%252F1.1.2%20Tasa%20cero%20cupon%20pesos",
    "https://totoro.banrep.gov.co/analytics/saw.dll?Download&Format=excel2007&Extension=.xls&BypassCache=true&lang=es&NQUser=publico&NQPassword=publico123&path=%252Fshared%252FSeries%20Estad%25C3%25ADsticas_T%252F1.%20Tasas%20TES%252F1.1%20Tasa%20cero%20cup%25C3%25B3n%252F1.1.2%20Tasa%20cero%20cupon%20pesos_IQY&SyncOperation=1",
    "https://totoro.banrep.gov.co/analytics/saw.dll?Download&Format=csv&Extension=.csv&BypassCache=true&lang=es&NQUser=publico&NQPassword=publico123&path=%252Fshared%252FSeries%20Estad%25C3%25ADsticas_T%252F1.%20Tasas%20TES%252F1.1%20Tasa%20cero%20cup%25C3%25B3n%252F1.1.2%20Tasa%20cero%20cupon%20pesos",
]


@probe("banrep_tes")
def _():
    res = []
    for u in BANREP:
        try:
            r = get(u)
            ct = r.headers.get("content-type", "")
            info = {"url": u[-90:], "status": r.status_code, "ct": ct, "bytes": len(r.content), "start": r.content[:300].decode("latin-1", "replace")}
            try:
                import pandas as pd
                if r.content[:2] == b"PK" or b"<table" in r.content[:5000].lower() or "excel" in ct or "spreadsheet" in ct:
                    if r.content[:2] == b"PK":
                        df = pd.read_excel(io.BytesIO(r.content), header=None)
                    else:
                        df = pd.read_html(io.BytesIO(r.content))[0]
                    info["shape"] = list(df.shape)
                    info["rows_head"] = df.head(8).astype(str).values.tolist()
                    info["rows_tail"] = df.tail(4).astype(str).values.tolist()
            except Exception as e:  # noqa: BLE001
                info["parse_error"] = str(e)[:300]
            res.append(info)
        except Exception as e:  # noqa: BLE001
            res.append({"url": u[-90:], "error": str(e)[:300]})
    return {"intentos": res}


@probe("eastmoney_china10")
def _():
    u = ("https://datacenter-web.eastmoney.com/api/data/v1/get?reportName=RPTA_WEB_TREASURYYIELD&columns=ALL"
         "&sortColumns=SOLAR_DATE&sortTypes=-1&pageNumber=1&pageSize=5&source=WEB&client=WEB")
    r = get(u)
    j = r.json()
    res = j.get("result") or {}
    return {"status": r.status_code, "pages": res.get("pages"), "count": res.get("count"), "sample": (res.get("data") or [])[:2]}


def fridays(n, end=None):
    d = end or dt.date.today()
    while d.weekday() != 4:
        d -= dt.timedelta(days=1)
    for _ in range(n):
        yield d
        d -= dt.timedelta(days=7)


FS_BASES = [
    "https://advantage.factset.com/hubfs/Website/Resources%20Section/Research%20Desk/Earnings%20Insight/",
    "https://go.factset.com/hubfs/Resources%20Section/Research%20Desk/Earnings%20Insight/",
]


def factset_try(day):
    tag = day.strftime("%m%d%y")
    for b in FS_BASES:
        for suf in ("", "A"):
            u = f"{b}EarningsInsight_{tag}{suf}.pdf"
            r = get(u)
            if r.status_code == 200 and r.content[:4] == b"%PDF":
                return u, r.content
    return None, None


def factset_parse(text):
    t = re.sub(r"\s+", " ", text)
    m = re.search(r"forward 12-month P/E ratio for the S&P 500 is (\d+\.\d)", t)
    m10 = re.search(r"10-year average \((\d+\.\d)\)", t)
    m5 = re.search(r"5-year average \((\d+\.\d)\)", t)
    return {"pe_fwd": float(m.group(1)) if m else None, "avg10": float(m10.group(1)) if m10 else None, "avg5": float(m5.group(1)) if m5 else None}


@probe("factset_reciente")
def _():
    for d in fridays(4):
        u, c = factset_try(d)
        if u:
            return {"fecha": d.isoformat(), "url": u, "bytes": len(c), **factset_parse(pdf_text(c))}
    return {"ok_found": False}


@probe("factset_historico")
def _():
    out = []
    for years in (1, 3, 5, 8, 10):
        target = dt.date.today() - dt.timedelta(days=int(365.25 * years))
        found = None
        for d in fridays(3, target):
            u, c = factset_try(d)
            if u:
                found = {"anios": years, "fecha": d.isoformat(), "url": u, **factset_parse(pdf_text(c))}
                break
        out.append(found or {"anios": years, "found": False})
    return {"muestras": out}


MSCI_PDF = {
    "china_usd": "https://www.msci.com/documents/10199/e67c4c7b-b016-4e59-a460-b42574cde2e6",
    "colombia_usd": "https://www.msci.com/documents/10199/6386f1c9-ab47-4185-8196-4f0d0ab3d3cc",
    "em_usd": "https://www.msci.com/documents/10199/c0db0a48-01f2-4ba9-ad01-226fd5678111",
}
MSCI_PAGES = {"china": 302400, "colombia": 917000, "em": 891800, "acwi": 892400, "usa": 984000, "emu": 106, "world": 990100}


def msci_parse(text):
    t = re.sub(r"[ \t]+", " ", text)
    title = re.search(r"(MSCI [A-Za-z ]+Index \([A-Z]{3}\))", t)
    fd = re.search(r"FUNDAMENTALS\s*\(([A-Z]{3} \d{2}, \d{4})\)", t)
    rows = re.findall(r"\n\s*(\d+\.\d{2}) (-?\d+\.\d{2}) (-?\d+\.\d{2}) (\d+\.\d{2})\s*\n", t)
    return {"title": title.group(1) if title else None, "fecha": fd.group(1) if fd else None, "filas_divyld_pe_pefwd_pbv": rows[:4]}


@probe("msci_fichas")
def _():
    res = {}
    for k, u in MSCI_PDF.items():
        try:
            r = get(u)
            ok = r.content[:4] == b"%PDF"
            res[k] = {"status": r.status_code, "pdf": ok, "bytes": len(r.content)}
            if ok:
                res[k].update(msci_parse(pdf_text(r.content)))
        except Exception as e:  # noqa: BLE001
            res[k] = {"error": str(e)[:200]}
    return res


@probe("msci_paginas")
def _():
    res = {}
    for k, code in MSCI_PAGES.items():
        try:
            r = get(f"https://www.msci.com/indexes/index/{code}")
            t = re.sub(r"<[^>]+>", " ", r.text)
            t = re.sub(r"\s+", " ", t)
            m = re.search(r"P/E Fwd\s*([\d.]+)", t)
            asof = re.search(r"Data as of ([A-Z][a-z]+ \d{1,2}, \d{4})", t)
            name = re.search(r"<title>([^<]+)</title>", r.text)
            res[k] = {"status": r.status_code, "bytes": len(r.content), "title": name.group(1)[:80] if name else None, "pe_fwd": m.group(1) if m else None, "asof": asof.group(1) if asof else None}
        except Exception as e:  # noqa: BLE001
            res[k] = {"error": str(e)[:200]}
    return res


@probe("wayback_msci")
def _():
    res = {}
    for k, u in MSCI_PDF.items():
        r = get("https://web.archive.org/cdx/search/cdx", params={"url": u.replace("https://", ""), "output": "json", "filter": "statuscode:200", "collapse": "timestamp:6"})
        rows = r.json()[1:] if r.status_code == 200 and r.text.strip() else []
        res[k] = {"status": r.status_code, "n_meses": len(rows), "primero": rows[0][1] if rows else None, "ultimo": rows[-1][1] if rows else None}
    # Probar descargar una captura antigua de China
    rows = get("https://web.archive.org/cdx/search/cdx", params={"url": MSCI_PDF["china_usd"].replace("https://", ""), "output": "json", "filter": "statuscode:200", "collapse": "timestamp:6"}).json()[1:]
    if rows:
        ts = rows[len(rows) // 3][1]
        r = get(f"https://web.archive.org/web/{ts}id_/{MSCI_PDF['china_usd']}")
        res["muestra_china"] = {"ts": ts, "pdf": r.content[:4] == b"%PDF", **(msci_parse(pdf_text(r.content)) if r.content[:4] == b"%PDF" else {})}
    return res


@probe("stoxx")
def _():
    res = {}
    urls = {"actual": "https://www.stoxx.com/document/Bookmarks/CurrentFactsheets/SX5E.pdf"}
    for y, mth in ((2016, "November"), (2019, "June"), (2023, "May"), (2025, "October")):
        urls[f"{y}-{mth}"] = f"https://www.stoxx.com/document/Indices/Factsheets/{y}/{mth}/SX5E.pdf"
    for k, u in urls.items():
        r = get(u)
        ok = r.content[:4] == b"%PDF"
        info = {"status": r.status_code, "pdf": ok, "bytes": len(r.content)}
        if ok:
            t = pdf_text(r.content)
            i = t.find("Trailing Projected")
            info["frag"] = re.sub(r"\s+", " ", t[i:i + 260]) if i >= 0 else None
            asof = re.search(r"all data as of ([A-Z][a-z]+\.? \d{1,2}, \d{4})", t)
            info["asof"] = asof.group(1) if asof else None
        res[k] = info
    return res


FRED = ["DGS10", "CPIAUCSL", "CP0000EZ19M086NEST", "COLCPIALLMINMEI", "CHNCPIALLMINMEI", "RTWEXEMEGS", "RTWEXAFEGS", "RTWEXBGS",
        "DEXUSEU", "DEXCHUS", "DTWEXEMEGS", "COLIRLTLT01STM", "IRLTLT01DEM156N", "RBCOBIS", "RBXMBIS", "RBCNBIS", "RBUSBIS"]


@probe("fred_sin_clave")
def _():
    res = {}
    for s in FRED:
        try:
            r = get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={s}")
            lines = [l for l in r.text.splitlines() if re.match(r"^\d{4}-", l)]
            res[s] = {"status": r.status_code, "n": len(lines), "primero": lines[0] if lines else None, "ultimo": lines[-1] if lines else None}
        except Exception as e:  # noqa: BLE001
            res[s] = {"error": str(e)[:200]}
    return res


@probe("yahoo")
def _():
    res = {}
    for s in ("DX-Y.NYB", "EMB", "^STOXX50E", "^GSPC", "ACWI", "EEM", "MCHI", "COLO", "^HSI"):
        r = get(f"https://query1.finance.yahoo.com/v8/finance/chart/{s}", params={"range": "10y", "interval": "1d"})
        try:
            j = r.json()["chart"]["result"][0]
            ts = j["timestamp"]
            res[s] = {"status": r.status_code, "n": len(ts), "desde": dt.datetime.utcfromtimestamp(ts[0]).date().isoformat(), "hasta": dt.datetime.utcfromtimestamp(ts[-1]).date().isoformat()}
        except Exception as e:  # noqa: BLE001
            res[s] = {"status": r.status_code, "error": str(e)[:150], "body": r.text[:150]}
    return res


if __name__ == "__main__":
    import os
    for run in PROBES:
        run()
    os.makedirs("diagnostico", exist_ok=True)
    OUT["_generado"] = dt.datetime.utcnow().isoformat() + "Z"
    with open("diagnostico/fuentes.json", "w", encoding="utf-8") as f:
        json.dump(OUT, f, ensure_ascii=False, indent=1, default=str)
