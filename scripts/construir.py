"""Arma datos/valoracion.json (lo que lee la app) a partir de los datos crudos guardados."""
import json, math, os, bisect, datetime as dt
from comun import leer, RAIZ, log, fecha, INICIO

# Emergentes = MSCI EM sin China. Pesos por país: los cinco mayores de la ficha mensual de MSCI EM ex China
# (se leen solos cada mes); estos son solo el respaldo si la ficha no se pudo leer.
PESOS_EMX_DEF = {"TW": 36.1, "KR": 24.57, "IN": 14.66, "BR": 4.88, "ZA": 3.81}
PAIS_COD = {"Taiwan": "TW", "South Korea": "KR", "Korea": "KR", "India": "IN", "Brazil": "BR", "South Africa": "ZA",
            "Saudi Arabia": "SA", "Mexico": "MX", "Indonesia": "ID", "Malaysia": "MY", "Thailand": "TH"}
EM_MONEDA = {"KR": "KRW", "IN": "INR", "BR": "BRL", "ZA": "ZAR", "MX": "MXN", "ID": "IDR", "CN": "CNY"}
# Fórmula oficial del DXY (ICE): exponentes por moneda y área de IPC
DXY = {"EUR": (-0.576, "XM"), "JPY": (0.136, "JP"), "GBP": (-0.119, "GB"), "CAD": (0.091, "CA"),
       "SEK": (0.042, "SE"), "CHF": (0.036, "CH")}
PESOS_GLOBAL_DEF = {"us": 0.78, "ez": 0.085, "cn": 0.035, "em": 0.10, "co": 0.0003}   # respaldo; se recalcula con capitalizaciones MSCI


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


