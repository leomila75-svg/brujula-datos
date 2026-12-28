"""El mercado hoy: síntesis escrita con IA y audio con voz neuronal.

1. Reúne los movimientos del mercado (Yahoo Finance, cierres y precios del día), la agenda económica
   (datos/calendario.json) y titulares públicos de CNBC, Bloomberg, Investing.com y medios colombianos (RSS y
   Google Noticias).
2. Pide a un modelo de lenguaje (Gemini si hay clave; si no, un modelo abierto que corre en el mismo proceso) una
   síntesis propia en español para Global y para Colombia: qué pasó, por qué, qué implica para cada mercado, qué
   vigilar, con las fuentes. El texto es original: los titulares solo se citan y enlazan.
3. Convierte la locución a audio con Kokoro (voz neuronal de código abierto, Apache 2.0) y la publica en la rama
   «audio» (se reemplaza en cada corrida, para que el repositorio no crezca).
4. Escribe datos/mercado_hoy.json. Si algo falla, conserva el archivo anterior (la app usa su lectura por reglas).
"""
import datetime as dt
import html
import json
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import requests

RAIZ = Path(__file__).resolve().parent.parent
SALIDA = RAIZ / "datos" / "mercado_hoy.json"
UA = {"User-Agent": "Mozilla/5.0 (brujula-de-mercado; +https://github.com/leomila75-svg/brujula-datos)"}
COT = dt.timezone(dt.timedelta(hours=-5))
VOZ = os.environ.get("VOZ", "ef_dora")  # Dora: voz femenina (elegida el 14-dic)
# Quién escribe: Gemini (gratis con una clave de Google AI Studio, si se guarda como secreto GEMINI_API_KEY) y, si no
# hay clave o falla, un modelo abierto (Qwen3 de 8.000 millones de parámetros) que corre dentro del mismo proceso de
# GitHub con llama.cpp, sin cuentas ni costo. GitHub Models, la opción gratuita prevista, fue retirado por GitHub.
PROVEEDORES = []
if os.environ.get("GEMINI_API_KEY"):
    PROVEEDORES += [{"nombre": m, "modelo": m, "url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
                     "cab": {"Authorization": "Bearer " + os.environ["GEMINI_API_KEY"]}, "espera": 120} for m in ("gemini-2.5-flash", "gemini-2.0-flash")]
if os.environ.get("LLM_LOCAL"):
    PROVEEDORES.append({"nombre": os.environ.get("LLM_NOMBRE", "modelo abierto"), "modelo": "local",
                        "url": os.environ["LLM_LOCAL"].rstrip("/") + "/v1/chat/completions", "cab": {}, "espera": 1500})

ACTIVOS = [  # (código Yahoo, nombre, tipo, id en la app, futuro fuera de la sesión de Nueva York)
    ("^GSPC", "S&P 500", "acc", "spy", "ES=F"), ("^NDX", "Nasdaq 100", "acc", "qqq", "NQ=F"), ("^DJI", "Dow Jones", "acc", "dji", "YM=F"),
    ("^STOXX50E", "Euro Stoxx 50", "acc", "ezu", None),
    ("^N225", "Nikkei 225", "acc", "ewj", None), ("EEM", "Emergentes (EEM)", "acc", "eem", None), ("EMXC", "Emergentes sin China (EMXC)", "acc", "emxc", None),
    ("MCHI", "China (MCHI)", "acc", "mchi", None), ("ILF", "Latinoamérica (ILF)", "acc", "ilf", None),
    ("EWT", "Taiwán (EWT)", "acc", "ewt", None), ("EWY", "Corea (EWY)", "acc", "ewy", None), ("INDA", "India (INDA)", "acc", "inda", None), ("COLO", "Colombia (COLO)", "acc", "colo", None),
    ("^VIX", "VIX", "vix", "", None), ("^TNX", "Tesoro EE.UU. 10 años", "tasa", "dgs10", None), ("DX-Y.NYB", "Dólar (DXY)", "fx", "broad", None),
    ("COP=X", "Dólar/peso colombiano", "fx", "usdcop", None), ("EURUSD=X", "Euro/dólar", "fx", "eurusd", None), ("CNY=X", "Dólar/yuan", "fx", "usdcny", None),
    ("JPY=X", "Dólar/yen", "fx", "usdjpy", None), ("GBPUSD=X", "Libra/dólar", "fx", "gbpusd", None), ("MXN=X", "Dólar/peso mexicano", "fx", "usdmxn", None),
    ("BRL=X", "Dólar/real brasileño", "fx", "usdbrl", None),
    ("BZ=F", "Petróleo Brent", "cmd", "brent", None), ("GC=F", "Oro", "cmd", "gold", None), ("HG=F", "Cobre", "cmd", "copper", None), ("BTC-USD", "Bitcoin", "cmd", "btc", None),
]
def gn(q, es=True):
    q = requests.utils.quote(q, safe="+():\"")
    return (f"https://news.google.com/rss/search?q={q}+when:1d&hl=es-419&gl=US&ceid=US:es-419" if es
            else f"https://news.google.com/rss/search?q={q}+when:1d&hl=en-US&gl=US&ceid=US:en")


RSS = [  # (medio, url, ámbito)
    ("CNBC", "https://www.cnbc.com/id/100003114/device/rss/rss.html", "global"),
    ("CNBC", "https://www.cnbc.com/id/20910258/device/rss/rss.html", "global"),
    ("CNBC", "https://www.cnbc.com/id/10000664/device/rss/rss.html", "global"),
    ("Bloomberg", "https://feeds.bloomberg.com/markets/news.rss", "global"),
    ("Investing.com", "https://www.investing.com/rss/news_25.rss", "global"),
    ("Investing.com", "https://www.investing.com/rss/news.rss", "global"),
    ("Google Noticias", gn("mercados OR bolsa OR Fed OR \"Wall Street\""), "global"),
    ("CNBC", "https://www.cnbc.com/id/15839135/device/rss/rss.html", "us"),
    ("Google Noticias", gn("\"S&P 500\" OR Nasdaq OR \"Wall Street\" OR Fed OR Treasury", es=False), "us"),
    ("Google Noticias", gn("\"Euro Stoxx\" OR \"European stocks\" OR ECB OR \"euro zone\" OR Bund", es=False), "eu"),
    ("Google Noticias", gn("BCE OR \"zona euro\" OR \"bolsas europeas\""), "eu"),
    ("Google Noticias", gn("\"China stocks\" OR yuan OR PBOC OR \"Hang Seng\" OR \"China economy\"", es=False), "cn"),
    ("Google Noticias", gn("\"emerging markets\" OR Brazil OR India OR Korea OR Taiwan stocks", es=False), "em"),
    ("Google Noticias", gn("Bovespa OR \"peso mexicano\" OR \"mercados emergentes\" OR Latinoamérica bolsas"), "em"),
    # v5.3: Latinoamérica y Asia sin China
    ("Google Noticias", gn("Bovespa OR Ibovespa OR \"peso mexicano\" OR Banxico OR \"Banco Central de Chile\" OR \"Copom\" OR Latinoamérica mercados"), "latam"),
    ("Google Noticias", gn("Brazil stocks OR Mexico peso OR Banxico OR Copom OR \"Latin America\" markets", es=False), "latam"),
    ("Google Noticias", gn("Taiwan stocks OR TSMC OR Kospi OR \"Korean won\" OR Sensex OR Nifty OR RBI OR \"Bank of Korea\"", es=False), "asia"),
    ("Google Noticias", "https://news.google.com/rss/search?q=(d%C3%B3lar+OR+TES+OR+Colcap+OR+%22Banco+de+la+Rep%C3%BAblica%22+OR+inflaci%C3%B3n)+Colombia+when:1d&hl=es-419&gl=CO&ceid=CO:es-419", "colombia"),
    ("Google Noticias", "https://news.google.com/rss/search?q=site:larepublica.co+OR+site:valoraanalitik.com+OR+site:portafolio.co+when:1d&hl=es-419&gl=CO&ceid=CO:es-419", "colombia"),
]
# Regiones de la app: enfoque del texto y activo de referencia para que la app detecte si el texto quedó viejo.
REGIONES = {
    "global": ("GLOBAL: de lo internacional a lo local, con Colombia al final.", "spy"),
    "us": ("ESTADOS UNIDOS: S&P 500, Nasdaq 100, Dow Jones, Tesoro a 10 años, Reserva Federal, dólar, resultados de empresas y datos económicos de EE.UU.", "spy"),
    "eu": ("ZONA EURO: Euro Stoxx 50, Banco Central Europeo, bonos europeos (Bund), euro/dólar y economía europea; conecta con EE.UU. solo si explica el movimiento.", "ezu"),
    "cn": ("CHINA: acciones chinas (MCHI), bonos y tasas de China, yuan, Banco Popular de China, economía y políticas de China, tensiones comerciales.", "mchi"),
    "em": ("EMERGENTES SIN CHINA: EMXC, Latinoamérica (ILF), Brasil, México, India, Corea, Taiwán, sus bancos centrales y sus monedas frente al dólar.", "emxc"),
    "latam": ("LATINOAMÉRICA (sin Colombia, que tiene su propia región): Brasil, México, Chile y Perú; Ibovespa, bolsa mexicana, ILF, bonos a 10 años de Brasil y México, real y peso mexicano, Copom y Banxico.", "ilf"),
    "asia": ("ASIA SIN CHINA: Taiwán, Corea e India (95 % de la región) y el Sudeste Asiático; TSMC y tecnológicas, Kospi, Sensex/Nifty, bonos de Corea e India, won, rupia, dólar taiwanés, Banco de Corea y RBI.", "ewt"),
    "colombia": ("COLOMBIA: TES (deuda pública; la privada solo si hay noticia), peso colombiano (dólar/peso), acciones colombianas (COLCAP, COLO), Banco de la República, inflación y petróleo; conecta con lo que pasa afuera.", "colo"),
}
# Orden «de arriba hacia abajo» de los párrafos (pedido de Leonardo el 23-dic-2026): primero acciones, luego renta fija
# y luego monedas; en Global, EE.UU. es la referencia obligada, después la región que hace noticia y al final Colombia
# (TES, dólar y acciones). Cada región aplica la misma lógica con sus propios mercados y noticias.
ORDEN = {
    # 24-dic: Global más corto (tres párrafos); cada región se cuenta con sus propios mercados y empresas.
    "global": [
        "Estados Unidos, la historia del día: S&P 500 y Nasdaq 100 con la causa concreta (empresas, dato o decisión con nombre propio) y el Tesoro a 10 años.",
        "Afuera: el dólar global y lo que más se movió en el resto del mundo (una región, una moneda o una materia prima, solo lo más importante).",
        "Colombia en dos frases: primero los TES, luego el dólar/peso y por último las acciones colombianas.",
    ],
    "us": ["Acciones: S&P 500 y Nasdaq 100 con la causa concreta y las empresas que explican el día (cuánto se mueven y, si publicaron resultados, frente a lo esperado); el Dow Jones solo si se movió distinto.",
           "Renta fija: Tesoro a 10 años, la Reserva Federal y el dato que movió las tasas (observado frente a esperado).",
           "Dólar: DXY y euro/dólar; otra moneda solo si fue relevante."],
    "eu": ["Acciones: Euro Stoxx 50 y las empresas europeas que explican el día.", "Renta fija: el bono alemán a 10 años (Bund, línea [bono]) y el Banco Central Europeo.",
           "Moneda: euro frente al dólar (y la libra si fue relevante)."],
    "cn": ["Acciones chinas (MCHI y bolsas de China) y las empresas que explican el día.", "Renta fija y política monetaria: el bono chino a 10 años (línea [bono]) y el Banco Popular de China.",
           "Moneda: yuan frente al dólar, y lo que implica para el comercio y las materias primas."],
    "em": ["Acciones emergentes: EMXC, Latinoamérica (ILF) y el país o la empresa que haga noticia.",
           "Renta fija: bonos a 10 años de los emergentes (línea [bono]) y los bancos centrales con noticia.",
           "Monedas emergentes frente al dólar (peso mexicano, real y otras con noticia)."],
    "latam": ["Acciones: Brasil (Ibovespa) y México primero, con sus empresas con noticia; luego Chile o Perú si hacen noticia.",
              "Renta fija: bonos a 10 años de Latinoamérica (línea [bono]) y sus bancos centrales (Copom, Banxico) si hay noticia.",
              "Monedas: real y peso mexicano frente al dólar (y el peso chileno o el sol si fueron relevantes)."],
    "asia": ["Acciones: Taiwán (TSMC y tecnológicas), Corea (Kospi, Samsung, SK Hynix) e India (Sensex/Nifty), con las empresas que explican el día.",
             "Renta fija: bonos a 10 años de Asia sin China (línea [bono]) y sus bancos centrales (Banco de Corea, RBI) si hay noticia.",
             "Monedas: dólar taiwanés, won y rupia frente al dólar."],
    "colombia": ["TES: deuda pública (y privada si hay noticia): tasas, la forma de la curva (corto, 5 y 10 años) cuando cambie, y por qué.", "Dólar/peso colombiano y por qué.",
                 "Acciones colombianas (COLCAP, COLO) y las empresas que explican el día."],
}
# Duración de la locución: Global es el resumen corto; cada región, su propia historia.
LOC = {"global": "unos 45 segundos (100 a 130 palabras)"}
LOC_REG = "unos 65 segundos (150 a 180 palabras)"


def log(*a):
    print(*a, flush=True)


# ------------------------------------------------------------------ mercado
def num(x, d, signo=False):
    t = f"{abs(x):,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return (("+" if x > 0 else "−" if x < 0 else "") if signo else ("−" if x < 0 else "")) + t


try:  # hora de Nueva York y de Fráncfort con su horario de verano
    from zoneinfo import ZoneInfo  # noqa: PLC0415
    NY, FRA = ZoneInfo("America/New_York"), ZoneInfo("Europe/Berlin")
except Exception:  # noqa: BLE001
    NY, FRA = dt.timezone(dt.timedelta(hours=-5)), dt.timezone(dt.timedelta(hours=1))


