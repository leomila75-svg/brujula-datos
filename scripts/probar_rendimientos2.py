"""Prueba en GitHub: descarga la historia larga y arma rendimientos.json; guarda un resumen para revisar."""
import json, math, os, sys, shutil
sys.path.insert(0, os.path.dirname(__file__))
import rendimientos as R
from comun import RAIZ

info = R.descargar(historia=True)
pesos = json.load(open(os.path.join(RAIZ, "datos", "valoracion.json"))).get("pesos_emx")
res = R.construir_rendimientos(pesos)
js = json.load(open(os.path.join(RAIZ, "datos", "rendimientos.json")))
resumen = {"descarga": info, "construir": res, "tam_kb": round(os.path.getsize(os.path.join(RAIZ, "datos", "rendimientos.json")) / 1024), "bloques": {}}
n = js["n"]
for k, b in js["bloques"].items():
    r = b["r"]; f = b["fx"] or [0] * n
    ok = [x for x in r if x is not None]
    nul = len(r) - len(ok)
    # rentabilidad anualizada en moneda de origen y en USD de los últimos 5 años (1260 días)
    def anual(xs, dias):
        xs = [x for x in xs[-dias:] if x is not None]
        return round((math.exp(sum(xs) / js["escala"] * 252 / max(1, len(xs))) - 1) * 100, 2)
    usd = [a + (c or 0) if a is not None else None for a, c in zip(r, f)]
    vol = [x / js["escala"] for x in ok[-1260:]]
    m = sum(vol) / len(vol); sd = (sum((x - m) ** 2 for x in vol) / len(vol)) ** 0.5 * 252 ** 0.5 * 100
    resumen["bloques"][k] = {"nombre": b["nombre"], "nulos": nul, "anual5_origen": anual(r, 1260), "anual5_usd": anual(usd, 1260),
                             "vol5": round(sd, 1), "ultimo": r[-1]}
resumen["estres"] = {k: {"nombre": e["nombre"], "usdcop": e["usdcop"], **{b: e["bloques"][b] for b in e["bloques"]}} for k, e in js["estres"].items()}
os.makedirs("diagnostico", exist_ok=True)
json.dump(resumen, open("diagnostico/rendimientos_resumen.json", "w"), ensure_ascii=False, indent=1)
shutil.copy(os.path.join(RAIZ, "datos", "rendimientos.json"), "diagnostico/rendimientos_prueba.json")
print(json.dumps(resumen, ensure_ascii=False)[:3000])
