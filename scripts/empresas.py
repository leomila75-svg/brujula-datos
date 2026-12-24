"""Utilidades por sector y por acción (módulo Utilidades de la app, 15-dic-2026).

Para las mayores empresas de cada región (lista abajo; se toma de los principales componentes de los índices MSCI)
lee de Yahoo Finance, en una sola consulta por empresa: sector, capitalización, utilidades por acción (UPA) de los
últimos 12 meses y esperadas, los últimos cuatro trimestres (UPA esperada frente a observada y sorpresa), el
crecimiento observado del último trimestre frente al mismo trimestre del año anterior, el crecimiento esperado del año
fiscal en curso y del siguiente (consenso de analistas), la revisión de las UPA esperadas en 90 días y la próxima fecha
de resultados.

Agregados por sector y por región: promedios ponderados por capitalización en dólares de las empresas cubiertas (se
excluyen los crecimientos de más de ±150 %, que suelen venir de utilidades cercanas a cero). Global = todas las
empresas de las cinco regiones. Salida: datos/utilidades_empresas.json. Si una empresa falla hoy, se conserva su
último dato (con su fecha).
"""
import datetime as dt
import json
import os
import sys
import time

from comun import leer, log, RAIZ

SALIDA = os.path.join(RAIZ, "datos", "utilidades_empresas.json")

EMPRESAS = {
    "us": ["NVDA", "AAPL", "MSFT", "AMZN", "GOOGL", "META", "AVGO", "TSLA", "BRK-B", "JPM", "LLY", "V", "ORCL", "WMT",
           "MA", "XOM", "NFLX", "COST", "JNJ", "HD", "PG", "ABBV", "BAC", "UNH", "AMD", "PLTR", "CSCO", "KO", "GE", "CVX",
           "IBM", "MU", "CAT", "RTX", "LIN", "NEE", "SO", "PLD", "AMT", "SHW"],
    "eu": ["ASML.AS", "SAP.DE", "SIE.DE", "MC.PA", "ALV.DE", "SAN.MC", "TTE.PA", "SU.PA", "AIR.PA", "OR.PA", "DTE.DE",
           "IBE.MC", "RMS.PA", "SAF.PA", "BNP.PA", "UCG.MI", "ISP.MI", "ENEL.MI", "RHM.DE", "MUV2.DE", "CS.PA", "SAN.PA",
           "INGA.AS", "BBVA.MC", "ITX.MC", "EL.PA", "PRX.AS", "DB1.DE", "ADYEN.AS", "BAS.DE", "ENI.MI", "AI.PA", "DG.PA",
           "VNA.DE"],
    "cn": ["0700.HK", "9988.HK", "3690.HK", "1810.HK", "0939.HK", "1398.HK", "PDD", "9618.HK", "1211.HK", "9999.HK",
           "3988.HK", "2318.HK", "9888.HK", "0941.HK", "0883.HK", "1288.HK", "9961.HK", "2899.HK", "0857.HK",
           "600519.SS", "300750.SZ", "2015.HK", "0386.HK", "2628.HK", "0688.HK", "0836.HK", "600900.SS", "1088.HK",
           "0981.HK", "2269.HK", "1093.HK"],
    "em": ["2330.TW", "005930.KS", "000660.KS", "RELIANCE.NS", "HDFCBANK.NS", "ICICIBANK.NS", "INFY.NS", "TCS.NS",
           "BHARTIARTL.NS", "2317.TW", "2454.TW", "2222.SR", "1120.SR", "NPN.JO", "ITUB4.SA", "PETR4.SA", "VALE3.SA",
           "WALMEX.MX", "GFNORTEO.MX", "005380.KS", "LT.NS", "SBIN.NS", "2308.TW", "035420.KS", "AMXB.MX",
           "FEMSAUBD.MX", "NTPC.NS", "SUNPHARMA.NS", "2382.TW", "BBAS3.SA", "ULTRACEMCO.NS", "7010.SR", "SBK.JO",
           "DLF.NS"],
    "colombia": ["EC", "CIB", "AVAL", "ISA.CL", "GEB.CL", "GRUPOARGOS.CL", "GRUPOSURA.CL", "CEMARGOS.CL", "CELSIA.CL",
                 "PFDAVVNDA.CL", "CORFICOLCF.CL", "MINEROS.CL", "PROMIGAS.CL", "BOGOTA.CL"],
}
SECTOR = {
    "Technology": "Tecnología", "Communication Services": "Comunicaciones", "Consumer Cyclical": "Consumo discrecional",
    "Consumer Defensive": "Consumo básico", "Financial Services": "Financiero", "Healthcare": "Salud",
    "Industrials": "Industrial", "Energy": "Energía", "Basic Materials": "Materiales", "Real Estate": "Inmobiliario",
    "Utilities": "Servicios públicos",
}
MODULOS = "price,summaryProfile,summaryDetail,defaultKeyStatistics,financialData,earningsHistory,earningsTrend,calendarEvents"
LIM = 150.0  # % — crecimientos por encima de esto (en valor absoluto) no entran en los promedios