# Sesiones cortas de Nueva York (cierra a la 1:00 p. m.): el texto lo dice y toma el cierre a esa hora.
CIERRE_CORTO = {"2026-11-27": "el día siguiente a Acción de Gracias", "2026-12-24": "Nochebuena", "2027-11-26": "el día siguiente a Acción de Gracias"}


def cierre_ny(d=None):
    d = d or dt.datetime.now(NY).date()
    return 13 if d.isoformat() in CIERRE_CORTO else 16


def sesion_ny():
    n = dt.datetime.now(NY)
    return n.weekday() < 5 and (n.hour, n.minute) >= (9, 30) and n.hour < cierre_ny(n.date())


def momento(ambito="global"):
    """En qué parte del día está cada mercado cuando se escribe el texto (pedido de Leonardo el 23-dic-2026: decir si
    es la preapertura, la apertura, cómo va el día o el cierre)."""
    ny, fr, co = dt.datetime.now(NY), dt.datetime.now(FRA), dt.datetime.now(COT)
    h, hf, hc = ny.hour + ny.minute / 60, fr.hour + fr.minute / 60, co.hour + co.minute / 60
    if ny.weekday() >= 5:
        return {"fase": "fin de semana", "texto": "Fin de semana: los mercados están cerrados; todas las cifras son del cierre del viernes (habla en pasado: «cerró», «terminó la semana»)."}
    abre_co = (dt.datetime.combine(ny.date(), dt.time(9, 30), NY)).astimezone(COT).strftime("%H:%M")
    if h < 9.5:
        fase, us = "preapertura", f"Nueva York todavía no abre (abre a las {abre_co} de Colombia): las cifras de los índices de EE.UU. son futuros; di «antes de la apertura, los futuros del S&P 500 suben/bajan…»."
    elif h < 10.5:
        fase, us = "apertura", "Nueva York acaba de abrir (menos de una hora): di cómo abrió Wall Street («abre al alza», «abre a la baja», «abre estable») con la variación de hoy."
    elif h < cierre_ny(ny.date()):
        fase, us = "sesión", "Nueva York está en plena sesión: di cómo va el día «a esta hora» y cómo abrió (con la «apertura» de MOVIMIENTOS: al alza, a la baja o estable)."
    else:
        fase, us = "cierre", "Nueva York ya cerró: las cifras de EE.UU. son del cierre del día; di «cerró» y da el nivel de cierre del S&P 500."
    festivo = CIERRE_CORTO.get(ny.date().isoformat())
    if festivo:
        us += f" Hoy es {festivo}: Wall Street tiene sesión corta (cierra a la 1:00 p. m. de Nueva York) y poco volumen; es parte del contexto del día."
    eu = "Europa está abierta (cierra a las 11:30 de Colombia): di cómo va." if 9 <= hf < 17.5 else ("Europa ya cerró: sus cifras son del cierre de hoy." if hf >= 17.5 else "Europa todavía no abre.")
    co_t = "la Bolsa de Colombia todavía no abre (abre a las 9:30)" if hc < 9.5 else ("la Bolsa de Colombia está abierta" if hc < 16 else "la Bolsa de Colombia ya cerró")
    asia = "Asia ya cerró su sesión de hoy: sus cifras son de su cierre."
    if ambito in ("eu",):
        cerr = festivo_hoy("eu")
        if cerr:
            eu = f"Hoy no abre {cerr} (festivo); las cifras de Europa son del cierre anterior: habla en pasado («cerró»)."
        return {"fase": fase, "texto": f"{eu} Empieza por Europa (no por Wall Street)."}
    if ambito in ("cn", "asia"):
        return {"fase": fase, "texto": f"{asia} Empieza por {'China' if ambito == 'cn' else 'Taiwán, Corea e India'} (no por Wall Street)."}
    if ambito in ("latam", "em"):
        bz = "las bolsas de Brasil y México están abiertas" if 9 <= hc < 16 else ("las bolsas de Brasil y México ya cerraron" if hc >= 16 else "las bolsas de Brasil y México todavía no abren")
        cerr = " ni ".join(x for x in (festivo_hoy("em"),) if x)
        if cerr:
            bz = f"hoy no abre {cerr} (festivo); las demás bolsas de la región siguen su horario"
        return {"fase": fase, "texto": f"En Latinoamérica, {bz}; los ETF de EE.UU. que siguen a la región (ILF, EMXC) se mueven con la sesión de Nueva York. {asia if ambito == 'em' else ''} Empieza por la región (no por Wall Street)."}
    if ambito == "colombia":
        return {"fase": fase, "texto": f"En Colombia, {co_t}. Empieza por los TES (no por Wall Street)."}
    return {"fase": fase, "texto": f"{us} {eu} {asia} En Colombia, {co_t}."}


def chart(sym, **params):
    r = requests.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(sym)}", params=params, headers=UA, timeout=20)
    return r.json()["chart"]["result"][0]


def ultimo(sym):
    """Último precio con preapertura y posmercado (como la app) y el cierre anterior de referencia."""
    j = chart(sym, range="1d", interval="5m", includePrePost="true")
    c = [x for x in (j["indicators"]["quote"][0].get("close") or []) if x is not None]
    meta = j["meta"]
    last = c[-1] if c else meta.get("regularMarketPrice")
    prev = meta.get("chartPreviousClose") or meta.get("previousClose")
    tss = j.get("timestamp") or []
    ts = (tss or [meta.get("regularMarketTime")])[-1]
    # Apertura de la sesión regular de hoy: el primer precio desde el inicio de la sesión.
    apertura = None
    try:
        ini = meta["currentTradingPeriod"]["regular"]["start"]
        ops = j["indicators"]["quote"][0].get("open") or []
        apertura = next((o for t, o in zip(tss, ops) if t >= ini and o is not None), None)
    except Exception:  # noqa: BLE001
        apertura = None
    return last, prev, dt.datetime.fromtimestamp(ts, dt.timezone.utc) if ts else None, apertura


MON_LOCAL = {"usdcop": "el peso colombiano", "usdmxn": "el peso mexicano", "usdbrl": "el real", "usdcny": "el yuan", "usdjpy": "el yen"}


def lectura_mov(ida, tipo, cambio):
    """Qué significa el movimiento, ya interpretado, para que el texto no confunda tasas con precios ni monedas."""
    if cambio is None or abs(cambio) < 1e-9:
        return ""
    if tipo == "tasa":
        return " → la tasa sube: los bonos se desvalorizan" if cambio > 0 else " → la tasa baja: los bonos se valorizan"
    if ida in MON_LOCAL:
        return f" → {MON_LOCAL[ida]} se {'debilita' if cambio > 0 else 'fortalece'} frente al dólar"
    if ida in ("eurusd", "gbpusd"):
        return f" → {'el euro' if ida == 'eurusd' else 'la libra'} {'sube' if cambio > 0 else 'baja'} frente al dólar"
    if ida == "broad":
        return f" → el dólar se {'fortalece' if cambio > 0 else 'debilita'} frente a las demás monedas"
    return ""


def cotizaciones():
    """Movimientos con la misma base que la app: índices de EE.UU. en futuros fuera de la sesión de Nueva York,
    ETF con preapertura, y la fecha del dato para no presentar el cierre de ayer como si fuera de hoy."""
    out, ref = [], {}
    hoy = dt.datetime.now(NY).date()
    en_sesion = sesion_ny()
    for sym, nombre, tipo, ida, fut in ACTIVOS:
        try:
            usa = fut if (fut and not en_sesion) else sym
            last, prev, ts, ape = ultimo(usa)
            d = chart(sym, range="1mo", interval="1d")
            c = [x for x in d["indicators"]["quote"][0]["close"] if x is not None]
            wk = c[-6] if len(c) >= 6 else c[0]
            mo = c[0]
            base = "futuro" if usa != sym else ""
            viejo = ts is not None and ts.astimezone(NY).date() < hoy and tipo != "cmd"
            etq = "cierre anterior" if viejo else ("futuro, hoy" if base else "hoy")
            if not viejo and not base and ts is not None and tipo in ("acc", "tasa"):
                tny = ts.astimezone(NY)
                if usa.isalpha() and (tny.hour, tny.minute) < (9, 30):  # ETF de EE.UU. antes de la apertura
                    etq = "preapertura, hoy"
            nm = f"{nombre} ({'futuro' if base else 'índice'})" if fut else nombre
            ap = ape is not None and not base and not viejo and tipo in ("acc", "tasa") and prev
            if tipo == "tasa":  # rendimiento en %: los cambios van en puntos básicos
                out.append(f"[{ida}] {nm}: {num(last, 2)} %; {etq} {num((last - prev) * 100, 0, True)} pb" + (f" (apertura {num((ape - prev) * 100, 0, True)} pb)" if ap else "")
                           + f", 5 días {num((last - wk) * 100, 0, True)} pb, 1 mes {num((last - mo) * 100, 0, True)} pb" + lectura_mov(ida, tipo, last - prev))
                ref[ida] = (last - prev) / 100
            else:
                ch = (last / prev - 1) * 100
                out.append(f"[{ida or '-'}] {nm}: {num(last, 2)}; {etq} {num(ch, 2, True)} %" + (f" (apertura {num((ape / prev - 1) * 100, 2, True)} %)" if ap else "")
                           + f", 5 días {num((last / wk - 1) * 100, 1, True)} %, 1 mes {num((last / mo - 1) * 100, 1, True)} %" + lectura_mov(ida, tipo, ch))
                if ida:
                    ref[ida] = round(ch, 3)
        except Exception as e:  # noqa: BLE001
            log("cotización", sym, e)
        time.sleep(0.3)
    return out, ref


# ------------------------------------------------------------------ empresas y contexto (estilo CNBC / Bloomberg)
# Pedido de Leonardo (24-dic): si el texto dice que los resultados pesan en las acciones, debe decir cuáles salieron y si
# sorprendieron; y contar una historia concreta, como CNBC y el Markets Wrap de Bloomberg (empresas con nombre propio,
# rachas, máximos). Las empresas son las que sigue Utilidades (datos/utilidades_empresas.json).
NOMBRES = {
    "2330.TW": "TSMC", "005930.KS": "Samsung", "000660.KS": "SK Hynix", "2222.SR": "Saudi Aramco", "RELIANCE.NS": "Reliance",
    "2454.TW": "MediaTek", "2317.TW": "Foxconn", "HDFCBANK.NS": "HDFC Bank", "ICICIBANK.NS": "ICICI Bank", "INFY.NS": "Infosys",
    "TCS.NS": "Tata Consultancy", "005380.KS": "Hyundai", "035420.KS": "Naver", "PETR4.SA": "Petrobras", "ITUB4.SA": "Itaú",
    "VALE3.SA": "Vale", "BBAS3.SA": "Banco do Brasil", "AMXB.MX": "América Móvil", "WALMEX.MX": "Walmex", "FEMSAUBD.MX": "Femsa",
    "GFNORTEO.MX": "Banorte", "0700.HK": "Tencent", "9988.HK": "Alibaba", "1398.HK": "ICBC", "0939.HK": "China Construction Bank",
    "600519.SS": "Kweichow Moutai", "0941.HK": "China Mobile", "0857.HK": "PetroChina", "3690.HK": "Meituan", "1211.HK": "BYD",
    "ASML.AS": "ASML", "MC.PA": "LVMH", "SAP.DE": "SAP", "SIE.DE": "Siemens", "OR.PA": "L'Oréal", "ITX.MC": "Inditex",
    "TTE.PA": "TotalEnergies", "ALV.DE": "Allianz", "AIR.PA": "Airbus", "IBE.MC": "Iberdrola", "SAN.MC": "Santander",
    "RMS.PA": "Hermès", "SU.PA": "Schneider Electric", "DTE.DE": "Deutsche Telekom", "RHM.DE": "Rheinmetall",
    "EC": "Ecopetrol", "CIB": "Grupo Cibest", "ISA.CL": "ISA", "GRUPOSURA.CL": "Grupo Sura", "GEB.CL": "Grupo Energía Bogotá",
    "PFDAVVNDA.CL": "Davivienda", "AVAL": "Grupo Aval", "GRUPOARGOS.CL": "Grupo Argos", "CEMARGOS.CL": "Cementos Argos",
    "BOGOTA.CL": "Banco de Bogotá", "CORFICOLCF.CL": "Corficolombiana", "CELSIA.CL": "Celsia", "PROMIGAS.CL": "Promigas",
    "MINEROS.CL": "Mineros", "LLY": "Eli Lilly", "AMZN": "Amazon", "GOOGL": "Alphabet", "META": "Meta", "BRK-B": "Berkshire Hathaway", "JPM": "JP Morgan",
}
SUF_LATAM = (".SA", ".MX", ".SN", ".LM", ".BA")
SUF_ASIA = (".TW", ".TWO", ".KS", ".KQ", ".NS", ".BO", ".JK", ".BK", ".SI", ".KL")
REF_CTX = {"global": ("^GSPC", "S&P 500"), "us": ("^GSPC", "S&P 500"), "eu": ("^STOXX50E", "Euro Stoxx 50"), "cn": ("MCHI", "acciones chinas (MCHI)"),
           "em": ("EMXC", "emergentes sin China (EMXC)"), "latam": ("ILF", "Latinoamérica (ILF)"), "asia": ("EWT", "Taiwán (EWT)"),
           "colombia": ("COLO", "acciones colombianas (COLO)")}


def corto(e):
    n = NOMBRES.get(e["s"]) or e.get("n") or e["s"]
    n = re.sub(r"[,.]?\s+(Inc\.?|Incorporated|Corporation|Corp\.?|Company|Co\.|Ltd\.?|LTD\.?|LIMITED|Limited|PLC|plc|S\.A\.|SA|AG|SE|N\.V\.|NV|Holdings?|Group|& Co\.?)$", "", n.strip())
    n = re.sub(r"[,.]?\s+(Inc\.?|Corporation|Corp\.?|Platforms|Technologies|Technology|TECHNOLOGY)$", "", n)
    n = re.sub(r"\s+(and|&)$", "", n)
    return n.title() if n.isupper() else n


