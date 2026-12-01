"""Expectativas de tasas de política por región («WIRP», idea 8): tasa de hoy y lo que descuenta el mercado.

Salida: datos/wirp.json. Fuentes públicas sin clave:
- EE.UU.: Fed de Atlanta, Market Probability Tracker (opciones de CME sobre futuros de SOFR a 3 meses), uso no
  comercial con atribución; tasa actual de la Fed de Nueva York (EFFR, SOFR y rango objetivo).
- Zona euro: BCE (tasa de depósito, €STR y curva AAA a 3, 6, 12 y 24 meses).
- Colombia: Banco de la República (tasa de política e IBR efectiva a 1, 3, 6 y 12 meses).
- China: chinamoney (Shibor y repo a 7 días) y bono a 2 años (CNBC).
- EM sin China: tasas de política del BIS; expectativa de mercado solo en Brasil (bono a 1 año, CNBC).
"""
import csv, io, json, os, datetime as dt
from comun import get, leer, guardar, log, RAIZ
import fuentes as F

MPT = ("https://www.atlantafed.org/-/media/Project/Atlanta/FRBA/Documents/research-and-data/data/"
       "market-probability-tracker/mpt_histdata.xlsx")
IBR = {"1m": 15325, "3m": 15326, "6m": 16561, "12m": 16563}
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


def _ecb(flujo, clave, n=5):
    u = f"https://data-api.ecb.europa.eu/service/data/{flujo}/{clave}?format=csvdata&detail=dataonly&lastNObservations={n}"
    rows = list(csv.DictReader(io.StringIO(get(u, timeout=(10, 60)).text)))
    return [(r["TIME_PERIOD"], float(r["OBS_VALUE"])) for r in rows if r.get("OBS_VALUE")]


def _ult(serie):
    k = max(serie)
    return k, serie[k]


def eeuu():
    effr = get("https://markets.newyorkfed.org/api/rates/unsecured/effr/last/1.json").json()["refRates"][0]
    sofr = get("https://markets.newyorkfed.org/api/rates/secured/sofr/last/1.json").json()["refRates"][0]
    lo, hi = float(effr["targetRateFrom"]), float(effr["targetRateTo"])
    out = {"nombre": "EE.UU. · Fed", "politica": {"valor": (lo + hi) / 2, "texto": f"{lo:.2f}–{hi:.2f} %".replace(".", ","),
                                                   "fecha": effr["effectiveDate"]},
           "referencia": {"nombre": "SOFR", "valor": float(sofr["percentRate"]), "fecha": sofr["effectiveDate"]},
           "fuente": "Fed de Atlanta, Market Probability Tracker (opciones de CME sobre futuros de SOFR a 3 meses); Fed de Nueva York",
           "nota": "Promedio esperado del SOFR en cada trimestre. El SOFR suele estar unos 10 pb por encima de la tasa efectiva de la Fed.",
           "mercado": []}
    import pandas as pd
    df = pd.read_excel(io.BytesIO(get(MPT, timeout=(10, 180)).content), sheet_name="DATA")
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    f = df["date"].max()
    d = df[(df["date"] == f) & df["field"].isin(["Rate: mean", "Prob: cut", "Prob: hike"])]
    piv = d.pivot_table(index="reference_start", columns="field", values="value", aggfunc="first").sort_index()
    ref = out["referencia"]["valor"]
    for k, r in list(piv.iterrows())[:6]:
        k = pd.Timestamp(k)
        tasa = float(r.get("Rate: mean"))
        if tasa > 20:                       # el archivo trae la tasa en puntos básicos
            tasa /= 100
        out["mercado"].append({"plazo": f"{MESES[k.month - 1]}-{str(k.year)[2:]}", "desde": k.date().isoformat(), "tasa": round(tasa, 3),
                               "cambio_pb": round((tasa - ref) * 100), "prob_recorte": round(float(r.get("Prob: cut", 0) or 0)),
                               "prob_alza": round(float(r.get("Prob: hike", 0) or 0))})
    out["fecha_mercado"] = str(pd.Timestamp(f).date())
    return out


