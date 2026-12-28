"""Diagnóstico (28-dic-2026): baja el logo oficial de Porvenir de su página web (pedido de Leonardo, para la app corporativa)."""
import os, re
import requests
UA = {"User-Agent": "Mozilla/5.0 (brujula-de-mercado)"}
os.makedirs("diagnostico/porvenir", exist_ok=True)
out = []
def p(*a):
    s = " ".join(str(x) for x in a); print(s); out.append(s)
B = "https://www.porvenir.com.co"
r = requests.get(B + "/", headers=UA, timeout=40)
html = r.text
cand = set()
for m in re.finditer(r"<img[^>]+>", html, re.I):
    tag = m.group(0)
    if re.search(r"logo|porvenir", tag, re.I) and not re.search(r"icons\.svg", tag):
        src = re.search(r"""src=["']([^"']+)""", tag)
        if src:
            p("TAG", tag[:240])
            cand.add(src.group(1))
for m in re.findall(r"""["'(]([^"'()\s]*logo[^"'()\s]*\.(?:svg|png|webp))""", html, re.I):
    cand.add(m)
css = re.findall(r"""href=["']([^"']+\.css[^"']*)""", html)
for c in css[:12]:
    try:
        t = requests.get(c if c.startswith("http") else B + c, headers=UA, timeout=30).text
        for m in re.findall(r"""url\(["']?([^"')]*logo[^"')]*)""", t, re.I):
            cand.add(m); p("CSS", c[-60:], m)
    except Exception as e:
        p("CSS ERROR", c, e)
for i, u in enumerate(sorted(cand)):
    url = u if u.startswith("http") else B + (u if u.startswith("/") else "/" + u)
    try:
        r2 = requests.get(url, headers=UA, timeout=40)
        base = url.split("?")[0]
        nombre = re.sub(r"[^a-zA-Z0-9._-]", "_", [x for x in base.split("/") if "." in x][-1])[:60]
        if r2.ok and len(r2.content) < 500000:
            open(f"diagnostico/porvenir/{i:02d}_{nombre}", "wb").write(r2.content)
        p("IMG", i, r2.status_code, r2.headers.get("content-type"), len(r2.content), url[:180])
    except Exception as e:
        p("IMG", i, "ERROR", e, url[:180])
open("diagnostico/porvenir/lista.txt", "w").write("\n".join(out))