def raw(x):
    if isinstance(x, dict):
        x = x.get("raw")
    return x if isinstance(x, (int, float)) and x == x else None


def pct(x, nd=1):
    return None if x is None else round(x * 100, nd)


class Yahoo:
    def __init__(self):
        from yfinance.data import YfData
        self.d = YfData()

    def json(self, url, params=None):
        for intento in range(4):
            try:
                return self.d.get_raw_json(url, params=params)
            except Exception as e:  # noqa: BLE001
                txt = str(e)
                if "404" in txt:
                    raise
                time.sleep(4 * (intento + 1) + (20 if "429" in txt else 0))
                err = e
        raise err  # noqa: F821

    def resumen(self, sym):
        j = self.json(f"https://query2.finance.yahoo.com/v10/finance/quoteSummary/{sym}",
                      {"modules": MODULOS, "formatted": "false", "corsDomain": "finance.yahoo.com"})
        r = (j.get("quoteSummary") or {}).get("result") or []
        return r[0] if r else None

    def fx(self, cur):
        """Dólares por unidad de la moneda (GBp y ZAc en centavos)."""
        if not cur or cur == "USD":
            return 1.0
        div = 1.0
        if cur in ("GBp", "ZAc", "ILA"):
            div, cur = 100.0, {"GBp": "GBP", "ZAc": "ZAR", "ILA": "ILS"}[cur]
        j = self.json(f"https://query1.finance.yahoo.com/v8/finance/chart/{cur}USD=X", {"range": "5d", "interval": "1d"})
        p = j["chart"]["result"][0]["meta"].get("regularMarketPrice")
        return p / div if p else None


def ficha(y, sym):
    r = y.resumen(sym)
    if not r:
        return None
    pr, sp, sd = r.get("price") or {}, r.get("summaryProfile") or {}, r.get("summaryDetail") or {}
    ks, fd = r.get("defaultKeyStatistics") or {}, r.get("financialData") or {}
    out = {
        "s": sym, "n": pr.get("shortName") or pr.get("longName") or sym,
        "sec": SECTOR.get(sp.get("sector"), sp.get("sector") or "Sin sector"), "ind": sp.get("industry"),
        "mon": pr.get("currency"),
        "mcap": raw(pr.get("marketCap")) or raw(sd.get("marketCap")) or (
            raw(ks.get("sharesOutstanding")) * raw(pr.get("regularMarketPrice"))
            if raw(ks.get("sharesOutstanding")) and raw(pr.get("regularMarketPrice")) else None),
        "px": raw(pr.get("regularMarketPrice")),
        "eps_tr": raw(ks.get("trailingEps")), "eps_fwd": raw(ks.get("forwardEps")),
        "pe_tr": raw(sd.get("trailingPE")), "pe_fwd": raw(sd.get("forwardPE")) or raw(ks.get("forwardPE")),
        "g_q": pct(raw(fd.get("earningsGrowth")) if raw(fd.get("earningsGrowth")) is not None else raw(ks.get("earningsQuarterlyGrowth"))),
    }
    q = []
    for h in (r.get("earningsHistory") or {}).get("history") or []:
        est, act = raw(h.get("epsEstimate")), raw(h.get("epsActual"))
        t = raw(h.get("quarter"))
        if act is None:
            continue
        sor = raw(h.get("surprisePercent"))
        q.append({"t": dt.datetime.fromtimestamp(t, dt.timezone.utc).strftime("%Y-%m-%d") if t else None, "est": est, "act": act,
                  "sor": pct(sor) if sor is not None else (round((act / est - 1) * 100 * (1 if est > 0 else -1), 1) if est else None)})
    out["q"] = sorted(q, key=lambda x: x["t"] or "")[-4:]
    for tr in (r.get("earningsTrend") or {}).get("trend") or []:
        per = tr.get("period")
        if per not in ("0y", "+1y"):
            continue
        k = "0" if per == "0y" else "1"
        out[f"g{k}"] = pct(raw(tr.get("growth")))
        out[f"fy{k}"] = (tr.get("endDate") or "")[:4] or None
        ee = tr.get("earningsEstimate") or {}
        out[f"eps{k}"] = raw(ee.get("avg"))
        if k == "1":
            out["n_an"] = raw(ee.get("numberOfAnalysts"))
        et = tr.get("epsTrend") or {}
        cur, d90 = raw(et.get("current")), raw(et.get("90daysAgo"))
        if cur is not None and d90 and d90 > 0:
            out[f"rev{k}"] = round((cur / d90 - 1) * 100, 1)
    ce = (r.get("calendarEvents") or {}).get("earnings") or {}
    fechas = [raw(x) for x in ce.get("earningsDate") or []]
    fechas = [f for f in fechas if f]
    if fechas:
        out["prox"] = dt.datetime.fromtimestamp(min(fechas), dt.timezone.utc).strftime("%Y-%m-%d")
    return out


def wavg(xs, campo, lim=LIM):
    v = [(x["cap"], x[campo]) for x in xs if x.get(campo) is not None and x.get("cap") and abs(x[campo]) <= lim]
    w = sum(c for c, _ in v)
    return (round(sum(c * g for c, g in v) / w, 1), len(v)) if w else (None, 0)