# ---------------------------------------------------------------- TES 10 años: curva oficial + SEN diario
def venc_tes(nemo):
    """Vencimiento de un TES por su nemotécnico: los 6 dígitos finales son DDMMAA (TFIT16090736 → 9-jul-2036)."""
    import re
    m = re.match(r"^T[A-Z]{3}\d{2}(\d{2})(\d{2})(\d{2})", nemo)
    if not m:
        return None
    try:
        return dt.date(2000 + int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except ValueError:
        return None


def sen_10y(sen, plazo=10.0):
    """TES tasa fija en pesos a 10 años con los cierres del SEN de cada día: interpolación lineal (por plazo) de la
    tasa del último cierre entre los dos títulos líquidos más cercanos a 10 años (uno antes y otro después)."""
    out, det = {}, {}
    for d, x in sen.items():
        bonos = x.get("bonos") if isinstance(x, dict) else None
        if not bonos:
            continue
        f0 = fecha(d)
        pts = []
        for b in bonos:
            if not b.get("nemo", "").startswith("TFIT"):
                continue
            ul = b.get("ul") or b.get("me") or b.get("ap")
            if not ul or ul[1] is None or not (2 < ul[1] < 30):
                continue
            if (b.get("n") or 0) < 3 and (b.get("monto") or 0) < 20000:   # liquidez mínima
                continue
            v = venc_tes(b["nemo"])
            if not v:
                continue
            t = (v - f0).days / 365.25
            if t > 0.5:
                pts.append((t, ul[1], b["nemo"]))
        pts.sort()
        lo = [p for p in pts if p[0] <= plazo]
        hi = [p for p in pts if p[0] > plazo]
        if lo and hi and hi[0][0] - lo[-1][0] <= 7:
            a, b = lo[-1], hi[0]
            out[d] = round(a[1] + (b[1] - a[1]) * (plazo - a[0]) / (b[0] - a[0]), 3)
            det[d] = [[a[2], round(a[0], 2), a[1]], [b[2], round(b[0], 2), b[1]]]
        else:
            cerca = [p for p in pts if abs(p[0] - plazo) <= 1.5]
            if cerca:
                c = min(cerca, key=lambda p: abs(p[0] - plazo))
                out[d] = c[1]
                det[d] = [[c[2], round(c[0], 2), c[1]]]
    return out, det


def empalme_tes(oficial, sen10):
    """Curva cero cupón oficial (BanRep, se publica con rezago) y, después de su último dato, el TES a 10 años del
    SEN. Para que la serie no salte, al SEN se le suma la diferencia típica entre ambas (mediana de los últimos 10
    días con los dos datos); mientras no haya días en común, la diferencia es cero."""
    if not sen10:
        return dict(oficial), None
    ult = max(oficial) if oficial else ""
    comunes = sorted(d for d in sen10 if d in oficial)[-10:]
    difs = sorted(oficial[d] - sen10[d] for d in comunes)
    base = (difs[len(difs) // 2] if len(difs) % 2 else (difs[len(difs) // 2 - 1] + difs[len(difs) // 2]) / 2) if difs else 0.0
    out = dict(oficial)
    nuevos = sorted(d for d in sen10 if d > ult)
    for d in nuevos:
        out[d] = round(sen10[d] + base, 3)
    return out, {"oficial_hasta": ult or None, "sen_desde": nuevos[0] if nuevos else None, "dias_sen": len(nuevos),
                 "ajuste_pb": round(base * 100, 1), "dias_comunes": len(comunes)}


def construir():
    pre = leer("precios.json", {})
    bon = leer("bonos.json", {})
    sen = leer("sen.json", {})
    fx = leer("monedas.json", {})
    ipc = leer("ipc.json", {})
    fs = leer("pe_factset.json", {})
    ms = leer("pe_msci.json", {})
    ecb = fx.get("ecb", {})
    usd = ecb.get("USD", {})

    meta = ms.get("_meta", {})
    # --- pesos de Emergentes (sin China) según MSCI
    pa = (meta.get("emx") or {}).get("paises") or {}
    pesos_emx = {PAIS_COD[k]: v for k, v in pa.items() if k in PAIS_COD} or dict(PESOS_EMX_DEF)
    # --- precios en moneda local para escalar el P/U
    eurusd = usd
    eur_f = asof_factory(eurusd, 5)
    ezu_local = {d: v / eur_f(d) for d, v in pre.get("EZU", {}).items() if eur_f(d)}
    twd = fx.get("twd", {})
    def usd_por(c, d):
        if c == "TW":
            x = twd.get(d)
            return 1 / x if x else None
        if c == "SA":
            return 1 / 3.75                      # riyal atado al dólar
        x = ecb.get(EM_MONEDA.get(c, ""), {}).get(d)
        return usd[d] / x if x and d in usd else None
    emfx, base = {}, None
    for d in sorted(set(usd) | set(twd)):
        vals = {c: usd_por(c, d) for c in pesos_emx}
        vals = {c: v for c, v in vals.items() if v}
        if len(vals) < len(pesos_emx):
            continue
        if base is None:
            base = vals
        emfx[d] = 100 * math.exp(sum(pesos_emx[c] * math.log(vals[c] / base[c]) for c in vals) / sum(pesos_emx.values()))
    emfx_f = asof_factory(emfx, 5)
    emxc_local = {}
    for d, v in pre.get("EMXC", {}).items():
        k = emfx_f(d)
        if k:
            emxc_local[d] = v / k * 100

    # --- P/U adelantado
    pc = leer("pe_colcap.json", {})
    pe_colcap = {d: x["pe"] for d, x in pc.items() if not d.startswith("_") and x.get("pe")}
    # EM sin China: la ficha propia tiene pocos datos archivados; entre ellos se usa la ficha de MSCI EM
    # (casi mensual) multiplicada por la razón EM sin China / EM interpolada entre los datos propios.
    emx_own = {d: x["pef"] for d, x in ms.get("emx", {}).items()}
    em_all = {d: x["pef"] for d, x in ms.get("em", {}).items()}
    razones = sorted((fecha(d), v / em_all[d]) for d, v in emx_own.items() if d in em_all)
    obs_emx = dict(emx_own)
    if razones:
        for d, v in em_all.items():
            if d in obs_emx:
                continue
            t = fecha(d)
            if t < razones[0][0] - dt.timedelta(days=45):
                continue
            prev = [r for r in razones if r[0] <= t]
            nxt = [r for r in razones if r[0] > t]
            if prev and nxt:
                a, b = prev[-1], nxt[0]
                w = (t - a[0]).days / max(1, (b[0] - a[0]).days)
                k = a[1] * (1 - w) + b[1] * w
            else:
                k = (prev[-1] if prev else nxt[0])[1]
            obs_emx[d] = round(v * k, 3)
    obs_us = {}
    for rep, x in fs.items():
        if not rep.startswith("_") and x.get("pe"):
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
        "em": (pe_diario(obs_emx, emxc_local), obs_emx, "MSCI EM sin China",
               "Fichas MSCI EM ex China (y MSCI EM entre fichas) y precio diario de EMXC en monedas locales"),
        "co": (pe_colcap, pe_colcap, "COLCAP",
               "Estimados de analistas por empresa (TradingView), ponderados por capitalización flotante; historia desde el " +
               (fecha(min(pe_colcap)).strftime("%d-%m-%Y") if pe_colcap else "inicio")),
    }

    # --- bono de Emergentes sin China: promedio ponderado (pesos MSCI) de los 10A locales con datos.
    #     Se limpian saltos de un día (datos erróneos), se usan solo días hábiles y se arrastra el último dato
    #     hasta 5 días. Un país que entra tarde (India) se suma con un ajuste fijo en su fecha de entrada, para
    #     que no haya salto de nivel. Taiwán no tiene fuente pública diaria.
    def limpio(ser):
        it = [(k, v) for k, v in ordenar(ser) if fecha(k).weekday() < 5]
        out = {}
        for i, (k, v) in enumerate(it):
            vec = [x for _, x in it[max(0, i - 3):i + 4]]
            med = sorted(vec)[len(vec) // 2]
            if len(vec) >= 5 and abs(v - med) > 0.75:
                continue
            out[k] = v
        return out
    series_em = {c: limpio(bon.get("em_" + c, {})) for c in pesos_emx if bon.get("em_" + c)}
    series_em = {c: v for c, v in series_em.items() if v}
    arr = {c: asof_factory(v, 5) for c, v in series_em.items()}
    inicio_c = {c: min(v) for c, v in series_em.items()}
    base_c = [c for c in series_em if inicio_c[c] <= INICIO[:8] + "28"]
    fechas = sorted(set().union(*[set(v) for v in series_em.values()])) if series_em else []
    em10, ajuste = {}, {}
    for d in fechas:
        ys = {c: arr[c](d) for c in series_em}
        if any(ys[c] is None for c in base_c) or not base_c:
            continue
        wb = sum(pesos_emx[c] for c in base_c)
        nivel_base = sum(pesos_emx[c] * ys[c] for c in base_c) / wb
        num, den = nivel_base * wb, wb
        for c in series_em:
            if c in base_c or ys[c] is None:
                continue
            if c not in ajuste:
                ajuste[c] = nivel_base - ys[c]      # entra sin mover el nivel
            num += pesos_emx[c] * (ys[c] + ajuste[c]); den += pesos_emx[c]
        em10[d] = round(num / den, 4)
    cobertura_em = {c: (min(v), len(v)) for c, v in series_em.items()}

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
        for c, w in pesos_emx.items():
            a, b = cpi.get(c), cpi.get("US")
            if not a or not b or a(d) is None or b(d) is None:
                continue
            tot += w * math.log(a(d) / b(d)); den += w
        return math.exp(tot / den) if den else None

    monedas = {
        "us": ("DXY", dxy, +1, dxy_factor, "ICE (vía Eastmoney)"),
        "ez": ("EUR/USD", eurusd, +1, rel("XM", 1), "BCE"),
        "cn": ("USD/CNY", usdcny, -1, rel("CN", -1), "BCE"),
        "em": ("Monedas EM sin China vs USD (índice)", emfx, +1, emfx_factor, "BCE y CNBC (canasta con pesos MSCI EM ex China)"),
        "co": ("USD/COP (TRM)", trm, -1, rel("CO", -1), "Superfinanciera (datos.gov.co)"),
    }
    # --- TES 10 años: oficial (cero cupón, rezagada) + SEN diario empalmado
    sen10, sen_det = sen_10y(sen)
    tes_co, emp = empalme_tes(bon.get("co", {}), sen10)
    if emp:
        u = max(sen10)
        emp["ultimo_sen"] = {"fecha": u, "tasa": sen10[u], "titulos": sen_det.get(u)}
        log("TES 10A:", emp)
    bonos = {
        "us": ("Tesoro EE.UU. 10 años", bon.get("us", {}), "Departamento del Tesoro de EE.UU."),
        "ez": ("Bund alemán 10 años", bon.get("de", {}), "Bundesbank"),
        "cn": ("Bono de China 10 años", bon.get("cn", {}), "ChinaBond (vía Eastmoney)"),
        "em": ("Bonos 10 años EM sin China (promedio ponderado)", em10, "CNBC; pesos MSCI EM ex China: " +
               ", ".join(f"{c} {pesos_emx[c]:.1f}%" + ("" if c in series_em else " (sin datos)") for c in pesos_emx)),
        "co": ("TES 10 años", tes_co, "Banco de la República: curva cero cupón a 10 años y, después de su último dato, "
               "cierres diarios del SEN (TES tasa fija interpolados a 10 años)"),
    }
    nombres = {"us": "EE.UU.", "ez": "Zona euro", "cn": "China", "em": "Emergentes (sin China)", "co": "Colombia"}
    mc = {}
    try:
        ac = meta["acwi"]
        mc["us"] = ac["mcap"] * ac["paises"]["United States"] / 100
    except Exception:
        pass
    for r, k in (("ez", "ez"), ("cn", "cn"), ("em", "emx"), ("co", "co")):
        if (meta.get(k) or {}).get("mcap"):
            mc[r] = meta[k]["mcap"]
    if len(mc) == 5:
        tot = sum(mc.values())
        pesos_global = {r: round(v / tot, 4) for r, v in mc.items()}
        nota_pesos = "Capitalización en USD de las fichas MSCI (EE.UU. = ACWI × peso de EE.UU.)"
    else:
        pesos_global, nota_pesos = PESOS_GLOBAL_DEF, "Pesos de respaldo (no se pudieron leer todas las capitalizaciones)"
    out = {"v": 2, "generado": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "pesos_global": pesos_global, "pesos_global_nota": nota_pesos, "mcap_usd_mill": mc,
           "pesos_emx": pesos_emx, "cobertura_bono_em": cobertura_em, "regiones": {}}
    for r in nombres:
        serie, obs, idx, fuente = pe[r]
        nm_fx, nom, sg, fac, fu_fx = monedas[r]
        real = real_desde_nominal(nom, fac) if nom else {}
        nb, sb, fb = bonos[r]
        out["regiones"][r] = {
            "nombre": nombres[r],
            "rv": comp(idx + (" · P/U estimado del año fiscal" if r == "co" else " · P/U adelantado 12m"), serie, +1, "x", fuente, dec=2,
                       extra={"obs": [[d, v] for d, v in sorted(obs.items())][-160:], "n_obs": len(obs),
                              **({"en_construccion": True, "detalle": pc.get("_ultimo")} if r == "co" else {})}),
            "bono": comp(nb, sb, -1, "%", fb, dec=3, extra=({"empalme": emp} if r == "co" and emp else None)),
            "fx": {"nominal": comp(nm_fx, nom, sg, "", fu_fx, dec=5),
                   "real": comp(nm_fx + " real", real, sg, "", fu_fx + " e IPC del BIS",
                                nota="Ajustada por inflación relativa frente a EE.UU., a precios de hoy", dec=5)},
        }
    out["extra"] = {"tpm": comp("Tasa de política monetaria (BanRep)", bon.get("tpm", {}), -1, "%", "Banco de la República", dec=2)}
    p = os.path.join(RAIZ, "datos", "valoracion.json")
    with open(p, "w") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))
    log("valoracion.json:", os.path.getsize(p) // 1024, "KB")
    return out


if __name__ == "__main__":
    construir()
