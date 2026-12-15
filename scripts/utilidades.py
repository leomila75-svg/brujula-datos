"""Módulo Utilidades de la app: utilidades esperadas y observadas de las empresas por región.

1. EE.UU. (S&P 500), con el Earnings Insight semanal de FactSet: temporada de resultados en curso (% que reportó, %
   que superó lo esperado y sorpresa agregada frente a sus promedios de 5 y 10 años), crecimiento observado frente al
   esperado al cierre de cada trimestre (historia de los últimos trimestres), crecimiento esperado del trimestre
   siguiente y de los años calendario, y utilidades esperadas a 12 meses (semanal).
2. Por región (MSCI: ACWI, USA, EMU, China, Emergentes sin China y Colombia), con las fichas mensuales: utilidades
   esperadas a 12 meses (precio / P/U adelantado) y sus revisiones a 3 y 12 meses; crecimiento esperado a 12 meses
   (P/U de los últimos 12 meses / P/U adelantado − 1); crecimiento observado en los últimos 12 meses (utilidades de
   12 meses de hoy frente a las de hace un año); y lo que se esperaba hace un año para estos 12 meses.
Salida: datos/utilidades.json. Fuentes públicas; ver la revisión de licencias antes de mostrarlo a clientes.
"""
import datetime as dt
import json
import sys

from comun import leer, guardar, log, RAIZ
import fuentes as F

import os
SALIDA = os.path.join(RAIZ, "datos", "utilidades.json")
REGIONES = [  # (clave en la app, clave MSCI, nombre, precio en datos/crudos/precios.json, moneda)
    ("global", "acwi", "Global (MSCI ACWI)", "ACWI", "USD"),
    ("us", "us", "EE.UU. (MSCI USA)", "SPX", "USD"),  # precio: S&P 500 como aproximación del MSCI USA
    ("eu", "ez", "Zona euro (MSCI EMU)", "EZU", "USD"),
    ("cn", "cn", "China (MSCI China)", "MCHI", "USD"),
    ("em", "emx", "EM sin China (MSCI)", "EMXC", "USD"),
    ("colombia", "co", "Colombia (MSCI Colombia)", "COLCAP", "COP"),
]


def asof(serie, d):
    """Último valor de una serie {fecha: valor} en o antes de d."""
    ks = [k for k in serie if k <= d]
    return serie[max(ks)] if ks else None


def trimestres(n=10):
    """Fin de los últimos n trimestres ya terminados hace al menos 70 días (temporada casi completa)."""
    hoy = dt.date.today()
    out = []
    y, q = hoy.year, (hoy.month - 1) // 3 + 1
    for _ in range(n + 2):
        q -= 1
        if q == 0:
            q, y = 4, y - 1
        fin = dt.date(y, q * 3, 31 if q in (1, 4) else 30)
        if (hoy - fin).days >= 70:
            out.append((f"Q{q} {y}", fin))
        if len(out) >= n:
            break
    return out


def viernes_cerca(d):
    base = d + dt.timedelta(days=(4 - d.weekday()) % 7)
    for k in (0, -7, 7, -14, 14, 21):
        yield base + dt.timedelta(days=k)


def factset_trimestral(cache):
    """Historia: para cada trimestre, el último informe de su temporada (entre 5 y 12 semanas después del cierre;
    después FactSet pasa a la previa del trimestre siguiente)."""
    hoy = dt.date.today()
    for nombre, fin in trimestres():
        c = cache.get(nombre)
        if c and c.get("crec_obs") is not None and c.get("crec_esp") is not None and (c.get("final") or (hoy - fin).days > 100):
            continue
        base = fin + dt.timedelta(days=84)
        base -= dt.timedelta(days=(base.weekday() - 4) % 7)  # viernes en o antes
        for k in range(0, 8):
            d = base - dt.timedelta(days=7 * k)
            if d > hoy or (d - fin).days < 35:
                continue
            hecho = False
            for dia in (d, d - dt.timedelta(days=1)):
                u, txt = F.factset_pdf(dia)
                if not txt:
                    continue
                x = F.factset_temporada(txt)
                if x.get("trimestre") == nombre and x.get("crec_obs") is not None and x.get("crec_esp") is not None:
                    x.update(informe=dia.isoformat(), url=u, final=(x.get("reportado") or 0) >= 97)
                    cache[nombre] = x
                    log("FactSet", nombre, dia, x.get("crec_esp"), "→", x.get("crec_obs"), f"{x.get('superan')}% superan", f"{x.get('reportado')}% reportó")
                    hecho = True
                break  # hubo informe ese día: si es de otra etapa, probar una semana antes
            if hecho:
                break
    return cache


