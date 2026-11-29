"""Diagnóstico 6: parámetros de los servicios de SUAMECA y listado de series de TES."""
import json, re, os, datetime as dt
import requests, urllib3
urllib3.disable_warnings()
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 Chrome/126 Safari/537.36",
      "Accept": "application/json, text/plain, */*"}
B = "https://suameca.banrep.gov.co"
OUT = {"generado": dt.datetime.utcnow().isoformat(timespec="seconds") + "Z"}
def get(u):
    return requests.get(u, headers=UA, timeout=(10, 60), verify=False)
ctx = {}
for app, js in (("/descarga-multiple-de-datos/", "main-TTHFPV3W.js"), ("/estadisticas-economicas/", "main-5N726WYO.js")):
    try:
        html = get(B + app).text
        for s in re.findall(r'src="([^"]+main[^"]+\.js)"', html):
            t = get(s if s.startswith("http") else B + s).text
            for name in ("consultaListadoSeries", "listarSeriesXCategoria", "consultaMegaMenu", "consultaDatosSeries",
                         "consultaInformacionSerieXTipoDato", "buscadorSeriesRestService", "consultaSerieParaGrafica",
                         "consultaMenuXId", "estadisticaEconomicaRestService"):
                for m in re.finditer(name, t):
                    ctx.setdefault(app + name, []).append(t[max(0, m.start() - 250):m.end() + 350])
    except Exception as e:
        OUT[app] = str(e)[:200]
OUT["contextos"] = {k: v[:3] for k, v in ctx.items()}
R = B + "/estadisticas-economicas-back/rest/estadisticaEconomicaRestService/"
for name in ("consultaListadoSeries", "consultaMegaMenu", "listarSeriesXCategoria", "consultaMenuXId?idMenu=1",
             "consultaMenuXId?idMenu=2", "consultaSeriesTematicasDisponibles"):
    try:
        r = get(R + name)
        OUT[name] = {"status": r.status_code, "bytes": len(r.content), "head": r.text[:600],
                     "tes": [m for m in re.findall(r'.{0,120}[Cc]ero [Cc]up.{0,160}', r.text)][:8]}
    except Exception as e:
        OUT[name] = str(e)[:200]
os.makedirs("diagnostico", exist_ok=True)
json.dump(OUT, open("diagnostico/fuentes6.json", "w"), ensure_ascii=False, indent=1)
print("listo")
