"""Composición de los fondos de pensiones obligatorias y de cesantías (28-dic-2026, pedido de Leonardo para Mi patrimonio).

Fuente: Superintendencia Financiera de Colombia, «Portafolio de inversión consolidada» (archivo mensual por tipo de fondo,
con cada AFP y el total del sistema). Se toma el último mes publicado de cada tipo de fondo y se resume en grupos que la
app lleva a sus 16 bloques:
  co_caja  liquidez en pesos (depósitos, carteras colectivas, simultáneas)
  co_rf1   renta fija local de corto plazo (CDT y papeles)
  co_rf5   renta fija local privada (bonos)
  co_tes   deuda pública colombiana (TES y deuda externa de la Nación)
  co_rv    acciones y fondos de capital privado locales
  ext_rv   inversiones en el exterior de renta variable (fondos, ETF, acciones, capital privado)
  ext_rf   inversiones en el exterior de renta fija
  usd_caja depósitos en moneda extranjera
y la cobertura cambiaria (porcentaje cubierto de la inversión en moneda extranjera, hoja COBERTURAS).

Uso: python scripts/fondos_afp.py [--diag]  →  datos/fondos_afp.json (con --diag imprime la clasificación fila por fila).
"""
import io, json, os, re, sys, unicodedata, datetime as dt
import pandas as pd
from comun import get, log, RAIZ

BASE = "https://www.superfinanciera.gov.co"
PAGS = {"obl": BASE + "/jsp/9118", "ces": BASE + "/jsp/9116"}
FONDOS = {  # id de la app: (página, patrón de la sección)
    "obl_con": ("obl", r"obligatorias\s*-\s*conservador"),
    "obl_mod": ("obl", r"obligatorias\s*-\s*moderado"),
    "obl_may": ("obl", r"obligatorias\s*-\s*mayor riesgo"),
    "obl_rp": ("obl", r"retiro programado"),
    "ces_lp": ("ces", r"largo plazo a.o (\d{4})"),
    "ces_cp": ("ces", r"corto plazo a.o (\d{4})"),
}
MESES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
DIAG = "--diag" in sys.argv


def norm(s):
    s = unicodedata.normalize("NFD", str(s)).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", s.replace("&nbsp;", " ")).strip()


def enlaces(html):
    """[(sección, mes, url)] en el orden de la página."""
    html = re.sub(r"&([a-z])(acute|tilde);", lambda m: m.group(1), html)
    res, sec = [], ""
    for m in re.finditer(r"(Portafolio[^<]{0,160})|<a[^>]+href=\"([^\"]+)\"[^>]*>([^<]{0,40})</a>", html):
        if m.group(1):
            sec = norm(m.group(1))
        elif m.group(2) and "idFile" in m.group(2):
            res.append((sec, norm(m.group(3)), m.group(2).replace("&amp;", "&")))
    return res


def ultimo(links, patron):
    """El último mes publicado de la sección (año del encabezado de la página o el actual)."""
    cand = [(s, m, u) for s, m, u in links if re.search(patron, s) and m in MESES]
    if not cand:
        return None
    s, m, u = max(cand, key=lambda x: MESES.index(x[1]))
    return s, m, (u if u.startswith("http") else BASE + u)


def grupo(path, fondo):
    """Grupo de la app para una fila del portafolio (ruta = modalidad / clase / clasificación / tipo de título)."""
    p = norm(path)
    ext = bool(re.search(r"del exterior|extranjer|exterior|internacional|fondos de indice|fondos mutuos", p)) and not re.search(r"deuda publica externa emitid|nacion", p)
    rv = bool(re.search(r"accion|participativ|capital privado|fondos? de indice|fondos? mutuos|fondos? bursatil|etf|commodit|inmobiliar|mixt", p))
    if re.search(r"derivad|forward|swap|futuro|opcion", p):
        return None
    if re.search(r"depositos a la vista|cuentas de ahorro|cuentas corrientes", p):
        return "usd_caja" if ext or re.search(r"moneda extranjera", p) else "co_caja"
    if ext:
        if re.search(r"deuda|bono|renta fija|tesoro|titulos de|notas", p) and not rv:
            return "ext_rf"
        return "ext_rv"
    if re.search(r"carteras colectivas|fondos de inversion colectiva|simultane|repo|operaciones de liquidez", p) and not re.search(r"capital privado", p):
        return "co_caja"
    if rv:
        return "co_rv"
    if re.search(r"tesoreria|deuda publica|nacion|bonos pensionales|reduccion de deuda", p):
        return "co_rf1" if fondo == "ces_cp" else "co_tes"
    if re.search(r"certificados de deposito|aceptaciones|papeles comerciales|pagares|facturas|cdt", p):
        return "co_rf1"
    return "co_rf1" if fondo == "ces_cp" else "co_rf5"


