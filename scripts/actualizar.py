"""Actualización diaria (y carga histórica) de los datos de Valoración.

Uso:
  python scripts/actualizar.py            # diario: trae lo reciente y rearma valoracion.json
  python scripts/actualizar.py --historia # además reconstruye 10 años (FactSet y fichas MSCI archivadas)
"""
import sys, json, os, re, time, datetime as dt, traceback
from concurrent.futures import ThreadPoolExecutor, as_completed
from comun import get, leer, guardar, fusionar, log, hoy, fecha, pdf_text, INICIO, RAIZ
import fuentes as F
import construir

HISTORIA = "--historia" in sys.argv
ESTADO = leer("estado.json", {})


def tarea(nombre):
    def deco(fn):
        def run():
            t0 = time.time()
            try:
                info = fn()
                ESTADO[nombre] = {"ok": hoy(), "info": info, "seg": round(time.time() - t0, 1)}
                log(f"✓ {nombre}", info)
            except Exception as e:  # noqa
                prev = ESTADO.get(nombre, {})
                prev.update({"error": f"{type(e).__name__}: {e}"[:300], "fecha_error": hoy()})
                ESTADO[nombre] = prev
                log(f"✗ {nombre}", e)
                traceback.print_exc()
        run.__name__ = nombre
        return run
    return deco


# ================================================================== precios
PRECIOS = {  # clave: (Eastmoney, CNBC)
    "SPX": ("100.SPX", ".SPX"), "EZU": ("107.EZU", "EZU"), "MCHI": ("105.MCHI", "MCHI"),
    "EEM": ("107.EEM", "EEM"), "DXY": ("100.UDI", ".DXY"), "ACWI": ("105.ACWI", "ACWI"),
    "SX5E": ("100.SX5E", ".STOXX50E"), "COLCAP": (None, ".COLCAP"), "EMXC": ("105.EMXC", "EMXC"),
}


@tarea("precios")
def precios():
    pre = leer("precios.json", {})
    info = {}
    for k, (em, cn) in PRECIOS.items():
        s, fuente = {}, None
        for nombre, fn, sym in (("eastmoney", F.eastmoney_kline, em), ("cnbc", F.cnbc_bars, cn)):
            if not sym:
                continue
            try:
                s = fn(sym)
                if len(s) > 100:
                    fuente = nombre
                    break
            except Exception as e:  # noqa
                log("precio", k, nombre, e)
            time.sleep(1)
        if fuente:
            pre[k] = fusionar(pre.get(k), s)
        info[k] = (max(pre[k]) if pre.get(k) else None, fuente)
    if not any(v[1] for v in info.values()):
        raise RuntimeError("ninguna fuente de precios respondió")
    guardar("precios.json", pre)
    return info


# ================================================================== bonos
EM_BONOS = {"CN": "CN10Y-CN", "IN": "IN10Y-IN", "KR": "KR10Y-KR", "BR": "BR10Y-BR", "ZA": "ZA10Y-ZA",
            "MX": "MX10Y-MX", "ID": "ID10Y-ID", "TW": "TW10Y-TW", "CL": "CL10Y-CL", "TH": "TH10Y-TH"}