def agregado(xs):
    """Promedios ponderados por capitalización (USD) y % que superó lo esperado en el último trimestre."""
    cap = sum(x["cap"] for x in xs if x.get("cap"))
    out = {"n": len(xs), "cap": round(cap, 1)}
    for campo, nom in (("g_q", "g_obs"), ("g0", "g0"), ("g1", "g1"), ("rev1", "rev1"), ("sor_u", "sorpresa")):
        out[nom], out[f"n_{nom}"] = wavg(xs, campo, 100 if campo == "sor_u" else LIM)
    con = [x for x in xs if x.get("sor_u") is not None]
    out["superan"] = round(100 * sum(1 for x in con if x["sor_u"] > 0) / len(con)) if con else None
    out["n_superan"] = len(con)
    return out


def main():
    previo = {}
    try:
        previo = {e["s"]: e for e in json.load(open(SALIDA)).get("empresas", [])}
    except Exception:  # noqa: BLE001
        pass
    y = Yahoo()
    fx, fichas, fallas = {}, {}, []
    hoy = dt.date.today().isoformat()
    for reg, syms in EMPRESAS.items():
        for s in syms:
            try:
                f = ficha(y, s)
            except Exception as e:  # noqa: BLE001
                f, err = None, str(e)[:120]
            else:
                err = "sin datos"
            if not f:
                fallas.append(f"{s}: {err}")
                if s in previo:
                    fichas[s] = dict(previo[s], viejo=True)
                continue
            try:
                if f["mon"] not in fx:
                    fx[f["mon"]] = y.fx(f["mon"])
            except Exception as e:  # noqa: BLE001
                log("moneda", f["mon"], e); fx[f["mon"]] = None
            r = fx.get(f["mon"])
            f["cap"] = round(f["mcap"] * r / 1e9, 2) if f.get("mcap") and r else (previo.get(s, {}).get("cap"))
            f["reg"], f["fecha"] = reg, hoy
            u = f["q"][-1] if f.get("q") else None
            f["sor_u"] = u["sor"] if u else None
            # Fecha en que publicó su último resultado (para «El mercado hoy»: qué empresas reportaron y si sorprendieron).
            # Si aparece un trimestre nuevo, la publicación fue en la fecha «prox» anterior (si ya pasó) o hoy.
            p = previo.get(s) or {}
            pu = (p.get("q") or [{}])[-1].get("t")
            if u and pu and u.get("t") != pu:
                f["rep"] = p["prox"] if p.get("prox") and p["prox"] <= hoy else hoy
            elif p.get("rep"):
                f["rep"] = p["rep"]
            fichas[s] = f
            time.sleep(0.4)
    log(f"empresas leídas: {len(fichas)} de {sum(len(v) for v in EMPRESAS.values())} · fallas: {len(fallas)}")
    for x in fallas:
        log("  falla", x)
    meta = leer("pe_msci.json", {}).get("_meta", {})
    idx = {"global": (meta.get("acwi") or {}).get("mcap"), "eu": (meta.get("ez") or {}).get("mcap"),
           "cn": (meta.get("cn") or {}).get("mcap"), "em": (meta.get("emx") or {}).get("mcap"),
           "colombia": (meta.get("co") or {}).get("mcap")}
    try:
        idx["us"] = meta["acwi"]["mcap"] * meta["acwi"]["paises"]["United States"] / 100
    except Exception:  # noqa: BLE001
        idx["us"] = None
    regiones = {}
    for reg in ["global"] + list(EMPRESAS):
        xs = [f for f in fichas.values() if reg == "global" or f["reg"] == reg]
        if not xs:
            continue
        a = agregado(xs)
        if idx.get(reg):
            a["cobertura"] = round(100 * a["cap"] * 1000 / idx[reg])  # cap en miles de millones; índice en millones
        secs = {}
        for x in xs:
            secs.setdefault(x["sec"], []).append(x)
        a["sectores"] = sorted(({"sec": k, **agregado(v), "emp": [e["s"] for e in sorted(v, key=lambda e: -(e.get("cap") or 0))]}
                                for k, v in secs.items()), key=lambda s: -s["cap"])
        for s in a["sectores"]:
            s["peso"] = round(100 * s["cap"] / a["cap"], 1) if a["cap"] else None
        regiones[reg] = a
    out = {"v": 1, "generado": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
           "fuente": "Yahoo Finance (consenso de analistas y resultados publicados)", "regiones": regiones,
           "empresas": sorted(fichas.values(), key=lambda e: -(e.get("cap") or 0)), "fallas": fallas}
    with open(SALIDA, "w") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))
    for reg, a in regiones.items():
        log(reg, {k: a.get(k) for k in ("n", "cap", "cobertura", "g_obs", "g0", "g1", "rev1", "superan", "sorpresa")})
    ej = next(iter(fichas.values()), None)
    if ej:
        log("ejemplo:", json.dumps(ej, ensure_ascii=False)[:900])
    return 0


if __name__ == "__main__":
    sys.exit(main())
