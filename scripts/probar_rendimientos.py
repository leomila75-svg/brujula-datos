"""Diagnóstico: fuentes con historia larga (desde 2007) para el módulo de portafolio, estrés, WIRP y calendario."""
import io, json, os, sys, time, datetime as dt
sys.path.insert(0, os.path.dirname(__file__))
from comun import get
import fuentes as F

INI = "2006-12-01"
out = {}


def resumen(s):
    if not s:
        return {"n": 0}
    ks = sorted(s)
    return {"n": len(ks), "desde": ks[0], "hasta": ks[-1], "v0": s[ks[0]], "v1": s[ks[-1]]}


def prueba(nombre, fn):
    t = time.time()
    try:
        out[nombre] = fn()
    except Exception as e:  # noqa
        out[nombre] = {"error": f"{type(e).__name__}: {e}"[:300]}
    out[nombre] = out[nombre] if isinstance(out[nombre], dict) else {"valor": out[nombre]}
    out[nombre]["seg"] = round(time.time() - t, 1)
    print(nombre, json.dumps(out[nombre], ensure_ascii=False)[:300], flush=True)


# ---------- Yahoo (cierre y cierre ajustado por dividendos)
def yahoo(sym):
    p1 = int(dt.datetime(2006, 12, 1).timestamp()); p2 = int(time.time())
    for host in ("query1", "query2"):
        try:
            u = f"https://{host}.finance.yahoo.com/v8/finance/chart/{sym}?period1={p1}&period2={p2}&interval=1d&events=div%2Csplit"
            js = get(u, tries=2).json()
            r = js["chart"]["result"][0]
            ts = r["timestamp"]; q = r["indicators"]["quote"][0]["close"]
            adj = (r["indicators"].get("adjclose") or [{}])[0].get("adjclose") or [None] * len(ts)
            fechas = [dt.datetime.utcfromtimestamp(x).date().isoformat() for x in ts]
            ok = [(f, c, a) for f, c, a in zip(fechas, q, adj) if c]
            return {"host": host, "n": len(ok), "desde": ok[0][0], "hasta": ok[-1][0],
                    "adj/close inicio": round(ok[0][2] / ok[0][1], 4) if ok[0][2] else None,
                    "adj/close fin": round(ok[-1][2] / ok[-1][1], 4) if ok[-1][2] else None}
        except Exception as e:  # noqa
            err = f"{host}: {type(e).__name__}: {e}"[:200]
    return {"error": err}


for s in ("SPY", "EZU", "MCHI", "FXI", "EEM", "EMXC", "GXG", "ICOL", "^SP500TR", "^VIX", "^COLCAP"):
    prueba("yahoo " + s, lambda s=s: yahoo(s))


# ---------- Eastmoney con ajuste (fqt=1 adelante, fqt=2 atrás) frente a sin ajuste
def em(secid):
    r = {}
    for fqt in (0, 1, 2):
        u = ("https://push2his.eastmoney.com/api/qt/stock/kline/get?secid=" + secid +
             f"&fields1=f1,f2,f3&fields2=f51,f52,f53&klt=101&fqt={fqt}&beg=20061201&end=20500101")
        ks = ((get(u, headers={"Referer": "https://quote.eastmoney.com/"}).json() or {}).get("data") or {}).get("klines") or []
        if ks:
            a, b = ks[0].split(","), ks[-1].split(",")
            r[f"fqt{fqt}"] = {"n": len(ks), "desde": a[0], "v0": float(a[2]), "hasta": b[0], "v1": float(b[2])}
        time.sleep(1)
    return r


for sid in ("107.SPY", "107.EZU", "105.MCHI", "107.FXI", "107.EEM", "105.EMXC", "107.GXG"):
    prueba("eastmoney " + sid, lambda sid=sid: em(sid))

# ---------- CNBC con historia larga
for sym in (".COLCAP", "CN10Y-CN", "BR10Y-BR", "MX10Y-MX", "KR10Y-KR", "ZA10Y-ZA", "ID10Y-ID", "US10Y", "DE10Y-DE",
            ".VIX", ".SPXTR", "GXG", "BR1Y-BR"):
    prueba("cnbc " + sym, lambda sym=sym: resumen(F.cnbc_bars(sym, beg=INI)))


# ---------- Stooq
def stooq(s):
    t = get(f"https://stooq.com/q/d/l/?s={s}&i=d").text.splitlines()
    return {"filas": len(t), "cabecera": t[0][:80] if t else None, "primera": t[1][:80] if len(t) > 1 else None,
            "ultima": t[-1][:80] if t else None}


for s in ("spy.us", "^spx"):
    prueba("stooq " + s, lambda s=s: stooq(s))


# ---------- CBOE VIX
def cboe():
    t = get("https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv").text.splitlines()
    return {"filas": len(t), "cabecera": t[0], "primera": t[1], "ultima": t[-1]}


prueba("cboe VIX", cboe)


# ---------- SUAMECA: IBR overnight (15324) y TES 10 años (15274)
for i in (15324, 15274, 59):
    prueba(f"suameca {i}", lambda i=i: resumen(F.suameca_serie(i)))


# ---------- Bundesbank y Tesoro antes de 2015
def bub():
    u = ("https://api.statistiken.bundesbank.de/rest/data/BBSSY/D.REN.EUR.A630.000000WT1010.A?format=csv&lang=en")
    n = [l.split(",")[0] for l in get(u, timeout=(10, 90)).text.splitlines() if l[:2] in ("19", "20") and l[4:5] == "-"]
    return {"n": len(n), "desde": min(n), "hasta": max(n)}


prueba("bundesbank 10a", bub)
prueba("tesoro 10a 2007", lambda: resumen(F.treasury_10y([2007])))
prueba("ecb monedas 2007", lambda: {k: resumen(v) for k, v in F.ecb(["USD", "CNY", "KRW", "INR", "BRL", "ZAR", "MXN", "IDR", "HKD"], inicio=INI).items()})
prueba("trm 2007", lambda: resumen(F.trm(INI)))


# ---------- Calendario económico
def ff():
    js = get("https://nfs.faireconomy.media/ff_calendar_thisweek.json").json()
    return {"n": len(js), "monedas": sorted({x.get("country") for x in js}), "ejemplo": js[:3]}


prueba("forexfactory semana", ff)


def fredcsv():
    t = get("https://fred.stlouisfed.org/graph/fredgraph.csv?id=CPIAUCSL").text.splitlines()
    return {"filas": len(t), "cabecera": t[0], "ultima": t[-1]}


prueba("fred csv sin clave", fredcsv)


# ---------- Licencia del Market Probability Tracker (Fed de Atlanta)
def licencia():
    import openpyxl
    u = "https://www.atlantafed.org/-/media/Project/Atlanta/FRBA/Documents/research-and-data/data/market-probability-tracker/mpt_histdata.xlsx"
    wb = openpyxl.load_workbook(io.BytesIO(get(u, timeout=(10, 180)).content), read_only=True)
    r = {"hojas": wb.sheetnames}
    for n in wb.sheetnames:
        if "lic" in n.lower() or "read" in n.lower() or "note" in n.lower() or "about" in n.lower():
            textos = []
            for row in wb[n].iter_rows(values_only=True):
                textos += [str(c) for c in row if c not in (None, "")]
            r[n] = " | ".join(textos)[:4000]
    return r


prueba("mpt licencia", licencia)

os.makedirs("diagnostico", exist_ok=True)
json.dump(out, open("diagnostico/rendimientos.json", "w"), ensure_ascii=False, indent=1)
