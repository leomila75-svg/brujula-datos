"""Lectores de cada fuente pública. Cada función devuelve series {fecha ISO: valor}."""
import csv, io, re, datetime as dt
from comun import get, pdf_text, log, INICIO, UA

# ================================================================== precios
def eastmoney_kline(secid, beg=INICIO):
    """Cierres diarios sin ajustar de Eastmoney (índices y ETF de EE.UU.)."""
    u = ("https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=" + secid +
         "&fields1=f1,f2,f3&fields2=f51,f52,f53&klt=101&fqt=0&beg=" + beg.replace("-", "") + "&end=20500101")
    js = get(u, headers={"Referer": "https://quote.eastmoney.com/"}).json() or {}
    out = {}
    for k in ((js.get("data") or {}).get("klines") or []):
        p = k.split(",")
        out[p[0]] = float(p[2])
    return out


def cnbc_bars(symbol, beg=INICIO):
    """Cierres diarios de CNBC (bonos, índices)."""
    b = beg.replace("-", "") + "000000"
    e = (dt.date.today() + dt.timedelta(days=1)).strftime("%Y%m%d") + "000000"
    u = f"https://ts-api.cnbc.com/harmony/app/bars/{symbol}/1D/{b}/{e}/adjusted/EST5EDT.json"
    js = get(u).json()
    out = {}
    for x in (js.get("barData") or {}).get("priceBars") or []:
        t = x["tradeTime"]
        out[f"{t[:4]}-{t[4:6]}-{t[6:8]}"] = float(x["close"])
    return out


def cnbc_ultimo(symbols):
    """Última cotización (para completar el día cuando las barras aún no lo traen)."""
    u = ("https://quote.cnbc.com/quote-html-webservice/restQuote/symbolType/symbol?symbols=" +
         "%7C".join(symbols) + "&requestMethod=itv&noform=1&partnerId=2&fund=1&exthrs=1&output=json&events=1")
    out = {}
    for q in get(u).json()["FormattedQuoteResult"]["FormattedQuote"]:
        if q.get("code") == 0 and q.get("last"):
            try:
                v = float(q["last"].replace("%", "").replace(",", ""))
                out[q["symbol"]] = (q.get("last_time", "")[:10], v)
            except ValueError:
                pass
    return out


# ================================================================== bonos
def treasury_10y(anios):
    out = {}
    for y in anios:
        u = (f"https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/"
             f"{y}/all?type=daily_treasury_yield_curve&field_tdr_date_value={y}&page&_format=csv")
        rd = csv.DictReader(io.StringIO(get(u).text))
        for row in rd:
            v = row.get("10 Yr")
            if v:
                m, d, yy = row["Date"].split("/")
                out[f"{yy}-{m}-{d}"] = float(v)
    return out


def bundesbank_10y():
    u = ("https://api.statistiken.bundesbank.de/rest/data/BBSSY/D.REN.EUR.A630.000000WT1010.A"
         "?format=csv&lang=en")
    out = {}
    for line in get(u, timeout=(10, 90)).text.splitlines():
        p = line.split(",")
        if len(p) >= 2 and re.match(r"\d{4}-\d{2}-\d{2}$", p[0]) and re.match(r"-?\d+(\.\d+)?$", p[1].strip()):
            if p[0] >= INICIO:
                out[p[0]] = float(p[1])
    return out


def eastmoney_bonos(paginas=1, campo="EMM00166466"):
    """Rendimientos diarios China 10A (EMM00166466) y EE.UU. 10A (EMG00001310)."""
    out = {}
    for pg in range(1, paginas + 1):
        u = ("https://datacenter-web.eastmoney.com/api/data/v1/get?reportName=RPTA_WEB_TREASURYYIELD&columns=ALL"
             f"&sortColumns=SOLAR_DATE&sortTypes=-1&pageNumber={pg}&pageSize=500&source=WEB&client=WEB")
        res = (get(u).json() or {}).get("result") or {}
        for x in res.get("data") or []:
            v = x.get(campo)
            if v is not None:
                out[x["SOLAR_DATE"][:10]] = float(v)
        if pg >= (res.get("pages") or 0):
            break
    return {k: v for k, v in out.items() if k >= INICIO}


