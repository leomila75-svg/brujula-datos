"""Series de retorno por bloque para el módulo de portafolio de Brújula de Mercado (ideas 9, 11, 15 y 16).

Bloques: acciones y bonos a 10 años de EE.UU., Zona euro, China, Emergentes sin China y Colombia, más caja en pesos
(IBR) y caja en dólares (EFFR). Para cada bloque se guarda el retorno diario en su moneda de origen y el movimiento
diario de esa moneda frente al dólar; la app arma con eso los retornos en pesos, en dólares o en moneda de origen.

Salida: datos/rendimientos.json (desde 2015-06-01, días hábiles lunes a viernes) con escenarios de estrés
calculados con la historia larga (desde 2007).
"""
import json, math, os, datetime as dt
from comun import leer, guardar, fusionar, log, RAIZ
import fuentes as F

INI_LARGO = "2006-12-01"
INI_SALIDA = "2015-06-01"
ESCALA = 1e5                    # retornos logarítmicos diarios × 100.000 (0,1 pb de precisión)

# Acciones: (clave en largos.json, fuente, símbolo). Índices con dividendos de CNBC cuando existen; los ETF de CNBC
# vienen ajustados por divisiones de acciones (no por dividendos) y el COLCAP es un índice de precios.
ACCIONES = {
    "SPXTR": ("cnbc", ".SPXTR"),                  # S&P 500 con dividendos (USD)
    "SX5ER": ("cnbc", ".STOXX50ER"),              # Euro Stoxx 50 con dividendos netos (EUR)
    "MSCI_CN": ("cnbc", ".dMICN00000NUS"),        # MSCI China con dividendos netos (USD)
    "MSCI_EM": ("cnbc", ".dMIEF00000NUS"),        # MSCI Emergentes con dividendos netos (USD)
    "EMXC": ("cnbc", "EMXC"),                     # ETF EM sin China (USD, desde jul-2017)
    "COLCAP": ("cnbc", ".COLCAP"),                # COLCAP (precios, COP, desde ene-2008)
    # v5.3: regiones de Emergentes sin China (índices MSCI netos en USD, ver regiones_em.py)
    "MSCI_AS": ("cnbc", ".dMIMS00000NUS"), "MSCI_LA": ("cnbc", ".dMILA00000NUS"),
    "MSCI_EMEA": ("cnbc", ".dMIEE00000NUS"), "MSCI_CO": ("cnbc", ".dMICO00000NUS"),
}
# Rendimiento por dividendo anual aproximado que se suma a las series sin dividendos (aproximación declarada en la app).
DIV = {"EMXC": 2.6, "COLCAP": 4.5}
# Peso de China dentro de MSCI Emergentes (aprox., fichas MSCI) para armar EM sin China antes de que existiera EMXC.
PESO_CHINA_EM = [("2007-01-01", 0.15), ("2010-01-01", 0.18), ("2014-01-01", 0.20), ("2016-01-01", 0.27), ("2017-07-01", 0.30)]
BONOS = {"us": "US10Y", "de": "DE10Y-DE", "cn": "CN10Y-CN", "BR": "BR10Y-BR", "KR": "KR10Y-KR", "ZA": "ZA10Y-ZA",
         "MX": "MX10Y-MX", "ID": "ID10Y-ID"}
ECB = ["USD", "CNY", "KRW", "INR", "BRL", "ZAR", "MXN", "IDR", "THB", "MYR", "PLN", "TRY", "HUF", "CZK"]
EM_MON = {"BR": "BRL", "KR": "KRW", "IN": "INR", "ZA": "ZAR", "MX": "MXN", "ID": "IDR", "TW": "TWD",
          "TH": "THB", "MY": "MYR", "PL": "PLN", "TR": "TRY", "HU": "HUF", "CZ": "CZK", "GR": "EUR"}

ESTRES = [
    ("2008", "Crisis financiera global", "2007-10-09", "2009-03-09"),
    ("2013", "Taper tantrum", "2013-05-21", "2013-09-05"),
    ("2020", "Covid", "2020-02-19", "2020-03-23"),
    ("2022", "Colombia 2022: TES y peso", "2022-06-17", "2022-11-04"),
]