@tarea("bonos")
def bonos():
    bon = leer("bonos.json", {})
    y0 = int(INICIO[:4])
    anios = range(y0, dt.date.today().year + 1) if (HISTORIA or not bon.get("us")) else [dt.date.today().year]
    bon["us"] = fusionar(bon.get("us"), F.treasury_10y(anios))
    bon["de"] = fusionar(bon.get("de"), F.bundesbank_10y())
    try:
        cn = F.eastmoney_bonos(paginas=8 if (HISTORIA or not bon.get("cn")) else 1)
    except Exception:
        cn = F.cnbc_bars("CN10Y-CN")
    bon["cn"] = fusionar(bon.get("cn"), cn)
    for c, sym in EM_BONOS.items():
        try:
            s = F.cnbc_bars(sym)
            if s:
                bon["em_" + c] = fusionar(bon.get("em_" + c), s)
        except Exception as e:  # noqa
            log("bono EM", c, e)
    # India (y Taiwán si aparece) no tienen historia pública diaria: se guarda la cotización de cada día
    try:
        q = F.cnbc_ultimo([EM_BONOS[c] for c in ("IN", "TW")])
        for c in ("IN", "TW"):
            if EM_BONOS[c] in q:
                d, v = q[EM_BONOS[c]]
                if d:
                    bon["em_" + c] = fusionar(bon.get("em_" + c), {d: v})
    except Exception as e:  # noqa
        log("cotización bonos", e)
    guardar("bonos.json", bon)
    return {k: max(v) if v else None for k, v in bon.items() if isinstance(v, dict)}


@tarea("tes")
def tes():
    bon = leer("bonos.json", {})
    s, i = F.tes_10y(historia=HISTORIA or not bon.get("co"), id_guardado=bon.get("_tes_id"))
    if s:
        bon["co"] = fusionar(bon.get("co"), s)
        bon["_tes_id"] = i
        guardar("bonos.json", bon)
    else:
        raise RuntimeError("TES: SUAMECA no devolvió la serie")
    # v5.3 (23-dic-2026): resto de la curva cero cupón del BanRep. TES en pesos a 1 y 5 años y en UVR (tasa real) a
    # 1, 5 y 10 años; con pesos − UVR se obtiene la inflación implícita (breakeven) de Colombia.
    for k, sid in F.TES_CURVA.items():
        try:
            c = F.suameca_serie(sid)
            if len(c) > 100:
                bon[k] = fusionar(bon.get(k), {d: v for d, v in c.items() if d >= F.INICIO})
        except Exception as e:  # noqa
            log("TES curva", k, sid, e)
    guardar("bonos.json", bon)
    try:
        t, j = F.tpm(bon.get("_tpm_id"))
        if t:
            bon["tpm"] = fusionar(bon.get("tpm"), t); bon["_tpm_id"] = j
            guardar("bonos.json", bon)
    except Exception as e:  # noqa
        log("TPM", e)
    return {"co": max(bon["co"]), "n": len(bon["co"]), "id": i, "tpm": max(bon["tpm"]) if bon.get("tpm") else None}


# ================================================================== monedas e IPC
ECB_MONEDAS = ["USD", "CNY", "JPY", "GBP", "CAD", "SEK", "CHF", "INR", "KRW", "BRL", "ZAR", "MXN", "IDR", "THB", "MYR", "PLN", "TRY", "HUF", "CZK"]


@tarea("monedas")
def monedas():
    fx = leer("monedas.json", {})
    vacio = not fx.get("ecb")
    ini = INICIO if (HISTORIA or vacio) else (dt.date.today() - dt.timedelta(days=40)).isoformat()
    nuevo = F.ecb(ECB_MONEDAS, ini)
    fx.setdefault("ecb", {})
    faltan = [m for m in ECB_MONEDAS if m not in fx["ecb"]]          # monedas nuevas: con toda su historia
    if faltan and not vacio:
        try:
            nuevo.update(F.ecb(faltan, INICIO))
        except Exception as e:  # noqa
            log("BCE monedas nuevas", faltan, e)
    for m, s in nuevo.items():
        fx["ecb"][m] = fusionar(fx["ecb"].get(m), s)
    fx["trm"] = fusionar(fx.get("trm"), F.trm(INICIO if (HISTORIA or not fx.get("trm")) else ini))
    try:
        twd = F.cnbc_bars("TWD=")              # dólar taiwanés por USD (no está en el BCE)
        if len(twd) > 100:
            fx["twd"] = fusionar(fx.get("twd"), twd)
    except Exception as e:  # noqa
        log("TWD", e)
    guardar("monedas.json", fx)
    return {"USD": max(fx["ecb"]["USD"]), "trm": max(fx["trm"])}