def leer(b, fondo):
    xs = pd.read_excel(io.BytesIO(b), sheet_name=None, header=None)
    hoja = next((v for k, v in xs.items() if norm(k).startswith("portafolio de inversion")), None)
    if hoja is None:
        raise ValueError("sin hoja PORTAFOLIO DE INVERSION")
    fecha = None
    for i in range(6):
        t = norm(hoja.iloc[i, 0])
        m = re.search(r"(\w+) (\d{1,2}) de (\d{4})", t)
        if m and m.group(1) in MESES:
            fecha = f"{m.group(3)}-{MESES.index(m.group(1)) + 1:02d}-{int(m.group(2)):02d}"
    fila_afp = next(i for i in range(12) if any("porvenir" in norm(x) for x in hoja.iloc[i].tolist()))
    afps = {}
    for j, x in enumerate(hoja.iloc[fila_afp].tolist()):
        n = norm(x)
        if n and n != "nan":
            afps[n] = j  # la columna «Valor»; el % está en j + 1
    col = {"porvenir": next(j for n, j in afps.items() if "porvenir" in n), "total": next(j for n, j in afps.items() if "total" in n)}
    nlab = min(afps.values())
    acum = {k: {} for k in col}
    carry = [""] * nlab
    filas = []
    for i in range(fila_afp + 2, len(hoja)):
        r = hoja.iloc[i].tolist()
        labs = [("" if str(x) == "nan" else str(x).strip()) for x in r[:nlab]]
        if not any(labs):
            continue
        if any(norm(x).startswith("total") for x in labs) or any(norm(x).startswith("fuente") for x in labs):
            continue
        # Las celdas combinadas llegan vacías: se completa con la etiqueta de arriba; la primera no vacía desde la
        # derecha es el tipo de título y las de su izquierda se heredan.
        k = max(j for j, x in enumerate(labs) if x)
        nombres = [x for x in labs if x]
        # las etiquetas se corren a la derecha cuando faltan columnas: el último nombre es el tipo de título
        nuevo = carry[:]
        for j in range(nlab):
            if labs[j]:
                nuevo[j] = labs[j]
                for jj in range(j + 1, nlab):
                    nuevo[jj] = ""
        if len(nombres) == 1 and k < nlab - 1:
            nuevo = carry[:-1] + [nombres[0]]
        carry = nuevo
        ruta = " / ".join(x for x in carry if x)
        g = grupo(ruta, fondo)
        for a, j in col.items():
            try:
                v = float(r[j + 1])
            except (TypeError, ValueError):
                v = 0.0
            if g and v:
                acum[a][g] = acum[a].get(g, 0.0) + v
        if DIAG:
            filas.append((ruta[-120:], g, r[col["total"] + 1]))
    # cobertura
    cob = {}
    hc = next((v for k, v in xs.items() if norm(k).startswith("cobertura")), None)
    if hc is not None:
        fa = next(i for i in range(12) if any("porvenir" in norm(x) for x in hc.iloc[i].tolist()))
        cols = {norm(x): j for j, x in enumerate(hc.iloc[fa].tolist()) if norm(x) and norm(x) != "nan"}
        for i in range(fa + 1, len(hc)):
            t = norm(hc.iloc[i, 0])
            if t.startswith("porcentaje cubierto"):
                for a, n in (("porvenir", "porvenir"), ("total", "total")):
                    j = next((jj for nn, jj in cols.items() if n in nn), None)
                    try:
                        cob[a] = float(hc.iloc[i, j])
                    except (TypeError, ValueError):
                        pass
    out = {}
    for a in col:
        s = sum(acum[a].values()) or 1.0
        out[a] = {g: round(v / s, 4) for g, v in sorted(acum[a].items()) if v / s >= 0.0005}
        if a in cob:
            out[a]["h"] = round(cob[a], 3)
    return fecha, out, filas


def main():
    pags = {}
    for k, u in PAGS.items():
        r = get(u, timeout=(15, 90))
        pags[k] = enlaces(r.text)
        log(k, len(pags[k]), "enlaces")
    res = {}
    for fid, (pg, patron) in FONDOS.items():
        u = ultimo(pags[pg], patron)
        if not u:
            log(fid, "sin enlace"); continue
        sec, mes, url = u
        try:
            b = get(url, timeout=(15, 120)).content
            fecha, comp, filas = leer(b, fid)
        except Exception as e:  # noqa
            log(fid, "error", e); continue
        res[fid] = {"fecha": fecha, "industria": comp["total"], "porvenir": comp["porvenir"]}
        log(fid, fecha, "industria", comp["total"], "porvenir", comp["porvenir"])
        if DIAG:
            for ruta, g, v in filas:
                try:
                    v = float(v)
                except (TypeError, ValueError):
                    v = 0
                if v:
                    print(f"   {fid} {g or '—':8} {v * 100:6.2f} % {ruta}")
    if not res:
        raise SystemExit("sin datos")
    destino = os.path.join(RAIZ, "datos", "fondos_afp.json")
    previo = {}
    if os.path.exists(destino):
        with open(destino) as fh:
            previo = json.load(fh).get("fondos", {})
    previo.update(res)
    with open(destino, "w") as fh:
        json.dump({"generado": dt.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"),
                   "fuente": "Superintendencia Financiera de Colombia: portafolio de inversión consolidada de los fondos de pensiones obligatorias y de cesantías (último mes publicado)",
                   "fondos": previo}, fh, ensure_ascii=False, separators=(",", ":"))
    if DIAG:
        os.makedirs(os.path.join(RAIZ, "diagnostico"), exist_ok=True)


if __name__ == "__main__":
    main()