# ------------------------------------------------------------------ descarga
def descargar(historia=False):
    L = leer("largos.json", {})
    completa = historia or not L.get("SPXTR")
    beg = INI_LARGO if completa else (dt.date.today() - dt.timedelta(days=60)).isoformat()
    info = {}

    def poner(clave, serie):
        if serie and len(serie) > (100 if completa and clave in L else 3):
            L[clave] = fusionar(L.get(clave), serie)
            info[clave] = max(L[clave])

    for k, (fuente, sym) in ACCIONES.items():
        try:
            # Series nuevas (o muy cortas): con toda su historia desde 2006.
            b0 = INI_LARGO if len(L.get(k) or {}) < 1000 else beg
            s = F.eastmoney_kline(sym, beg=b0) if fuente == "eastmoney" else F.cnbc_bars(sym, beg=b0)
            poner(k, s)
        except Exception as e:  # noqa
            log("largos", k, e)
    for k, sym in BONOS.items():
        try:
            poner("b_" + k, F.cnbc_bars(sym, beg=beg))
        except Exception as e:  # noqa
            log("largos bono", k, e)
    try:
        for m, s in F.ecb(ECB, inicio=beg).items():
            poner("fx_" + m, s)
    except Exception as e:  # noqa
        log("largos BCE", e)
    try:
        poner("fx_TWD", F.cnbc_bars("TWD=", beg=beg))
    except Exception as e:  # noqa
        log("largos TWD", e)
    try:
        poner("trm", F.trm(beg))
    except Exception as e:  # noqa
        log("largos TRM", e)
    for k, i in (("tes", 15274), ("tes1", 15272), ("tes5", 15273), ("ibr", 15324), ("tpm", 59)):
        try:
            poner(k, {d: v for d, v in F.suameca_serie(i).items() if d >= INI_LARGO})
        except Exception as e:  # noqa
            log("largos SUAMECA", k, e)
    try:
        u = ("https://markets.newyorkfed.org/api/rates/unsecured/effr/search.json?startDate=" + beg +
             "&endDate=" + (dt.date.today() + dt.timedelta(days=1)).isoformat())
        rr = F.get(u, timeout=(10, 120)).json().get("refRates") or []
        poner("effr", {x["effectiveDate"]: float(x["percentRate"]) for x in rr if x.get("percentRate") is not None})
    except Exception as e:  # noqa
        log("largos EFFR", e)
    guardar("largos.json", L)
    return {"completa": completa, "ultimos": info}


# ------------------------------------------------------------------ cálculo
def dias_habiles(d0, d1):
    a, b = dt.date.fromisoformat(d0), dt.date.fromisoformat(d1)
    out = []
    while a <= b:
        if a.weekday() < 5:
            out.append(a.isoformat())
        a += dt.timedelta(days=1)
    return out


def alinear(serie, eje, max_hueco=10):
    """Valores de la serie en cada día del eje, arrastrando el último dato hasta max_hueco días."""
    if not serie:
        return [None] * len(eje)
    ks = sorted(serie)
    out, j, ult, ult_d = [], 0, None, None
    for d in eje:
        while j < len(ks) and ks[j] <= d:
            ult, ult_d = serie[ks[j]], ks[j]
            j += 1
        if ult is None or (dt.date.fromisoformat(d) - dt.date.fromisoformat(ult_d)).days > max_hueco:
            out.append(None)
        else:
            out.append(ult)
    return out


def dlog(niv):
    """Retorno logarítmico diario de una serie de niveles alineada (0 si falta el dato)."""
    out = [None]
    for a, b in zip(niv[:-1], niv[1:]):
        out.append(math.log(b / a) if a and b and a > 0 and b > 0 else None)
    return out


def con_dividendo(r, dy):
    k = math.log(1 + dy / 100) / 252
    return [x + k if x is not None else None for x in r]


def empalmar(*rs):
    """Toma el primer retorno disponible en orden de preferencia (para cubrir el período previo a un ETF)."""
    return [next((r[i] for r in rs if r[i] is not None), None) for i in range(len(rs[0]))]


def bono_tr(y, eje, n=10):
    """Retorno total diario de un bono de plazo constante (10 años por defecto), a partir de su rendimiento (%):
    causación del día más el efecto precio por duración y convexidad (bono a la par, cupón anual)."""
    out = [None]
    for i in range(1, len(eje)):
        a, b = y[i - 1], y[i]
        if a is None or b is None:
            out.append(None)
            continue
        ya, dy = a / 100, (b - a) / 100
        if ya > 1e-6:
            dmac = (1 + ya) / ya * (1 - 1 / (1 + ya) ** n)
        else:
            dmac = n
        dmod = dmac / (1 + ya)
        conv = sum(t * (t + 1) * ya / (1 + ya) ** (t + 2) for t in range(1, n + 1)) + n * (n + 1) / (1 + ya) ** (n + 2)
        dias = (dt.date.fromisoformat(eje[i]) - dt.date.fromisoformat(eje[i - 1])).days
        r = math.log(1 + ya) * dias / 365 - dmod * dy + 0.5 * conv * dy * dy
        out.append(r)
    return out


