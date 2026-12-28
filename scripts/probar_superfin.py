"""Diagnóstico (28-dic-2026): composición de los fondos de pensiones obligatorias y de cesantías en la Superfinanciera
(portafolio de inversión consolidada, por tipo de fondo y por AFP). Busca los enlaces del año, baja el último mes y
muestra la estructura de la hoja."""
import io, os, re, requests
UA = {"User-Agent": "Mozilla/5.0 (brujula-de-mercado; datos públicos)"}
os.makedirs("diagnostico", exist_ok=True)
out = []
def p(*a):
    s = " ".join(str(x) for x in a); print(s); out.append(s)
PAGS = {
    "obligatorias": ["https://www.superfinanciera.gov.co/jsp/9118",
                     "https://www.superfinanciera.gov.co/publicaciones/9118/informes-y-cifrascifraspensiones-cesantias-y-fiduciariasinformacion-por-sector-pensiones-y-cesantiasregimen-de-ahorro-individual-con-solidaridad-fondos-de-pensiones-obligatoriasportafolio-de-inversionportafolio-de-inversion-consolidada-9118/"],
    "cesantias": ["https://www.superfinanciera.gov.co/jsp/9116", "https://www.superfinanciera.gov.co/publicaciones/9116"],
}
def links(html):
    # Enlace con su texto y el título de la sección anterior
    res, sec = [], ""
    for m in re.finditer(r"(Portafolio[^<]{0,160})|<a[^>]+href=\"([^\"]+)\"[^>]*>([^<]{0,60})</a>", html):
        if m.group(1):
            sec = re.sub(r"\s+", " ", m.group(1)).strip()
        elif m.group(2):
            res.append((sec, m.group(3).strip(), m.group(2).replace("&amp;", "&")))
    return res
def dump(b, nombre):
    import pandas as pd
    head = b[:8]
    p("   bytes", len(b), "inicio", head)
    try:
        xs = pd.read_excel(io.BytesIO(b), sheet_name=None, header=None)
    except Exception as e:
        p("   no es Excel legible:", e); p("   ", b[:300]); return
    for sh, df in xs.items():
        p(f"   HOJA {sh!r} {df.shape}")
        for i in range(min(len(df), 70)):
            fila = [str(x)[:28] for x in df.iloc[i, :14].tolist() if str(x) != "nan"]
            if fila: p("     ", i, " | ".join(fila))
for k, urls in PAGS.items():
    for u in urls:
        try:
            r = requests.get(u, headers=UA, timeout=60)
            p("PAG", k, u[:90], r.status_code, len(r.text))
            if not r.ok: continue
            L = [x for x in links(r.text) if "idFile" in x[2] or "descarg" in x[2].lower() or re.search(r"/jsp/|/publicaciones/", x[2]) and re.search(r"(?i)plazo|202[56]", x[1] + x[0])]
            for x in L[:80]: p("   LINK", x[0][:70], "|", x[1], "|", x[2][:140])
            files = [x for x in L if "idFile" in x[2]]
            if files:
                # el último mes con enlace de la primera sección (Moderado o largo plazo) y de cada sección
                vistos = set()
                for sec, txt, href in reversed(files):
                    if sec in vistos: continue
                    vistos.add(sec)
                    url = href if href.startswith("http") else "https://www.superfinanciera.gov.co" + href
                    b = requests.get(url, headers=UA, timeout=90).content
                    p("FILE", sec[:70], txt, url[-30:])
                    dump(b, sec)
                    if len(vistos) >= 2: break
            break
        except Exception as e:
            p("PAG", k, u[:90], "ERROR", e)
# Páginas por año de cesantías (enlaces «Portafolio largo plazo año 2026»)
open("diagnostico/superfin.txt", "w").write("\n".join(out))
