"""Calendario de datos económicos por región (idea 5): próximas publicaciones y la serie de cada dato.

Salida: datos/calendario.json.
- Eventos de EE.UU., Zona euro y China: calendario semanal público de Forex Factory (dato esperado y anterior).
- Colombia: calendario de publicaciones del DANE (IPC, mercado laboral, PIB) y reuniones del Banco de la República
  (agenda_manual.json, porque su página bloquea las consultas automáticas).
- Series para graficar: inflación anual (BIS), desempleo (BLS, Eurostat y OCDE), PIB trimestral (OCDE) y tasas de
  política (BIS).
"""
import csv, io, json, os, re, datetime as dt
from comun import get, leer, log, RAIZ

FF = ["https://nfs.faireconomy.media/ff_calendar_thisweek.json", "https://nfs.faireconomy.media/ff_calendar_nextweek.json"]
REG_FF = {"USD": "us", "EUR": "eu", "CNY": "cn"}
PAIS_EU = {"German": "Alemania", "French": "Francia", "Italian": "Italia", "Spanish": "España"}
CATS = [  # (patrón en el título, categoría, título en español)
    (r"Federal Funds Rate", "tasas", "Decisión de tasas de la Fed"),
    (r"FOMC (Statement|Press Conference)", "tasas", "Comunicado y rueda de prensa de la Fed"),
    (r"Main Refinancing Rate", "tasas", "Decisión de tasas del BCE"),
    (r"ECB Press Conference", "tasas", "Rueda de prensa del BCE"),
    (r"Loan Prime Rate", "tasas", "Tasa preferencial de préstamos (LPR)"),
    (r"Inflation Expectations", "inflacion", "Expectativas de inflación (U. de Michigan)"),
    (r"Core PCE Price Index", "inflacion", "Inflación PCE básica"),
    (r"Core CPI", "inflacion", "Inflación básica (IPC)"),
    (r"CPI|Inflation", "inflacion", "Inflación (IPC)"),
    (r"Non-Farm Employment Change", "empleo", "Nómina no agrícola"),
    (r"ADP Non-Farm", "empleo", "Empleo privado ADP"),
    (r"Unemployment Claims", "empleo", "Solicitudes de subsidio por desempleo"),
    (r"Unemployment Rate", "empleo", "Tasa de desempleo"),
    (r"JOLTS", "empleo", "Vacantes laborales (JOLTS)"),
    (r"GDP", "pib", "PIB"),
    (r"ISM Manufacturing PMI", "pmi", "PMI manufacturero ISM"),
    (r"ISM Services PMI", "pmi", "PMI de servicios ISM"),
    (r"Manufacturing PMI", "pmi", "PMI manufacturero"),
    (r"Services PMI", "pmi", "PMI de servicios"),
    (r"Composite PMI", "pmi", "PMI compuesto"),
]
SERIE = {("us", "inflacion"): "ipc_US", ("eu", "inflacion"): "ipc_XM", ("cn", "inflacion"): "ipc_CN", ("co", "inflacion"): "ipc_CO",
         ("us", "empleo"): "des_US", ("eu", "empleo"): "des_EA", ("co", "empleo"): "des_CO",
         ("us", "pib"): "pib_USA", ("eu", "pib"): "pib_EA20", ("cn", "pib"): "pib_CHN", ("co", "pib"): "pib_COL",
         ("us", "tasas"): "tasa_US", ("eu", "tasas"): "tasa_XM", ("cn", "tasas"): "tasa_CN", ("co", "tasas"): "tasa_CO"}
MESES = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7, "agosto": 8,
         "septiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12}


def serie_de(reg, cat, titulo):
    """Serie que se grafica para un evento: solo cuando el dato publicado es el mismo de la serie."""
    if cat == "empleo" and not re.search(r"Unemployment Rate", titulo):
        return None
    if cat == "inflacion" and re.search(r"Expectations|PCE|PPI", titulo):
        return None
    if cat == "pmi":
        return None
    return SERIE.get((reg, cat))


def eventos_ff():
    out, vistos = [], set()
    for u in FF:
        try:
            js = get(u, tries=2).json()
        except Exception as e:  # noqa
            log("calendario FF", u[-20:], e)
            continue
        for x in js:
            reg = REG_FF.get(x.get("country"))
            if not reg or x.get("impact") not in ("High", "Medium"):
                continue
            t = x.get("title", "")
            cat = next(((c, es) for p, c, es in CATS if re.search(p, t)), None)
            if not cat:
                continue
            pais = next((v for k, v in PAIS_EU.items() if t.startswith(k + " ")), None)
            tit = (pais + " · " if pais else "") + cat[1]
            if re.search(r"\bm/m\b", t):
                tit += " (mensual)"
            elif re.search(r"\by/y\b", t):
                tit += " (anual)"
            elif re.search(r"\bq/q\b", t):
                tit += " (trimestral)"
            if re.search(r"Flash|Prelim", t):
                tit += ", preliminar"
            clave = (x.get("date"), t, x.get("country"))
            if clave in vistos:
                continue
            vistos.add(clave)
            out.append({"fecha": x.get("date"), "region": reg, "titulo": tit, "original": t, "categoria": cat[0],
                        "impacto": "alto" if x.get("impact") == "High" else "medio", "pronostico": x.get("forecast") or None,
                        "anterior": x.get("previous") or None, "serie": serie_de(reg, cat[0], t), "fuente": "Forex Factory"})
    return out


