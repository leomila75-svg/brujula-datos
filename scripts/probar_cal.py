"""Diagnóstico: WIRP completo y fuentes para el calendario económico (idea 5)."""
import json, os, sys, re, time
sys.path.insert(0, os.path.dirname(__file__))
from comun import get
out = {}
def prueba(n, fn):
    t = time.time()
    try: out[n] = fn()
    except Exception as e: out[n] = {"error": f"{type(e).__name__}: {e}"[:300]}
    print(n, json.dumps(out[n], ensure_ascii=False)[:600], round(time.time() - t, 1), flush=True)
import wirp
prueba("wirp", lambda: wirp.construir_wirp())
prueba("wirp_json", lambda: json.load(open("datos/wirp.json"))["regiones"])
prueba("ff_next", lambda: (lambda js: {"n": len(js), "ej": [x for x in js if x.get("country") in ("USD", "EUR", "CNY") and x.get("impact") == "High"][:8]})(get("https://nfs.faireconomy.media/ff_calendar_nextweek.json").json()))
prueba("ff_this_keys", lambda: sorted(get("https://nfs.faireconomy.media/ff_calendar_thisweek.json").json()[0].keys()))
def dane():
    r = get("https://www.dane.gov.co/index.php/calendario", timeout=(10, 40))
    t = re.sub(r"<[^>]+>", " ", r.text); t = re.sub(r"\s+", " ", t)
    i = t.find("IPC")
    return {"status": r.status_code, "len": len(r.text), "muestra": t[max(0, i - 300): i + 700]}
prueba("dane_calendario", dane)
def banrep():
    r = get("https://www.banrep.gov.co/es/calendario-junta-directiva", timeout=(10, 40))
    t = re.sub(r"<[^>]+>", " ", r.text); t = re.sub(r"\s+", " ", t)
    i = t.lower().find("2027") if "2027" in t else t.lower().find("2026")
    return {"status": r.status_code, "muestra": t[max(0, i - 400): i + 900]}
prueba("banrep_calendario", banrep)
def bls():
    r = get("https://api.bls.gov/publicAPI/v1/timeseries/data/LNS14000000", timeout=(10, 40)).json()
    d = r["Results"]["series"][0]["data"]
    return {"status": r.get("status"), "n": len(d), "ultimo": d[0]}
prueba("bls_desempleo", bls)
def eurostat():
    u = "https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/une_rt_m?geo=EA20&s_adj=SA&age=TOTAL&sex=T&unit=PC_ACT&sinceTimePeriod=2024-01"
    js = get(u, timeout=(10, 60)).json()
    t = js["dimension"]["time"]["category"]["index"]; v = js["value"]
    k = max(t, key=t.get)
    return {"n": len(v), "ultimo": (k, v.get(str(t[k])))}
prueba("eurostat_desempleo", eurostat)
def oecd():
    u = ("https://sdmx.oecd.org/public/rest/data/OECD.SDD.NAD,DSD_NAMAIN1@DF_QNA_EXPENDITURE_GROWTH_OECD,1.1/"
         "Q..USA+EA20+CHN+COL+BRA+IND+KOR+ZAF.S1..B1GQ......G1.?startPeriod=2024-Q1&dimensionAtObservation=AllDimensions&format=csvfilewithlabels")
    r = get(u, timeout=(10, 90))
    lines = r.text.splitlines()
    return {"status": r.status_code, "n": len(lines), "cab": lines[0][:300] if lines else None, "ej": lines[1:4]}
prueba("oecd_pib", oecd)
os.makedirs("diagnostico", exist_ok=True)
json.dump(out, open("diagnostico/calendario.json", "w"), ensure_ascii=False, indent=1)