def factset_actual():
    """El informe más reciente (viernes de las últimas tres semanas)."""
    hoy = dt.date.today()
    for k in range(0, 24):
        d = hoy - dt.timedelta(days=k)
        if d.weekday() not in (3, 4):
            continue
        u, txt = F.factset_pdf(d)
        if txt:
            x = F.factset_temporada(txt)
            x.update(F.factset_parse(txt))
            x.update(informe=d.isoformat(), url=u)
            # fragmentos para revisar el lector si FactSet cambia la redacción
            import re
            t = re.sub(r"\s+", " ", txt)
            x["_frases"] = [t[max(0, m.start() - 80):m.start() + 220] for m in re.finditer(r"have reported|blended|estimated \(?year|For CY|trailing 12-month", t)][:12]
            return x
    return None


def eps_hist(fs, spx, anios=4):
    """Utilidades esperadas a 12 meses del S&P 500 (FactSet, semanal): las del informe o precio / P/U adelantado."""
    d0 = (dt.date.today() - dt.timedelta(days=365 * anios)).isoformat()
    out = []
    for k in sorted(fs):
        if k.startswith("_") or k < d0:
            continue
        x = fs[k]
        px = x.get("px") or asof(spx, k)
        eps = x.get("eps") or (px / x["pe"] if px and x.get("pe") else None)
        if eps:
            out.append([k, round(eps, 2)])
    return out


def region(ms, pre, clave, precio):
    s = ms.get(clave) or {}
    p = pre.get(precio) or {}
    filas = []
    for d in sorted(s):
        x = s[d]
        px = asof(p, d)
        if not px or not x.get("pef"):
            continue
        filas.append({"d": d, "fwd": px / x["pef"], "tr": px / x["pe"] if x.get("pe") else None, "pe": x.get("pe"), "pef": x["pef"]})
    if not filas:
        return None
    # El dato más reciente con P/U de 12 meses (las fichas del mes en curso a veces aún no lo tienen).
    ult = filas[-1]
    def hace(meses, campo, base=None, tol=45):
        """Ficha más cercana a «meses» antes de la base (las fichas archivadas tienen huecos)."""
        b = dt.date.fromisoformat((base or ult)["d"]) - dt.timedelta(days=int(30.44 * meses))
        cand = [f for f in filas if f.get(campo) and abs((dt.date.fromisoformat(f["d"]) - b).days) <= tol]
        return min(cand, key=lambda f: abs((dt.date.fromisoformat(f["d"]) - b).days)) if cand else None
    r = {"fecha": ult["d"], "pe_fwd": ult["pef"], "pe_tr": ult["pe"]}
    for m, nom, tol in ((3, "rev3m", 25), (12, "rev12m", 40)):
        h = hace(m, "fwd", None, tol)
        r[nom] = round((ult["fwd"] / h["fwd"] - 1) * 100, 1) if h else None
    ut = next((f for f in reversed(filas) if f.get("tr")), None)
    if ut and (dt.date.fromisoformat(ult["d"]) - dt.date.fromisoformat(ut["d"])).days <= 70:
        if ut is ult:
            r["crec_esp"] = round((ult["pe"] / ult["pef"] - 1) * 100, 1)
        h12 = hace(12, "tr", ut)
        if h12:
            r["crec_obs"] = round((ut["tr"] / h12["tr"] - 1) * 100, 1)
            r["esp_hace12"] = round((h12["pe"] / h12["pef"] - 1) * 100, 1)
            r["fecha_hace12"], r["fecha_obs"] = h12["d"], ut["d"]
    # utilidades esperadas a 12 meses, mensual, base 100 hace 3 años (o el primer dato)
    d3 = (dt.date.fromisoformat(ult["d"]) - dt.timedelta(days=365 * 3)).isoformat()
    serie = [f for f in filas if f["d"] >= d3]
    if serie:
        b = serie[0]["fwd"]
        r["eps_idx"] = [[f["d"], round(f["fwd"] / b * 100, 1)] for f in serie]
    return r