def empresas_de(ambito):
    try:
        E = json.loads((RAIZ / "datos" / "utilidades_empresas.json").read_text()).get("empresas", [])
    except Exception:  # noqa: BLE001
        return []
    if ambito in ("global", "us"):
        xs = [e for e in E if e.get("reg") == "us"]
    elif ambito in ("eu", "cn", "colombia"):
        xs = [e for e in E if e.get("reg") == ambito]
    else:
        xs = [e for e in E if e.get("reg") == "em"]
        if ambito == "latam":
            xs = [e for e in xs if e["s"].endswith(SUF_LATAM)]
        elif ambito == "asia":
            xs = [e for e in xs if e["s"].endswith(SUF_ASIA)]
    return sorted(xs, key=lambda e: -(e.get("cap") or 0))


def _upa(x):
    return num(x, 2) if x is not None else "s. d."


def _fecha_corta(iso):
    d = dt.date.fromisoformat(iso)
    return f"{d.day} de {MESES_ES[d.month - 1]}"


def empresas_hoy(ambito, heads):
    """Las empresas grandes de la región que más se mueven hoy y las que publicaron resultados en los últimos días, con
    la utilidad por acción frente a lo esperado y la sorpresa. Devuelve líneas para el modelo."""
    xs = empresas_de(ambito)
    if not xs:
        return []
    hoy = dt.datetime.now(COT).date()
    recientes = [e for e in xs if e.get("rep") and 0 <= (hoy - dt.date.fromisoformat(e["rep"])).days <= 4]
    mirar = xs[: (12 if ambito in ("global", "us") else 10)]
    mirar += [e for e in recientes if e not in mirar]
    hoy_ny = dt.datetime.now(NY).date()
    filas = []
    for e in mirar:
        try:
            last, prev, ts, _ = ultimo(e["s"])
            ch = (last / prev - 1) * 100 if last and prev else None
        except Exception as ex:  # noqa: BLE001
            log("empresa", e["s"], ex)
            ch, ts = None, None
        time.sleep(0.25)
        if ch is None:
            continue
        etq = "hoy"
        if ts is not None:
            tl = ts.astimezone(NY)
            if tl.date() < hoy_ny:
                etq = "cierre anterior"
            elif e.get("reg") == "us" and (tl.hour, tl.minute) < (9, 30):
                etq = "preapertura, hoy"
        filas.append((e, ch, etq))
    filas.sort(key=lambda f: -abs(f[1]))
    elegidas = [f for f in filas if abs(f[1]) >= 1][:5] or filas[:3]
    elegidas += [f for f in filas if f[0] in recientes and f not in elegidas]
    out = []
    for e, ch, etq in elegidas:
        nom = corto(e)
        txt = f"[empresa] {nom}: {etq} {num(ch, 1, True)} %"
        if e in recientes and e.get("q"):
            u = e["q"][-1]
            sor = u.get("sor")
            juicio = ("superó lo esperado" if sor > 0.5 else "quedó por debajo de lo esperado" if sor < -0.5 else "quedó en línea con lo esperado") if sor is not None else ""
            txt += (f"; publicó resultados el {_fecha_corta(e['rep'])}: utilidad por acción {_upa(u.get('act'))} frente a "
                    f"{_upa(u.get('est'))} esperada → {juicio}" + (f" (sorpresa {num(sor, 1, True)} %)" if sor is not None else ""))
        clave = nom.split()[0].lower()
        ns = [h["id"] for h in heads if len(clave) > 2 and re.search(rf"\b{re.escape(clave)}", h["titulo"].lower())][:2]
        if ns:
            txt += f"; titulares {', '.join(map(str, ns))}"
        out.append(txt)
    return out


def contexto(ambito):
    """Racha, distancia al máximo de 12 meses y variación del mes y del año del índice principal de la región."""
    sym, nom = REF_CTX[ambito]
    try:
        j = chart(sym, range="1y", interval="1d")
        cl = j["indicators"]["quote"][0]["close"]
        par = [(t, x) for t, x in zip(j.get("timestamp") or [], cl) if x is not None]
    except Exception as e:  # noqa: BLE001
        log("contexto", sym, e)
        return []
    if len(par) < 30:
        return []
    c = [x for _, x in par]
    fechas = [dt.datetime.fromtimestamp(t, NY).date() for t, _ in par]
    hoy = dt.datetime.now(NY).date()
    hasta = "hasta hoy" if fechas[-1] == hoy else "hasta el cierre anterior"
    signo = 1 if c[-1] > c[-2] else -1
    racha = 0
    for i in range(len(c) - 1, 0, -1):
        if (c[i] - c[i - 1]) * signo > 0:
            racha += 1
        else:
            break
    partes = []
    if racha >= 2:
        ords = {2: "segunda", 3: "tercera", 4: "cuarta", 5: "quinta", 6: "sexta", 7: "séptima", 8: "octava"}
        partes.append(f"{ords.get(racha, f'{racha}.ª')} sesión seguida {'al alza' if signo > 0 else 'a la baja'}")
    dist = (c[-1] / max(c) - 1) * 100
    partes.append("en su máximo de 12 meses" if dist > -0.15 else f"a {num(-dist, 1)} % de su máximo de 12 meses")
    mes = next((c[i] for i in range(len(c) - 1, -1, -1) if fechas[i].month != fechas[-1].month), None)
    ano = next((c[i] for i in range(len(c) - 1, -1, -1) if fechas[i].year != fechas[-1].year), None)
    if mes:
        partes.append(f"en {MESES_ES[fechas[-1].month - 1]} {num((c[-1] / mes - 1) * 100, 1, True)} %")
    if ano:
        partes.append(f"en {fechas[-1].year} {num((c[-1] / ano - 1) * 100, 1, True)} %")
    return [f"[contexto] {nom} ({hasta}): " + "; ".join(partes)]


# 24-dic: bono a 10 años de cada región (del proceso de Valoración), para que el párrafo de renta fija tenga cifra real
# y el modelo no la invente (había puesto la tasa del Tesoro como si fuera la del Bund).
BONO_REG = {"eu": "ez", "cn": "cn", "em": "em", "latam": "la", "asia": "as"}


def bonos_region(ambito):
    r = BONO_REG.get(ambito)
    if not r:
        return []
    try:
        v = json.loads((RAIZ / "datos" / "valoracion.json").read_text())
        c = ({**v.get("regiones", {}), **v.get("regiones_em", {})}.get(r) or {}).get("bono") or {}
        d, pts = dt.date.fromisoformat(c["d0"]), []
        for dd, x in zip(c["dd"], c["v"]):
            d += dt.timedelta(days=dd)
            pts.append((d, x))
    except Exception as e:  # noqa: BLE001
        log("bono región", ambito, e)
        return []
    if len(pts) < 7:
        return []
    (f1, y1), (_, y0) = pts[-1], pts[-2]
    y5 = pts[-6][1]
    ch = (y1 - y0) * 100
    return [f"[bono] {c.get('nombre', 'Bono 10 años')} (dato del {f1.isoformat()}): {num(y1, 2)} %; día {num(ch, 0, True)} pb, 5 días {num((y1 - y5) * 100, 0, True)} pb"
            + lectura_mov("", "tasa", ch / 100 if abs(ch) >= 0.5 else 0)]


def festivo_hoy(region):
    """Nombre del mercado cerrado hoy en la región (calendario de festivos de la app), o ''."""
    try:
        c = json.loads((RAIZ / "datos" / "calendario.json").read_text())
    except Exception:  # noqa: BLE001
        return ""
    hoy = dt.datetime.now(COT).date().isoformat()
    return " ni ".join(sorted({f.get("mercado") or "" for f in c.get("festivos", []) if f.get("fecha") == hoy and f.get("region") == region} - {""}))


def tes():
    """TES para el párrafo de Colombia: tasa del TES a 10 años (BanRep) y los más negociados del día en el SEN."""
    out = []
    try:
        bb = json.loads((RAIZ / "datos" / "crudos" / "bonos.json").read_text())
        b = bb.get("co", {})
        ks = sorted(b)
        if len(ks) > 22:
            u, a, w, m = b[ks[-1]], b[ks[-2]], b[ks[-6]], b[ks[-22]]
            viejo = ks[-1] < dt.datetime.now(COT).strftime("%Y-%m-%d")
            out.append(f"[tes10] TES 10 años (BanRep, dato del {ks[-1]}{', NO de hoy: el movimiento de hoy lo da [sen]' if viejo else ''}): {num(u, 2)} %; día {num((u - a) * 100, 0, True)} pb, 5 días {num((u - w) * 100, 0, True)} pb, 1 mes {num((u - m) * 100, 0, True)} pb"
                       + lectura_mov("tes10", "tasa", u - a).replace("los bonos", "los TES"))
        # v5.3: curva cero cupón 1-5-10 años, pendiente e inflación implícita (pesos menos UVR).
        c1, c5, u5, u10 = bb.get("co1") or {}, bb.get("co5") or {}, (bb.get("uvr5") or {}), (bb.get("uvr10") or {})
        if c1 and c5 and len(ks) > 22:
            f = ks[-1]
            y1, y5, y10 = c1.get(f), c5.get(f), b[f]
            if None not in (y1, y5, y10):
                pend, pend_m = (y10 - y1) * 100, None
                if c1.get(ks[-22]) is not None:
                    pend_m = pend - (b[ks[-22]] - c1[ks[-22]]) * 100
                infl = f"; inflación implícita (pesos menos UVR) 5 años {num(y5 - u5[f], 2)} %, 10 años {num(y10 - u10[f], 2)} %" if f in u5 and f in u10 else ""
                out.append(f"[tescurva] Curva TES cero cupón (BanRep, {f}): 1 año {num(y1, 2)} %, 5 años {num(y5, 2)} %, 10 años {num(y10, 2)} %; "
                           f"pendiente 10 menos 1 año {num(pend, 0)} pb" + (f" ({num(pend_m, 0, True)} pb en 1 mes)" if pend_m is not None else "") + infl)
    except Exception as e:  # noqa: BLE001
        log("tes 10 años", e)
    try:
        sen = json.loads((RAIZ / "datos" / "crudos" / "sen.json").read_text())
        ks = sorted(sen)
        if len(ks) >= 2:
            hoy, ant = sen[ks[-1]]["bonos"], {x["nemo"]: x for x in sen[ks[-2]]["bonos"]}
            top = sorted(hoy, key=lambda x: -(x.get("monto") or 0))[:3]
            partes = []
            for x in top:
                y = x.get("ul", [None, None])[1]
                p = ant.get(x["nemo"])
                d = (y - p["ul"][1]) * 100 if p and y is not None and p.get("ul") else None
                plazo = re.search(r"(\d{2})(\d{2})(\d{2})-", x["nemo"])
                vence = f"20{plazo.group(3)}" if plazo else ""
                partes.append(f"TES {vence} {num(y, 2)} %" + (f" ({num(d, 0, True)} pb)" if d is not None else ""))
            ds = [(x.get("ul", [None, None])[1] - ant[x["nemo"]]["ul"][1]) for x in top if x.get("ul", [None, None])[1] is not None and ant.get(x["nemo"]) and ant[x["nemo"]].get("ul")]
            prom = sum(ds) / len(ds) if ds else None
            out.append(f"[sen] TES más negociados en el SEN del Banco de la República ({ks[-1]} frente a {ks[-2]}): " + "; ".join(partes)
                       + (lectura_mov("sen", "tasa", prom).replace("los bonos", "los TES") if prom is not None and abs(prom) >= 0.02 else ""))
    except Exception as e:  # noqa: BLE001
        log("tes sen", e)
    return out


def agenda():
    try:
        c = json.loads((RAIZ / "datos" / "calendario.json").read_text())
    except Exception:  # noqa: BLE001
        return []
    hoy = dt.datetime.now(COT)
    # Viernes, sábado y domingo: la agenda cubre también la semana siguiente (publicación especial de los viernes).
    hasta = 3 if hoy.weekday() < 4 else (11 - hoy.weekday())
    out = []
    for e in c.get("eventos", []):
        try:
            f = dt.datetime.fromisoformat(e["fecha"])
        except Exception:  # noqa: BLE001
            continue
        if -1 <= (f - hoy).total_seconds() / 86400 <= hasta and (hasta == 3 or e.get("impacto") == "alto" or (f - hoy).total_seconds() / 86400 <= 3):
            x = {"fecha": f.strftime("%Y-%m-%d %H:%M"), "region": e.get("region"), "evento": e.get("titulo"), "impacto": e.get("impacto"),
                 "esperado": e.get("pronostico"), "anterior": e.get("anterior")}
            if f <= hoy:
                x["estado"] = "ya publicado"
            if e.get("observado"):
                so = e.get("sorpresa") or {}
                x["observado"] = e["observado"]
                x["sorpresa"] = {"positiva": "positiva", "negativa": "negativa", "en_linea": "en línea"}.get(so.get("sentido"), so.get("sentido"))
                if so.get("magnitud"):
                    x["sorpresa"] += f" {so['magnitud']}"
            out.append(x)
    out.sort(key=lambda x: (x["impacto"] != "alto", x["fecha"]))
    return out[:18]


# Solo titulares de mercados y economía (el 24-dic se citó una nota de turismo navideño de CNBC).
FINANZAS = re.compile(r"(?i)\b(stocks?|shares?|equit|markets?|wall street|s&p|nasdaq|dow|index|indices|futures|bonds?|yields?|treasur|"
                      r"rates?|fed\b|federal reserve|central bank|ecb|boj|pboc|inflation|cpi|gdp|jobs|payrolls|economy|economic|earnings|profit|"
                      r"revenue|guidance|dollar|euro|yen|yuan|peso|real|currenc|oil|crude|brent|gold|copper|bitcoin|crypto|tariff|trade|"
                      r"deal|merger|acquisi|ipo|chip|semiconductor|bank|investors?|traders?|bolsas?|acciones|mercados?|bonos?|tasas?|"
                      r"inflaci|econom|dólar|divisas?|petróleo|oro|cobre|resultados|utilidad|ganancias|banco|emisor|tes\b|colcap|"
                      r"aranceles?|comercio|recorte|alza|baja|banrep|reserva federal|bce|copom|banxico|deuda|fiscal|déficit|presupuesto)")