# ================================================================== monedas
def ecb(monedas, inicio=INICIO):
    """Tasas de referencia del BCE: unidades de cada moneda por 1 EUR."""
    u = ("https://data-api.ecb.europa.eu/service/data/EXR/D." + "+".join(monedas) +
         f".EUR.SP00.A?format=csvdata&detail=dataonly&startPeriod={inicio}")
    rd = csv.DictReader(io.StringIO(get(u, timeout=(10, 120)).text))
    out = {m: {} for m in monedas}
    for row in rd:
        if row.get("OBS_VALUE"):
            out[row["CURRENCY"]][row["TIME_PERIOD"]] = float(row["OBS_VALUE"])
    return out


def trm(inicio=INICIO):
    u = ("https://www.datos.gov.co/resource/32sa-8pi3.json?$select=valor,vigenciadesde"
         f"&$where=vigenciadesde%3E='{inicio}T00:00:00'&$order=vigenciadesde&$limit=6000")
    return {x["vigenciadesde"][:10]: float(x["valor"]) for x in get(u, timeout=(10, 90)).json()}


def bis(flow, key, inicio="2014-01"):
    """Series del BIS (CSV). Devuelve {REF_AREA: {periodo: valor}}."""
    u = f"https://stats.bis.org/api/v1/data/{flow}/{key}/all?format=csv&startPeriod={inicio}"
    rd = csv.DictReader(io.StringIO(get(u, timeout=(10, 120)).text))
    out = {}
    for row in rd:
        if row.get("OBS_VALUE") not in (None, "", "NaN"):
            out.setdefault(row["REF_AREA"], {})[row["TIME_PERIOD"]] = float(row["OBS_VALUE"])
    return out


# ================================================================== P/U adelantado
FACTSET_BASES = [
    "https://advantage.factset.com/hubfs/Website/Resources%20Section/Research%20Desk/Earnings%20Insight/",
    "https://insight.factset.com/hubfs/Resources%20Section/Research%20Desk/Earnings%20Insight/",
    "https://go.factset.com/hubfs/Resources%20Section/Research%20Desk/Earnings%20Insight/",
]


def factset_parse(text):
    t = re.sub(r"\s+", " ", text)
    m = re.search(r"forward 12-month P/E ratio (?:for the S&P 500 )?(?:is|was) (\d+\.\d)", t)
    a10 = re.search(r"10-year average \((\d+\.\d)\)", t)
    a5 = re.search(r"5-year average \((\d+\.\d)\)", t)
    eps = re.search(r"forward 12-month EPS estimate \(\$\s?(\d[\d,]*\.\d+)\)", t)
    px = re.search(r"closing price \((\d[\d,]*\.\d+)\)", t)
    num = lambda g: float(g.group(1).replace(",", "")) if g else None
    return {"pe": num(m), "p10": num(a10), "p5": num(a5), "eps": num(eps), "px": num(px)}


