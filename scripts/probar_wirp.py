"""Diagnóstico: fuentes para las expectativas de tasas de política por región (idea «WIRP»)."""
import csv, io, json, os, re, sys, datetime as dt, traceback
import urllib.parse as up
sys.path.insert(0, os.path.dirname(__file__))
from comun import get
import fuentes as F

R = {}


def prueba(nombre):
    def deco(fn):
        try:
            R[nombre] = {"ok": True, "res": fn()}
        except Exception as e:  # noqa
            R[nombre] = {"ok": False, "error": f"{type(e).__name__}: {e}"[:400], "tb": traceback.format_exc()[-600:]}
        print(nombre, "OK" if R[nombre]["ok"] else "FALLA", str(R[nombre].get("res", R[nombre].get("error")))[:300], flush=True)
        return fn
    return deco


@prueba("atlanta_mpt")
def _():
    base = "https://www.atlantafed.org/research-and-data/data/market-probability-tracker"
    html = get(base, timeout=(10, 60)).text
    links = sorted(set(re.findall(r'href="([^"]+)"', html)))
    datos = [l for l in links if re.search(r"(xlsx|xls|csv|zip|json)(\?|$)|historical|source|mpt", l, re.I)]
    out = {"n_links": len(links), "candidatos": datos[:25]}
    for l in datos:
        u = l if l.startswith("http") else up.urljoin(base, l)
        if not re.search(r"(xlsx|xls|csv|zip|json)(\?|$)", u, re.I):
            continue
        try:
            r = get(u, timeout=(10, 120))
            info = {"url": u, "status": r.status_code, "bytes": len(r.content), "tipo": r.headers.get("content-type")}
            if u.lower().endswith((".xlsx", ".xls")):
                import pandas as pd
                xl = pd.ExcelFile(io.BytesIO(r.content))
                info["hojas"] = xl.sheet_names[:10]
                df = xl.parse(xl.sheet_names[0], nrows=8)
                info["columnas"] = [str(c) for c in df.columns][:20]
                info["filas"] = df.astype(str).values.tolist()[:6]
            elif u.lower().endswith(".csv"):
                info["inicio"] = r.text[:800]
            out.setdefault("descargas", []).append(info)
        except Exception as e:  # noqa
            out.setdefault("descargas", []).append({"url": u, "error": str(e)[:200]})
    return out


@prueba("nyfed_effr_sofr")
def _():
    a = get("https://markets.newyorkfed.org/api/rates/unsecured/effr/last/3.json").json()
    b = get("https://markets.newyorkfed.org/api/rates/secured/sofr/last/3.json").json()
    return {"effr": [(x["effectiveDate"], x["percentRate"], x.get("targetRateFrom"), x.get("targetRateTo")) for x in a["refRates"]],
            "sofr": [(x["effectiveDate"], x["percentRate"]) for x in b["refRates"]]}


@prueba("treasury_bills")
def _():
    y = dt.date.today().year
    u = (f"https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/"
         f"{y}/all?type=daily_treasury_yield_curve&field_tdr_date_value={y}&page&_format=csv")
    rows = list(csv.DictReader(io.StringIO(get(u).text)))
    r0 = rows[0]
    return {k: r0.get(k) for k in ("Date", "1 Mo", "2 Mo", "3 Mo", "4 Mo", "6 Mo", "1 Yr", "2 Yr")}


@prueba("ecb_estr_curva_dfr")
def _():
    out = {}
    for nombre, flujo, clave in [("estr", "EST", "B.EU000A2X2A25.WT"),
                                  ("dfr", "FM", "D.U2.EUR.4F.KR.DFR.LEV"),
                                  ("yc_3m", "YC", "B.U2.EUR.4F.G_N_A.SV_C_YM.SR_3M"),
                                  ("yc_6m", "YC", "B.U2.EUR.4F.G_N_A.SV_C_YM.SR_6M"),
                                  ("yc_1y", "YC", "B.U2.EUR.4F.G_N_A.SV_C_YM.SR_1Y"),
                                  ("yc_2y", "YC", "B.U2.EUR.4F.G_N_A.SV_C_YM.SR_2Y")]:
        u = f"https://data-api.ecb.europa.eu/service/data/{flujo}/{clave}?format=csvdata&detail=dataonly&lastNObservations=3"
        try:
            rows = list(csv.DictReader(io.StringIO(get(u, timeout=(10, 60)).text)))
            out[nombre] = [(r["TIME_PERIOD"], r["OBS_VALUE"]) for r in rows]
        except Exception as e:  # noqa
            out[nombre] = "error: " + str(e)[:120]
    return out