@tarea("ipc")
def ipc():
    areas = "US+XM+CN+CO+JP+GB+CA+SE+CH+IN+KR+BR+ZA+MX+ID+TW+SA"
    s = F.bis("WS_LONG_CPI", f"M.{areas}.628", "2014-01")
    if len(s) >= 10:
        guardar("ipc.json", s)
    return {a: max(v) for a, v in s.items()}


# ================================================================== FactSet (EE.UU.)
def viernes(desde, hasta):
    d = desde + dt.timedelta(days=(4 - desde.weekday()) % 7)
    while d <= hasta:
        yield d
        d += dt.timedelta(days=7)


@tarea("factset")
def factset():
    fs = leer("pe_factset.json", {})
    hoy_ = dt.date.today()
    sin = set(fs.pop("_sin", []))              # viernes ya buscados sin informe (no se repiten)
    if HISTORIA or not fs:
        inicio = dt.date(2016, 6, 1)
    else:
        inicio = fecha(max(k for k in fs if not k.startswith("_"))) + dt.timedelta(days=1)
    pend = [d for d in viernes(inicio, hoy_)
            if d.isoformat() not in fs and (d - dt.timedelta(days=1)).isoformat() not in fs
            and d.isoformat() not in sin]
    def una(d):
        for dia in (d, d - dt.timedelta(days=1)):
            u, x = F.factset_informe(dia)
            if x and x.get("pe"):
                return dia.isoformat(), dict(x, url=u)
        return None, None
    nuevos = 0
    with ThreadPoolExecutor(3) as ex:
        for f in as_completed([ex.submit(una, d) for d in pend]):
            k, x = f.result()
            if k:
                fs[k] = x; nuevos += 1
    for d in pend:
        if d.isoformat() not in fs and (d - dt.timedelta(days=1)).isoformat() not in fs and (hoy_ - d).days > 10:
            sin.add(d.isoformat())
    # informes antiguos que solo están en el Internet Archive
    if HISTORIA:
        nuevos += factset_archivo(fs)
    ult = max((k for k in fs if not k.startswith("_")), default=None)
    n = len(fs)
    fs["_sin"] = sorted(sin)
    guardar("pe_factset.json", dict(sorted(fs.items())))
    return {"ultimo": ult, "n": n, "nuevos": nuevos, "sin_informe": len(sin)}


def factset_archivo(fs):
    n = 0
    for pref in ("insight.factset.com/hubfs/Resources%20Section/Research%20Desk/Earnings%20Insight/",
                 "factset.com/websitefiles/PDFs/earningsinsight/"):
        q = ("http://web.archive.org/cdx/search/cdx?url=" + pref + "&matchType=prefix&fl=timestamp,original"
             "&filter=statuscode:200&from=2016&to=2019&collapse=urlkey&output=json&limit=5000")
        try:
            rows = get(q, timeout=(10, 120)).json()[1:]
        except Exception as e:  # noqa
            log("CDX FactSet", e); continue
        for ts, url in rows:
            m = re.search(r"nsight2?_(\d{2})(\d{2})(\d{2})(?:[Aa])?\.pdf", url) or \
                re.search(r"nsight_(\d{1,2})\.(\d{1,2})\.(\d{2})", url)
            if not m:
                continue
            try:
                d = dt.date(2000 + int(m.group(3)), int(m.group(1)), int(m.group(2)))
            except ValueError:
                continue
            if d.isoformat() in fs or d < dt.date(2016, 6, 1):
                continue
            try:
                r = get(f"https://web.archive.org/web/{ts}id_/{url}", timeout=(10, 90), tries=2)
                if r.content[:4] == b"%PDF":
                    x = F.factset_parse(pdf_text(r.content, 10))
                    if x.get("pe"):
                        fs[d.isoformat()] = dict(x, url="wayback:" + url); n += 1
            except Exception as e:  # noqa
                log("Wayback FactSet", url, e)
            time.sleep(1)
    return n