def factset_temporada(text):
    """Temporada de resultados del S&P 500 en un Earnings Insight: % que ya reportó, % que superó lo esperado (y sus
    promedios de 5 y 10 años), sorpresa agregada, crecimiento observado (blended) frente al esperado al cierre del
    trimestre, crecimiento esperado del trimestre siguiente y de los años calendario, y P/U de los últimos 12 meses.
    FactSet cambia la redacción entre informes, así que cada dato acepta varias formas."""
    t = re.sub(r"\s+", " ", text).replace("’", "'").replace("–", "-")
    f = lambda x: float(x.replace(",", "")) if x is not None else None
    YOY = r"\(?(?:year-over-year\)? ?)?\)?\s?"
    out = {}
    def first(*pats):
        for pat in pats:
            m = re.search(pat, t)
            if m:
                return m
        return None
    m = first(r"For Q(?P<q>\d) (?P<y>\d{4}) \(with (?P<p>\d+)% of (?:the )?S&P 500 companies reporting actual results",
              r"(?P<p>\d+)% of (?:the )?(?:companies in the )?S&P 500 (?:companies )?have reported (?:actual )?results for Q(?P<q>\d) (?P<y>\d{4})")
    if m:
        out.update(reportado=f(m.group("p")), trimestre=f"Q{m.group('q')} {m.group('y')}")
    m = first(r"Of these companies, (?P<v>\d+)% have reported actual EPS above (?:the )?(?:mean )?(?:EPS )?estimates?[^%]{0,60}?5-year average (?:of )?\(?(?P<a5>\d+)%\)?[^%]{0,40}?10-year average (?:of )?\(?(?P<a10>\d+)%",
              r"(?P<v>\d+)% of (?:the )?S&P 500 companies have reported (?:an )?actual EPS above (?:the )?(?:mean )?(?:EPS )?estimates?[^%]{0,80}?5-year average of (?P<a5>\d+)%[^%]{0,40}?10-year average of (?P<a10>\d+)%",
              r"(?P<v>\d+)% of (?:the )?S&P 500 companies have reported a positive EPS surprise[^%]{0,80}?5-year average of (?P<a5>\d+)%[^%]{0,40}?10-year average of (?P<a10>\d+)%")
    if m:
        out.update(superan=f(m.group("v")), superan5=f(m.group("a5")), superan10=f(m.group("a10")))
    else:
        m = first(r"(\d+)% of (?:the )?S&P 500 companies have reported (?:a positive EPS surprise|(?:an )?actual EPS above)")
        if m:
            out["superan"] = f(m.group(1))
    m = first(r"(?:reporting|reported) (?:earnings|EPS) that (?:are|is|were) (?P<v>-?\d+\.\d)% (?P<d>above|below) (?:the )?(?:mean )?estimates?[^%]{0,60}?5-year average of (?P<a5>-?\d+\.\d)%[^%]{0,40}?10-year average of (?P<a10>-?\d+\.\d)%")
    if m:
        v = f(m.group("v")) * (1 if m.group("d") == "above" else -1)
        out.update(sorpresa=v, sorpresa5=f(m.group("a5")), sorpresa10=f(m.group("a10")))
    def crec(*pats):
        mm = first(*pats)
        if not mm:
            return None
        g = mm.groupdict()
        v = f(g["v"])
        if g.get("dir") and "decline" in g["dir"]:
            v = -abs(v)
        return v, g
    r = crec(rf"For Q(?P<q>\d) (?P<y>\d{{4}}),? the blended {YOY}(?P<dir>earnings growth|earnings decline) (?:rate )?for the S&P 500 is (?P<v>-?\d+\.\d)%",
             rf"blended {YOY}(?P<dir>earnings growth|earnings decline) (?:rate )?for (?:the S&P 500 )?(?:for )?Q(?P<q>\d) (?P<y>\d{{4}}) is (?P<v>-?\d+\.\d)%",
             rf"S&P 500 is reporting {YOY}(?P<dir>earnings growth|earnings decline) of (?P<v>-?\d+\.\d)% for Q(?P<q>\d) (?P<y>\d{{4}})",
             rf"S&P 500 reported {YOY}(?P<dir>earnings growth|earnings decline) of (?P<v>-?\d+\.\d)% for Q(?P<q>\d) (?P<y>\d{{4}})")
    if r:
        out["crec_obs"] = r[0]
        out.setdefault("trimestre", f"Q{r[1]['q']} {r[1]['y']}")
    r = crec(rf"On (?P<d>[A-Z][a-z]+ \d{{1,2}}), the estimated {YOY}(?P<dir>earnings growth|earnings decline) (?:rate )?for (?:the S&P 500 )?(?:for )?Q(?P<q>\d) (?P<y>\d{{4}}) was (?P<v>-?\d+\.\d)%")
    if r and (not out.get("trimestre") or out["trimestre"] == f"Q{r[1]['q']} {r[1]['y']}"):
        out.update(crec_esp=r[0], fecha_esp=r[1]["d"])
    # Trimestre siguiente (o el que viene, entre temporadas): crecimiento esperado hoy.
    for mm in re.finditer(rf"For Q(?P<q>\d) (?P<y>\d{{4}}),? (?:analysts are (?:projecting|calling for|expecting|predicting)|the estimated) {YOY}(?P<dir>earnings growth|earnings decline) (?:rate )?(?:of|is|for the S&P 500 is) (?P<v>-?\d+\.\d)%", t):
        q = f"Q{mm.group('q')} {mm.group('y')}"
        if q != out.get("trimestre"):
            v = f(mm.group("v")) * (-1 if "decline" in mm.group("dir") else 1)
            out["siguiente"] = {"trimestre": q, "crec_esp": v}
            break
    anual = []
    for mm in re.finditer(rf"For CY ?(\d{{4}}),? analysts are (?:projecting|calling for|expecting|predicting) {YOY}(earnings growth|earnings decline) (?:rate )?of (-?\d+\.\d)%", t):
        v = f(mm.group(3)) * (-1 if "decline" in mm.group(2) else 1)
        if not any(a["anio"] == int(mm.group(1)) for a in anual):
            anual.append({"anio": int(mm.group(1)), "crec_esp": v})
    if anual:
        out["anual"] = anual
    m = first(rf"For Q\d \d{{4}},? the blended {YOY}revenue growth (?:rate )?for the S&P 500 is (-?\d+\.\d)%",
              rf"blended {YOY}revenue growth (?:rate )?for (?:the S&P 500 )?(?:for )?Q\d \d{{4}} is (-?\d+\.\d)%",
              rf"S&P 500 is reporting {YOY}revenue growth of (-?\d+\.\d)%")
    if m:
        out["ingresos_obs"] = f(m.group(1))
    m = first(r"(\d+)% of (?:the )?S&P 500 companies have reported (?:a positive revenue surprise|(?:actual )?revenues? above)")
    if m:
        out["ingresos_superan"] = f(m.group(1))
    m = first(r"trailing 12-month P/E ratio (?:for the S&P 500 )?(?:is|was) (\d+\.\d)")
    if m:
        out["pe_tr"] = f(m.group(1))
    # Entre temporadas (informe de «previa»): no hay % reportado ni crecimiento observado; el crecimiento esperado al
    # cierre del trimestre anterior es el punto de partida de la previa del que viene.
    if not out.get("trimestre") and out.get("siguiente"):
        pv = dict(out["siguiente"])
        if out.get("crec_esp") is not None:
            pv.update(inicio=out.pop("crec_esp"), fecha_inicio=out.pop("fecha_esp", None))
        out["previa"] = pv
    return out


