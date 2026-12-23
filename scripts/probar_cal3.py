"""Diagnóstico (23-dic-2026): fuentes públicas de datos observados del calendario económico."""
import json, os, requests, datetime as dt
OUT = "diagnostico/cal3.txt"
os.makedirs("diagnostico", exist_ok=True)
H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
     "Accept": "application/json, text/plain, */*", "Accept-Language": "en-US,en;q=0.9", "Origin": "https://www.nasdaq.com", "Referer": "https://www.nasdaq.com/"}
log = []
def p(*a):
    s = " ".join(str(x) for x in a); print(s); log.append(s)
for d in ["2026-12-16", "2026-12-18", "2026-12-19", "2026-12-22", "2026-12-23"]:
    try:
        r = requests.get(f"https://api.nasdaq.com/api/calendar/economicevents?date={d}", headers=H, timeout=30)
        p("nasdaq", d, r.status_code, len(r.text))
        j = r.json()
        rows = ((j.get("data") or {}).get("rows")) or []
        p("  filas", len(rows))
        for x in rows[:40]:
            p("   ", json.dumps(x, ensure_ascii=False)[:300])
    except Exception as e:
        p("nasdaq error", d, e)
for u in ["https://www.forexfactory.com/calendar?day=dec22.2026", "https://calendar-api.fxstreet.com/en/api/v1/eventDates/2026-12-22T00:00:00Z/2026-12-23T23:59:59Z",
          "https://finviz.com/calendar/economic", "https://api.tradingeconomics.com/calendar/country/united%20states/2026-12-22/2026-12-23?c=guest:guest&f=json",
          "https://query1.finance.yahoo.com/v8/finance/chart/%5EVIX?interval=5m&range=1d"]:
    try:
        r = requests.get(u, headers={"User-Agent": H["User-Agent"], "Accept": "*/*", "Referer": "https://www.fxstreet.com/"}, timeout=30)
        p("url", u, r.status_code, len(r.text), r.text[:400].replace("\n", " "))
    except Exception as e:
        p("url error", u, e)
open(OUT, "w").write("\n".join(log))