# ================================================================== fichas MSCI
MSCI_ACTUAL = {
    "ez": ["7395c222-b136-4372-baa7-a4480d7d003c", "255599/msci-emu-index-net.pdf"],
    "cn": ["e67c4c7b-b016-4e59-a460-b42574cde2e6", "255599/msci-china-index-usd-net.pdf"],
    "em": ["c0db0a48-01f2-4ba9-ad01-226fd5678111", "255599/msci-emerging-markets-index-usd-net.pdf"],
    "co": ["6386f1c9-ab47-4185-8196-4f0d0ab3d3cc"],
    "acwi": ["255599/msci-acwi-net.pdf", "a71b65b5-d0ea-4b5c-a709-24b1213bc3c5"],
    "emx": ["b2a52d3e-fda2-a11a-4be6-c92fbf1f74c0", "255599/msci-emerging-markets-ex-china-index-usd-net.pdf"],
    # v5.3 (23-dic-2026): Latinoamérica y Asia sin China (regiones nuevas de la app y bloques de Portafolio)
    "la": ["255599/msci-emerging-markets-latin-america-index-usd-net.pdf"],
    "as": ["255599/msci-emerging-markets-asia-ex-china-index-usd-net.pdf"],
    "us": ["67a768a1-71d0-4bd0-8d7e-f7b53e8d0d9f", "543ede35-09f9-4fa7-84ad-74e6750b2a42",
           "1e6851ab-03b8-4504-b9f3-b8cb91509ede", "255599/msci-usa-index-gross.pdf"],
}
ALIAS = {
    "ez": {"MSCI EMU", "MSCI EMU (USD)", "MSCI EMU (Local)", "MSCI EMU (EUR)"},
    "cn": {"MSCI China"},
    "em": {"MSCI Emerging Markets", "MSCI EM"},
    "co": {"MSCI Colombia"},
    "acwi": {"MSCI ACWI"},
    "emx": {"MSCI Emerging Markets ex China", "MSCI Emerging Markets Ex China", "MSCI EM ex China"},
    "us": {"MSCI USA"},
    "la": {"MSCI EM Latin America", "MSCI Emerging Markets Latin America"},
    "as": {"MSCI EM Asia ex China", "MSCI Emerging Markets Asia ex China"},
}
from fuentes_msci import MSCI_ARCHIVO  # noqa: E402  (UUID de fichas que traen cada índice)


def registrar(ms, parsed, fuente):
    """Guarda el P/U adelantado («pef») y, desde dic-2026, también el P/U de los últimos 12 meses («pe»), que con el
    precio da las utilidades observadas (módulo Utilidades)."""
    nuevos = 0
    for r, alias in ALIAS.items():
        fila = F.msci_fila(parsed, alias)
        v = fila and fila.get("pef")
        if v:
            pe = fila.get("pe")
            cur = ms.setdefault(r, {}).get(parsed["fecha"])
            if cur is None:
                ms[r][parsed["fecha"]] = {"pef": v, "pe": pe, "fuente": fuente}; nuevos += 1
            else:
                if cur.get("pe") is None and pe:
                    cur["pe"] = pe; nuevos += 1
                if abs(cur["pef"] - v) > 0.02:
                    ms.setdefault("_conflictos", []).append([r, parsed["fecha"], cur["pef"], v, fuente])
    return nuevos


