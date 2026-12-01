"""Prueba: arma wirp.json y calendario.json y guarda copias para revisar."""
import json, os, sys, shutil
sys.path.insert(0, os.path.dirname(__file__))
import wirp, calendario
from comun import RAIZ
r = {"wirp": wirp.construir_wirp(), "cal": calendario.construir_calendario()}
os.makedirs("diagnostico", exist_ok=True)
for f in ("wirp.json", "calendario.json"):
    shutil.copy(os.path.join(RAIZ, "datos", f), "diagnostico/prueba_" + f)
c = json.load(open("diagnostico/prueba_calendario.json"))
r["eventos"] = c["eventos"][:40]; r["series"] = {k: [v["nombre"], len(v["datos"]), v["datos"][-1]] for k, v in c["series"].items()}
w = json.load(open("diagnostico/prueba_wirp.json")); r["us"] = w["regiones"].get("us", {}).get("mercado")
json.dump(r, open("diagnostico/cal2.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps(r, ensure_ascii=False)[:3000])