def zona_euro():
    dfr = _ecb("FM", "D.U2.EUR.4F.KR.DFR.LEV")[-1]
    estr = _ecb("EST", "B.EU000A2X2A25.WT")[-1]
    out = {"nombre": "Zona euro · BCE", "politica": {"valor": dfr[1], "texto": f"{dfr[1]:.2f} %".replace(".", ","), "fecha": dfr[0]},
           "referencia": {"nombre": "€STR", "valor": estr[1], "fecha": estr[0]},
           "fuente": "BCE: tasa de depósito, €STR y curva de bonos AAA de la zona euro",
           "nota": "Aproximación con la curva de bonos AAA: incluye una prima por plazo, por eso exagera algo las alzas.", "mercado": []}
    for plazo, cod in (("3 meses", "3M"), ("6 meses", "6M"), ("1 año", "1Y"), ("2 años", "2Y")):
        f, v = _ecb("YC", f"B.U2.EUR.4F.G_N_A.SV_C_YM.SR_{cod}")[-1]
        out["mercado"].append({"plazo": plazo, "tasa": round(v, 3), "cambio_pb": round((v - estr[1]) * 100)})
        out["fecha_mercado"] = f
    return out


def colombia():
    tf, tv = _ult(F.suameca_serie(59))
    o_f, o_v = _ult(F.suameca_serie(15324))
    out = {"nombre": "Colombia · Banco de la República", "politica": {"valor": tv, "texto": f"{tv:.2f} %".replace(".", ","), "fecha": tf},
           "referencia": {"nombre": "IBR overnight", "valor": o_v, "fecha": o_f},
           "fuente": "Banco de la República (SUAMECA): tasa de política e IBR efectiva",
           "nota": "La IBR a cada plazo es el promedio esperado de la tasa overnight en ese período.", "mercado": []}
    for plazo, i in (("1 mes", IBR["1m"]), ("3 meses", IBR["3m"]), ("6 meses", IBR["6m"]), ("12 meses", IBR["12m"])):
        f, v = _ult(F.suameca_serie(i))
        out["mercado"].append({"plazo": plazo, "tasa": round(v, 3), "cambio_pb": round((v - tv) * 100)})
        out["fecha_mercado"] = f
    return out


def china():
    js = get("https://www.chinamoney.com.cn/r/cms/www/chinamoney/data/shibor/shibor.json", timeout=(10, 30)).json()
    sh = {r["termCode"]: float(r["shibor"]) for r in js.get("records", []) if r.get("shibor")}
    rp = get("https://www.chinamoney.com.cn/r/cms/www/chinamoney/data/currency/frr.json", timeout=(10, 30)).json()
    fr7 = None
    for r in rp.get("records", []):
        if str(r.get("productCode", "")).upper().startswith("FR007"):
            try:
                fr7 = float(r.get("value") or r.get("frr") or r.get("rate"))
            except (TypeError, ValueError):
                pass
    ref = fr7 or sh.get("1W")
    fecha = (js.get("data") or {}).get("showDateCN", "")[:10]
    out = {"nombre": "China · PBoC", "politica": {"valor": ref, "texto": f"{ref:.2f} %".replace(".", ",") if ref else "—", "fecha": fecha},
           "referencia": {"nombre": "Repo a 7 días" if fr7 else "Shibor a 1 semana", "valor": ref, "fecha": fecha},
           "fuente": "chinamoney (Shibor y repo a 7 días) y bono del gobierno a 2 años (CNBC)",
           "nota": "Aproximación: China no tiene un mercado público de expectativas de tasas; se compara la curva corta con el repo a 7 días.",
           "mercado": [], "fecha_mercado": fecha}
    for plazo, k in (("3 meses", "3M"), ("6 meses", "6M"), ("1 año", "1Y")):
        if k in sh and ref:
            out["mercado"].append({"plazo": f"Shibor {plazo}", "tasa": sh[k], "cambio_pb": round((sh[k] - ref) * 100)})
    try:
        f, v = _ult(F.cnbc_bars("CN2Y-CN", beg=(dt.date.today() - dt.timedelta(days=20)).isoformat()))
        if ref:
            out["mercado"].append({"plazo": "Bono a 2 años", "tasa": v, "cambio_pb": round((v - ref) * 100)})
    except Exception as e:  # noqa
        log("wirp CN2Y", e)
    return out


