"""Diagnóstico: resumen del último día del Market Probability Tracker (media y probabilidades por ventana)."""
import io, json, os, sys
sys.path.insert(0, os.path.dirname(__file__))
from comun import get
import pandas as pd

u = "https://www.atlantafed.org/-/media/Project/Atlanta/FRBA/Documents/research-and-data/data/market-probability-tracker/mpt_histdata.xlsx"
df = pd.read_excel(io.BytesIO(get(u, timeout=(10, 180)).content), sheet_name="DATA")
df["value"] = pd.to_numeric(df["value"], errors="coerce")
ult = df["date"].max()
out = {"fecha": str(ult), "ventanas": {}}
for f in sorted(df["date"].unique())[-6:]:
    d = df[(df["date"] == f) & df["field"].isin(["Rate: mean", "Rate: 25th percentile", "Rate: 75th percentile", "Prob: cut", "Prob: hike"])]
    piv = d.pivot_table(index="reference_start", columns="field", values="value", aggfunc="first")
    out["ventanas"][str(f)] = {str(k)[:10]: {c: round(float(v), 2) for c, v in r.items()} for k, r in piv.iterrows()}
out["rango_objetivo"] = str(df[df["date"] == ult]["target_range"].iloc[0])
os.makedirs("diagnostico", exist_ok=True)
json.dump(out, open("diagnostico/mpt_resumen.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps(out["ventanas"][str(ult)], ensure_ascii=False)[:1500])