def factset_pdf(dia):
    """Texto completo del Earnings Insight de esa fecha (o None)."""
    tag = dia.strftime("%m%d%y")
    for base in FACTSET_BASES:
        for suf in ("", "A", "a"):
            u = f"{base}EarningsInsight_{tag}{suf}.pdf"
            try:
                r = get(u, tries=2, timeout=(8, 40), pausa=2)
            except Exception:
                continue
            if r.status_code == 200 and r.content[:4] == b"%PDF":
                return u, pdf_text(r.content, 24)
    return None, None


def factset_informe(dia):
    """Descarga y lee el Earnings Insight del día (viernes, o el jueves si el viernes fue feriado)."""
    tag = dia.strftime("%m%d%y")
    for base in FACTSET_BASES:
        for suf in ("", "A", "a"):
            u = f"{base}EarningsInsight_{tag}{suf}.pdf"
            try:
                r = get(u, tries=2, timeout=(8, 40), pausa=2)
                if r.status_code in (403, 429):          # límite de consultas: esperar y reintentar una vez
                    import time as _t; _t.sleep(15)
                    r = get(u, tries=1, timeout=(8, 40))
            except Exception:
                continue
            if r.status_code == 200 and r.content[:4] == b"%PDF":
                return u, factset_parse(pdf_text(r.content, 10))
    return None, None


MESES = {m: i for i, m in enumerate(["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT",
                                     "NOV", "DEC"], 1)}
NUM = r"(\d+\.\d+|na|NA|-)"