def caja(tasa, eje, base=365, efectiva=True):
    out = [None]
    for i in range(1, len(eje)):
        a = tasa[i - 1]
        if a is None:
            out.append(None)
            continue
        dias = (dt.date.fromisoformat(eje[i]) - dt.date.fromisoformat(eje[i - 1])).days
        out.append(math.log(1 + a / 100) * dias / base if efectiva else math.log(1 + a / 100 * dias / base))
    return out


def ponderar(rs, pesos):
    """Promedio ponderado día a día con los pesos de los componentes que tienen dato."""
    out = []
    for i in range(len(next(iter(rs.values())))):
        num = den = 0.0
        for k, r in rs.items():
            if r[i] is not None and pesos.get(k):
                num += pesos[k] * r[i]
                den += pesos[k]
        out.append(num / den if den else None)
    return out


def bloques(L, eje, pesos_emx):
    al = lambda k, h=10: alinear(L.get(k, {}), eje, h)  # noqa
    # Monedas: USD por unidad de moneda local (sube = la moneda local se aprecia frente al dólar)
    usd_eur = al("fx_USD")
    def usd_por(m):
        if m == "EUR":
            return usd_eur
        if m == "TWD":
            return [1 / x if x else None for x in al("fx_TWD")]
        loc = al("fx_" + m)
        return [u / x if u and x else None for u, x in zip(usd_eur, loc)]
    usd_cop = [1 / x if x else None for x in al("trm")]
    f_eur, f_cny, f_cop = dlog(usd_eur), dlog(usd_por("CNY")), dlog(usd_cop)
    # Canastas de Emergentes sin China (pesos MSCI por país)
    em_fx = {c: dlog(usd_por(m)) for c, m in EM_MON.items()}
    em_fx["CO"] = f_cop
    for c in ("SA", "AE", "QA", "KW"):                       # monedas atadas al dólar
        em_fx[c] = [0.0] * len(eje)
    f_em_rv = ponderar({c: em_fx[c] for c in pesos_emx}, pesos_emx)
    paises_rf = [c for c in ("BR", "KR", "ZA", "MX", "ID") if L.get("b_" + c)]
    pesos_rf = {c: pesos_emx.get(c, 0) or 2.0 for c in paises_rf}       # MX e ID no están en la ficha: peso menor
    f_em_rf = ponderar({c: em_fx[c] for c in paises_rf}, pesos_rf)
    # Acciones → moneda de origen
    r_us = dlog(al("SPXTR"))
    r_eu = dlog(al("SX5ER"))
    r_cn = dlog(al("MSCI_CN"))
    r_emall, r_emxc = dlog(al("MSCI_EM")), con_dividendo(dlog(al("EMXC")), DIV["EMXC"])
    def w_cn(d):
        w = PESO_CHINA_EM[0][1]
        for f, x in PESO_CHINA_EM:
            if d >= f:
                w = x
        return w
    sint = [((a - w_cn(d) * b) / (1 - w_cn(d))) if a is not None and b is not None else None
            for d, a, b in zip(eje, r_emall, r_cn)]          # EM sin China sintético (antes de EMXC)
    r_emu = empalmar(r_emxc, sint)
    r_em = [a - b if a is not None and b is not None else a for a, b in zip(r_emu, f_em_rv)]
    r_co = con_dividendo(dlog(al("COLCAP")), DIV["COLCAP"])
    # v5.3: Asia sin China, Latam sin Colombia y Otros emergentes (EMEA), en dólares y luego en moneda de origen
    import regiones_em as RE
    A = RE.anclas(leer("pe_msci.json", {}).get("_meta", {}))
    r_as_u = RE.sin_parte(eje, al("MSCI_AS"), al("MSCI_CN"), A["cn_en_asia"], A["fecha"])
    r_la_u = RE.sin_parte(eje, al("MSCI_LA"), al("MSCI_CO"), A["co_en_latam"], A["fecha"])
    r_ot_u = dlog(al("MSCI_EMEA"))
    canasta = lambda w: ponderar({c: em_fx[c] for c in w if c in em_fx}, {c: v for c, v in w.items() if c in em_fx})  # noqa
    f_as = canasta(RE.MON_AS)
    f_la = canasta({c: v for c, v in RE.MON_LA.items() if c != "CO"})
    f_ot = canasta(RE.MON_OT)
    loc = lambda r, f: [a - b if a is not None and b is not None else a for a, b in zip(r, f)]  # noqa
    REG_EM = {"as": loc(r_as_u, f_as), "la": loc(r_la_u, f_la), "ot": loc(r_ot_u, f_ot), "anclas": A,
              "f": {"as": f_as, "la": f_la, "ot": f_ot}}
    # Bonos a 10 años (retorno total en moneda local)
    b = {k: bono_tr(al("b_" + k), eje) for k in ("us", "de", "cn")}
    # TES: curva cero cupón oficial y, después de su último dato, cierres diarios del SEN (mismo empalme de Valoración)
    try:
        import construir as C
        sen10, _ = C.sen_10y(leer("sen.json", {}))
        tes_s, _ = C.empalme_tes(L.get("tes", {}), sen10)
    except Exception as e:  # noqa
        log("rendimientos: empalme TES", e)
        tes_s = L.get("tes", {})
    tes = alinear(tes_s, eje)
    b["co"] = bono_tr(tes, eje)
    # v5.3: TES a 1 y 5 años (misma curva oficial + SEN interpolado a cada plazo)
    for pl in (1, 5):
        try:
            sp, _ = C.sen_10y(leer("sen.json", {}), plazo=float(pl))
            ts, _ = C.empalme_tes(L.get(f"tes{pl}", {}), sp)
        except Exception as e:  # noqa
            log(f"rendimientos: empalme TES {pl}", e)
            ts = L.get(f"tes{pl}", {})
        b[f"co{pl}"] = bono_tr(alinear(ts, eje), eje, pl)
    rf_em = ponderar({c: bono_tr(al("b_" + c), eje) for c in paises_rf}, pesos_rf)
    # Caja
    ibr = empalmar(al("ibr"), al("tpm"))
    c_cop = caja(ibr, eje, 365, True)
    c_usd = caja(al("effr"), eje, 360, False)
    cero = [0.0] * len(eje)
    B = {
        "us_rv": ("Acciones EE.UU.", "us", "rv", "USD", r_us, cero, "S&P 500 con dividendos (CNBC)"),
        "us_rf": ("Bonos EE.UU. 10 años", "us", "rf", "USD", b["us"], cero, "Tesoro a 10 años (CNBC): retorno total estimado"),
        "eu_rv": ("Acciones Zona euro", "eu", "rv", "EUR", r_eu, f_eur, "Euro Stoxx 50 con dividendos netos (CNBC)"),
        "eu_rf": ("Bonos Zona euro 10 años", "eu", "rf", "EUR", b["de"], f_eur, "Bund alemán a 10 años (CNBC): retorno total estimado"),
        "cn_rv": ("Acciones China", "cn", "rv", "HKD", r_cn, cero, "MSCI China con dividendos netos (CNBC), en dólares; el dólar de Hong Kong está atado al dólar"),
        "cn_rf": ("Bonos China 10 años", "cn", "rf", "CNY", b["cn"], f_cny, "Bono del gobierno chino a 10 años (CNBC): retorno total estimado"),
        "em_rv": ("Acciones EM sin China", "em", "rv", "Canasta", r_em, f_em_rv, f"ETF EMXC + dividendo aprox. {DIV['EMXC']} % (antes de jul-2017, MSCI Emergentes con dividendos menos China); en canasta de monedas"),
        "as_rv": ("Acciones Asia sin China", "em", "rv", "Canasta", REG_EM["as"], REG_EM["f"]["as"],
                  "MSCI EM Asia menos China (diferencia de capitalización con el peso de la ficha MSCI), dividendos netos; canasta de monedas de Taiwán, Corea, India y Sudeste Asiático"),
        "la_rv": ("Acciones Latam sin Colombia", "em", "rv", "Canasta", REG_EM["la"], REG_EM["f"]["la"],
                  "MSCI EM Latin America menos Colombia (diferencia de capitalización), dividendos netos; canasta de monedas de Brasil y México"),
        "ot_rv": ("Acciones Otros emergentes (EMEA)", "em", "rv", "Canasta", REG_EM["ot"], REG_EM["f"]["ot"],
                  "MSCI EM EMEA (Europa emergente, Medio Oriente y África), dividendos netos; canasta de monedas (rand, zloty, lira; Golfo atado al dólar)"),
        "em_rf": ("Bonos EM sin China 10 años", "em", "rf", "Canasta", rf_em, f_em_rf, "Bonos a 10 años de " + ", ".join(paises_rf) + " (CNBC), ponderados"),
        "co_rv": ("Acciones Colombia", "co", "rv", "COP", r_co, f_cop, f"COLCAP + dividendo aprox. {DIV['COLCAP']} %"),
        "co_rf1": ("TES 1 año", "co", "rf", "COP", b["co1"], f_cop, "TES cero cupón a 1 año (Banco de la República) y SEN: retorno total estimado"),
        "co_rf5": ("TES 5 años", "co", "rf", "COP", b["co5"], f_cop, "TES cero cupón a 5 años (Banco de la República) y SEN: retorno total estimado"),
        "co_rf": ("TES 10 años", "co", "rf", "COP", b["co"], f_cop, "TES cero cupón a 10 años (Banco de la República): retorno total estimado"),
        "co_caja": ("Efectivo en pesos (IBR)", "co", "caja", "COP", c_cop, f_cop, "IBR overnight (TPM antes de 2008)"),
        "usd_caja": ("Dólar (efectivo en dólares)", "us", "caja", "USD", c_usd, cero, "Tasa efectiva de los fondos federales (Fed de Nueva York)"),
    }
    B["_anclas"] = A
    return B, f_cop


