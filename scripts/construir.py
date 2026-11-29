"""Arma datos/valoracion.json (lo que lee la app) a partir de los datos crudos guardados."""
import json, math, os, bisect, datetime as dt
from comun import leer, RAIZ, log, fecha, INICIO

# Pesos aproximados por país en MSCI EM (los que tienen bono 10A y moneda con datos públicos diarios)
PESOS_EM = {"CN": 0.30, "IN": 0.20, "KR": 0.12, "BR": 0.06, "ZA": 0.04, "MX": 0.03, "ID": 0.02}
EM_MONEDA = {"CN": "CNY", "IN": "INR", "KR": "KRW", "BR": "BRL", "ZA": "ZAR", "MX": "MXN", "ID": "IDR"}
# Fórmula oficial del DXY (ICE): exponentes por moneda y área de IPC
DXY = {"EUR": (-0.576, "XM"), "JPY": (0.136, "JP"), "GBP": (-0.119, "GB"), "CAD": (0.091, "CA"),
       "SEK": (0.042, "SE"), "CHF": (0.036, "CH")}
PESOS_GLOBAL = {"us": 0.45, "ez": 0.20, "cn": 0.15, "em": 0.20}   # propuesta; Colombia no entra en Global


def ordenar(s):
    return sorted((k, v) for k, v in s.items() if v is not None and not (isinstance(v, float) and math.isnan(v)))


def asof_factory(s, max_dias=10):
    items = ordenar(s)
    keys = [k for k, _ in items]
    def f(d):
        i = bisect.bisect_right(keys, d) - 1
        if i < 0:
            return None
        if (fecha(d) - fecha(keys[i])).days > max_dias:
            return None
        return items[i][1]
    return f


# ---------------------------------------------------------------- P/U adelantado diario
def pe_diario(obs, precio, retraso=0):
    """obs: {fecha_dato: P/U}; precio: {fecha: nivel en moneda local}.
    Utilidad implícita = precio / P/U en cada dato publicado; entre datos se interpola (log) y después
    del último dato se mantiene. P/U diario = precio del día / utilidad implícita."""
    px = asof_factory(precio, 7)
    anclas = []
    for d, pe in sorted(obs.items()):
        p = px(d)
        if p and pe:
            anclas.append((fecha(d), math.log(p / pe)))
    if not anclas:
        return {}
    out = {}
    j = 0
    for d, p in ordenar(precio):
        t = fecha(d)
        if t < anclas[0][0]:
            continue
        while j + 1 < len(anclas) and anclas[j + 1][0] <= t:
            j += 1
        a = anclas[j]
        if j + 1 < len(anclas):
            b = anclas[j + 1]
            w = (t - a[0]).days / max(1, (b[0] - a[0]).days)
            le = a[1] * (1 - w) + b[1] * w
        else:
            le = a[1]
        out[d] = round(p / math.exp(le), 3)
    return out


# ---------------------------------------------------------------- ayudas de monedas
def cpi_diario(cpi_mensual):
    """{AAAA-MM: índice} -> función fecha -> índice (se usa el mes; si falta, el último publicado)."""
    items = sorted(cpi_mensual.items())
    keys = [k for k, _ in items]
    def f(d):
        i = bisect.bisect_right(keys, d[:7]) - 1
        return items[i][1] if i >= 0 else None
    return f


def real_desde_nominal(nominal, factor):
    """Convierte una serie nominal en real multiplicando por un factor de precios relativos y
    reexpresa todo a precios de hoy (el último dato real coincide con el nominal)."""
    out = {}
    for d, v in ordenar(nominal):
        k = factor(d)
        if k:
            out[d] = v * k
    if not out:
        return {}
    last = max(out)
    esc = nominal[last] / out[last]
    return {d: round(v * esc, 5) for d, v in out.items()}


# ---------------------------------------------------------------- compactar para la app
def compacta(serie, dec=3):
    items = [(k, v) for k, v in ordenar(serie) if k >= INICIO]
    if not items:
        return None
    d0 = fecha(items[0][0])
    dd, vv, prev = [], [], d0
    for k, v in items:
        t = fecha(k)
        dd.append((t - prev).days)
        prev = t
        vv.append(round(v, dec))
    return {"d0": items[0][0], "dd": dd, "v": vv, "ultimo": items[-1][0]}


