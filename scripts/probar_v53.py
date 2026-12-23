"""Diagnóstico (23-dic-2026) para la v5.3: curva TES 2/5 años, índices MSCI regionales de emergentes, bonos de
Latam y Asia, fichas MSCI regionales, ETF de respaldo y fichas técnicas de Pensiones Voluntarias de noviembre."""
import json, os, re, datetime as dt, urllib.parse as up
from comun import get, pdf_text
import fuentes as F

D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "diagnostico")
os.makedirs(D, exist_ok=True)
out = {}


def corto(s):
    if not s:
        return {"n": 0}
    ks = sorted(s)
    return {"n": len(ks), "desde": ks[0], "hasta": ks[-1], "ultimo": s[ks[-1]]}


# 1) SUAMECA: TES cero cupón en pesos a 1, 2, 5 años
try:
    res = {}
    for q in ("cero cupón", "TES pesos", "curva cero cupón TES", "tasa cero cupón"):
        try:
            js = get(F.BUSCADOR + "busquedaPalabraClave?palabraClave=" + up.quote(q), verify=False, tries=2,
                     headers={"Accept": "application/json"}, timeout=(10, 90)).json()
            c = []
            F._candidatos(js, c)
            res[q] = [(i, n) for i, n in c if re.search(r"cero|TES|cup", n, re.I)][:60]
        except Exception as e:  # noqa
            res[q] = f"error {e}"
    out["suameca_busqueda"] = res
    ids = sorted({i for v in res.values() if isinstance(v, list) for i, n in v
                  if re.search(r"cero cup", n, re.I) and re.search(r"pesos", n, re.I) and not re.search(r"uvr", n, re.I)})
    out["suameca_series"] = {}
    for i in ids[:20]:
        try:
            out["suameca_series"][i] = corto(F.suameca_serie(i))
        except Exception as e:  # noqa
            out["suameca_series"][i] = f"error {e}"
except Exception as e:  # noqa
    out["suameca_error"] = str(e)

# 2) CNBC: búsqueda de símbolos MSCI regionales
look = {}
for q in ("MSCI EM Latin", "MSCI Emerging Markets Latin", "MSCI EM Asia", "MSCI Emerging Markets Asia", "MSCI EM EMEA",
          "MSCI Emerging Markets EMEA", "MSCI EM ex China", "MSCI Latin America"):
    try:
        u = ("https://symlookup.cnbc.com/symservice/symlookup.do?prefix=" + up.quote(q) +
             "&partnerid=20064&pgok=1&pgsize=50")
        js = get(u, tries=2).json()
        look[q] = [(x.get("symbolName"), x.get("companyName"), x.get("issueType")) for x in js][:25]
    except Exception as e:  # noqa
        look[q] = f"error {e}"
out["cnbc_lookup"] = look

cands = [".dMIEL00000NUS", ".dMILA00000NUS", ".dMIEM0LA0NUS", ".dMIAS00000NUS", ".dMIEA00000NUS", ".dMIEE00000NUS",
         ".dMIEMEA000NUS", ".dMIAXCN000NUS", ".dMIEF00000NUS", ".dMICN00000NUS", ".dMIEFXCN00NUS", ".dMIEU00000NUS",
         ".MIEF00000PUS", ".MILA00000PUS",
         "ILF", "EWT", "EWY", "INDA", "EPI", "PIN", "EIDO", "THD", "EWM", "EPHE", "EZA", "KSA", "TUR", "EPOL", "UAE",
         "QAT", "EWZ", "EWW", "ECH", "EPU", "GXG", "EMXC", "FRDM", "AAXJ", "EEMA", "EMEM",
         "TW10Y-TW", "CL10Y-CL", "PE10Y-PE", "IN10Y-IN", "TH10Y-TH", "MY10Y-MY", "PH10Y-PH", "CO10Y-CO", "ZA10Y-ZA",
         "BR10Y-BR", "MX10Y-MX", "KR10Y-KR", "ID10Y-ID", "SA10Y-SA", "PL10Y-PL", "TR10Y-TR"]
bars = {}
for s in cands:
    try:
        bars[s] = corto(F.cnbc_bars(s, beg="2007-01-01"))
    except Exception as e:  # noqa
        bars[s] = f"error {str(e)[:80]}"
out["cnbc_bars"] = bars

# 3) Fichas MSCI con dirección por nombre
fichas = {}
for nm in ("msci-em-latin-america-index-usd-net.pdf", "msci-emerging-markets-latin-america-index-usd-net.pdf",
           "msci-em-latin-america-index.pdf", "msci-em-asia-ex-china-index-usd-net.pdf",
           "msci-emerging-markets-asia-ex-china-index-usd-net.pdf", "msci-em-asia-index-usd-net.pdf",
           "msci-emerging-markets-asia-index-usd-net.pdf", "msci-em-emea-index-usd-net.pdf",
           "msci-emerging-markets-emea-index-usd-net.pdf", "msci-emerging-markets-ex-china-index-usd-net.pdf"):
    try:
        r = get("https://www.msci.com/documents/10199/255599/" + nm, tries=2, timeout=(10, 60))
        info = {"status": r.status_code, "tipo": r.headers.get("content-type"), "bytes": len(r.content)}
        if r.status_code == 200 and r.content[:4] == b"%PDF":
            t = pdf_text(r.content, 3)
            p = F.msci_parse(t)
            info["parse"] = p and {k: p[k] for k in ("fecha", "titulo", "nombres", "filas", "paises")}
        fichas[nm] = info
    except Exception as e:  # noqa
        fichas[nm] = f"error {str(e)[:80]}"
out["msci_fichas"] = fichas

# 4) Pensiones Voluntarias: centro de fichas técnicas de Porvenir
pv = {}
try:
    r = get("https://integraciones.masivapp.com/FichasTecnicasPorvenir", tries=2, timeout=(10, 60))
    pv["status"] = r.status_code
    html = r.text
    pv["bytes"] = len(html)
    pv["ids"] = sorted(set(re.findall(r"idFile=(\d+)", html)))[:200]
    pv["opciones"] = re.findall(r"<option[^>]*value=\"?(\d+)\"?[^>]*>([^<]{3,90})</option>", html)[:300]
    pv["muestra"] = re.sub(r"\s+", " ", html)[:3000]
except Exception as e:  # noqa
    pv["error"] = str(e)[:200]
for idf in (113, 9, 60, 8):
    for mes in (11, 10):
        try:
            u = f"https://integraciones.masivapp.com/FichasTecnicasPorvenir/Home/GetUlrS3?idFile={idf}&month={mes}&year=2026&typeFile=FICHATECNICA"
            r = get(u, tries=2, timeout=(10, 60))
            pv[f"{idf}_{mes}"] = {"status": r.status_code, "txt": r.text[:300]}
        except Exception as e:  # noqa
            pv[f"{idf}_{mes}"] = f"error {str(e)[:100]}"
out["pv"] = pv

with open(os.path.join(D, "v53.json"), "w") as fh:
    json.dump(out, fh, ensure_ascii=False, indent=1, default=str)
print("ok", {k: (len(v) if hasattr(v, "__len__") else v) for k, v in out.items()})