@tarea("msci")
def msci():
    ms = leer("pe_msci.json", {})
    nuevos = 0
    for r, docs in MSCI_ACTUAL.items():
        for doc in docs:
            try:
                rr = get("https://www.msci.com/documents/10199/" + doc, timeout=(10, 60))
                if rr.content[:4] != b"%PDF":
                    continue
                p = F.msci_parse(pdf_text(rr.content, 2))
                if p:
                    log("ficha", r, doc[:8], p["fecha"], p.get("titulo"), p.get("nombres"), [f["pef"] for f in p["filas"]])
                    nuevos += registrar(ms, p, doc[:8])
                    if p.get("titulo") in ALIAS[r] or (p.get("nombres") and p["nombres"][0] in ALIAS[r]):
                        meta = ms.setdefault("_meta", {})
                        if not meta.get(r) or meta[r]["fecha"] <= p["fecha"]:
                            meta[r] = {"fecha": p["fecha"], "mcap": p.get("mcap"), "paises": p.get("paises")}
                    break
            except Exception as e:  # noqa
                log("MSCI", doc, e)
    if HISTORIA:
        nuevos += msci_archivo(ms)
    ms["_conflictos"] = ms.get("_conflictos", [])[-200:]
    guardar("pe_msci.json", ms)
    return {r: (max(ms[r]), len(ms[r])) for r in ALIAS if ms.get(r)} | {"nuevos": nuevos, "meta": ms.get("_meta")}


def kid(uid):
    """Identificador corto de una ficha: el UUID (8 caracteres) o el nombre del archivo si la dirección es por nombre."""
    return uid.split("/")[-1][:30] if "/" in uid else uid[:8]


def msci_archivo(ms, clave="_capturas", desde=None, grupos=None):
    """Recorre las capturas mensuales del Internet Archive de cada ficha y guarda todos los P/U
    adelantados que encuentre (del índice propio y de los comparadores). Con clave="_capturas_pe" vuelve a leer las
    capturas (desde el año indicado) para completar el P/U de los últimos 12 meses."""
    hechos = set(ms.get(clave, []))
    tareas = []
    for grupo, uids in MSCI_ARCHIVO.items():
        if grupos and grupo not in grupos:
            continue
        for uid in uids:
            for host in ("msci.com", "support.msci.com"):
                q = ("http://web.archive.org/cdx/search/cdx?url=" + host + "/documents/10199/" + uid +
                     "&fl=timestamp,original,mimetype&filter=statuscode:200&collapse=timestamp:6&output=json")
                try:
                    rows = get(q, timeout=(10, 90)).json()[1:]
                except Exception as e:  # noqa
                    log("CDX", uid, e); rows = []
                for ts, orig, mime in rows:
                    key = kid(uid) + ":" + ts[:6]
                    if desde and ts[:4] < desde:
                        continue
                    if key not in hechos and ("pdf" in mime or mime in ("unk", "application/octet-stream")):
                        tareas.append((ts, orig, uid))
                time.sleep(1)
    log("capturas MSCI por leer:", len(tareas))
    nuevos = 0
    def leer_cap(t):
        ts, orig, uid = t
        r = get(f"https://web.archive.org/web/{ts}id_/{orig}", timeout=(10, 90), tries=2, pausa=5)
        if r.content[:4] != b"%PDF":
            return None
        return F.msci_parse(pdf_text(r.content, 2)), uid, ts
    with ThreadPoolExecutor(3) as ex:
        futs = [ex.submit(leer_cap, t) for t in tareas]
        for i, f in enumerate(as_completed(futs)):
            try:
                res = f.result()
            except Exception as e:  # noqa
                continue
            if res and res[0]:
                nuevos += registrar(ms, res[0], "wb:" + kid(res[1]))
                hechos.add(kid(res[1]) + ":" + res[2][:6])
            if i % 40 == 0:
                log(f"  {i}/{len(tareas)} capturas, {nuevos} datos nuevos")
                ms[clave] = sorted(hechos)
                guardar("pe_msci.json", ms)          # avance parcial por si el proceso se corta
    ms[clave] = sorted(hechos)
    return nuevos


@tarea("colcap")
def colcap():
    pc = leer("pe_colcap.json", {})
    pre = leer("precios.json", {})
    trm = leer("monedas.json", {}).get("trm", {})
    x = F.colcap_estimados(trm[max(trm)] if trm else None)
    if not x:
        raise RuntimeError("sin estimados")
    d = max(pre.get("COLCAP", {hoy(): 0}))             # fecha del último cierre del COLCAP
    filas = x.pop("filas")
    pc[d] = x
    pc["_ultimo"] = {"fecha": d, "filas": filas}
    guardar("pe_colcap.json", dict(sorted(pc.items())))
    return {"fecha": d, **x}


