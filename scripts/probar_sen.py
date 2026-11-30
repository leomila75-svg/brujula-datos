"""Diagnóstico único: encabezados de la tabla de cierres SEN (rueda CONH) para interpretar las columnas."""
import json, os, re, sys
sys.path.insert(0, os.path.dirname(__file__))
from comun import get

r = get("https://quimbaya.banrep.gov.co/sistema-financiero/cierres-sen/CONH.htm", verify=False, timeout=(10, 40))
html = r.content.decode("latin1", "replace")
txt = lambda c: re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", c)).strip()
filas = []
for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S | re.I)[:12]:
    filas.append([txt(c) for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", tr, re.S | re.I)])
plano = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html))
os.makedirs("diagnostico", exist_ok=True)
json.dump({"primeras_filas": filas, "texto_inicio": plano[:1500], "largo": len(html)},
          open("diagnostico/sen_columnas.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps(filas[:8], ensure_ascii=False))