def msci_parse(text):
    """Lee una ficha de índice MSCI: fecha de cierre, nombres en orden y filas de fundamentales."""
    m = re.search(r"FUNDAMENTALS\s*\(\s*([A-Z]{3})\s+(\d{1,2}),\s+(\d{4})\s*\)", text)
    if not m:
        return None
    fecha = dt.date(int(m.group(3)), MESES[m.group(1)], int(m.group(2))).isoformat()
    i = m.end()
    seg = text[i:i + 600]
    rows = re.findall(rf"^\s*{NUM}\s+{NUM}\s+{NUM}\s+{NUM}\s*$", seg, re.M)
    # nombres en el orden de las tablas de rentabilidad (mismo orden que los fundamentales)
    names = []
    lines = [x.strip() for x in text[:i].splitlines()]
    joined = []
    for k, ln in enumerate(lines):          # «MSCI Emerging Markets ex» + «China 1.0 2.0 ...»
        if joined and joined[-1].startswith("MSCI ") and not re.search(r"\d+\.\d+", joined[-1]) \
                and re.match(r"^[A-Za-z][A-Za-z ()/&%-]*\s+(-?\d+\.\d+\s+){5,}", ln):
            joined[-1] = joined[-1] + " " + ln
        else:
            joined.append(ln)
    for ln in joined:
        mm = re.match(r"^(MSCI [^\d\-].*?)\s+(-?\d+\.\d+\s+){5,}-?\d+\.\d+\s*$", ln.strip())
        if mm:
            nm = mm.group(1).strip()
            if nm not in names:
                names.append(nm)
    tit = re.search(r"(MSCI [^\n|]+?)\s+Index\s*\((?:USD|EUR|HKD|CNY|COP|GBP|JPY|LOCAL)\)\s*\|", text)
    def f(x):
        try:
            return float(x)
        except ValueError:
            return None
    filas = [{"dy": f(a), "pe": f(b), "pef": f(c), "pb": f(d)} for a, b, c, d in rows]
    titulo = tit.group(1).strip() if tit else None
    if titulo and titulo not in names and len(names) == len(filas) - 1:
        names = [titulo] + names          # el nombre propio se partió en dos líneas
    mc = re.search(r"Mkt Cap\s*\(\s*([A-Z]{3})\s+Millions\)\s*Index\s+([\d,]+\.\d+)", text)
    cw = re.search(r"COUNTRY WEIGHTS\s*\n(.+?\n.+?)\n", text)
    paises = {}
    if cw:
        for nm, pc in re.findall(r"([A-Z][A-Za-z .]+?)\s+(\d+(?:\.\d+)?)%", cw.group(1)):
            paises[nm.strip()] = float(pc)
    return {"fecha": fecha, "titulo": titulo, "nombres": names, "filas": filas,
            "mcap": float(mc.group(2).replace(",", "")) if mc and mc.group(1) == "USD" else None, "paises": paises}


def msci_fila(parsed, alias):
    """Fila completa (P/U pasado «pe», adelantado «pef», dividendo, P/VL) del índice buscado dentro de una ficha."""
    if not parsed or not parsed["filas"]:
        return None
    names, filas = parsed["nombres"], parsed["filas"]
    if parsed.get("titulo") in alias:
        return filas[0]
    if len(names) == len(filas):
        for nm, fila in zip(names, filas):
            if nm in alias:
                return fila
    return None


def msci_valor(parsed, alias):
    """P/U adelantado del índice buscado dentro de una ficha (propio o comparador)."""
    if not parsed or not parsed["filas"]:
        return None
    names, filas = parsed["nombres"], parsed["filas"]
    if parsed.get("titulo") in alias:          # la primera fila siempre es el índice de la ficha
        return filas[0]["pef"]
    if len(names) == len(filas):
        for nm, fila in zip(names, filas):
            if nm in alias:
                return fila["pef"]
        return None
    if parsed.get("titulo") in alias:
        return filas[0]["pef"]
    return None


# ================================================================== TES (Banco de la República, SUAMECA)
SUAMECA = "https://suameca.banrep.gov.co/estadisticas-economicas-back/rest/estadisticaEconomicaRestService/"
TES_ID = None          # se descubre por nombre la primera vez y queda guardado en datos/crudos/bonos.json
# Curva cero cupón (SUAMECA, buscador de series, 23-dic-2026): pesos 1 y 5 años; UVR 1, 5 y 10 años (el de 10 años en
# pesos, 15274, lo trae tes_10y).
TES_CURVA = {"co1": 15272, "co5": 15273, "uvr1": 15275, "uvr5": 15276, "uvr10": 15277}


def suameca_serie(id_serie):
    """Serie completa de SUAMECA: lista [[milisegundos, valor], ...] -> {fecha: valor}.
    (El certificado del sitio no trae la cadena intermedia; los datos son públicos.)"""
    js = get(SUAMECA + f"consultaInformacionSerie?idSerie={id_serie}", verify=False,
             headers={"Accept": "application/json"}, timeout=(10, 90)).json()
    if not js:
        return {}
    out = {}
    for ms, v in js[0].get("data") or []:
        if v is None:
            continue
        d = (dt.datetime(1970, 1, 1) + dt.timedelta(milliseconds=ms) - dt.timedelta(hours=5)).date()
        out[d.isoformat()] = float(v)
    return out