def titulares():
    vistos, out = set(), []
    ahora = dt.datetime.now(dt.timezone.utc)
    for medio, url, ambito in RSS:
        try:
            r = requests.get(url, headers=UA, timeout=20)
            r.raise_for_status()
            raiz = ET.fromstring(r.content)
        except Exception as e:  # noqa: BLE001
            log("rss", medio, url[:60], e)
            continue
        n = 0
        for it in raiz.iter("item"):
            t = html.unescape((it.findtext("title") or "").strip())
            link = (it.findtext("link") or "").strip()
            fuente = medio
            src = it.find("source")
            if medio == "Google Noticias" and src is not None and src.text:
                fuente = src.text.strip()
                t = re.sub(r"\s+-\s+[^-]+$", "", t)
            desc = re.sub(r"<[^>]+>", " ", html.unescape(it.findtext("description") or ""))
            desc = re.sub(r"\s+", " ", desc).strip()[:280]
            pub = it.findtext("pubDate") or ""
            try:
                fp = dt.datetime.strptime(pub[:25].strip(), "%a, %d %b %Y %H:%M:%S")
                fp = fp.replace(tzinfo=dt.timezone.utc)
                if (ahora - fp).total_seconds() > 36 * 3600:
                    continue
                hora = fp.astimezone(COT).strftime("%d/%m %H:%M")
            except Exception:  # noqa: BLE001
                hora = ""
            k = re.sub(r"\W+", " ", t.lower())[:70]
            if not t or k in vistos or not FINANZAS.search(f"{t} {desc}"):
                continue
            vistos.add(k)
            out.append({"id": len(out) + 1, "medio": fuente, "titulo": t, "resumen": desc if desc and desc.lower() != t.lower() else "", "hora": hora, "url": link, "ambito": ambito})
            n += 1
            if n >= 12:
                break
    return out


# ------------------------------------------------------------------ modelo de lenguaje (GitHub Models)
# 28-dic (Leonardo): «El mercado hoy» dice qué está pasando exactamente ahora (qué dijo la Fed, qué dato salió, qué
# resultados), mucho más corto, sin repetir, sin temas genéricos, sin explicar relaciones entre variables y sin listar el
# desempeño de cada activo. Formato de «5 things to know» (CNBC) y «Five Things You Need to Know» (Bloomberg): un
# titular con los 2 o 3 hechos del momento y de 1 a 4 puntos, cada uno con un hecho concreto. Las cifras de mercado van
# aparte, armadas por código; la locución también la arma el código con los puntos (no se repite nada).
SISTEMA = """Eres el editor de mercados de una administradora de pensiones en Colombia. Escribes «El mercado hoy» como «5 things to know» de CNBC y «Five Things You Need to Know» de Bloomberg: los hechos concretos que están moviendo los mercados en este momento. Español de Colombia, sin recomendar comprar o vender nada.
Qué escribir:
- De 1 a 4 puntos, del más al menos importante. Cada punto es UN hecho concreto de las últimas horas, tomado de TITULARES, DATOS_PUBLICADOS o EMPRESAS: quién hizo o dijo qué, con su cifra o su frase. Niveles de detalle que sirven (forma, no contenido): «[funcionario] dijo que [frase concreta]»; «[dato] fue [cifra], frente a [cifra] esperada»; «[empresa] reportó utilidad por acción de [cifra] frente a [cifra] esperada y su acción [sube/baja] [cifra]»; «[gobierno] anunció [medida concreta]».
- Si de un tema solo sabes algo general («la Fed», «la inflación», «los resultados», «las tensiones comerciales», «los inversionistas») sin qué pasó exactamente, NO lo escribas.
- No expliques relaciones entre variables ni consecuencias («lo que implica», «lo que valoriza», «esto presiona», «porque las tasas…»).
- No hagas listas del desempeño de índices, monedas o acciones: las cifras de mercado ya están en la app. Una cifra de mercado solo entra si es parte del hecho (por ejemplo, cuánto se mueve la acción que reportó).
- Habla solo del ENFOQUE. En Global: lo más importante del mundo en este momento, sea de donde sea.
- Empieza por los TITULARES marcados «principal»: son la noticia que cuentan varios medios a la vez.
- No inventes causas: escribe por qué se movió algo solo si el titular lo dice. Nada de «expectativas», «apuestas» ni «tensiones» sin decir cuáles.
- Si hay pocos hechos concretos, escribe menos puntos. Nunca rellenes ni repitas.
- Con tus palabras y en español (muchos titulares están en inglés). Coma decimal.
- Responde SOLO con un objeto JSON válido, sin texto adicional."""

ESQUEMA = """{
 "titular": "máximo 14 palabras: los 2 o 3 hechos principales del momento, con nombre propio, separados por punto y coma",
 "puntos": [{"tema": "2 a 4 palabras (quién o qué: «Reserva Federal», «Nvidia», «Inflación de Japón»)", "texto": "1 o 2 frases, máximo 35 palabras: el hecho exacto con su cifra o frase", "fuente": "número del titular (0 si viene de DATOS_PUBLICADOS o EMPRESAS)"}],
 "porque": [{"id": "código entre corchetes de MOVIMIENTOS (por ejemplo spy)", "texto": "por qué se movió hoy, en máximo 18 palabras y con nombre propio; si nada lo explica, «sin un catalizador claro»"}] (los 3 a 5 activos del enfoque que más se movieron)
}"""


EN = set("the and of to in is on for with as by at from that this are was be has have its will but after amid stocks shares rise rises fall falls higher lower market markets says".split())
ES = set("el la los las de del y en que por con para se una un su al es como más sube baja mercado mercados dólar tasas".split())


def ingles(t):
    w = re.findall(r"[a-záéíóúñ]+", t.lower())
    return sum(x in EN for x in w) > sum(x in ES for x in w)


def coherente(x, mov):
    """Descarta un «por qué se movió» que contradice el signo del movimiento del día (p. ej., «cayó» si subió)."""
    linea = next((m for m in mov if m.startswith(f"[{x['id']}]")), "")
    m = re.search(r"(?:hoy|anterior) ([+−-])", linea)
    if not m:
        return True
    sube = m.group(1) == "+"
    t = x["texto"].lower()
    baja_txt = re.search(r"\b(cay|baj|perdi|cae|retroced|se desvaloriz|se debilit)", t)
    sube_txt = re.search(r"\b(subi|sube|gan[oó]|avanz|repunt|se valoriz|se fortalec)", t)
    if sube and baja_txt and not sube_txt:
        return False
    if not sube and sube_txt and not baja_txt:
        return False
    return True


# El titular no puede decir que el mercado de la región cae si hoy sube (o al revés): era la queja del 15-dic.
SUBE_T = re.compile(r"\b(suben?|ganan?|avanzan?|repuntan?|rebotan?|se valorizan?|al alza|alzas?|ganancias)\b")
BAJA_T = re.compile(r"\b(caen?|caídas?|bajan?|pierden?|retroceden?|se desvalorizan?|se desploman?|ceden?|a la baja|pérdidas)\b")
NOMBRE_REF = {"spy": "el S&P 500", "ezu": "el Euro Stoxx 50", "mchi": "las acciones chinas (MCHI)", "emxc": "los emergentes sin China (EMXC)"}


def titular_coherente(ambito, titular, ref):
    """False si el titular describe el mercado de la región en sentido contrario a su movimiento de hoy. Colombia no
    se revisa (su titular suele ser sobre el peso) y Global solo cuando EE.UU., Europa y emergentes van en el mismo
    sentido (si no, «mixto» es una lectura válida)."""
    if ambito == "colombia":
        return True
    rid = REGIONES[ambito][1]
    chg = ref.get(rid)
    if ambito == "global" and all(ref.get(k) is not None for k in ("spy", "ezu", "eem")):
        chg = 0.65 * ref["spy"] + 0.2 * ref["ezu"] + 0.15 * ref["eem"]  # pesos aproximados del MSCI ACWI
    if chg is None or abs(chg) < 0.4:
        return True
    t = titular.lower()
    sube, baja = bool(SUBE_T.search(t)), bool(BAJA_T.search(t))
    return not ((chg > 0 and baja and not sube) or (chg < 0 and sube and not baja))


DIAS_ES = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
MESES_ES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]


def fecha_es(d):
    return f"{DIAS_ES[d.weekday()]} {d.day} de {MESES_ES[d.month - 1]} de {d.year}, {d:%H:%M}"


STOP_T = set("that this with from after amid will says said over into more than their about como para pero sobre entre desde hasta tras ante "
             "este esta estos estas según donde cuando también stocks shares market markets mercado mercados acciones bolsa".split())


def _claves(t):
    return {w[:6] for w in re.findall(r"[a-záéíóúñ]{4,}", t.lower()) if w not in STOP_T}


def peso_titulares(heads):
    """Cuántos medios distintos cuentan la misma noticia (comparten 2 o más palabras clave): la noticia del momento
    es la que repiten varios medios (28-dic: Trump y la Fed, el ataque a Cuba, la ley de chips)."""
    ks = [_claves(h["titulo"]) for h in heads]
    for h, k in zip(heads, ks):
        h["peso"] = len({o["medio"] for o, ko in zip(heads, ks) if o is not h and len(k & ko) >= 2})
    return heads


def pedir(ambito, mov, agen, heads, nota="", ctx=None, emp=None):
    foco = REGIONES[ambito][0]
    peso_titulares(heads)
    orden = lambda xs: sorted(xs, key=lambda h: -h.get("peso", 0))  # noqa: E731
    propios = orden([h for h in heads if h["ambito"] == ambito])
    hs = orden(propios[:10] + orden([h for h in heads if h["ambito"] == "global"])[:6]) if ambito != "global" else propios[:16]
    top = {h["id"] for h in hs[:5] if h.get("peso", 0) >= 2}
    datos = {
        "fecha_hora_colombia": fecha_es(dt.datetime.now(COT)),
        "MOMENTO": momento(ambito)["fase"],
        "enfoque": foco,
        "TITULARES": [{"n": h["id"], "medio": h["medio"], "hora": h["hora"], "titulo": h["titulo"], "resumen": h["resumen"],
                       **({"principal": True} if h["id"] in top else {})} for h in hs],
        "EMPRESAS": emp or ["(sin datos de empresas)"],
        "DATOS_PUBLICADOS": [x for x in agen if x.get("estado") == "ya publicado"],
        "MOVIMIENTOS": [re.sub(r"\s*→.*$", "", m) for m in mov if not m.startswith(("[tescurva]", "[contexto]"))],
    }
    esq = ESQUEMA
    prompt = (f"Datos:\n{json.dumps(datos, ensure_ascii=False)}\n\nEscribe El mercado hoy con este esquema JSON "
              f"({'máximo 3 puntos' if ambito == 'global' else 'máximo 4 puntos'}):\n{esq}\n\n"
              "IMPORTANTE: escribe TODOS los textos en español de Colombia. Muchos titulares están en inglés: no los copies, "
              "explica su contenido en español con tus palabras. Solo los nombres propios y de índices quedan como son." + nota)
    ultimo = None
    for prov in PROVEEDORES:
        for intento in range(2):
            try:
                cuerpo = {"model": prov["modelo"], "messages": [{"role": "system", "content": SISTEMA}, {"role": "user", "content": prompt}],
                          "temperature": 0.2, "max_tokens": 3000, "response_format": {"type": "json_object"}}
                if prov["modelo"] == "local":
                    cuerpo["chat_template_kwargs"] = {"enable_thinking": False}  # Qwen3: responde sin «pensar» en voz alta
                r = requests.post(prov["url"], headers={"Content-Type": "application/json", **prov["cab"]}, json=cuerpo, timeout=prov["espera"])
                if r.status_code == 429:
                    ultimo = f"{prov['nombre']}: límite de uso (429)"
                    log("modelo", ultimo)
                    break
                if r.status_code >= 400 or "json" not in r.headers.get("content-type", ""):
                    raise ValueError(f"HTTP {r.status_code} {r.headers.get('content-type', '')} · {r.text[:240]!r}")
                txt = r.json()["choices"][0]["message"]["content"]
                txt = re.sub(r"<think>.*?</think>", "", txt, flags=re.S)
                txt = re.sub(r"^```(json)?|```$", "", txt.strip()).strip()
                j = json.loads(txt)
                if not j.get("titular") or not isinstance(j.get("puntos"), list) or not j["puntos"]:
                    raise ValueError("respuesta incompleta")
                if ingles(j["titular"] + " " + " ".join(str(x.get("texto", "")) for x in j["puntos"] if isinstance(x, dict))[:400]):
                    raise ValueError("respondió en inglés: " + j["titular"][:80])
                usados = {int(str(x.get("fuente"))) for x in j["puntos"] if isinstance(x, dict) and str(x.get("fuente", "")).isdigit()}
                j["fuentes"] = [{"n": h["id"], "medio": h["medio"], "titulo": h["titulo"], "url": h["url"], "hora": h["hora"]} for h in hs if h["id"] in usados][:8]
                ids = {a[3] for a in ACTIVOS if a[3]}
                j["porque"] = [{"id": str(x.get("id", "")).strip("[] ").lower(), "texto": str(x.get("texto", "")).strip()}
                               for x in (j.get("porque") or []) if isinstance(x, dict)]
                j["porque"] = [x for x in j["porque"] if x["id"] in ids and x["texto"] and coherente(x, mov)][:10]
                for x in j["porque"]:  # signo del movimiento explicado (la app lo descarta si hoy va al revés)
                    linea = next((m for m in mov if m.startswith(f"[{x['id']}]")), "")
                    m = re.search(r"(?:hoy|anterior) ([+−-])([\d.,]+)", linea)
                    if m:
                        x["chg"] = (-1 if m.group(1) in "−-" else 1) * float(m.group(2).replace(".", "").replace(",", "."))
                j["modelo"] = prov["nombre"]
                return j
            except Exception as e:  # noqa: BLE001
                ultimo = f"{prov['nombre']}: {e}"
                log("modelo", ultimo)
                if "HTTP 4" in str(e):
                    break
                time.sleep(4)
    raise RuntimeError(ultimo or "sin modelo")


