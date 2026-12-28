"""Diagnóstico (28-dic-2026): baja el logo oficial de Porvenir de su página web (pedido de Leonardo, para la app corporativa)."""
import os, re, sys
sys.path.insert(0, os.path.dirname(__file__))
import requests
UA = {"User-Agent": "Mozilla/5.0 (brujula-de-mercado)"}
os.makedirs("diagnostico/porvenir", exist_ok=True)
out = []
def p(*a):
    s = " ".join(str(x) for x in a); print(s); out.append(s)
B = "https://www.porvenir.com.co"
cand = set()
for u in [B + "/", B + "/web/canales-de-servicio"]:
    try:
        r = requests.get(u, headers=UA, timeout=40)
        p("PAG", u, r.status_code, len(r.text))
        for m in re.findall(r"""(?:src|href|content)=["']([^"']+\.(?:svg|png|webp|jpg)[^"']*)["']""", r.text, re.I):
            if re.search(r"logo|porvenir|marca|brand|header", m, re.I):
                cand.add(m if m.startswith("http") else B + (m if m.startswith("/") else "/" + m))
        for m in re.findall(r"<svg[^>]*(?:logo|porvenir)[^>]*>.*?</svg>", r.text, re.I | re.S)[:3]:
            p("SVG EN LÍNEA", len(m)); open(f"diagnostico/porvenir/inline_{len(out)}.svg", "w").write(m)
    except Exception as e:
        p("PAG", u, "ERROR", e)
for i, u in enumerate(sorted(cand)[:25]):
    try:
        r = requests.get(u, headers=UA, timeout=40)
        ext = u.split("?")[0].rsplit(".", 1)[-1].lower()[:4]
        f = f"diagnostico/porvenir/c{i:02d}.{ext}"
        if r.ok and len(r.content) < 400000:
            open(f, "wb").write(r.content)
        p("IMG", i, r.status_code, r.headers.get("content-type"), len(r.content), u[:160])
    except Exception as e:
        p("IMG", i, "ERROR", e, u[:160])
open("diagnostico/porvenir/lista.txt", "w").write("\n".join(out))