def comp(nombre, serie, sentido, unidad, fuente, nota=None, dec=3, extra=None):
    c = compacta(serie, dec)
    if not c:
        return None
    c.update({"nombre": nombre, "sentido": sentido, "unidad": unidad, "fuente": fuente})
    if nota:
        c["nota"] = nota
    if extra:
        c.update(extra)
    return c


def construir():
    pre = leer("precios.json", {})
    bon = leer("bonos.json", {})
    fx = leer("monedas.json", {})
    ipc = leer("ipc.json", {})
    fs = leer("pe_factset.json", {})
    ms = leer("pe_msci.json", {})
    ecb = fx.get("ecb", {})
    usd = ecb.get("USD", {})

    # --- precios en moneda local para escalar el P/U
    eurusd = usd
    eur_f = asof_factory(eurusd, 5)
    ezu_local = {d: v / eur_f(d) for d, v in pre.get("EZU", {}).items() if eur_f(d)}
    # índice de monedas emergentes: valor en USD de cada moneda (base 100)
    emfx = {}
    base = None
    for d in sorted(usd):
        vals = {}
        for c, ccy in EM_MONEDA.items():
            x = ecb.get(ccy, {}).get(d)
            if x:
                vals[c] = usd[d] / x
        if len(vals) < len(EM_MONEDA):
            continue
        if base is None:
            base = vals
        emfx[d] = 100 * math.exp(sum(PESOS_EM[c] * math.log(vals[c] / base[c]) for c in vals) / sum(PESOS_EM.values()))
    emfx_f = asof_factory(emfx, 5)
    eem_local = {}
    for d, v in pre.get("EEM", {}).items():
        k = emfx_f(d)
        if k:
            eem_local[d] = v / k * 100

    # --- P/U adelantado
    obs_us = {}
    for rep, x in fs.items():
        if x.get("pe"):
            d = fecha(rep) - dt.timedelta(days=1)          # el informe del viernes usa el cierre del jueves
            # si el informe trae precio y utilidad esperada, el P/U exacto; si no, el redondeado a 1 decimal
            obs_us[d.isoformat()] = round(x["px"] / x["eps"], 3) if x.get("px") and x.get("eps") else x["pe"]
    pe = {
        "us": (pe_diario(obs_us, pre.get("SPX", {})), obs_us, "S&P 500",
               "FactSet Earnings Insight (semanal) y cierre diario del S&P 500"),
        "ez": (pe_diario({d: x["pef"] for d, x in ms.get("ez", {}).items()}, ezu_local),
               {d: x["pef"] for d, x in ms.get("ez", {}).items()}, "MSCI EMU",
               "Ficha mensual MSCI EMU y precio diario de EZU en euros"),
        "cn": (pe_diario({d: x["pef"] for d, x in ms.get("cn", {}).items()}, pre.get("MCHI", {})),
               {d: x["pef"] for d, x in ms.get("cn", {}).items()}, "MSCI China",
               "Ficha mensual MSCI China y precio diario de MCHI"),
        "em": (pe_diario({d: x["pef"] for d, x in ms.get("em", {}).items()}, eem_local),
               {d: x["pef"] for d, x in ms.get("em", {}).items()}, "MSCI Emerging Markets",
               "Ficha mensual MSCI EM y precio diario de EEM en monedas locales"),
        "co": (pe_diario({d: x["pef"] for d, x in ms.get("co", {}).items()}, pre.get("COLCAP", {})),
               {d: x["pef"] for d, x in ms.get("co", {}).items()}, "COLCAP",
               "Ficha mensual MSCI Colombia y precio diario del MSCI COLCAP"),
    }

    # --- bonos de emergentes: promedio ponderado de los 10A locales disponibles
    fs_em = {c: asof_factory(bon.get("em_" + c, {}), 5) for c in PESOS_EM}
    em10 = {}
    fechas = sorted(set().union(*[set(bon.get("em_" + c, {})) for c in PESOS_EM]))
    for d in fechas:
        num = den = 0.0
        for c, w in PESOS_EM.items():
            y = fs_em[c](d)
            if y is not None:
                num += w * y; den += w
        if den >= 0.55 * sum(PESOS_EM.values()):
            em10[d] = num / den

    # --- monedas nominales y reales
    cpi = {a: cpi_diario(s) for a, s in ipc.items()}
    def rel(area_loc, signo):
        """factor real: (IPC_local/IPC_EE.UU.)^signo"""
        def f(d):
            a, b = cpi.get(area_loc), cpi.get("US")
            if not a or not b or a(d) is None or b(d) is None:
                return None
            return (a(d) / b(d)) ** signo
        return f
    usdcny = {d: ecb["CNY"][d] / usd[d] for d in usd if d in ecb.get("CNY", {})}
    trm = fx.get("trm", {})
    dxy = pre.get("DXY", {})
    def dxy_factor(d):
        tot = 0.0
        for ccy, (w, area) in DXY.items():
            a, b = cpi.get(area), cpi.get("US")
            if not a or not b or a(d) is None or b(d) is None:
                return None
            # el DXY sube cuando el dólar se fortalece; en términos reales se corrige por IPC EE.UU./IPC del socio
            tot += abs(w) * math.log(b(d) / a(d))
        return math.exp(tot)
    def emfx_factor(d):
        tot = den = 0.0
        for c, w in PESOS_EM.items():
            a, b = cpi.get(c), cpi.get("US")
            if not a or not b or a(d) is None or b(d) is None:
                continue
            tot += w * math.log(a(d) / b(d)); den += w
        return math.exp(tot / den) if den else None

    monedas = {
        "us": ("DXY", dxy, +1, dxy_factor, "ICE (vía Eastmoney)"),
        "ez": ("EUR/USD", eurusd, +1, rel("XM", 1), "BCE"),
        "cn": ("USD/CNY", usdcny, -1, rel("CN", -1), "BCE"),
        "em": ("Monedas EM vs USD (índice)", emfx, +1, emfx_factor, "BCE (canasta ponderada MSCI EM)"),
        "co": ("USD/COP (TRM)", trm, -1, rel("CO", -1), "Superfinanciera (datos.gov.co)"),
    }
    bonos = {
        "us": ("Tesoro EE.UU. 10 años", bon.get("us", {}), "Departamento del Tesoro de EE.UU."),
        "ez": ("Bund alemán 10 años", bon.get("de", {}), "Bundesbank"),
        "cn": ("Bono de China 10 años", bon.get("cn", {}), "ChinaBond (vía Eastmoney)"),
        "em": ("Bonos 10 años emergentes (promedio)", em10, "CNBC (China, Corea, Brasil, Sudáfrica, México, Indonesia; India sin historia pública)"),
        "co": ("TES 10 años (cero cupón)", bon.get("co", {}), "Banco de la República"),
    }
    nombres = {"us": "EE.UU.", "ez": "Zona euro", "cn": "China", "em": "Emergentes", "co": "Colombia"}
    out = {"v": 1, "generado": dt.datetime.utcnow().isoformat(timespec="seconds") + "Z",
           "pesos_global": PESOS_GLOBAL, "regiones": {}}
    for r in nombres:
        serie, obs, idx, fuente = pe[r]
        nm_fx, nom, sg, fac, fu_fx = monedas[r]
        real = real_desde_nominal(nom, fac) if nom else {}
        nb, sb, fb = bonos[r]
        out["regiones"][r] = {
            "nombre": nombres[r],
            "rv": comp(idx + " · P/U adelantado 12m", serie, +1, "x", fuente, dec=2,
                       extra={"obs": [[d, v] for d, v in sorted(obs.items())][-160:], "n_obs": len(obs)}),
            "bono": comp(nb, sb, -1, "%", fb, dec=3),
            "fx": {"nominal": comp(nm_fx, nom, sg, "", fu_fx, dec=5),
                   "real": comp(nm_fx + " real", real, sg, "", fu_fx + " e IPC del BIS",
                                nota="Ajustada por inflación relativa frente a EE.UU., a precios de hoy", dec=5)},
        }
    p = os.path.join(RAIZ, "datos", "valoracion.json")
    with open(p, "w") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))
    log("valoracion.json:", os.path.getsize(p) // 1024, "KB")
    return out


if __name__ == "__main__":
    construir()
