"""Diagnóstico 7: TES diarios del SEN (BanRep, CONH), componentes del COLCAP con estimados (TradingView),
MSCI EM ex China, y datos de India/Taiwán para emergentes sin China."""
import json, re, os, datetime as dt, io
import requests, urllib3
urllib3.disable_warnings()
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126 Safari/537.36"}
OUT = {"generado": dt.datetime.utcnow().isoformat(timespec="seconds") + "Z"}
def get(u, **kw):
    return requests.get(u, headers=UA, timeout=(10, 45), **kw)
def guard(name, fn):
    try: OUT[name] = fn()
    except Exception as e: OUT[name] = {"error": f"{type(e).__name__}: {e}"[:300]}
    print(name, "listo", flush=True)

def sen():
    out = {}
    for path in ("robots.txt", "sistema-financiero/cierres-sen/CONH.htm", "sistema-financiero/cierres-sen/CTM0.htm"):
        r = get("https://quimbaya.banrep.gov.co/" + path, verify=False)
        t = r.content.decode("latin1", "replace")
        txt = re.sub(r"<[^>]+>", " | ", t); txt = re.sub(r"\s+", " ", txt)
        out[path] = {"status": r.status_code, "bytes": len(r.content), "ctype": r.headers.get("content-type"),
                     "texto": txt[:2500], "html": t[:1500]}
    return out
guard("sen", sen)

TV = "https://scanner.tradingview.com/colombia/scan"
def tv(cols, extra=None, rng=(0, 60)):
    body = {"columns": cols, "range": list(rng), "sort": {"sortBy": "market_cap_basic", "sortOrder": "desc"}}
    if extra: body.update(extra)
    r = requests.post(TV, json=body, headers=dict(UA, **{"Content-Type": "application/json", "Origin": "https://www.tradingview.com"}), timeout=(10, 45))
    return r.status_code, r.text[:3000]

def tradingview():
    out = {}
    base = ["name", "description", "close", "currency", "market_cap_basic"]
    st, txt = tv(base, {"symbols": {"symbolset": ["SYML:BVC;ICAP"]}})
    out["componentes_colcap"] = {"status": st, "texto": txt}
    cands = ["earnings_per_share_forecast_next_fy", "earnings_per_share_forecast_fy", "earnings_per_share_fy",
             "earnings_per_share_forecast_next_fq", "earnings_per_share_forecast_fq", "price_earnings_forward_fy",
             "non_gaap_price_to_earnings_per_share_forecast_next_fy", "price_earnings_ttm", "earnings_per_share_diluted_ttm",
             "float_shares_outstanding", "float_shares_outstanding_current", "total_shares_outstanding_fundamental",
             "fundamental_currency_code", "fiscal_period_end_fy", "earnings_release_next_date", "number_of_employees",
             "recommendation_mark", "price_target_average", "revenue_forecast_next_fy", "eps_forecast_next_fy",
             "earnings_per_share_estimate_fy"]
    ok = {}
    for c in cands:
        st, txt = tv(["name", c], {"symbols": {"tickers": ["BVC:ECOPETROL", "BVC:CIBEST", "BVC:ISA"]}}, (0, 3))
        ok[c] = (st, txt[:400])
    out["columnas"] = ok
    return out
guard("tradingview", tradingview)

def msci_emxc():
    from pypdf import PdfReader
    out = {}
    for doc in ("b2a52d3e-fda2-a11a-4be6-c92fbf1f74c0", "255599/msci-emerging-markets-ex-china-index-usd-net.pdf",
                "68ba6e15-672b-4b05-8140-6df3412ac472"):
        r = get("https://www.msci.com/documents/10199/" + doc)
        if r.content[:4] != b"%PDF":
            out[doc] = {"status": r.status_code}; continue
        t = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(r.content)).pages[:2])
        i = t.find("FUNDAMENTALS"); j = t.find("COUNTRY WEIGHTS"); k = t.find("Mkt Cap")
        out[doc] = {"fund": t[i:i + 220], "paises": t[j:j + 260], "mcap": t[k:k + 80], "titulo": t[:120]}
    for k in ("msci.com", "support.msci.com"):
        q = ("http://web.archive.org/cdx/search/cdx?url=" + k + "/documents/10199/b2a52d3e-fda2-a11a-4be6-c92fbf1f74c0"
             "&fl=timestamp&filter=statuscode:200&collapse=timestamp:6&output=json")
        try: out["wb_" + k] = len(get(q, timeout=(10, 60)).json()[1:])
        except Exception as e: out["wb_" + k] = str(e)[:100]
    return out
guard("msci_emxc", msci_emxc)

def emxc_precios_y_bonos():
    out = {}
    u = ("https://push2his.eastmoney.com/api/qt/stock/kline/get?secid={}&fields1=f1,f2,f3&fields2=f51,f52,f53"
         "&klt=101&fqt=0&beg=20150101&end=20500101")
    for sid in ("105.EMXC", "107.EMXC", "106.EMXC"):
        try:
            d = (get(u.format(sid), headers={"Referer": "https://quote.eastmoney.com/"}).json() or {}).get("data") or {}
            k = d.get("klines") or []
            out[sid] = [len(k), k[0] if k else None, k[-1] if k else None]
        except Exception as e: out[sid] = str(e)[:100]
    for s in ("IN10Y-IN", "IN10Y", "TW10Y-TW", "TW10Y", "SA10Y-SA", "EMXC", "TWD=", "USDTWD", "INR=", "SAR="):
        try:
            b = get(f"https://ts-api.cnbc.com/harmony/app/bars/{s}/1D/20200101000000/20261128000000/adjusted/EST5EDT.json").json()
            bars = (b.get("barData") or {}).get("priceBars") or []
            out["cnbc_" + s] = [len(bars), bars[-1]["close"] if bars else None]
        except Exception as e: out["cnbc_" + s] = str(e)[:80]
    q = ("https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol?symbols=" +
         "%7C".join(["IN10Y-IN", "TW10Y-TW", "TW10YT=RR", "TWD=", "SA10Y-SA", "SAR="]) +
         "&requestMethod=itv&noform=1&partnerId=2&fund=1&exthrs=1&output=json&events=1")
    out["cnbc_quotes"] = [{k: x.get(k) for k in ("symbol", "name", "last", "code")} for x in get(q).json()["FormattedQuoteResult"]["FormattedQuote"]]
    return out
guard("emxc", emxc_precios_y_bonos)

os.makedirs("diagnostico", exist_ok=True)
json.dump(OUT, open("diagnostico/fuentes7.json", "w"), ensure_ascii=False, indent=1)
