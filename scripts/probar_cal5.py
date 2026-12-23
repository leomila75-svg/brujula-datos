"""Diagnóstico (23-dic): eventos de Colombia y emergentes en FXStreet y eventos del DANE."""
import json, datetime as dt, os
from comun import get
import calendario as C
hoy = dt.date.today()
js = get(C.FXS.format(a=(hoy - dt.timedelta(days=10)).isoformat(), b=(hoy + dt.timedelta(days=21)).isoformat()), headers=C.FXS_H, tries=2, timeout=(10, 60)).json()
out = {"co_em": [{k: x.get(k) for k in ("dateUtc", "countryCode", "name", "volatility", "actual", "consensus", "previous", "unit", "ratioDeviation")}
                 for x in js if x.get("countryCode") in ("CO", "BR", "MX", "CL", "PE")]}
try:
    out["dane"] = C.eventos_dane()
except Exception as e:
    out["dane_error"] = str(e)
try:
    out["manual"] = C.eventos_manuales()
except Exception as e:
    out["manual_error"] = str(e)
D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "diagnostico"); os.makedirs(D, exist_ok=True)
json.dump(out, open(os.path.join(D, "cal5.json"), "w"), ensure_ascii=False, indent=1, default=str)
print(len(out["co_em"]))