# ------------------------------------------------------------------ voz (Kokoro)
# Cómo se dicen en voz alta las siglas y símbolos que el lector de voz pronuncia mal (15-dic: «S&P 500» sonaba
# «s and persand»; en la jerga de mercados se dice «es and pi»).
VOZ_REEMPLAZOS = [
    (r"\bS\s*&\s*P\s*500\b", "es and pi quinientos"), (r"\bS\s*&\s*P\b", "es and pi"), (r"\bSP500\b", "es and pi quinientos"),
    (r"\bEE\.\s?UU\.(?=\s+[A-ZÁÉÍÓÚÑ¿¡]|\s*$)", "Estados Unidos."), (r"\bEE\.\s?UU\.?", "Estados Unidos"),
    (r"\bUSD/COP\b", "dólar en pesos"), (r"\bEUR/USD\b", "euro frente al dólar"),
    (r"\bUS\$\s?(\d[\d.,]*)", r"\1 dólares"), (r"\bUS\$", "dólares"), (r"(\d)\.(\d{1,2})(?!\d)", r"\1,\2"),
    (r"\bpb\b", "puntos básicos"), (r"\bAI\b", "IA"), (r"&", " y "),
    # v5.3 (23-dic): lectura más natural: sin símbolos, siglas entre paréntesis ni barras, y decimales cortos.
    (r"\s*\((?:[A-Z][A-Za-z0-9.&]{1,7}|[^)]{0,4})\)", ""), (r"\bDXY\b", "índice del dólar"),
    (r"\b(dólar|euro|libra|yuan|yen)/(peso|dólar|yen|yuan|real|won|rupia)", r"\1 frente al \2"), (r"(?<=[a-záéíóú])/(?=[a-záéíóúA-Z])", " y "),
    (r"\b((?:sub|baj|ca[yí]|retroced|perd|gan|avanz|cerr)\w*\s+(?:un\s+|una\s+)?)[+−–-](?=\d)", r"\1"),
    (r"(?<!\w)\+(?=\d)", ""), (r"(?<!\w)[−–-](?=\d)", "menos "), (r"(\d),0+(?!\d)", r"\1"), (r"\s*%", " por ciento"),
]


def _decimal_corto(m):
    # Solo variaciones: los niveles («a 5,03 %», «en 12,93 %») se dejan como están.
    if re.search(r"\b(a|en|de|del|al)\s+$", m.string[max(0, m.start() - 5):m.start()]):
        return m.group(0)
    from decimal import ROUND_HALF_UP, Decimal  # noqa: PLC0415
    t = str(Decimal(m.group(1) + "." + m.group(2)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP)).replace(".", ",")
    return t[:-2] if t.endswith(",0") else t


def para_voz(texto):
    # Porcentajes con dos decimales: a uno (0,63 % → 0,6 %), como se dicen en voz alta.
    texto = re.sub(r"(\d+),(\d{2})(?=\s*(?:%|por ciento))", _decimal_corto, texto)
    for pat, rep_ in VOZ_REEMPLAZOS:
        texto = re.sub(pat, rep_, texto)
    return re.sub(r"[ \t]{2,}", " ", texto)


def a_voz(textos):
    """textos: {nombre: texto}. Devuelve {nombre: (ruta mp3, segundos)} en una carpeta temporal."""
    from kokoro import KPipeline  # noqa: PLC0415
    import numpy as np  # noqa: PLC0415
    import soundfile as sf  # noqa: PLC0415
    pipe = KPipeline(lang_code="e")
    try:  # acento latinoamericano (seseo) en lugar del de España
        from misaki.espeak import EspeakG2P  # noqa: PLC0415
        pipe.g2p = EspeakG2P(language="es-419")
    except Exception as e:  # noqa: BLE001
        log("es-419 no disponible:", e)
    out = {}
    carpeta = Path("/tmp/voz")
    carpeta.mkdir(exist_ok=True)
    for nombre, (texto, voz) in textos.items():
        # Frase por frase (v5.3): la entonación no se corta a mitad de frase y cada frase cierra con una pausa breve.
        partes = [a for _, _, a in pipe(para_voz(texto), voice=voz, speed=1.0, split_pattern=r"\n+|(?<=[.!?])\s+")]
        if not partes:
            continue
        pausa = np.zeros(int(24000 * 0.18), dtype=np.float32)
        audio = np.concatenate([np.concatenate([np.asarray(p, dtype=np.float32), pausa]) for p in partes])
        wav, mp3 = carpeta / f"{nombre}.wav", carpeta / f"{nombre}.mp3"
        sf.write(wav, audio, 24000)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-ac", "1", "-b:a", "64k", str(mp3)], check=True)
        out[nombre] = (mp3, round(len(audio) / 24000, 1))
    return out