@prueba("bis_tasas_politica")
def _():
    u = "https://stats.bis.org/api/v1/data/WS_CBPOL/D.US+XM+CN+KR+IN+BR+ZA+TW+CO/all?format=csv&startPeriod=2026-10-01"
    rows = list(csv.DictReader(io.StringIO(get(u, timeout=(10, 120)).text)))
    ult = {}
    for r in rows:
        if r.get("OBS_VALUE") not in (None, "", "NaN"):
            ult[r["REF_AREA"]] = (r["TIME_PERIOD"], r["OBS_VALUE"])
    return ult


@prueba("suameca_ibr")
def _():
    out = {}
    for q in ["IBR", "indicador bancario de referencia"]:
        js = get(F.BUSCADOR + "busquedaPalabraClave?palabraClave=" + up.quote(q), verify=False,
                 headers={"Accept": "application/json"}, timeout=(10, 90)).json()
        c = []
        F._candidatos(js, c)
        out[q] = [(i, n) for i, n in c if re.search(r"ibr|bancario de referencia", n, re.I)][:40]
    ids = []
    for q in out:
        for i, n in out[q]:
            if i not in ids:
                ids.append(i)
    ult = {}
    for i in ids[:14]:
        try:
            s = F.suameca_serie(i)
            if s:
                k = max(s)
                ult[i] = {"n": len(s), "desde": min(s), "ultimo": (k, s[k])}
        except Exception as e:  # noqa
            ult[i] = "error: " + str(e)[:100]
    out["ultimos"] = ult
    return out


@prueba("china_curva_eastmoney")
def _():
    u = ("https://datacenter-web.eastmoney.com/api/data/v1/get?reportName=RPTA_WEB_TREASURYYIELD&columns=ALL"
         "&sortColumns=SOLAR_DATE&sortTypes=-1&pageNumber=1&pageSize=2&source=WEB&client=WEB")
    x = get(u).json()["result"]["data"][0]
    return x


@prueba("china_chinamoney")
def _():
    out = {}
    for nombre, u in [("shibor", "https://www.chinamoney.com.cn/r/cms/www/chinamoney/data/shibor/shibor.json"),
                      ("fr007_irs", "https://www.chinamoney.com.cn/r/cms/www/chinamoney/data/currency/irs-curve-FR007.json"),
                      ("repo", "https://www.chinamoney.com.cn/r/cms/www/chinamoney/data/currency/frr.json")]:
        try:
            r = get(u, tries=1, timeout=(10, 30))
            out[nombre] = {"status": r.status_code, "inicio": r.text[:400]}
        except Exception as e:  # noqa
            out[nombre] = "error: " + str(e)[:150]
    return out


@prueba("cnbc_cortos")
def _():
    sims = ["US1Y", "US2Y", "DE1Y-DE", "DE2Y-DE", "CN1Y-CN", "CN2Y-CN", "KR1Y-KR", "KR2Y-KR", "KR3Y-KR", "IN1Y-IN",
            "IN2Y-IN", "BR1Y-BR", "BR2Y-BR", "ZA2Y-ZA", "ZA3Y-ZA", "TW2Y-TW", "TW1Y-TW", "CO1Y-CO", "CO2Y-CO"]
    q = F.cnbc_ultimo(sims)
    hist = {}
    for s in ["KR2Y-KR", "BR1Y-BR", "BR2Y-BR", "ZA2Y-ZA", "IN1Y-IN", "TW2Y-TW", "CN1Y-CN", "DE1Y-DE"]:
        try:
            b = F.cnbc_bars(s, "2026-01-01")
            hist[s] = {"n": len(b), "ultimo": (max(b), b[max(b)]) if b else None}
        except Exception as e:  # noqa
            hist[s] = "error: " + str(e)[:100]
    return {"cotizacion": q, "historia_2026": hist}


@prueba("brasil_di_b3")
def _():
    out = {}
    for nombre, u in [("b3_di1", "https://www2.bmf.com.br/pages/portal/bmfbovespa/lumis/lum-ajustes-do-pregao-ptBR.asp"),
                      ("anbima", "https://www.anbima.com.br/informacoes/est-termo/CZ.asp")]:
        try:
            r = get(u, tries=1, timeout=(10, 30))
            out[nombre] = {"status": r.status_code, "bytes": len(r.content), "tiene_DI1": "DI1" in r.text}
        except Exception as e:  # noqa
            out[nombre] = "error: " + str(e)[:150]
    return out


os.makedirs("diagnostico", exist_ok=True)
json.dump(R, open("diagnostico/wirp.json", "w"), ensure_ascii=False, indent=1, default=str)
