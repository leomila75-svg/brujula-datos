"""Diagnóstico: estructura y licencia del archivo histórico del Market Probability Tracker (Fed de Atlanta)."""
import io, json, os, sys
sys.path.insert(0, os.path.dirname(__file__))
from comun import get
import pandas as pd

u = "https://www.atlantafed.org/-/media/Project/Atlanta/FRBA/Documents/research-and-data/data/market-probability-tracker/mpt_histdata.xlsx"
xl = pd.ExcelFile(io.BytesIO(get(u, timeout=(10, 180)).content))
out = {}
for h in xl.sheet_names:
    df = xl.parse(h, header=None)
    out[h] = {"forma": list(df.shape), "inicio": df.head(25).astype(str).values.tolist()}
    if h == "DATA":
        df2 = xl.parse(h)
        out[h]["columnas"] = [str(c) for c in df2.columns]
        out[h]["final"] = df2.tail(30).astype(str).values.tolist()
        for c in df2.columns[:6]:
            try:
                out[h].setdefault("unicos", {})[str(c)] = [str(x) for x in df2[c].dropna().unique()[-15:]]
            except Exception:
                pass
os.makedirs("diagnostico", exist_ok=True)
json.dump(out, open("diagnostico/mpt.json", "w"), ensure_ascii=False, indent=1, default=str)
print(json.dumps({h: out[h]["forma"] for h in out}))