def publicar_audio(archivos):
    """Sube los mp3 a la rama «audio» (huérfana, se reemplaza en cada corrida) y devuelve el commit."""
    tmp = Path("/tmp/rama-audio")
    subprocess.run(["rm", "-rf", str(tmp)], check=True)
    tmp.mkdir()
    for nombre, (ruta, _) in archivos.items():
        (tmp / f"{nombre}.mp3").write_bytes(Path(ruta).read_bytes())
    (tmp / "README.md").write_text("Audio de «El mercado hoy» (se reemplaza en cada corrida).\n")
    remoto = subprocess.run(["git", "-C", str(RAIZ), "remote", "get-url", "origin"], capture_output=True, text=True, check=True).stdout.strip()
    cab = subprocess.run(["git", "-C", str(RAIZ), "config", "--get-all", "http.https://github.com/.extraheader"], capture_output=True, text=True).stdout.strip()
    g = ["git", "-C", str(tmp)]
    subprocess.run(g + ["init", "-q", "-b", "audio"], check=True)
    subprocess.run(g + ["config", "user.name", "brujula-bot"], check=True)
    subprocess.run(g + ["config", "user.email", "brujula-bot@users.noreply.github.com"], check=True)
    if cab:
        subprocess.run(g + ["config", "http.https://github.com/.extraheader", cab], check=True)
    subprocess.run(g + ["add", "-A"], check=True)
    subprocess.run(g + ["commit", "-q", "-m", "Audio " + dt.datetime.now(dt.timezone.utc).strftime("%F %H:%M")], check=True)
    subprocess.run(g + ["push", "-q", "-f", remoto, "audio"], check=True)
    return subprocess.run(g + ["rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()


# ------------------------------------------------------------------ principal
# El flujo de GitHub corre una tarea por región en paralelo (--region) y luego las une (--unir), para que las seis
# regiones tengan su texto y su audio en unos 15 minutos. --revisar decide si hace falta correr (texto de menos de
# 50 minutos: no), porque GitHub no garantiza las corridas programadas y por eso se programan varias.
PARCIAL = Path("/tmp/parcial")


def revisar():
    try:
        j = json.loads(SALIDA.read_text())
        age = (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(j["generado"].replace("Z", "+00:00"))).total_seconds() / 60
    except Exception:  # noqa: BLE001
        age = 1e9
    forzar = os.environ.get("FORZAR") == "1"
    correr = forzar or age > 50
    log(f"último texto hace {age:.0f} min · correr: {correr}")
    with open(os.environ.get("GITHUB_OUTPUT", "/dev/null"), "a") as f:
        f.write(f"correr={'true' if correr else 'false'}\n")
    return 0


# ---------------------------------------------------------------- «Atentos a…»: desde el calendario (23-dic-2026)
# El modelo pequeño inventaba eventos y fechas cuando la agenda venía vacía; ahora la lista y la frase final de la
# locución salen del calendario, por región.
PAISES_REG = {"latam": {"BR", "MX", "CL", "PE", "AR"}, "asia": {"TW", "KR", "IN", "ID", "TH", "MY", "PH", "VN"}}
REG_CAL = {"us": {"us"}, "eu": {"eu"}, "cn": {"cn"}, "em": {"em"}, "latam": {"em"}, "asia": {"em"}, "colombia": {"co", "us"}}
REG_FEST = {"global": {"us", "co", "eu"}, "us": {"us"}, "eu": {"eu"}, "cn": {"cn"}, "em": {"em"}, "latam": {"em", "co"}, "asia": set(), "colombia": {"co", "us"}}
NOM_REG = {"us": "Estados Unidos", "eu": "la zona euro", "cn": "China", "co": "Colombia", "em": "emergentes"}
DIA_C = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
MES_C = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]


def _hora12(f):
    h = f.hour % 12 or 12
    return f"{h}:{f.minute:02d} {'a. m.' if f.hour < 12 else 'p. m.'}"


def _dia_voz(f, hoy):
    d = (f.date() - hoy.date()).days
    return "hoy" if d == 0 else "mañana" if d == 1 else f"el {DIAS_ES[f.weekday()]} {f.day}"


def proximos(ambito, hoy=None):
    """Hasta 3 eventos que vienen para la región (mayor impacto primero) y los festivos de sus bolsas en 3 días."""
    try:
        c = json.loads((RAIZ / "datos" / "calendario.json").read_text())
    except Exception:  # noqa: BLE001
        return [], []
    hoy = hoy or dt.datetime.now(COT)
    regs = REG_CAL.get(ambito)
    ev = []
    for e in c.get("eventos", []):
        try:
            f = dt.datetime.fromisoformat(e["fecha"]).astimezone(COT)
        except Exception:  # noqa: BLE001
            continue
        dias = (f - hoy).total_seconds() / 86400
        if dias <= 0 or dias > 14 or e.get("impacto") not in ("alto", "medio"):
            continue
        if regs and e.get("region") not in regs:
            continue
        if ambito in PAISES_REG and e.get("pais") not in PAISES_REG[ambito]:
            continue
        if ambito == "em" and e.get("pais") in PAISES_REG["latam"] | PAISES_REG["asia"] and e.get("impacto") != "alto":
            continue
        if ambito == "colombia" and e.get("region") == "us" and e.get("impacto") != "alto":
            continue
        if not regs and e.get("impacto") != "alto":
            continue
        ev.append((dias > 7, e.get("impacto") != "alto", f, e))
    ev.sort(key=lambda x: (x[0], x[1], x[2]))
    # Un mismo dato en versión mensual y anual cuenta una vez («Inflación (mensual y anual)»).
    uno, vistos = [], {}
    for x in ev:
        t = x[3].get("titulo") or ""
        base = re.sub(r"\s*\((mensual|anual|trimestral)\)", "", t)
        k = (x[2].date(), x[3].get("pais"), base)
        if k in vistos:
            y = vistos[k]
            if "(mensual y anual)" not in y[3]["titulo"] and re.search(r"\((mensual|anual)\)", t):
                y[3]["titulo"] = re.sub(r"\s*\((mensual|anual)\)", " (mensual y anual)", y[3]["titulo"], count=1)
            continue
        x = (x[0], x[1], x[2], dict(x[3]))
        vistos[k] = x
        uno.append(x)
    ev = sorted(uno[:3], key=lambda x: x[2])
    fest = []
    for x in c.get("festivos", []):
        try:
            f = dt.datetime.fromisoformat(x["fecha"] + "T12:00:00").replace(tzinfo=COT)
        except Exception:  # noqa: BLE001
            continue
        if 0 <= (f.date() - hoy.date()).days <= 3 and x.get("region") in REG_FEST.get(ambito, set()):
            fest.append((f, x))
    return ev, fest


def vigilar_de(ambito, hoy=None):
    hoy = hoy or dt.datetime.now(COT)
    ev, fest = proximos(ambito, hoy)
    out, voz = [], []
    por_dia = {}
    for f, x in fest:
        por_dia.setdefault((f.date(), x["nombre"]), []).append(x["mercado"])
    for (d, nombre), mercados in sorted(por_dia.items()):
        f = dt.datetime.combine(d, dt.time(12), COT)
        out.append(f"{DIA_C[f.weekday()].capitalize()} {f.day} {MES_C[f.month - 1]} · Festivo: {nombre} ({', '.join(mercados)} cerrada{'s' if len(mercados) > 1 else ''})")
        nm = [{"B3 de Brasil": "Brasil", "Bolsa Mexicana": "México"}.get(m, m.replace("Bolsa de ", "")) for m in mercados]
        voz.append(f"{_dia_voz(f, hoy)} {'cierran' if len(nm) > 1 else 'cierra'} {(', '.join(nm[:-1]) + ' y ' + nm[-1]) if len(nm) > 1 else nm[0]} por {nombre}")
    for _, _, f, e in ev:
        pron = f" (esperado {e['pronostico']})" if e.get("pronostico") else ""
        reg = NOM_REG.get(e.get("region"), "")
        tit = e.get("titulo") or "Dato económico"
        out.append(f"{DIA_C[f.weekday()].capitalize()} {f.day} {MES_C[f.month - 1]}, {_hora12(f)} · {tit}{'' if '·' in tit or not reg else ' · ' + reg}{pron}")
        nom = tit.split(" · ")[-1] if " · " in tit else tit
        donde = tit.split(" · ")[0] if " · " in tit else reg
        nom = re.sub(r"\s*\([A-Z]{2,6}\)", "", nom)
        nom = re.sub(r"\s*\(([^)]*)\)", r" \1", nom).replace(", preliminar", " preliminar")
        if len(nom) > 1 and nom[1].islower():
            nom = nom[0].lower() + nom[1:]
        voz.append(f"{_dia_voz(f, hoy)}, {nom}{' en ' + donde if donde else ''}")
    frase, voz = "", voz[:4]
    if voz:
        frase = "Atentos a lo que viene: " + ("; ".join(voz[:-1]) + " y " + voz[-1] if len(voz) > 1 else voz[0]) + "."
    return out[:4], frase


def _coma(t):
    return re.sub(r"(\d)\.(\d{1,2})(?=\s*(?:%|pb|puntos))", r"\1,\2", t) if isinstance(t, str) else t


def _sentido(f):
    """Corrige dos confusiones frecuentes: índices de acciones en «puntos básicos» y tasas que suben leídas como más
    demanda por bonos."""
    f = re.sub(r"((?:S&P 500|Nasdaq 100|Dow Jones|Euro Stoxx 50|Nikkei 225|COLCAP|índice)[^.;]{0,40}?\d+(?:,\d+)?)\s*(?:puntos básicos|pb)\b", r"\1 %", f)
    if re.search(r"\b(sube|suben|subió|subieron|al alza)\b", f) and re.search(r"tasa|TES|Tesoro|bono", f):
        f = re.sub(r"lo que (?:indica|refleja|muestra) una (?:mayor demanda|demanda mayor) por (?:los )?bonos", "lo que desvaloriza los bonos", f)
    if re.search(r"\b(baja|bajan|bajó|bajaron|cae|caen|cayó)\b", f) and re.search(r"tasa|TES|Tesoro|bono", f):
        f = re.sub(r"lo que (?:indica|refleja|muestra) una (?:menor demanda|demanda menor) por (?:los )?bonos", "lo que valoriza los bonos", f)
    return f


# 24-dic: frases de relleno que no dicen nada (estilo CNBC/Bloomberg: cada frase con un hecho).
RELLENO = re.compile(r"(?i)(jornada mixta|ambiente económico|expectativas positivas|datos (económicos )?mixtos|dinamismo|"
                     r"en un contexto de|inversionistas (están|se mantienen) atentos|se ajusta a la tendencia|movimientos relevantes|"
                     r"sin fuerza significativa|muestran? (una )?(jornada|comportamiento)|no hay noticia relevante|no publicaron datos|no hubo datos|"
                     r"ambiente financiero|mejor ambiente|mejora en el ambiente|sin señales claras|alza general|confianza en el entorno|"
                     r"tras un contexto)")
OTRA_REGION = re.compile(r"(?i)\b(Colombia|colombian[oa]s?|COLCAP|TES)\b")
# 24-dic: cada región habla de lo suyo. Una frase que menciona mercados de otra región y ninguno de la propia se quita.
TERMINOS = {
    "us": r"Wall Street|S&P|Nasdaq|Dow Jones|Bitcoin|cripto|Tesoro|Reserva Federal|\bFed\b|DXY|índice del dólar|Estados Unidos|EE\.?\s?UU",
    "eu": r"Euro\s?Stoxx|Europa|europe[oa]s?|BCE|Banco Central Europeo|Bund|alem[aá]n|Alemania|Francia|zona euro",
    "cn": r"China|chin[oa]s?|MCHI|yuan|Hang Seng|Shanghái|Banco Popular de China|PBOC|Hong Kong",
    "asia": r"Taiw[aá]n|taiwan[eé]s|TSMC|Corea|coreana?s?|Kospi|won\b|India|Sensex|Nifty|rupia|RBI|Samsung|SK Hynix|Asia",
    "latam": r"Brasil|brasile[nñ]|Ibovespa|real\b|México|mexican[oa]|Banxico|Copom|Chile|Per[uú]|ILF|Latinoam[eé]rica|Petrobras|Vale\b",
    "colombia": r"Colombia|colombian[oa]s?|COLCAP|COLO\b|TES\b|peso\b|Banco de la República|Ecopetrol",
}
TERMINOS["em"] = "|".join([TERMINOS["asia"], TERMINOS["latam"], r"EMXC|emergentes"])
_RX = {k: re.compile(f"(?i)({v})") for k, v in TERMINOS.items()}


def _ajena(f, ambito):
    if ambito == "global" or ambito not in _RX:
        return False
    if _RX[ambito].search(f):
        return False
    otras = [k for k in _RX if k != ambito and not (ambito == "em" and k in ("asia", "latam")) and not (k == "em" and ambito in ("asia", "latam"))]
    return any(_RX[k].search(f) for k in otras)


RESULTADOS = re.compile(r"(?i)\bresultados\b|\butilidad(es)? (trimestral|por acción)|reporte trimestral|balances?\b")
SUBE_V = r"(?:sub\w*|gan\w*|avanz\w*|repunt\w*|se valoriz\w*|se fortalec\w*|se aprecia\w*)"
BAJA_V = r"(?:baj\w*|ca[eyí]\w*|pierd\w*|perdi\w*|retroced\w*|se desvaloriz\w*|se debilit\w*|se deprecia\w*|cede\w*)"
# Nombre en el texto → código en MOVIMIENTOS; «inv»: la moneda local se fortalece cuando el dólar frente a ella baja.
DIRECCION = [(r"S&P 500", "spy", 1), (r"Nasdaq(?: 100)?", "qqq", 1), (r"Dow Jones", "dji", 1), (r"Euro Stoxx(?: 50)?", "ezu", 1),
             (r"peso colombiano", "usdcop", -1), (r"peso mexicano", "usdmxn", -1), (r"real(?: brasileño)?", "usdbrl", -1),
             (r"yuan", "usdcny", -1), (r"yen", "usdjpy", -1), (r"(?:índice del )?dólar global|índice del dólar|DXY", "broad", 1),
             (r"oro", "gold", 1), (r"cobre", "copper", 1), (r"petróleo(?: Brent)?", "brent", 1), (r"bitcoin", "btc", 1)]
CTX = {"mov": [], "resultados": False}


def _signo(ida):
    linea = next((m for m in CTX["mov"] if m.startswith(f"[{ida}]")), "")
    m = re.search(r"(?:hoy|anterior) ([+−-])([\d.,]+)", linea)
    if not m or float(m.group(2).replace(".", "").replace(",", ".")) < 0.05:
        return 0
    return 1 if m.group(1) == "+" else -1


MON_DE = {"peso colombiano": "usdcop", "peso mexicano": "usdmxn", "real": "usdbrl", "real brasileño": "usdbrl", "yuan": "usdcny", "yen": "usdjpy"}


def _contradice(f):
    """True si la frase dice que un activo sube cuando hoy baja (o al revés)."""
    try:
        for nom, ida, k in DIRECCION:
            sg = _signo(ida)
            if not sg:
                continue
            for m in re.finditer(rf"(?i)(?<![/\w])(?:el |la |los )?(?:{nom})\b(?!\s*(?:/|frente al peso))\s+(?:\w+\s+){{0,2}}?({SUBE_V}|{BAJA_V})", f):
                if m.group(1) and (1 if re.match(SUBE_V, m.group(1), re.I) else -1) * k != sg:
                    return True
        # «el dólar se debilita frente al peso mexicano» = el peso mexicano se fortalece
        for m in re.finditer(rf"(?i)\bdólar\s+(?:\w+\s+){{0,2}}?({SUBE_V}|{BAJA_V})\s+frente al (peso colombiano|peso mexicano|real brasileño|real|yuan|yen)\b", f):
            sg = _signo(MON_DE[m.group(2).lower()])
            if sg and (1 if re.match(SUBE_V, m.group(1), re.I) else -1) != sg:
                return True
    except Exception as e:  # noqa: BLE001
        log("coherencia", e)
    return False


def _clausulas_ajenas(f, ambito):
    """Quita de una frase las cláusulas («…, mientras que…», «… y el peso colombiano…») que hablan de otra región."""
    if ambito == "global" or ambito not in _RX:
        return f
    partes = re.split(r"(,\s+(?:mientras(?: que)?|y|aunque|pero)\s+|\s+y\s+(?=(?:el|la|los|las)\s))", f)
    if len(partes) < 3:
        return f
    out = [partes[0]]
    for i in range(1, len(partes), 2):
        sep, cl = partes[i], partes[i + 1]
        if _ajena(cl, ambito):
            continue
        out += [sep, cl]
    g = "".join(out).strip()
    return g if g.endswith((".", "!", "?")) else g.rstrip(",; ") + "."


def _sin_resultados(f):
    """Quita la atribución a «resultados» cuando ninguna empresa publicó ni hay titular de resultados."""
    if CTX["resultados"] or not RESULTADOS.search(f):
        return f
    g = re.sub(r"(?i),?\s*(?:tras|por|con|gracias a|impulsad[oa]s? por|apoyad[oa]s? en)\s+(?:los\s+)?(?:buenos\s+|sólidos\s+|malos\s+|débiles\s+)?resultados[^,.;]*", "", f)
    return g if not RESULTADOS.search(g) else ""


def _palabras(f):
    return {w for w in re.findall(r"\d[\d.,]*\d|\d|[a-záéíóúñ]+", f.lower()) if len(w) > 3 or w[0].isdigit()}


def _cifras(w):
    return {x for x in w if x[0].isdigit() and len(x) > 1}


def _sin_repetir(textos, ambito):
    """Quita en todos los párrafos las frases de relleno, las que repiten otra ya dicha (60 % de palabras en común) y,
    fuera de Global y Colombia, las que hablan de Colombia (cada región se cuenta sola)."""
    dichas, out = [], []
    for t in textos:
        frases = [f for f in re.split(r"(?<=[.!?])\s+", (t or "").strip()) if f]
        quedan = []
        for f in frases:
            w = _palabras(f)
            if RELLENO.search(f):
                partes = [x for x in re.split(r",\s+", f) if not RELLENO.search(x)]
                f2 = ", ".join(partes).strip()
                if re.search(r"\d", f2) and len(f2) > 25:
                    f = f2 if f2.endswith((".", "!", "?")) else f2 + "."
                elif len(frases) > 1:
                    continue
                w = _palabras(f)
            f = _sin_resultados(_clausulas_ajenas(f, ambito))
            f = re.sub(r"^[A-ZÁÉÍÓÚ][^:.\d]{2,60}:\s+(?=[A-ZÁÉÍÓÚ])", "", f)  # «Afuera: …», «Estados Unidos, la historia del día: …»
            if len(re.findall(r"\w+", f)) < 4:
                continue
            f = re.sub(r"(?i)\b(?:sub|baj|ca)\w*\s+0\s+(?:puntos básicos|pb)\b", "se mantuvo estable", f)
            if not f or _ajena(f, ambito) or _contradice(f):
                continue
            w = _palabras(f)
            if w and any(len(w & d) / max(1, min(len(w), len(d))) >= 0.6 or len(_cifras(w) & _cifras(d)) >= 2 for d in dichas):
                continue
            dichas.append(w)
            quedan.append(f)
        out.append(" ".join(quedan))  # un párrafo que solo repetía o hablaba de otra región se quita entero
    return [x for x in out if x]


def pulir(j):
    """Correcciones seguras que el modelo pequeño a veces omite: coma decimal, cierre con «Atentos a…» y sin eventos
    ya publicados en «vigilar»."""
    for k in ("titular", "resumen", "locucion"):
        j[k] = _coma(j.get(k))
    j["parrafos"] = [_coma(p) for p in (j.get("parrafos") or [])]
    dia = DIAS_ES[dt.datetime.now(COT).weekday()]
    fix = lambda t: re.sub(r"\b(este|esta)\s+(lunes|martes|miércoles|jueves|viernes|sábado|domingo)\b", f"este {dia}", t) if isinstance(t, str) else t  # noqa: E731
    for k in ("titular", "resumen"):
        j[k] = fix(j.get(k))
    j["resumen"] = " ".join(_sentido(f) for f in re.split(r"(?<=[.!?])\s+", j["resumen"] or ""))
    j["resumen"] = (_sin_repetir([j["resumen"]], j.get("_ambito") or "global") or [""])[0]
    j["parrafos"] = [" ".join(_sentido(f) for f in re.split(r"(?<=[.!?])\s+", fix(p))) for p in j["parrafos"]]
    j["parrafos"] = _sin_repetir(j["parrafos"], j.get("_ambito") or "global")
    if not j["resumen"] and j["parrafos"]:
        j["resumen"] = " ".join(re.split(r"(?<=[.!?])\s+", j["parrafos"][0])[:2])
    j["implicaciones"] = []  # 24-dic: repetían los párrafos; la app oculta la sección cuando viene vacía
    frases = re.split(r"(?<=[.!?])\s+", fix(j.get("locucion") or "").strip())
    frases = [f for f in frases if not re.match(r"(?i)(atentos|vigil|hay que vigilar|para mañana|en los próximos días)", f)]
    frases = [f for i, f in enumerate(frases) if i == 0 or not re.match(r"(?i)esto es el mercado hoy\.?$", f)]
    # Sin frases repetidas (el modelo pequeño repite «El peso colombiano se fortalece…»).
    vistas, limpias = set(), []
    for f in frases:
        k = " ".join(re.findall(r"\w+", f.lower())[:6])
        if k in vistas:
            continue
        vistas.add(k)
        limpias.append(_sentido(f))
    frases = _sin_repetir([" ".join(limpias)], j.get("_ambito") or "global")
    frases = re.split(r"(?<=[.!?])\s+", frases[0]) if frases else limpias
    j["vigilar"], cierre = vigilar_de(j.get("_ambito") or "global")
    j["locucion"] = " ".join(frases + ([cierre] if cierre else []))


# ------------------------------------------------------------------ 28-dic: puntos concretos, cifras y locución
# Cifras de mercado por región (las arma el código; el modelo no las lista). Nombre corto para la línea de cifras.
CIFRAS = {
    "global": ["spy", "qqq", "dgs10", "broad", "usdcop", "brent"],
    "us": ["spy", "qqq", "dji", "dgs10", "broad", "eurusd"],
    "eu": ["ezu", "bono", "eurusd", "gbpusd", "brent"],
    "cn": ["mchi", "bono", "usdcny", "copper"],
    "em": ["emxc", "ilf", "bono", "usdmxn", "usdbrl"],
    "latam": ["ilf", "bono", "usdbrl", "usdmxn", "copper"],
    "asia": ["ewt", "ewy", "inda", "bono", "usdjpy"],
    "colombia": ["sen", "usdcop", "colo", "brent"],
}
CORTO = {"spy": "S&P 500", "qqq": "Nasdaq 100", "dji": "Dow Jones", "dgs10": "Tesoro 10 años", "broad": "Dólar (DXY)",
         "usdcop": "Dólar/peso", "eurusd": "Euro/dólar", "gbpusd": "Libra/dólar", "usdcny": "Dólar/yuan", "usdmxn": "Dólar/peso mexicano",
         "usdbrl": "Dólar/real", "usdjpy": "Dólar/yen", "brent": "Brent", "gold": "Oro", "copper": "Cobre", "btc": "Bitcoin",
         "ezu": "Euro Stoxx 50", "mchi": "China (MCHI)", "emxc": "EM sin China", "ilf": "Latam (ILF)", "ewt": "Taiwán (EWT)",
         "ewy": "Corea (EWY)", "inda": "India (INDA)", "colo": "Acciones Colombia (COLO)"}
NIVEL = {"spy", "dgs10", "usdcop", "bono", "sen"}  # cifras que muestran nivel (las demás, solo el cambio)


def cifras_de(ambito, mov):
    out = []
    for ida in CIFRAS.get(ambito, []):
        linea = next((m for m in mov if m.startswith(f"[{ida}]")), "")
        if not linea:
            continue
        if ida == "sen":  # TES más negociados en el SEN: el de plazo más largo
            xs = re.findall(r"TES (\d{4}) ([\d.,]+) % \(([+−-]?\d+) pb\)", linea)
            if not xs:
                continue
            meta = dt.datetime.now(COT).year + 10
            ano, nv, ch = min(xs, key=lambda x: abs(int(x[0]) - meta))
            out.append({"id": "sen", "n": f"TES {ano}", "v": f"{nv} %", "c": f"{'+' if not ch.startswith(('-', '−')) and ch != '0' else ''}{ch.replace('-', '−')} pb", "t": "SEN"})
            continue
        m = re.match(r"\[\w+\] ([^:]+?)(?: \([^)]*\))?: ([^;]+); ([a-zñ ,]*?)\s*([+−-]?[\d.,]+) (%|pb)", linea)
        if not m:
            continue
        nom, nivel, etq, ch, u = m.groups()
        n = CORTO.get(ida) or (re.sub(r"\s*\(.*", "", nom) if ida == "bono" else nom)
        out.append({"id": ida, "n": n, "v": nivel.strip() if ida in NIVEL else "", "c": f"{ch} {u}".replace("-", "−"),
                    "t": "cierre ant." if "anterior" in etq else ("futuro" if "(futuro)" in linea else "")})
    return out


def cifras_txt(cf):
    return " · ".join(f"{c['n']} {c['v'] + ' ' if c['v'] else ''}{'(' + c['c'] + ')' if c['v'] else c['c']}" for c in cf)


EXPLICA = re.compile(r"(?i),?\s*(?:lo que|lo cual|esto|que)\s+(?:implica|significa|refleja|indica|desvaloriza|valoriza|presiona|favorece|"
                     r"beneficia|perjudica|impulsa|afecta|sugiere|muestra|generó|genera|provocó|provoca|causó|llevó|presionó|afectó|impulsó|"
                     r"favoreció|benefició|perjudicó|valorizó|desvalorizó|pone|puso|deja|dejó)[^.;]*")
GENERICO = re.compile(r"(?i)^(?:los|las|el|la)?\s*(?:mercados?|inversionistas?|inversores|resultados|utilidades|señales|expectativas|"
                      r"tensiones|datos|temporada)\b")
HECHO = re.compile(r"(?i)\d|\b(dijo|afirmó|anunció|reportó|publicó|informó|aprobó|decidió|recortó|subió la tasa|mantuvo|elevó|"
                   r"redujo|firmó|prometió|advirtió|esperad[oa]s?|frente a|superó|por debajo|acuerdo|prórroga|aranceles?|ley|leyes|ataque|"
                   r"sanciones?|controles|dejó|llamó|ordenó|impuso|lanzó|renunció|nombró|vetó|demandó|compró|vendió|adquirió)\b")
PERF = re.compile(r"\b(sube|subió|suben|baja|bajó|bajan|cae|cayó|caen|gana|ganó|pierde|perdió)\b[^.]{0,30}\d[\d,]*\s*%")
CONECT = ["", "Además, ", "También, ", "Y "]


VOZ_CIFRAS = {"global": ["spy", "dgs10", "usdcop"], "us": ["spy", "qqq", "dgs10"], "eu": ["ezu", "bono"], "cn": ["mchi", "bono"],
              "em": ["emxc", "ilf"], "latam": ["ilf", "bono"], "asia": ["ewt", "ewy", "inda"], "colombia": ["sen", "usdcop", "colo"]}


def _fase_voz(ambito, fase):
    if ambito in ("cn", "asia"):
        return "al cierre en Asia"
    if ambito == "eu":
        return "en Europa"
    if ambito == "colombia":
        h = dt.datetime.now(COT)
        hc = h.hour + h.minute / 60
        return "antes de la apertura" if hc < 9 else ("a esta hora" if hc < 16 else "al cierre")
    return {"preapertura": "antes de la apertura", "apertura": "en la apertura", "sesión": "a esta hora", "cierre": "al cierre"}.get(fase, "")


def _num(txt):
    try:
        return float(re.sub(r"[^\d,.-]", "", txt.replace("−", "-")).replace(".", "").replace(",", "."))
    except ValueError:
        return 0.0


def _cifra_voz(c):
    v = _num(c["c"])
    pb = c["c"].endswith("pb")
    estable = abs(v) < (0.5 if pb else 0.05)
    mag = (f"{abs(v):.0f} puntos básicos" if round(abs(v)) != 1 else "1 punto básico") if pb else f"{abs(v):.1f}".replace(".", ",") + " %"
    sube = v > 0
    plural = c["id"] == "colo"
    verbo = ("se mantienen estables" if plural else "se mantiene estable") if estable else (("suben " if plural else "sube ") if sube else ("bajan " if plural else "baja ")) + mag
    if c["id"] in ("dgs10", "sen", "bono"):
        nom = {"dgs10": "la tasa del Tesoro a 10 años", "sen": f"la tasa del {c['n']}", "bono": "la tasa del " + c["n"][0].lower() + c["n"][1:]}[c["id"]]
        return f"{nom} está en {c['v']}" + ("" if estable else f" y {'sube' if sube else 'baja'} {mag}")
    if c["id"] == "usdcop":
        return f"el dólar está en {round(_num(c['v'])):,} pesos".replace(",", ".") + ("" if estable else f" y {'sube' if sube else 'baja'} {mag}")
    nom = {"spy": "el S&P 500", "qqq": "el Nasdaq 100", "dji": "el Dow Jones", "ezu": "el Euro Stoxx 50", "broad": "el índice del dólar",
           "brent": "el petróleo Brent", "colo": "las acciones colombianas", "mchi": "las acciones chinas", "emxc": "los emergentes sin China",
           "ilf": "las acciones latinoamericanas", "ewt": "Taiwán", "ewy": "Corea", "inda": "India"}.get(c["id"], c["n"])
    if c["id"] in ("mchi", "emxc", "ilf"):
        verbo = "se mantienen estables" if estable else ("suben " if sube else "bajan ") + mag
    return f"{nom} {verbo}"


ARTIC = re.compile(r"^(El|La|Los|Las|Un|Una|En|Por|Con|Según|Tras|Hoy|Este|Esta)\b")

# 28-dic: causas inventadas o vagas («impulsado por expectativas…», «tras la decisión del BCE y la expectativa…»,
# «afectada por titulares…», «tras una caída en su valoración»). Se quita la cláusula; el hecho queda.
CAUSA = re.compile(r"(?i),?\s*(?:(?:impulsad|presionad|afectad|motivad|arrastrad|lastrad|favorecid|golpead|apoyad)[oa]s?\s+(?:por|en)"
                   r"|tras|debido a|ante|en medio de|por)\s+[^.;]*?(?=,\s|\.|;|$)")
VAGO = re.compile(r"(?i)expectativ|apuesta|tensiones|titulares|valoraci|estrategia|sentimiento|incertidumbre|volatilidad|presiones|"
                  r"factores|temores|nerviosismo|cautela|perspectiva|un dólar fuerte|preferencia")
SEGUN = re.compile(r"(?i)\s*,?\s*según (?:los )?(?:titulares|reportes|informes|datos)(?: de [A-ZÁÉÍÓÚ][\w.]*(?: [A-ZÁÉÍÓÚ][\w.]*)?)?")
# Monedas que delatan el país: «Taiwán… 20 trillones de wones» era un anuncio de Corea.
MONEDA_PAIS = [(r"\bwon(?:es)?\b", "Corea"), (r"\byen(?:es)?\b", "Japón"), (r"\byuan(?:es)?\b", "China"), (r"\brupias?\b", "India"),
               (r"\breales\b", "Brasil"), (r"dólares taiwaneses", "Taiwán")]
PAISES = ["Corea", "Japón", "China", "India", "Brasil", "Taiwán", "México", "Chile", "Indonesia", "Tailandia"]


def _sin_tilde(t):
    return t.translate(str.maketrans("áéíóúÁÉÍÓÚñÑ", "aeiouAEIOUnN"))


def _nums(t):
    """Todos los valores numéricos de un texto, leídos con coma o punto decimal (los titulares en inglés usan punto)."""
    out = set()
    for x in re.findall(r"\d+(?:[.,]\d+)*", t):
        for v in (x.replace(".", "").replace(",", "."), x.replace(",", "")):
            try:
                out.add(round(float(v), 3))
            except ValueError:
                pass
    return out


def _propios(seg):
    """Nombres propios de un tramo de frase (sin la primera palabra): «TSMC», «Taiwán», «EWT», «Alibaba»."""
    ws = re.findall(r"[A-ZÁÉÍÓÚ][\w&.-]+", seg)
    return {_sin_tilde(w).lower()[:5] for w in ws[1:] if len(w) > 2} | {_sin_tilde(w).lower()[:5] for w in re.findall(r"\b[A-Z]{3,}\b", seg)}


def anclada(frase, fuentes):
    """True si cada cifra en % de la frase está en los datos que recibió el modelo y, si la cifra va con un nombre propio
    («La acción de TSMC cayó 1,49 %»), en una línea que nombre ese mismo actor (28-dic: el 1,49 % era de Taiwán, no de TSMC)."""
    for m in re.finditer(r"(\d+(?:,\d+)?)\s*%", frase):
        v = float(m.group(1).replace(",", "."))
        cand = [f for f, ns in fuentes if any(abs(v - n) <= 0.06 for n in ns)]
        if not cand:
            return False
        ini = max(frase.rfind(", ", 0, m.start()), frase.rfind("; ", 0, m.start()), frase.rfind(" mientras ", 0, m.start()), -1)
        nombres = _propios(frase[ini + 1:m.start()]) - {"punto", "basic"}
        if nombres and not any(any(n in _sin_tilde(f).lower() for n in nombres) for f in cand):
            return False
    return True


def _limpia(t):
    t = re.sub(r"(?i)\s*\(?\bfuente:?\s*\d+\)?\.?", "", t).strip()
    t = SEGUN.sub("", t)
    t = re.sub(r"(?i)\breportó una (?:caída|baja) del? (\d+(?:,\d+)?\s*%)(?: en su acción)?", r"cae \1", t)
    t = re.sub(r"(?i)\breportaron (?:caídas|bajas) del? ", "caen ", t)
    t = re.sub(r"(?i)\breportó (?:un )?(?:alza|aumento|avance) del? (\d+(?:,\d+)?\s*%)(?: en su acción)?", r"sube \1", t)
    t = re.sub(r"(?i)\btrillones\b", "billones", t)   # trillion (inglés) = billón (español)
    t = CAUSA.sub(lambda m: "" if VAGO.search(m.group(0)) else m.group(0), t)
    return re.sub(r"\s+([,.;])", r"\1", re.sub(r"\s{2,}", " ", t)).strip(" ,;")


# 28-dic: notas de opinión («las narrativas occidentales ignoran su resiliencia») y construcciones internas de la app
# («el promedio ponderado de bonos de Asia sin China») no son noticia.
OPINION = re.compile(r"(?i)narrativa|resilien|transformaci|panorama|reflexi|columna|opinión|entra a 20\d\d|promedio ponderado")
COL_RX = re.compile(r"(?i)colombi|COLCAP|\bpeso\b|\bdólar\b|\bTES\b|BanRep|Banco de la República|Ecopetrol|Bancolombia|\bGrupo |\bISA\b|"
                    r"Nutresa|Petro\b|Hacienda|DANE|Fedesarrollo|Bogotá|Superfinanciera|Celsia|Davivienda|\bAval\b|Argos|Canacol|Corficolombiana")


def _trivial(frase):
    """Una frase cuyo único dato es un movimiento menor a 0,05 % («el yuan cayó 0,01 %») no es noticia."""
    xs = [float(x.replace(",", ".")) for x in re.findall(r"(\d+(?:,\d+)?)\s*%", frase)]
    return bool(xs) and max(xs) < 0.05


def _supero(t):
    """«superó los $3.400, alcanzando $3.396,29»: quita «superó…» si el nivel dicho en la misma frase está por debajo."""
    m = re.search(r"(?i),?\s*(?:y\s+)?super[óa]\s+(?:los\s+)?\$?\s?([\d.]+(?:,\d+)?)[^,.;]*", t)
    if not m:
        return t
    tope = _num(m.group(1))
    niveles = [_num(x) for x in re.findall(r"\$\s?([\d.]+(?:,\d+)?)", t[m.end():])]
    if any(0 < n < tope for n in niveles):
        t = t[:m.start()] + t[m.end():]
    return t


def _pais_errado(t):
    for rx, pais in MONEDA_PAIS:
        if re.search(rx, t, re.I) and pais not in t and any(p in t for p in PAISES if p != pais):
            return True
    return False


def _titular_de(texto):
    """Titular desde un punto: la primera cláusula, sin «Bloomberg reporta que», entera si cabe en 20 palabras; si no, hasta
    la última coma o conjunción antes de la palabra 14 y nunca terminada en preposición o artículo."""
    c = re.split(r"(?<=[.!?])\s+(?=[A-ZÁÉÍÓÚ])", texto.strip())[0].rstrip(".")
    c = re.sub(r"^(?:[A-Z][\w.]+ (?:reporta|informa|dice|señala) que)\s+", "", c)
    c = re.split(r"[;:]\s|,\s(?:mientras|lo que|pero)", c)[0]
    ws = c.split()
    if len(ws) > 20:
        corte = max((i + 1 for i, w in enumerate(ws[:15]) if w.endswith(",") and i >= 6), default=0) or \
            max((i for i, w in enumerate(ws[:15]) if w in ("y", "mientras") and i >= 8), default=15)
        ws = ws[:corte]
    while ws and ws[-1].lower().strip(",") in ("de", "del", "la", "el", "los", "las", "a", "en", "y", "con", "por", "un", "una", "que", "sobre"):
        ws.pop()
    t = " ".join(ws).rstrip(",")
    return t[0].upper() + t[1:] if t else t


def armar(j, ambito, mov, fuentes=None):
    """Limpia los puntos (solo hechos concretos, sin explicaciones, sin causas vagas, sin cifras que no estén en los datos,
    sin otra región, sin repetir) y arma el titular, los campos que lee la app (puntos, cifras; y parrafos y resumen para
    la app 5.1), y la locución."""
    fu = [(f, _nums(f)) for f in (fuentes if fuentes is not None else mov)]
    pts, dichas = [], []
    for x in j.get("puntos") or []:
        if not isinstance(x, dict):
            continue
        tema = _coma(str(x.get("tema", "")).strip().rstrip(":."))[:40]
        t = _coma(re.sub(r"\s+", " ", str(x.get("texto", ""))).strip())
        t = EXPLICA.sub("", t).strip()
        t = _sin_resultados(t)
        t = re.sub(r"^[A-ZÁÉÍÓÚ][^:.\d]{2,40}:\s+(?=[A-ZÁÉÍÓÚ])", "", t)
        t = _supero(_limpia(t))
        frases = [f.strip() for f in re.split(r"(?<=[.!?])\s+(?=[A-ZÁÉÍÓÚ])", t) if f.strip()]
        buenas = [f for f in frases if anclada(f, fu) and not _trivial(f) and not (OPINION.search(f) and not re.search(r"\d", f))]
        if len(buenas) < len(frases):
            log(ambito, "frase descartada (cifra sin respaldo, movimiento trivial u opinión):", " | ".join(f for f in frases if f not in buenas))
        t = " ".join(f if f.endswith((".", "!", "?")) else f + "." for f in buenas)
        if _pais_errado(t):
            log(ambito, "país y moneda no coinciden, descartado:", t)
            continue
        if OPINION.search(t) or (ambito == "colombia" and not COL_RX.search(t + " " + tema)):
            log(ambito, "opinión, dato interno o fuera de Colombia, descartado:", t)
            continue
        if not t or len(re.findall(r"\w+", t)) < 5:
            continue
        if not t.endswith((".", "!", "?")):
            t += "."
        if RELLENO.search(t) or not HECHO.search(t) or (GENERICO.search(t) and not re.search(r"\d", t)):
            log(ambito, "punto genérico descartado:", t)
            continue
        if len(PERF.findall(t)) >= 2 and not re.search(r"(?i)\b(dijo|anunció|reportó|publicó|esperad)", t):
            log(ambito, "punto que solo lista desempeños, descartado:", t)
            continue
        if _ajena(t, ambito) or _contradice(t):
            log(ambito, "punto de otra región o contradictorio, descartado:", t)
            continue
        w = _palabras(t + " " + tema)
        if any(len(w & d) / max(1, min(len(w), len(d))) >= 0.5 for d in dichas):
            continue
        dichas.append(w)
        solo_cifra = bool(PERF.search(t) or re.search(r"\d\s*(?:puntos? básicos?|pb)\b", t)) and not re.search(r"(?i)\b(dijo|anunció|publicó|aprobó|decidió|advirtió|firmó|prometió|"
                                                             r"esperad|frente a|ley|acuerdo|ataque|aranceles?|utilidad)", t)
        pts.append({"tema": tema or "Hoy", "texto": t, "fuente": x.get("fuente"), "_cifra": solo_cifra})
    # Solo una cifra de mercado suelta cuando hay noticias (28-dic: «hace una lista de todos los desempeños»).
    if any(not p["_cifra"] for p in pts):
        sueltas = [p for p in pts if p["_cifra"]][1:]
        if sueltas:
            log(ambito, "desempeños de sobra, descartados:", " | ".join(p["texto"] for p in sueltas))
        pts = [p for p in pts if p not in sueltas]
    else:
        pts = pts[:2]
    for p in pts:
        p.pop("_cifra", None)
    pts = pts[: (3 if ambito == "global" else 4)]
    j["puntos"] = pts
    tit = _coma(str(j.get("titular") or "").strip().rstrip("."))
    tit = _sin_resultados(tit).rstrip(".") if tit else tit
    if not tit or RELLENO.search(tit) or not pts or any(_ajena(x, ambito) for x in tit.split(";")):
        if pts:  # titular desde el primer punto (y el segundo si el primero es corto)
            tit = _titular_de(pts[0]["texto"])
        if len(pts) > 1 and len(tit.split()) < 9:
            t2 = _titular_de(pts[1]["texto"])
            if len(t2.split()) <= 9:
                tit += "; " + t2[0].lower() + t2[1:] if ARTIC.match(t2) else "; " + t2
    if ambito == "colombia" and tit:  # 28-dic: el titular de Colombia sin «acciones emergentes caen» ni otros mercados
        partes = [x.strip() for x in tit.split(";") if x.strip() and not re.search(r"(?i)emergentes|wall street|nasdaq|s&p|asia|europ|china|jap", x)]
        tit = "; ".join(partes) if partes else (_titular_de(pts[0]["texto"]) if pts else tit)
        tit = tit[0].upper() + tit[1:] if tit else tit
    j["titular"] = tit
    cf = cifras_de(ambito, mov)
    j["cifras"] = cf
    j["cifras_txt"] = cifras_txt(cf)
    # Compatibilidad con la app 5.1: un párrafo por punto y el primer punto como resumen.
    j["parrafos"] = [f"{p['tema']}: {p['texto']}" for p in pts]
    j["resumen"] = pts[0]["texto"] if pts else (j["cifras_txt"] or tit)
    j["implicaciones"] = []
    j["vigilar"], cierre = vigilar_de(ambito)
    fase = momento(ambito)["fase"]
    reg = {"global": "", "us": " en Estados Unidos", "eu": " en la zona euro", "cn": " en China", "em": " en los emergentes",
           "latam": " en Latinoamérica", "asia": " en Asia", "colombia": " en Colombia"}[ambito]
    # El titular no se lee: los puntos ya dicen lo mismo con detalle (sin repetir).
    voz = [f"Esto es El mercado hoy{reg}."]
    voz += [CONECT[min(i, 3)] + (p["texto"][0].lower() + p["texto"][1:] if i and ARTIC.match(p["texto"]) else p["texto"])
            for i, p in enumerate(pts)]
    cv = [c for k in VOZ_CIFRAS.get(ambito, []) for c in cf if c["id"] == k]
    if cv:
        fv = _fase_voz(ambito, fase)
        partes = [_cifra_voz(c) for c in cv]
        voz.append(f"En las cifras{', ' + fv if fv else ''}: " + "; ".join(partes[:-1]) + (" y " if len(partes) > 1 else "") + partes[-1] + ".")
    if cierre:
        voz.append(cierre)
    j["locucion"] = " ".join(v for v in voz if v)
    return j


def una_region(ambito):
    t0 = time.time()
    mov, ref = cotizaciones()
    mov += tes() + bonos_region(ambito)
    agen = agenda()
    heads = titulares()
    ctx = contexto(ambito)
    emp = empresas_hoy(ambito, heads)
    log(f"{ambito}: movimientos {len(mov)} · agenda {len(agen)} · titulares {len(heads)} · empresas {len(emp)}")
    for m in mov + ctx + emp:
        log("  ", m)
    PARCIAL.mkdir(exist_ok=True)
    if len(mov) < 6 or len([h for h in heads if h["ambito"] in (ambito, "global")]) < 6:
        log("datos insuficientes")
        return 0
    try:
        j = pedir(ambito, mov, agen, heads, ctx=ctx, emp=emp)
    except Exception as e:  # noqa: BLE001
        log(ambito, "sin síntesis:", e)
        return 0
    rid = REGIONES[ambito][1]
    if not titular_coherente(ambito, j["titular"], ref):
        chg = ref[rid]  # (en Global, el S&P 500 como referencia del texto)
        log(ambito, "titular en sentido contrario al mercado:", j["titular"], f"({rid} {chg:+.2f} %); se pide de nuevo")
        nota = (f"\n\nATENCIÓN: hoy {NOMBRE_REF.get(rid, rid)} {'SUBE' if chg > 0 else 'BAJA'} {abs(chg):.2f} %. El titular y el resumen "
                f"deben describir ese movimiento; no digas que los mercados {'caen' if chg > 0 else 'suben'}.")
        try:
            j2 = pedir(ambito, mov, agen, heads, nota, ctx=ctx, emp=emp)
            j = j2 if titular_coherente(ambito, j2["titular"], ref) else dict(j2, incoherente=True)
        except Exception as e:  # noqa: BLE001
            log(ambito, "segundo intento:", e)
            j["incoherente"] = True
        if j.get("incoherente"):
            log(ambito, "sigue en sentido contrario: la app mostrará la lectura automática")
    j["momento"] = momento(ambito)["fase"]  # la app lo muestra junto a la hora: preapertura, apertura, sesión o cierre
    CTX["mov"] = mov
    CTX["resultados"] = any("publicó resultados" in x for x in emp) or any(
        re.search(r"(?i)\b(earnings|results|resultados|quarterly profit|beats? estimates|misses? estimates)\b", h["titulo"]) for h in heads if h["ambito"] in (ambito, "global"))
    t2 = _sin_resultados(j.get("titular") or "")
    if t2 and t2 != j.get("titular"):
        log(ambito, "titular sin resultados que lo respalden:", j["titular"], "→", t2)
        j["titular"] = t2.rstrip(".")
    armar(j, ambito, mov, fuentes=mov + ctx + emp + [f"{h['titulo']} {h['resumen']}" for h in heads])
    if not j["puntos"]:
        log(ambito, "sin hechos concretos: se conserva el texto anterior")
        return 0
    j["ref"] = {"id": rid, "chg": ref.get(rid)}
    j["generado"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    j["fuentes_rss"] = sorted({h["medio"] for h in heads if h["ambito"] in (ambito, "global")})
    log(ambito, "·", j["modelo"], "·", j["titular"])
    try:
        arch = a_voz({ambito: (j["locucion"], VOZ)})
        if ambito in arch:
            Path(arch[ambito][0]).replace(PARCIAL / f"{ambito}.mp3")
            j["seg_audio"] = arch[ambito][1]
    except Exception as e:  # noqa: BLE001
        log("audio no disponible:", e)
    j["seg"] = round(time.time() - t0, 1)
    (PARCIAL / f"{ambito}.json").write_text(json.dumps(j, ensure_ascii=False))
    return 0


def unir(carpeta):
    """Une los resultados de las regiones con el archivo anterior y publica todos los audios en la rama «audio»."""
    carpeta = Path(carpeta)
    previo = json.loads(SALIDA.read_text()) if SALIDA.exists() else {}
    res = {"v": 2, "voz": VOZ}
    nuevos = 0
    for k in REGIONES:
        f = next(carpeta.rglob(f"{k}.json"), None)
        if f:
            res[k] = json.loads(f.read_text()); nuevos += 1
        elif previo.get(k):
            res[k] = {**previo[k], "viejo": True}
    if not nuevos:
        log("ninguna región nueva: se conserva el archivo anterior")
        return 0
    res["generado"] = max(res[k]["generado"] for k in REGIONES if res.get(k) and res[k].get("generado")) if any(res.get(k, {}).get("generado") for k in REGIONES) else dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    res["fuentes_rss"] = sorted({m for k in REGIONES if res.get(k) for m in res[k].get("fuentes_rss", [])})
    # Audios: los nuevos y, para las regiones sin texto nuevo, los de la corrida anterior (la rama se reemplaza).
    arch = {}
    for k in REGIONES:
        f = next(carpeta.rglob(f"{k}.mp3"), None)
        if f and res.get(k) and not res[k].get("viejo"):
            arch[k] = (f, res[k].get("seg_audio"))
        elif (previo.get("audio") or {}).get(k):
            try:
                r = requests.get(previo["audio"][k]["url"], timeout=30)
                if r.ok and len(r.content) > 1000:
                    tmp = Path(f"/tmp/prev_{k}.mp3"); tmp.write_bytes(r.content)
                    arch[k] = (tmp, previo["audio"][k].get("seg"))
            except Exception as e:  # noqa: BLE001
                log("audio previo", k, e)
    if arch:
        try:
            sha = publicar_audio(arch)
            res["audio"] = {k: {"url": f"https://raw.githubusercontent.com/leomila75-svg/brujula-datos/{sha}/{k}.mp3", "seg": s} for k, (_, s) in arch.items()}
        except Exception as e:  # noqa: BLE001
            log("no se pudo publicar el audio:", e)
            res["audio"] = previo.get("audio")
    SALIDA.write_text(json.dumps(res, ensure_ascii=False, indent=1))
    log("regiones nuevas:", nuevos, "· audios:", sorted(arch))
    return 0


if __name__ == "__main__":
    if "--revisar" in sys.argv:
        sys.exit(revisar())
    if "--region" in sys.argv:
        sys.exit(una_region(sys.argv[sys.argv.index("--region") + 1]))
    if "--unir" in sys.argv:
        sys.exit(unir(sys.argv[sys.argv.index("--unir") + 1]))
    print("uso: --revisar | --region R | --unir CARPETA")