def enteros(r):
    return [None if x is None else int(round(x * ESCALA)) for x in r]


def construir_rendimientos(pesos_emx):
    L = leer("largos.json", {})
    if not L.get("SPXTR") or not L.get("trm"):
        raise RuntimeError("faltan series largas")
    # Último día hábil con cierre de al menos una bolsa (los índices con dividendos de CNBC a veces llegan un día
    # después: ese día queda sin dato y se completa en la corrida siguiente).
    fin = max(max(L[k]) for k in ("SPXTR", "SX5ER", "MSCI_EM", "COLCAP") if L.get(k))
    fin = min(fin, (dt.date.today() - dt.timedelta(days=0)).isoformat())
    eje = dias_habiles("2007-01-02", fin)
    B, f_cop = bloques(L, eje, pesos_emx)
    anclas = B.pop("_anclas", None)
    i0 = eje.index(next(d for d in eje if d >= INI_SALIDA))
    out_b = {}
    for k, (nom, reg, cls, mon, r, f, fuente) in B.items():
        out_b[k] = {"nombre": nom, "region": reg, "clase": cls, "moneda": mon, "fuente": fuente,
                    "r": enteros(r[i0:]), "fx": None if all(x == 0 for x in f) else enteros(f[i0:])}
    # Escenarios de estrés con la historia larga: retorno acumulado (log) de cada bloque en su moneda y de su moneda
    estres = {}
    for cod, nom, a, b in ESTRES:
        ia = next(i for i, d in enumerate(eje) if d > a)      # retorno desde el cierre del día a
        ib = max(i for i, d in enumerate(eje) if d <= b)
        res = {}
        for k, (_, _, _, _, r, f, _) in B.items():
            rr = [x for x in r[ia:ib + 1] if x is not None]
            ff = [x for x in f[ia:ib + 1] if x is not None]
            cobertura = len(rr) / (ib - ia + 1)
            res[k] = {"r": round(sum(rr), 5) if cobertura > 0.8 else None, "fx": round(sum(ff), 5) if ff else 0.0}
        cop = [x for x in f_cop[ia:ib + 1] if x is not None]
        estres[cod] = {"nombre": nom, "desde": a, "hasta": b, "bloques": res, "usdcop": round(-sum(cop), 5)}
    js = {
        "v": 1, "generado": dt.datetime.utcnow().isoformat(timespec="seconds") + "Z",
        "inicio": eje[i0], "fin": fin, "n": len(eje) - i0, "escala": ESCALA,
        "nota": "Retornos logarítmicos diarios en días hábiles (lunes a viernes). r: en la moneda de origen del bloque; "
                "fx: movimiento de esa moneda frente al dólar (positivo = se aprecia). usdcop: movimiento del dólar en pesos.",
        "usdcop": enteros([-x if x is not None else None for x in f_cop[i0:]]),
        "bloques": out_b, "estres": estres, "pesos_emx": pesos_emx, "pesos_emx_regiones": anclas,
    }
    with open(os.path.join(RAIZ, "datos", "rendimientos.json"), "w") as fh:
        json.dump(js, fh, ensure_ascii=False, separators=(",", ":"))
    return {"fin": fin, "n": js["n"], "bloques": len(out_b)}