def emergentes():
    u = "https://stats.bis.org/api/v1/data/WS_CBPOL/D.KR+IN+BR+ZA+TW/all?format=csv&startPeriod=" + \
        (dt.date.today() - dt.timedelta(days=120)).isoformat()
    ult = {}
    for r in csv.DictReader(io.StringIO(get(u, timeout=(10, 120)).text)):
        if r.get("OBS_VALUE") not in (None, "", "NaN"):
            ult[r["REF_AREA"]] = (r["TIME_PERIOD"], float(r["OBS_VALUE"]))
    nombres = {"KR": "Corea", "IN": "India", "BR": "Brasil", "ZA": "Sudáfrica", "TW": "Taiwán"}
    paises = []
    for c in ("TW", "KR", "IN", "BR", "ZA"):
        p = {"pais": nombres[c], "politica": ult[c][1] if c in ult else None, "fecha": ult[c][0] if c in ult else None}
        if c == "BR":
            try:
                f, v = _ult(F.cnbc_bars("BR1Y-BR", beg=(dt.date.today() - dt.timedelta(days=20)).isoformat()))
                p["mercado_1a"] = v
                if p["politica"] is not None:
                    p["cambio_pb"] = round((v - p["politica"]) * 100)
            except Exception as e:  # noqa
                log("wirp BR1Y", e)
        paises.append(p)
    return {"nombre": "EM sin China", "paises": paises,
            "fuente": "BIS (tasas de política); Brasil: bono a 1 año (CNBC)",
            "nota": "Solo Brasil tiene una tasa de mercado diaria gratuita; en los demás se muestra la tasa de política."}


def construir_wirp():
    out = {"v": 1, "generado": dt.datetime.utcnow().isoformat(timespec="seconds") + "Z", "regiones": {}}
    info = {}
    for k, fn in (("us", eeuu), ("eu", zona_euro), ("co", colombia), ("cn", china), ("em", emergentes)):
        try:
            out["regiones"][k] = fn()
            info[k] = "ok"
        except Exception as e:  # noqa
            log("wirp", k, e)
            info[k] = f"{type(e).__name__}: {e}"[:160]
    # Historia del cambio esperado a ~12 meses (para ver cómo se mueven las expectativas)
    hist = leer("wirp_hist.json", {})
    hoy = dt.date.today().isoformat()
    fila = {}
    R = out["regiones"]
    if "us" in R and R["us"].get("mercado"):
        m = R["us"]["mercado"]; fila["us"] = m[min(3, len(m) - 1)]["cambio_pb"]
    if "eu" in R:
        fila["eu"] = next((x["cambio_pb"] for x in R["eu"]["mercado"] if x["plazo"] == "1 año"), None)
    if "co" in R:
        fila["co"] = next((x["cambio_pb"] for x in R["co"]["mercado"] if x["plazo"] == "12 meses"), None)
    if "cn" in R:
        fila["cn"] = next((x["cambio_pb"] for x in R["cn"]["mercado"] if "1 año" in x["plazo"]), None)
    if fila:
        hist[hoy] = fila
        hist = dict(sorted(hist.items())[-760:])
        guardar("wirp_hist.json", hist)
    out["historia_12m"] = hist
    if not out["regiones"]:
        raise RuntimeError("ninguna fuente de WIRP respondió")
    # Si una región falló hoy, se conserva la de la corrida anterior (marcada como tal).
    p = os.path.join(RAIZ, "datos", "wirp.json")
    if os.path.exists(p):
        try:
            prev = json.load(open(p))
            for k, v in prev.get("regiones", {}).items():
                if k not in out["regiones"]:
                    v["anterior"] = True
                    out["regiones"][k] = v
        except Exception:  # noqa
            pass
    with open(p, "w") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))
    return info