@tarea("sen")
def sen():
    import zoneinfo
    ahora = dt.datetime.now(zoneinfo.ZoneInfo("America/Bogota"))
    if ahora.weekday() >= 5 or ahora.hour < 13:
        return {"omitido": "solo días hábiles después de las 13:00"}
    x = F.sen_conh()
    s = leer("sen.json", {})
    if x["fecha"] and x["bonos"]:
        s[x["fecha"]] = {"bonos": x["bonos"]}
        guardar("sen.json", dict(sorted(s.items())[-400:]))
    elif x.get("html"):
        with open(os.path.join(RAIZ, "datos", "crudos", "sen_muestra.html"), "w") as fh:
            fh.write(x["html"])
    return {"fecha": x["fecha"], "bonos": len(x["bonos"])}


@tarea("largos")
def largos():
    import rendimientos as R
    return R.descargar(HISTORIA)


@tarea("rendimientos")
def rendimientos():
    import rendimientos as R
    try:
        with open(os.path.join(RAIZ, "datos", "valoracion.json")) as fh:
            pesos = json.load(fh).get("pesos_emx") or {}
    except Exception:  # noqa
        pesos = {}
    return R.construir_rendimientos(pesos or {"BR": 4.9, "IN": 14.7, "ZA": 3.8, "KR": 24.6, "TW": 36.1})


@tarea("wirp")
def wirp_t():
    import wirp
    return wirp.construir_wirp()


@tarea("calendario")
def calendario_t():
    import calendario
    return calendario.construir_calendario()


def main():
    log("Inicio", "historia" if HISTORIA else "diario")
    for fn in (precios, bonos, tes, monedas, ipc, factset, msci, colcap, sen, largos):
        fn()
    try:
        construir.construir()
        ESTADO["construir"] = {"ok": hoy()}
    except Exception as e:  # noqa
        traceback.print_exc()
        ESTADO["construir"] = {"error": str(e)[:300], "fecha_error": hoy()}
    rendimientos()
    wirp_t()
    calendario_t()
    ESTADO["_corrida"] = dt.datetime.utcnow().isoformat(timespec="seconds") + "Z"
    with open(os.path.join(RAIZ, "datos", "estado.json"), "w") as fh:
        json.dump(ESTADO, fh, ensure_ascii=False, indent=1)
    guardar("estado.json", ESTADO)


if __name__ == "__main__":
    if "--msci-pe" in sys.argv:          # una vez: P/U de los últimos 12 meses en las capturas desde 2022 (Utilidades)
        ms = leer("pe_msci.json", {})
        n = msci_archivo(ms, clave="_capturas_pe", desde="2022")
        guardar("pe_msci.json", ms)
        log("P/U de 12 meses completados:", n)
    elif "--msci-em-reg" in sys.argv:    # una vez: historia de las fichas de Latam y Asia sin China (23-dic-2026)
        ms = leer("pe_msci.json", {})
        n = msci_archivo(ms, clave="_capturas", desde="2016", grupos=["EM_REG"])
        guardar("pe_msci.json", ms)
        log("Latam / Asia sin China: datos nuevos", n, "· fechas", len(ms.get("la", {})), len(ms.get("as", {})))
        main()
    elif "--msci-usa" in sys.argv:       # una vez: historia de las fichas MSCI USA (encontradas el 15-dic-2026)
        ms = leer("pe_msci.json", {})
        n = msci_archivo(ms, clave="_capturas", desde="2019", grupos=["USA"])
        guardar("pe_msci.json", ms)
        log("MSCI USA: datos nuevos", n, "· fechas", len(ms.get("us", {})))
    else:
        main()