def eventos_dane():
    r = get("https://www.dane.gov.co/index.php/calendario", timeout=(10, 40))
    t = re.sub(r"<[^>]+>", " ", r.text)
    t = re.sub(r"\s+", " ", t)
    pat = re.compile(r"(Lunes|Martes|Miércoles|Jueves|Viernes|Sábado|Domingo), (\d{1,2}) (" + "|".join(m.capitalize() for m in MESES) + r") (\d{4})")
    ms = list(pat.finditer(t))
    out = []
    for i, m in enumerate(ms):
        d = dt.date(int(m.group(4)), MESES[m.group(3).lower()], int(m.group(2)))
        txt = t[m.end(): ms[i + 1].start() if i + 1 < len(ms) else m.end() + 3000]
        for patron, cat, tit in ((r"Índice de Precios al Consumidor \(IPC\)", "inflacion", "Inflación (IPC) · DANE"),
                                 (r"Mercado laboral \(GEIH\)|GEIH - Mercado laboral(?! de| para)|Gran Encuesta Integrada de Hogares", "empleo", "Mercado laboral (desempleo) · DANE"),
                                 (r"Producto Interno Bruto \(PIB\)", "pib", "PIB · DANE")):
            if re.search(patron, txt):
                out.append({"fecha": d.isoformat() + "T00:00:00-05:00", "region": "co", "titulo": tit, "categoria": cat, "impacto": "alto",
                            "pronostico": None, "anterior": None, "serie": SERIE.get(("co", cat)), "fuente": "DANE"})
    return out


def eventos_manuales():
    p = os.path.join(RAIZ, "scripts", "agenda_manual.json")
    if not os.path.exists(p):
        return []
    return [dict(x, serie=SERIE.get((x["region"], x["categoria"]))) for x in json.load(open(p))]


# ------------------------------------------------------------------ series
def serie_ipc():
    ipc = leer("ipc.json", {})
    out = {}
    nombres = {"US": "EE.UU.", "XM": "Zona euro", "CN": "China", "CO": "Colombia", "BR": "Brasil", "IN": "India", "KR": "Corea", "ZA": "Sudáfrica"}
    for c, nom in nombres.items():
        s = ipc.get(c) or {}
        ks = sorted(s)
        datos = []
        for k in ks:
            a = f"{int(k[:4]) - 1}{k[4:]}"
            if a in s and s[a]:
                datos.append([k, round((s[k] / s[a] - 1) * 100, 2)])
        if datos:
            out["ipc_" + c] = {"nombre": f"Inflación anual · {nom}", "unidad": "%", "frec": "M", "fuente": "BIS (IPC)", "datos": datos[-120:]}
    return out


def serie_tasas():
    u = "https://stats.bis.org/api/v1/data/WS_CBPOL/D.US+XM+CN+CO+BR+IN+KR+ZA/all?format=csv&startPeriod=2016-01-01"
    mes = {}
    for r in csv.DictReader(io.StringIO(get(u, timeout=(10, 120)).text)):
        if r.get("OBS_VALUE") not in (None, "", "NaN"):
            mes.setdefault(r["REF_AREA"], {})[r["TIME_PERIOD"][:7]] = float(r["OBS_VALUE"])
    nombres = {"US": "EE.UU. (Fed)", "XM": "Zona euro (BCE)", "CN": "China", "CO": "Colombia (BanRep)", "BR": "Brasil", "IN": "India", "KR": "Corea", "ZA": "Sudáfrica"}
    return {"tasa_" + c: {"nombre": f"Tasa de política · {nombres[c]}", "unidad": "%", "frec": "M", "fuente": "BIS",
                          "datos": [[k, v] for k, v in sorted(s.items())]} for c, s in mes.items()}


