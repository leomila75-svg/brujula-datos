"""Diagnóstico 3 (23-dic-2026): qué índice MSCI de CNBC es EM EMEA y cómo se reparten EM, Asia y Latam
(regresiones de retornos diarios con índices del mismo horario de cierre)."""
import json, os, math
import numpy as np
import fuentes as F

D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "diagnostico")
syms = [".dMIEF00000NUS", ".dMIMS00000NUS", ".dMIAS00000NUS", ".dMILA00000NUS", ".dMIME00000NUS", ".dMIEMA0000NUS",
        ".dMIEE00000NUS", ".dMICN00000NUS", ".dMITW00000NUS", ".dMIKR00000NUS", ".dMIIN00000NUS", ".dMIBR00000NUS",
        ".dMIMX00000NUS", ".dMICO00000NUS", ".dMIZA00000NUS"]
S = {s: F.cnbc_bars(s, beg="2007-01-01") for s in syms}
dias = sorted(set.intersection(*[set(v) for v in S.values() if v]))
R = {s: np.diff(np.log([S[s][d] for d in dias])) for s in syms if S[s]}
out = {"dias": [dias[0], dias[-1], len(dias)]}


def ols(y, xs, desde=0):
    Y = R[y][desde:]
    X = np.column_stack([R[x][desde:] for x in xs])
    b, res, *_ = np.linalg.lstsq(X, Y, rcond=None)
    r2 = 1 - ((Y - X @ b) ** 2).sum() / ((Y - Y.mean()) ** 2).sum()
    return {"b": [round(float(v), 4) for v in b], "r2": round(float(r2), 5), "x": xs}


n = len(dias) - 1
ult = max(0, n - 500)            # últimos ~2 años
out["EF_MS_LA_ME"] = ols(".dMIEF00000NUS", [".dMIMS00000NUS", ".dMILA00000NUS", ".dMIME00000NUS"], ult)
out["EF_MS_LA_EMA"] = ols(".dMIEF00000NUS", [".dMIMS00000NUS", ".dMILA00000NUS", ".dMIEMA0000NUS"], ult)
out["EF_MS_LA_EE"] = ols(".dMIEF00000NUS", [".dMIMS00000NUS", ".dMILA00000NUS", ".dMIEE00000NUS"], ult)
out["EF_AS_LA_EMA"] = ols(".dMIEF00000NUS", [".dMIAS00000NUS", ".dMILA00000NUS", ".dMIEMA0000NUS"], ult)
out["MS_CN_TW_KR_IN"] = ols(".dMIMS00000NUS", [".dMICN00000NUS", ".dMITW00000NUS", ".dMIKR00000NUS", ".dMIIN00000NUS"], ult)
out["LA_BR_MX_CO"] = ols(".dMILA00000NUS", [".dMIBR00000NUS", ".dMIMX00000NUS", ".dMICO00000NUS"], ult)
out["EMA_ZA"] = ols(".dMIEMA0000NUS", [".dMIZA00000NUS"], ult)
out["ME_ZA"] = ols(".dMIME00000NUS", [".dMIZA00000NUS"], ult)
# mismas regresiones en 2010-2012 para ver estabilidad
out["EF_MS_LA_EMA_2010"] = ols(".dMIEF00000NUS", [".dMIMS00000NUS", ".dMILA00000NUS", ".dMIEMA0000NUS"], 700) if n > 1500 else None
with open(os.path.join(D, "v53c.json"), "w") as fh:
    json.dump(out, fh, indent=1, default=str)
print(json.dumps(out)[:2000])