BUSCADOR = "https://suameca.banrep.gov.co/buscador-de-series/rest/buscadorSeriesRestService/"


def _candidatos(obj, out):
    """Recorre el JSON y junta (id, nombre) de cualquier objeto que parezca una serie."""
    if isinstance(obj, dict):
        i = next((obj[k] for k in ("idSerie", "id", "codigoSerie", "idSeries") if k in obj and obj[k] not in (None, "")), None)
        n = next((obj[k] for k in ("nombreSerie", "nombre", "descripcionSerie", "descripcion", "label", "titulo")
                  if isinstance(obj.get(k), str)), None)
        if i is not None and n:
            try:
                out.append((int(str(i)), n))
            except ValueError:
                pass
        for v in obj.values():
            _candidatos(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _candidatos(v, out)


def suameca_buscar(patrones):
    """Busca el id de una serie por su nombre en el buscador público de SUAMECA."""
    import urllib.parse as up
    rutas = [BUSCADOR + "busquedaPalabraClave?palabraClave=" + up.quote("cero cupón"),
             BUSCADOR + "busquedaPalabraClave?palabraClave=" + up.quote("TES pesos 10 años"),
             BUSCADOR + "listarSeriesXCategoria"]
    for ruta in rutas:
        try:
            r = get(ruta, verify=False, tries=2, headers={"Accept": "application/json"}, timeout=(10, 90))
            js = r.json()
        except Exception as e:  # noqa
            log("SUAMECA buscador", ruta[-60:], e)
            continue
        cands = []
        _candidatos(js, cands)
        hits = [(i, n) for i, n in cands if all(re.search(p, n, re.I) for p in patrones)]
        log("SUAMECA buscador", ruta[-50:], len(cands), "series;", hits[:3])
        if hits:
            return hits[0][0], hits[0][1], ruta
    return None, None, None


def tpm(id_guardado=None):
    """Tasa de política monetaria del Banco de la República (diaria). Devuelve (serie, id)."""
    ids = [x for x in (id_guardado, 59) if x]
    for i in ids:
        try:
            s = suameca_serie(i)
        except Exception:
            s = {}
        if len(s) > 100 and 0 < list(s.values())[-1] < 30:
            return {k: v for k, v in s.items() if k >= INICIO}, i
    i, nombre, ruta = suameca_buscar([r"pol[ií]tica monetaria", r"^(?!.*real)"])
    log("TPM: serie encontrada", i, nombre)
    if i:
        s = suameca_serie(i)
        if len(s) > 100:
            return {k: v for k, v in s.items() if k >= INICIO}, i
    return {}, None


def tes_10y(historia=False, id_guardado=None):
    """Tasa cero cupón de los TES en pesos a 10 años (BanRep). Devuelve (serie, id)."""
    ids = [x for x in (id_guardado, TES_ID) if x]
    if not ids:
        i, nombre, ruta = suameca_buscar([r"cero cup", r"pesos", r"10 a", r"^(?!.*uvr)"])
        log("TES: serie encontrada", i, nombre, ruta)
        if i:
            ids.append(i)
    for i in ids:
        s = suameca_serie(i)
        if len(s) > 100:
            return {k: v for k, v in s.items() if k >= INICIO}, i
    return {}, None



# ================================================================== COLCAP de abajo hacia arriba (TradingView)
TV_COLS = ["name", "description", "close", "currency", "market_cap_basic", "float_shares_outstanding",
           "total_shares_outstanding_fundamental", "earnings_per_share_forecast_next_fy", "earnings_per_share_fy",
           "fiscal_period_end_fy", "fundamental_currency_code"]


def colcap_estimados(trm=None):
    """Componentes del COLCAP con el estimado de analistas de la utilidad por acción del año fiscal en curso.
    P/U del índice = 1 / promedio ponderado (capitalización flotante) de la rentabilidad por utilidad E/P."""
    body = {"columns": TV_COLS, "symbols": {"symbolset": ["SYML:BVC;ICAP"]}, "range": [0, 80],
            "sort": {"sortBy": "market_cap_basic", "sortOrder": "desc"}}
    h = {"Content-Type": "application/json", "Origin": "https://www.tradingview.com", "Referer": "https://www.tradingview.com/"}
    r = _S_post("https://scanner.tradingview.com/colombia/scan", body, h)
    filas, num, den, den_total = [], 0.0, 0.0, 0.0
    for x in r.get("data", []):
        d = dict(zip(TV_COLS, x["d"]))
        px, eps, fl = d["close"], d["earnings_per_share_forecast_next_fy"], d["float_shares_outstanding"]
        if not px or not fl:
            continue
        if eps is not None and d.get("fundamental_currency_code") == "USD" and d.get("currency") == "COP" and trm:
            eps = eps * trm                      # empresa que reporta en dólares
        w = px * fl                             # capitalización flotante de la línea (COP)
        den_total += w
        pe = px / eps if eps else None
        fila = {"s": x["s"].split(":")[-1], "px": px, "eps": eps, "pe": round(pe, 2) if pe else None,
                "w": w, "fy": dt.datetime.utcfromtimestamp(d["fiscal_period_end_fy"]).year + 1 if d.get("fiscal_period_end_fy") else None}
        filas.append(fila)
        if eps is not None and pe and -200 < pe < 200:
            num += w * eps / px; den += w
    tot = sum(f["w"] for f in filas) or 1
    for f in filas:
        f["peso"] = round(100 * f["w"] / tot, 2); del f["w"]
    if not den or num <= 0:
        return None
    return {"pe": round(den / num, 3), "cobertura": round(100 * den / den_total, 1), "n": len(filas), "filas": filas}


def _S_post(url, body, headers):
    import requests as _rq
    h = dict(UA); h.update(headers)
    for k in range(3):
        try:
            r = _rq.post(url, json=body, headers=h, timeout=(10, 45))
            if r.status_code == 200:
                return r.json()
        except Exception:
            pass
        import time as _t; _t.sleep(3 * (k + 1))
    raise RuntimeError("TradingView no respondió")


# ================================================================== TES negociados hoy en el SEN (BanRep)
def sen_conh():
    """Cierres de compraventas t+0 del SEN (primer escalón, rueda CONH). Se lee una vez al día, después del cierre.
    La tabla trae, por título, una fila con nemotécnico, ISIN, CFI, nominal transado (millones), número de cierres,
    apertura (precio limpio y tasa) y variación (%); y debajo, filas «Último», «Mínimo», «Medio» y «Máximo»."""
    r = get("https://quimbaya.banrep.gov.co/sistema-financiero/cierres-sen/CONH.htm", verify=False, timeout=(10, 40))
    html = r.content.decode("latin1", "replace")
    m = re.search(r"Cierres:\s*\w+\s+(\d{1,2})\s+de\s+(\w+)\s+de\s+(\d{4})", re.sub(r"\s+", " ", html))
    MES = {"enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6, "julio": 7, "agosto": 8,
           "septiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12}
    fecha = dt.date(int(m.group(3)), MES.get(m.group(2).lower(), 1), int(m.group(1))).isoformat() if m else None

    def num(x):
        try:
            return float(x.replace(",", ""))
        except (ValueError, AttributeError):
            return None
    CLASE = {"ultimo": "ul", "último": "ul", "minimo": "mi", "mínimo": "mi", "medio": "me", "maximo": "ma", "máximo": "ma"}
    bonos, act = [], None
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S | re.I):
        celdas = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", c)).strip()
                  for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S | re.I)]
        if not celdas:
            continue
        if re.match(r"^(TF|TU|TC)[A-Z0-9]{6,}", celdas[0]) and len(celdas) >= 10:
            act = {"nemo": celdas[0], "isin": celdas[1], "cfi": celdas[2], "monto": num(celdas[3]),
                   "n": int(num(celdas[4]) or 0), "ap": [num(celdas[6]), num(celdas[7])], "var": [num(celdas[8]), num(celdas[9])]}
            bonos.append(act)
        elif act and celdas[0].lower() in CLASE and len(celdas) >= 3:
            act[CLASE[celdas[0].lower()]] = [num(celdas[1]), num(celdas[2])]
    return {"fecha": fecha, "bonos": bonos, "html": html if not bonos else None}