def serie_desempleo():
    out = {}
    try:
        js = get("https://api.bls.gov/publicAPI/v1/timeseries/data/LNS14000000", timeout=(10, 40)).json()
        d = js["Results"]["series"][0]["data"]
        out["des_US"] = {"nombre": "Tasa de desempleo · EE.UU.", "unidad": "%", "frec": "M", "fuente": "BLS",
                         "datos": sorted([[f"{x['year']}-{x['period'][1:]}", float(x["value"])] for x in d if x["period"].startswith("M") and x["period"] != "M13"])}
    except Exception as e:  # noqa
        log("calendario BLS", e)
    for geo in ("EA20", "EA"):
        try:
            u = ("https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/une_rt_m?geo=" + geo +
                 "&s_adj=SA&age=TOTAL&sex=T&unit=PC_ACT&sinceTimePeriod=2018-01")
            js = get(u, timeout=(10, 60)).json()
            idx = js["dimension"]["time"]["category"]["index"]
            val = js.get("value", {})
            datos = sorted([[k, float(val[str(i)])] for k, i in idx.items() if str(i) in val])
            if datos:
                out["des_EA"] = {"nombre": "Tasa de desempleo · Zona euro", "unidad": "%", "frec": "M", "fuente": "Eurostat", "datos": datos}
                break
        except Exception as e:  # noqa
            log("calendario Eurostat", geo, e)
    try:
        u = ("https://sdmx.oecd.org/public/rest/data/OECD.SDD.TPS,DSD_LFS@DF_IALFS_UNE_M,1.0/COL+USA+EA20..._Z.Y._T.Y_GE15..M"
             "?startPeriod=2018-01&dimensionAtObservation=AllDimensions&format=csvfilewithlabels")
        rows = list(csv.DictReader(io.StringIO(get(u, timeout=(10, 90)).text)))
        por = {}
        for r in rows:
            if r.get("OBS_VALUE"):
                por.setdefault(r["REF_AREA"], {})[r["TIME_PERIOD"]] = round(float(r["OBS_VALUE"]), 2)
        for area, clave, nom in (("COL", "des_CO", "Colombia"), ("USA", "des_US", "EE.UU."), ("EA20", "des_EA", "Zona euro")):
            if por.get(area) and clave not in out:
                out[clave] = {"nombre": f"Tasa de desempleo · {nom}", "unidad": "%", "frec": "M", "fuente": "OCDE",
                              "datos": [list(x) for x in sorted(por[area].items())]}
    except Exception as e:  # noqa
        log("calendario OCDE desempleo", e)
    return out


def serie_pib():
    u = ("https://sdmx.oecd.org/public/rest/data/OECD.SDD.NAD,DSD_NAMAIN1@DF_QNA_EXPENDITURE_GROWTH_OECD,1.1/"
         "Q..USA+EA20+CHN+COL+BRA+IND+KOR+ZAF.S1..B1GQ......G1.?startPeriod=2016-Q1&dimensionAtObservation=AllDimensions&format=csvfilewithlabels")
    rows = list(csv.DictReader(io.StringIO(get(u, timeout=(10, 90)).text)))
    nombres = {"USA": "EE.UU.", "EA20": "Zona euro", "CHN": "China", "COL": "Colombia", "BRA": "Brasil", "IND": "India", "KOR": "Corea", "ZAF": "Sudáfrica"}
    s = {}
    for r in rows:
        if r.get("OBS_VALUE"):
            s.setdefault(r["REF_AREA"], {})[r["TIME_PERIOD"]] = round(float(r["OBS_VALUE"]), 2)
    return {"pib_" + c: {"nombre": f"PIB, variación trimestral · {nombres.get(c, c)}", "unidad": "%", "frec": "T", "fuente": "OCDE",
                         "datos": [[k, v] for k, v in sorted(x.items())]} for c, x in s.items()}


def construir_calendario():
    eventos, info = [], {}
    for nombre, fn in (("ff", eventos_ff), ("dane", eventos_dane), ("manual", eventos_manuales)):
        try:
            e = fn(); eventos += e; info[nombre] = len(e)
        except Exception as ex:  # noqa
            log("calendario", nombre, ex); info[nombre] = f"error: {ex}"[:120]
    hoy = dt.date.today()
    eventos = [e for e in eventos if hoy - dt.timedelta(days=7) <= dt.date.fromisoformat(e["fecha"][:10]) <= hoy + dt.timedelta(days=21)]
    eventos.sort(key=lambda e: e["fecha"])
    series = {}
    for nombre, fn in (("ipc", serie_ipc), ("tasas", serie_tasas), ("desempleo", serie_desempleo), ("pib", serie_pib)):
        try:
            x = fn(); series.update(x); info["s_" + nombre] = len(x)
        except Exception as ex:  # noqa
            log("calendario serie", nombre, ex); info["s_" + nombre] = f"error: {ex}"[:120]
    # el último dato de cada serie acompaña al evento (para mostrar «último» cuando no hay pronóstico)
    for e in eventos:
        s = series.get(e.get("serie") or "")
        if s and s["datos"]:
            e["ultimo"] = s["datos"][-1]
    out = {"v": 1, "generado": dt.datetime.utcnow().isoformat(timespec="seconds") + "Z", "eventos": eventos, "series": series,
           "nota": "EE.UU., Zona euro y China: calendario de Forex Factory (dato esperado y anterior). Colombia: DANE y Banco de la República. "
                   "EM sin China: sin calendario público gratuito; se muestran sus tasas de política e inflación."}
    with open(os.path.join(RAIZ, "datos", "calendario.json"), "w") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))
    return info