def main():
    fs = leer("pe_factset.json", {})
    ms = leer("pe_msci.json", {})
    pre = leer("precios.json", {})
    cache = leer("utilidades_factset.json", {})
    previo = {}
    try:
        previo = json.load(open(SALIDA))
    except Exception:  # noqa: BLE001
        pass
    try:
        cache = factset_trimestral(cache)
        guardar("utilidades_factset.json", cache)
    except Exception as e:  # noqa: BLE001
        log("historia FactSet:", e)
    actual = None
    try:
        actual = factset_actual()
    except Exception as e:  # noqa: BLE001
        log("informe actual FactSet:", e)
    sp = {"eps_fwd_hist": eps_hist(fs, pre.get("SPX") or {})}
    def qkey(q):
        n, y = q.split()
        return (int(y), int(n[1]))
    if not actual and previo.get("sp500", {}).get("ultimo"):
        actual = previo["sp500"]["ultimo"]
    if actual:
        sp["ultimo"] = {k: v for k, v in actual.items() if k != "_frases"}
        log("FactSet último informe", actual.get("informe"), {k: actual.get(k) for k in ("trimestre", "reportado", "superan", "crec_esp", "crec_obs", "previa", "anual", "pe", "pe_tr")})
        if not actual.get("trimestre") and actual.get("_frases"):
            log("frases (para revisar el lector):\n  " + "\n  ".join(actual["_frases"][:6]))
    # Temporada: la que está en curso o, entre temporadas, la última completa (con la previa de la siguiente).
    if actual and actual.get("trimestre") and actual.get("crec_obs") is not None:
        sp["temporada"] = {k: v for k, v in actual.items() if k != "_frases"}
    elif cache:
        q = max(cache, key=qkey)
        sp["temporada"] = dict(cache[q], cerrada=True)
    if actual and actual.get("previa"):
        sp["previa"] = actual["previa"]
    if actual and actual.get("anual"):
        sp["anual"] = actual["anual"]
    sp["trimestres"] = [dict(q=k, **{c: v.get(c) for c in ("crec_esp", "crec_obs", "superan", "sorpresa", "informe", "final")})
                        for k, v in sorted(cache.items(), key=lambda kv: qkey(kv[0]))]
    reg = {}
    for app, clave, nombre, precio, mon in REGIONES:
        try:
            x = region(ms, pre, clave, precio)
        except Exception as e:  # noqa: BLE001
            log("región", app, e); x = None
        if app == "us":
            # EE.UU.: si aún no hay ficha MSCI USA, utilidades esperadas del S&P 500 (FactSet) para las revisiones
            h = sp["eps_fwd_hist"]
            if (not x or x.get("rev3m") is None) and len(h) > 14:
                ult = h[-1]
                def back(dias):
                    lim = (dt.date.fromisoformat(ult[0]) - dt.timedelta(days=dias)).isoformat()
                    c = [e for e in h if e[0] <= lim]
                    return c[-1] if c else None
                b3, b12 = back(91), back(365)
                x = x or {"fecha": ult[0]}
                x["rev3m"] = round((ult[1] / b3[1] - 1) * 100, 1) if b3 else None
                x["rev12m"] = round((ult[1] / b12[1] - 1) * 100, 1) if b12 else None
                nombre = "EE.UU. (S&P 500, FactSet)"
                if not x.get("eps_idx"):
                    d3 = (dt.date.fromisoformat(ult[0]) - dt.timedelta(days=365 * 3)).isoformat()
                    ser = [e for e in h if e[0] >= d3][::4]
                    if ser:
                        x["eps_idx"] = [[d, round(v / ser[0][1] * 100, 1)] for d, v in ser]
            a = sp.get("ultimo") or {}  # P/U de 12 meses y adelantado del mismo informe
            if x is not None and x.get("crec_esp") is None and a.get("pe_tr") and a.get("pe"):
                x["crec_esp"] = round((a["pe_tr"] / a["pe"] - 1) * 100, 1)
            # Observado: utilidades de 12 meses (S&P 500 ÷ P/U de 12 meses de FactSet) hoy frente a hace un año.
            spx = pre.get("SPX") or {}
            tr = sorted([(v["informe"], v["pe_tr"]) for v in cache.values() if v.get("pe_tr") and v.get("informe")] +
                        ([(a["informe"], a["pe_tr"])] if a.get("pe_tr") and a.get("informe") else []))
            if x is not None and x.get("crec_obs") is None and len(tr) >= 2:
                d1, p1 = tr[-1]
                b = dt.date.fromisoformat(d1) - dt.timedelta(days=365)
                c0 = [t for t in tr if abs((dt.date.fromisoformat(t[0]) - b).days) <= 60]
                if c0 and asof(spx, d1) and asof(spx, c0[0][0]):
                    d0, p0 = min(c0, key=lambda t: abs((dt.date.fromisoformat(t[0]) - b).days))
                    x["crec_obs"] = round(((asof(spx, d1) / p1) / (asof(spx, d0) / p0) - 1) * 100, 1)
                    f0 = asof(fs, d0) or {}
                    if f0.get("pe"):
                        x["esp_hace12"] = round((p0 / f0["pe"] - 1) * 100, 1)
                    x["fecha_hace12"], x["fecha_obs"] = d0, d1
        if x:
            x.update(nombre=nombre, moneda=mon)
            reg[app] = x
    out = {"v": 1, "generado": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "sp500": sp, "regiones": reg}
    with open(SALIDA, "w") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    log("regiones:", {k: {c: v.get(c) for c in ("fecha", "rev3m", "rev12m", "crec_esp", "crec_obs", "esp_hace12")} for k, v in reg.items()})
    log("trimestres:", [(t["q"], t["crec_esp"], t["crec_obs"]) for t in sp["trimestres"]])
    return 0


if __name__ == "__main__":
    sys.exit(main())
