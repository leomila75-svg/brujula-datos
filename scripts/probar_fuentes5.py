"""Diagnóstico 5: rutas internas de SUAMECA (BanRep) para las tasas cero cupón TES."""
import json, re, os, datetime as dt
import requests, urllib3

urllib3.disable_warnings()
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126 Safari/537.36"}
OUT = {"generado": dt.datetime.utcnow().isoformat(timespec="seconds") + "Z"}
BASE = "https://suameca.banrep.gov.co"


def get(u, **kw):
    return requests.get(u, headers=UA, timeout=(10, 60), verify=False, **kw)


for app in ("/descarga-multiple-de-datos/", "/estadisticas-economicas/"):
    try:
        html = get(BASE + app).text
        res = {"strings": set(), "ids": set()}
        for s in re.findall(r'src="([^"]+\.js)"', html):
            if "jquery" in s:
                continue
            js = get(s if s.startswith("http") else BASE + s).text
            for lit in re.findall(r'"([^"\n]{4,160})"|\'([^\'\n]{4,160})\'|`([^`\n]{4,160})`', js):
                t = next(x for x in lit if x)
                if re.search(r"(consulta|rest/|Rest|back|descarga|serie|Serie|api/|\.json|sdmx|SDMX)", t) \
                        and not re.search(r"[{};]", t):
                    res["strings"].add(t)
            res["ids"] |= set(re.findall(r"idSerie[s]?[\"']?\s*[:=]\s*[\"']?(\d{3,7})", js))
        OUT[app] = {"strings": sorted(res["strings"])[:400], "ids": sorted(res["ids"])[:100]}
    except Exception as e:  # noqa
        OUT[app] = {"error": str(e)[:300]}

# intentos directos con nombres probables
REST = BASE + "/estadisticas-economicas-back/rest/estadisticaEconomicaRestService/"
for name in ("consultaSeriesHijas?idSerie=640001", "consultaHijos?idSerie=640001",
             "consultaSeriesXCategoria?idCategoria=640001", "consultaInformacionSerie?idSerie=640002",
             "consultaInformacionSerie?idSerie=640003", "consultaInformacionSerie?idSerie=640004",
             "consultaInformacionSerie?idSerie=640005", "consultaInformacionSerie?idSerie=640006",
             "consultaInformacionSerie?idSerie=15079", "consultaInformacionSerie?idSerie=241"):
    try:
        r = get(REST + name)
        txt = r.text
        info = {"status": r.status_code, "bytes": len(txt)}
        try:
            js = r.json()
            if isinstance(js, list) and js and isinstance(js[0], dict):
                info.update({k: js[0].get(k) for k in ("id", "nombre", "descripcionPeriodicidad", "fechaInicial",
                                                     "fechaFinal", "tieneHijos", "isSerie")})
                d = js[0].get("data")
                info["data_tipo"] = type(d).__name__
                info["data_muestra"] = (d[:3] + d[-2:]) if isinstance(d, list) else str(d)[:300]
        except Exception:
            info["head"] = txt[:200]
        OUT[name] = info
    except Exception as e:  # noqa
        OUT[name] = {"error": str(e)[:200]}

# totoro: reintento
try:
    u = ("https://totoro.banrep.gov.co/analytics/saw.dll?Download&Format=excel2007&Extension=.xls&BypassCache=true"
         "&lang=es&NQUser=publico&NQPassword=publico123&path=%252Fshared%252FSeries%20Estad%25C3%25ADsticas_T"
         "%252F1.%20Tasas%20TES%252F1.1%20Tasa%20cero%20cup%25C3%25B3n%252F1.1.2%20Tasa%20cero%20cupon%20pesos")
    r = get(u)
    OUT["totoro"] = {"status": r.status_code, "bytes": len(r.content), "head": r.content[:80].decode("latin1")}
except Exception as e:  # noqa
    OUT["totoro"] = {"error": str(e)[:200]}

os.makedirs("diagnostico", exist_ok=True)
json.dump(OUT, open("diagnostico/fuentes5.json", "w"), ensure_ascii=False, indent=1, default=str)
print("listo")
