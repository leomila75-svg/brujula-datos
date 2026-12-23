"""Calendario de datos económicos por región (idea 5): próximas publicaciones y la serie de cada dato.

Salida: datos/calendario.json.
- v5.2 (23-dic-2026): calendario público de FXStreet para EE.UU., Zona euro, China, Colombia y los principales
  emergentes, con el dato OBSERVADO, el esperado (consenso) y el anterior, y la sorpresa calificada: positiva,
  negativa o en línea (para la economía y los mercados) y leve, moderada o fuerte (desvío estándar del dato frente a
  sus sorpresas históricas, que publica FXStreet). Forex Factory queda de respaldo si FXStreet no responde.
- Eventos de EE.UU., Zona euro y China (respaldo): calendario semanal público de Forex Factory (esperado y anterior).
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


# ------------------------------------------------------------------ FXStreet (con dato observado)
FXS = "https://calendar-api.fxstreet.com/en/api/v1/eventDates/{a}T00:00:00Z/{b}T23:59:59Z"
FXS_H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
         "Accept": "application/json", "Referer": "https://www.fxstreet.com/", "Origin": "https://www.fxstreet.com"}
PAIS_FXS = {"US": ("us", None), "EMU": ("eu", None), "DE": ("eu", "Alemania"), "FR": ("eu", "Francia"), "IT": ("eu", "Italia"),
            "ES": ("eu", "España"), "CN": ("cn", None), "CO": ("co", None), "BR": ("em", "Brasil"), "MX": ("em", "México"),
            "IN": ("em", "India"), "KR": ("em", "Corea"), "ZA": ("em", "Sudáfrica"), "TW": ("em", "Taiwán"), "CL": ("em", "Chile"),
            "ID": ("em", "Indonesia"), "TR": ("em", "Turquía"), "PL": ("em", "Polonia"), "SA": ("em", "Arabia Saudita"), "PE": ("em", "Perú")}
BANCO = {"US": "de la Fed", "EMU": "del BCE", "CN": "del Banco Popular de China", "CO": "del Banco de la República", "BR": "del Banco Central de Brasil",
         "MX": "de Banxico", "IN": "del Banco de la Reserva de India", "KR": "del Banco de Corea", "ZA": "del Banco de Reserva de Sudáfrica",
         "CL": "del Banco Central de Chile", "PE": "del BCRP", "TR": "del Banco Central de Turquía", "PL": "del Banco Nacional de Polonia",
         "ID": "del Banco de Indonesia", "TW": "del Banco Central de Taiwán"}
# (patrón, categoría, título en español, signo): signo +1 = un dato más alto que lo esperado es positivo para la
# economía y los mercados; −1 = negativo (inflación, desempleo, tasas); 0 = solo se dice si quedó arriba o abajo.
CATS_FXS = [
    (r"Interest Rate Decision|Main Refinancing|Fed Funds|Monetary Policy Rate|Selic|Repo Rate|Policy Rate|Loan Prime Rate|^Interest Rate$|BCCH Interest Rate", "tasas", "Decisión de tasas {banco}", -1),
    (r"Rate On Deposit Facility", "tasas", "Tasa de depósito del BCE", -1),
    (r"FOMC Minutes", "tasas", "Minutas de la Fed", 0),
    (r"FOMC (Statement|Press Conference|Economic Projections)|ECB (Press Conference|Monetary Policy Statement)", "tasas", "Comunicado y rueda de prensa {banco}", 0),
    (r"Fed Chair .*(Speech|Testimony)|ECB President .*speech", "discurso", "Discurso del presidente {banco}", 0),
    (r"Core Personal Consumption Expenditures - Price Index \(YoY\)", "inflacion", "Inflación PCE básica (anual)", -1),
    (r"Core Personal Consumption Expenditures - Price Index \(MoM\)", "inflacion", "Inflación PCE básica (mensual)", -1),
    (r"^Personal Consumption Expenditures - Price Index \(YoY\)", "inflacion", "Inflación PCE (anual)", -1),
    (r"^Personal Consumption Expenditures - Price Index \(MoM\)", "inflacion", "Inflación PCE (mensual)", -1),
    (r"(Core Consumer Price Index|Consumer Price Index ex Food|CPI ex Food, Energy|Core Harmonized Index of Consumer Prices|Core Inflation).*\(YoY\)", "inflacion", "Inflación básica (anual)", -1),
    (r"(Core Consumer Price Index|Consumer Price Index ex Food|Core Harmonized Index of Consumer Prices).*\(MoM\)", "inflacion", "Inflación básica (mensual)", -1),
    (r"(Consumer Price Index|Harmonized Index of Consumer Prices|National Consumer Price Index|Inflation Rate|IPCA|CPI).*\(YoY\)", "inflacion", "Inflación (anual)", -1),
    (r"(Consumer Price Index|Harmonized Index of Consumer Prices|Inflation Rate|CPI).*\(MoM\)", "inflacion", "Inflación (mensual)", -1),
    (r"Producer Price Index ex Food & Energy \(YoY\)", "inflacion", "Precios al productor sin alimentos ni energía (anual)", -1),
    (r"Producer Price Index.*\(YoY\)", "inflacion", "Precios al productor (anual)", -1),
    (r"Producer Price Index.*\(MoM\)", "inflacion", "Precios al productor (mensual)", -1),
    (r"UoM 1-year Consumer Inflation", "inflacion", "Expectativas de inflación a 1 año (U. de Michigan)", -1),
    (r"Nonfarm Payrolls", "empleo", "Nómina no agrícola", 1),
    (r"ADP Employment Change$", "empleo", "Empleo privado ADP", 1),
    (r"Initial Jobless Claims", "empleo", "Solicitudes iniciales de subsidio por desempleo", -1),
    (r"Unemployment Rate|Jobless Rate$", "empleo", "Tasa de desempleo", -1),
    (r"JOLTS Job Openings", "empleo", "Vacantes laborales (JOLTS)", 1),
    (r"Average Hourly Earnings \(YoY\)", "empleo", "Salario por hora (anual)", 0),
    (r"Gross Domestic Product Annualized", "pib", "PIB (trimestral anualizado)", 1),
    (r"Gross Domestic Product \(QoQ\)|GDP \(QoQ\)", "pib", "PIB (trimestral)", 1),
    (r"Gross Domestic Product \(YoY\)|GDP \(YoY\)", "pib", "PIB (anual)", 1),
    (r"ISM Manufacturing PMI", "pmi", "PMI manufacturero ISM", 1),
    (r"ISM Services PMI", "pmi", "PMI de servicios ISM", 1),
    (r"NBS Manufacturing PMI", "pmi", "PMI manufacturero oficial (NBS)", 1),
    (r"NBS Non-Manufacturing PMI", "pmi", "PMI no manufacturero oficial (NBS)", 1),
    (r"(RatingDog|Caixin|S&P Global|HCOB).*Manufacturing PMI", "pmi", "PMI manufacturero", 1),
    (r"(RatingDog|Caixin|S&P Global|HCOB).*Services PMI", "pmi", "PMI de servicios", 1),
    (r"(S&P Global|HCOB).*Composite PMI", "pmi", "PMI compuesto", 1),
    (r"Retail Sales Control Group", "consumo", "Ventas minoristas, grupo de control", 1),
    (r"Retail Sales \((MoM|YoY)\)", "consumo", "Ventas minoristas ({per})", 1),
    (r"Industrial Production.*\((MoM|YoY)\)|Industrial Output", "produccion", "Producción industrial ({per})", 1),
    (r"Durable Goods Orders$", "produccion", "Pedidos de bienes durables", 1),
    (r"Michigan Consumer Sentiment", "confianza", "Confianza del consumidor (U. de Michigan)", 1),
    (r"Conference Board Consumer Confidence|^Consumer Confidence$", "confianza", "Confianza del consumidor", 1),
    (r"IFO – Business Climate", "confianza", "Clima de negocios IFO", 1),
    (r"ZEW Survey – Economic Sentiment", "confianza", "Expectativas económicas ZEW", 1),
    (r"Trade Balance", "comercio", "Balanza comercial", 0),
]
PER = {"MoM": "mensual", "YoY": "anual", "QoQ": "trimestral"}


def _num_txt(v, unidad):
    if v is None:
        return None
    t = f"{v:,.2f}".rstrip("0").rstrip(".") if abs(v) < 1000 else f"{v:,.1f}".rstrip("0").rstrip(".")
    return t + ("%" if unidad == "%" else "")


def calificar(act, cons, desvio, signo, mejor, cat=None):
    """Sorpresa del dato frente al consenso: sentido (positiva / negativa / en línea, o arriba / abajo cuando no se
    sabe qué es bueno) y magnitud según el desvío estándar frente a sus sorpresas históricas (FXStreet).
    Decisiones de tasas: la magnitud va por la diferencia en puntos básicos (hasta 10 leve, hasta 25 moderada, más
    fuerte), porque cualquier movimiento no esperado de un banco central es relevante."""
    if act is None or cons is None:
        return None
    if cat == "tasas":
        bp = round(abs(act - cons) * 100)
        if bp == 0:
            return {"sentido": "en_linea", "magnitud": None, "desvio": None, "arriba": None, "pb": 0}
        arriba = act > cons
        mag = "leve" if bp <= 10 else "moderada" if bp <= 25 else "fuerte"
        return {"sentido": "negativa" if arriba else "positiva", "magnitud": mag, "desvio": None, "arriba": arriba, "pb": bp if arriba else -bp}
    if act == cons or (desvio is not None and abs(desvio) < 0.1):
        return {"sentido": "en_linea", "magnitud": None, "desvio": desvio, "arriba": None}
    arriba = act > cons
    d = abs(desvio) if desvio is not None else None
    mag = None if d is None else "leve" if d < 0.75 else "moderada" if d < 1.75 else "fuerte"
    if signo:
        sentido = "positiva" if (arriba and signo > 0) or (not arriba and signo < 0) else "negativa"
    elif mejor is not None:
        sentido = "positiva" if mejor else "negativa"
    else:
        sentido = "arriba" if arriba else "abajo"
    return {"sentido": sentido, "magnitud": mag, "desvio": desvio, "arriba": arriba}


def eventos_fxs():
    hoy = dt.date.today()
    js = get(FXS.format(a=(hoy - dt.timedelta(days=10)).isoformat(), b=(hoy + dt.timedelta(days=21)).isoformat()),
             headers=FXS_H, tries=2, timeout=(10, 60)).json()
    out, vistos = [], set()
    for x in js:
        cc = x.get("countryCode")
        if cc not in PAIS_FXS or x.get("isSpeech") and not re.search(r"Fed Chair|ECB President", x.get("name") or ""):
            continue
        reg, pais = PAIS_FXS[cc]
        vol = x.get("volatility")
        nombre = (x.get("name") or "").strip()
        cat = next(((c, es, sg) for p_, c, es, sg in CATS_FXS if re.search(p_, nombre, re.I)), None)
        if vol in (None, "NONE"):
            continue  # festivos
        # Colombia: FXStreet marca casi todo como de impacto bajo; entran todos los datos clasificados.
        # Emergentes: los de impacto alto y, de cualquier impacto, las tasas y la inflación.
        if reg == "co":
            if not cat:
                continue
            vol = "HIGH" if cat[0] in ("tasas", "inflacion", "empleo", "pib") else "MEDIUM"
        elif reg == "em":
            if not (vol == "HIGH" or (cat and cat[0] in ("tasas", "inflacion"))):
                continue
            if cat and cat[0] == "tasas":
                vol = "HIGH"
        elif vol not in ("HIGH", "MEDIUM") or not cat and vol != "HIGH":
            continue
        if not cat:
            if x.get("actual") is None and x.get("consensus") is None:
                continue  # reuniones y eventos sin dato
            cat = ("otros", nombre, 0)
        m = re.search(r"\((MoM|YoY|QoQ)\)", nombre)
        tit = cat[1].format(banco=BANCO.get(cc, "del banco central"), per=PER.get(m.group(1), "") if m else "").replace(" ()", "")
        if pais and cat[0] != "tasas":
            tit = f"{pais} · {tit}"
        elif pais:
            tit = tit + f" ({pais})" if "{banco}" not in cat[1] else tit
        if x.get("isPreliminary"):
            tit += ", preliminar"
        clave = (x.get("dateUtc"), tit, cc)
        if clave in vistos:
            continue
        vistos.add(clave)
        u = x.get("unit")
        act, cons, prev = x.get("actual"), x.get("consensus"), x.get("previous")
        fecha = dt.datetime.fromisoformat(x["dateUtc"].replace("Z", "+00:00")).astimezone(dt.timezone(dt.timedelta(hours=-5)))
        out.append({"fecha": fecha.isoformat(), "region": reg, "pais": cc, "titulo": tit, "original": nombre, "categoria": cat[0],
                    "impacto": "alto" if vol == "HIGH" else "medio", "todo_dia": bool(x.get("isAllDay")),
                    "pronostico": _num_txt(cons, u), "anterior": _num_txt(x.get("revised") if x.get("revised") is not None else prev, u),
                    "observado": _num_txt(act, u), "obs": act, "esp": cons, "ant": prev, "unidad": u,
                    "sorpresa": calificar(act, cons, x.get("ratioDeviation"), cat[2], x.get("isBetterThanExpected"), cat[0]),
                    "serie": serie_de(reg, cat[0], nombre), "fuente": "FXStreet"})
    return out


# ------------------------------------------------------------------ festivos de las bolsas y resultados de empresas
# v5.2 (23-dic): para «Para vigilar» y la publicación especial de los viernes (la semana que viene).
MERCADOS = [("us", "NYSE", "Bolsa de Nueva York"), ("co", "XBOG", "Bolsa de Colombia"), ("eu", "XETR", "Bolsa de Fráncfort"),
            ("cn", "XSHG", "Bolsa de Shanghái"), ("em", "BVMF", "B3 de Brasil"), ("em", "XMEX", "Bolsa Mexicana")]
FEST_ES = {"Christmas Day": "Navidad", "Christmas Holiday": "Navidad", "Christmas Eve": "Nochebuena", "New Year's Day": "Año Nuevo",
           "New Year's Eve": "Fin de año", "Martin Luther King Jr. Day": "Día de Martin Luther King", "Washington's Birthday": "Día de los Presidentes",
           "Good Friday": "Viernes Santo", "Easter Monday": "Lunes de Pascua", "Memorial Day": "Día de los Caídos",
           "Juneteenth National Independence Day": "Juneteenth", "Independence Day": "Día de la Independencia", "Labor Day": "Día del Trabajo",
           "Labour Day": "Día del Trabajo", "Thanksgiving Day": "Acción de Gracias", "Chinese New Year (Spring Festival)": "Año Nuevo chino",
           "Chinese New Year's Eve": "Víspera del Año Nuevo chino", "National Day": "Día Nacional", "Carnival": "Carnaval",
           "Christmas Eve Day": "Nochebuena", "Second Day of Christmas": "San Esteban", "Boxing Day": "San Esteban", "St. Stephen's Day": "San Esteban",
           "New Year's Eve Day": "Fin de año", "Heiligabend": "Nochebuena", "Erster Weihnachtstag": "Navidad", "Zweiter Weihnachtstag": "San Esteban",
           "Silvester": "Fin de año", "Neujahr": "Año Nuevo", "Karfreitag": "Viernes Santo", "Ostermontag": "Lunes de Pascua", "Tag der Arbeit": "Día del Trabajo",
           "Dragon Boat Festival": "Festival del Bote del Dragón", "Mid-Autumn Festival": "Festival de Medio Otoño", "Tomb-Sweeping Day": "Día de los Difuntos (Qingming)",
           "Last Business Day of the Year": "Último día hábil del año", "Universal Fraternization Day": "Año Nuevo"}


def festivos():
    import holidays
    hoy = dt.date.today()
    fin = hoy + dt.timedelta(days=21)
    yrs = sorted({hoy.year, fin.year})
    out = []
    for reg, cod, mercado in MERCADOS:
        h = None
        for lang in (("es",) if cod == "XBOG" else ("en_US", "en_GB", "es")):
            try:
                h = holidays.financial_holidays(cod, years=yrs, language=lang)
                break
            except Exception:  # noqa: BLE001
                continue
        if h is None:
            h = holidays.financial_holidays(cod, years=yrs)
        for d, n in sorted(h.items()):
            if hoy - dt.timedelta(days=1) <= d <= fin and d.weekday() < 5:
                out.append({"fecha": d.isoformat(), "region": reg, "mercado": mercado, "nombre": FEST_ES.get(n, n)})
    return out


CORTOS = {"2330.TW": "TSMC", "TCS.NS": "Tata Consultancy Services", "005930.KS": "Samsung Electronics", "000660.KS": "SK Hynix",
          "HDFCBANK.NS": "HDFC Bank", "ICICIBANK.NS": "ICICI Bank", "RELIANCE.NS": "Reliance Industries", "INFY.NS": "Infosys"}


def _nombre_corto(n):
    n = re.sub(r"[,.]?\s+(Inc\.?|Incorporated|Corporation|Corp\.?|Company|Co\.|Ltd\.?|LTD\.?|LIMITED|Limited|PLC|plc|S\.A\.|SA|AG|SE|N\.V\.|NV|Holdings?|Group|& Co\.?)$", "", n.strip())
    n = re.sub(r"[,.]?\s+(Inc\.?|Incorporated|Corporation|Corp\.?|LTD\.?|LIMITED|Limited|PLC|Group)$", "", n)
    return n.title() if n.isupper() else n


def resultados():
    """Próximas publicaciones de resultados de las mayores empresas que sigue la app (Utilidades)."""
    with open(os.path.join(RAIZ, "datos", "utilidades_empresas.json")) as fh:
        emp = json.load(fh).get("empresas", [])
    hoy = dt.date.today()
    fin = hoy + dt.timedelta(days=21)
    out = []
    for e in emp:
        try:
            f = dt.date.fromisoformat(e.get("prox") or "")
        except ValueError:
            continue
        if hoy - dt.timedelta(days=1) <= f <= fin:
            reg = "co" if e.get("reg") == "colombia" else e.get("reg")
            out.append({"fecha": f.isoformat(), "s": e.get("s"), "n": CORTOS.get(e.get("s")) or _nombre_corto(e.get("n") or e.get("s")), "region": reg, "cap": e.get("cap")})
    out.sort(key=lambda x: (x["fecha"], -(x["cap"] or 0)))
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
    fxs = []
    try:
        fxs = eventos_fxs(); info["fxstreet"] = len(fxs)
    except Exception as ex:  # noqa
        log("calendario fxstreet", ex); info["fxstreet"] = f"error: {ex}"[:120]
    eventos += fxs
    fuentes = (("dane", eventos_dane), ("manual", eventos_manuales)) if len(fxs) > 20 else (("ff", eventos_ff), ("dane", eventos_dane), ("manual", eventos_manuales))
    for nombre, fn in fuentes:
        try:
            e = fn()
            # Colombia: si FXStreet ya trae el mismo dato ese día, queda el de FXStreet (tiene el observado).
            ya = {(x["fecha"][:10], x["categoria"]) for x in fxs if x["region"] == "co"}
            e = [x for x in e if not (x["region"] == "co" and (x["fecha"][:10], x["categoria"]) in ya)]
            eventos += e; info[nombre] = len(e)
        except Exception as ex:  # noqa
            log("calendario", nombre, ex); info[nombre] = f"error: {ex}"[:120]
    hoy = dt.date.today()
    eventos = [e for e in eventos if hoy - dt.timedelta(days=10) <= dt.date.fromisoformat(e["fecha"][:10]) <= hoy + dt.timedelta(days=21)]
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
    extra = {}
    for nombre, fn in (("festivos", festivos), ("resultados", resultados)):
        try:
            extra[nombre] = fn(); info[nombre] = len(extra[nombre])
        except Exception as ex:  # noqa
            log("calendario", nombre, ex); info[nombre] = f"error: {ex}"[:120]
    out = {"v": 1, "generado": dt.datetime.utcnow().isoformat(timespec="seconds") + "Z", "eventos": eventos, "series": series, **extra,
           "nota": "Calendario de FXStreet (dato observado, esperado y anterior) para EE.UU., Zona euro, China, Colombia y emergentes; "
                   "Colombia también con el DANE y el Banco de la República. Sorpresa: positiva o negativa para la economía y los mercados; "
                   "leve (menos de 0,75 desviaciones estándar de sus sorpresas históricas), moderada (hasta 1,75) o fuerte. "
                   "Decisiones de tasas: por la diferencia con lo esperado (hasta 10 pb leve, hasta 25 pb moderada, más fuerte)."}
    with open(os.path.join(RAIZ, "datos", "calendario.json"), "w") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))
    return info
