"""Diagnóstico 8: estimados de utilidad del año siguiente (TradingView), India y Taiwán 10A, EMXC."""
import json, os, datetime as dt
import requests
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126 Safari/537.36"}
OUT = {}
def guard(name, fn):
    try: OUT[name] = fn()
    except Exception as e: OUT[name] = {"error": f"{type(e).__name__}: {e}"[:300]}
    print(name, flush=True)
H = dict(UA, **{"Content-Type": "application/json", "Origin": "https://www.tradingview.com", "Referer": "https://www.tradingview.com/"})
def tv_fields():
    out = {}
    cands = ["earnings_per_share_forecast_fy_h", "earnings_per_share_fy_h", "earnings_per_share_estimate_fy_h",
             "earnings_fy_h", "earnings_estimate_fy_h", "fiscal_period_fy_h", "earnings_per_share_forecast_fq_h",
             "earnings_per_share_fq_h", "fiscal_period_fq_h", "earnings_per_share_forecast_next_fy_h",
             "revenue_forecast_fy_h", "earnings_release_date_fy_h", "earnings_per_share_forecast_next_fh",
             "price_earnings_forward_12m", "earnings_per_share_forecast_12m", "non_gaap_price_to_earnings_per_share_forecast_next_fy"]
    for c in cands:
        u = "https://scanner.tradingview.com/symbol?symbol=BVC%3AECOPETROL&fields=" + c + "&no_404=true"
        r = requests.get(u, headers=H, timeout=30)
        out["sym_" + c] = (r.status_code, r.text[:500])
        body = {"columns": ["name", c], "symbols": {"tickers": ["BVC:ECOPETROL", "NASDAQ:AAPL"]}, "range": [0, 2]}
        r = requests.post("https://scanner.tradingview.com/global/scan", json=body, headers=H, timeout=30)
        out["scan_" + c] = (r.status_code, r.text[:500])
    return out
guard("tradingview", tv_fields)
def bonos():
    out = {}
    for s in ("IN10Y-IN", "TW10Y-TW", "KR10Y-KR"):
        for rng in ("5Y", "10Y", "ALL"):
            try:
                r = requests.get(f"https://ts-api.cnbc.com/harmony/app/charts/{rng}.json?symbol={s}", headers=UA, timeout=30)
                js = r.json(); b = (js.get("barData") or {}).get("priceBars") or []
                out[f"{s}_{rng}"] = [r.status_code, len(b), b[0]["tradeTime"] if b else None, b[-1]["close"] if b else None]
            except Exception as e:
                out[f"{s}_{rng}"] = str(e)[:100]
    for s in ("TW10Y", "TWN10Y", "TWGB10Y-TW", "TW10YR-TW", "IN10YT=RR", "INDIA10Y"):
        q = ("https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol?symbols=" + s +
             "&requestMethod=itv&noform=1&partnerId=2&fund=1&exthrs=1&output=json&events=1")
        try:
            x = requests.get(q, headers=UA, timeout=30).json()["FormattedQuoteResult"]["FormattedQuote"][0]
            out["q_" + s] = [x.get("name"), x.get("last"), x.get("code")]
        except Exception as e:
            out["q_" + s] = str(e)[:80]
    for s in ("TWD=", "EMXC"):
        b = requests.get(f"https://ts-api.cnbc.com/harmony/app/bars/{s}/1D/20150101000000/20261128000000/adjusted/EST5EDT.json", headers=UA, timeout=30).json()
        bars = (b.get("barData") or {}).get("priceBars") or []
        out["bars_" + s] = [len(bars), bars[0]["tradeTime"] if bars else None]
    u = ("https://push2his.eastmoney.com/api/qt/stock/kline/get?secid={}&fields1=f1,f2,f3&fields2=f51,f52,f53"
         "&klt=101&fqt=0&beg=20150101&end=20500101")
    for sid in ("105.EMXC", "107.EMXC"):
        d = (requests.get(u.format(sid), headers=dict(UA, Referer="https://quote.eastmoney.com/"), timeout=30).json() or {}).get("data") or {}
        k = d.get("klines") or []
        out["em_" + sid] = [len(k), k[0] if k else None]
    return out
guard("bonos", bonos)
os.makedirs("diagnostico", exist_ok=True)
json.dump(OUT, open("diagnostico/fuentes8.json", "w"), ensure_ascii=False, indent=1)
