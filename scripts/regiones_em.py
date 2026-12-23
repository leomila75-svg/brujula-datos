"""Emergentes sin China por región (v5.3, 23-dic-2026): Asia sin China, Latinoamérica (con y sin Colombia) y
«Otros emergentes» (EMEA: Europa emergente, Medio Oriente y África).

Fuente: índices MSCI netos en dólares que publica CNBC, todos con el mismo horario de cierre que MSCI Emergentes
(se verificó por regresión el 23-dic-2026: EM = 0,816 EM Asia + 0,073 EM Latam + 0,111 EM EMEA, R² 0,9998):
  EM Asia .dMIMS00000NUS · EM Latam .dMILA00000NUS · EM EMEA .dMIEE00000NUS · China .dMICN00000NUS ·
  Colombia .dMICO00000NUS · Emergentes .dMIEF00000NUS.

Asia sin China y Latam sin Colombia se arman por diferencia de capitalización: la parte (China, Colombia) pesa en el
total lo que dice la ficha MSCI más reciente (ancla) y ese peso se mueve con el desempeño relativo de cada índice.
"""
import math

SIMBOLOS = {"MSCI_AS": ".dMIMS00000NUS", "MSCI_LA": ".dMILA00000NUS", "MSCI_EMEA": ".dMIEE00000NUS",
            "MSCI_CO": ".dMICO00000NUS"}
# Respaldo si no hay fichas (fichas MSCI al 30-nov-2026).
DEF = {"fecha": "2026-11-30", "cn_en_asia": 0.2469, "co_en_latam": 0.0245,
       "en_emxc": {"as": 0.776, "la": 0.0861, "ot": 0.1379}}
# Monedas de cada región (pesos de las fichas MSCI; el riyal y las monedas del Golfo están atadas al dólar).
MON_AS = {"TW": 43.97, "KR": 29.33, "IN": 22.43, "TH": 1.55, "MY": 1.54, "ID": 1.0}
MON_LA = {"BR": 59.58, "MX": 26.09, "CL": 6.34, "PE": 5.55, "CO": 2.45}
MON_OT = {"SA": 30.0, "ZA": 27.0, "AE": 11.0, "QA": 6.0, "KW": 6.0, "PL": 7.0, "TR": 4.0, "GR": 4.0, "HU": 2.0, "CZ": 1.0}


def anclas(meta):
    """Pesos de ancla desde las fichas MSCI guardadas en pe_msci.json (_meta): EM, EM ex China, EM Latam y
    EM Asia ex China. Si falta alguna, el respaldo."""
    try:
        em, emx = meta["em"]["paises"], meta["emx"]["paises"]
        la, axc = meta["la"]["paises"], meta["as"]["paises"]
        axc_em = em["Taiwan"] / axc["Taiwan"]                 # Asia sin China dentro de EM
        cn_en_asia = em["China"] / 100 / (axc_em + em["China"] / 100)
        en_as = emx["Taiwan"] / axc["Taiwan"]
        en_la = emx["Brazil"] / la["Brazil"]
        return {"fecha": meta["as"]["fecha"], "cn_en_asia": round(cn_en_asia, 4), "co_en_latam": la.get("Colombia", 2.45) / 100,
                "en_emxc": {"as": round(en_as, 4), "la": round(en_la, 4), "ot": round(1 - en_as - en_la, 4)}}
    except Exception:  # noqa: BLE001
        return dict(DEF)


def sin_parte(eje, total, parte, w_ancla, fecha_ancla):
    """Retornos logarítmicos diarios de (total − parte) por diferencia de capitalización. total y parte: niveles
    alineados con eje (listas, None si falta). El peso de la parte se mueve con su desempeño relativo al total."""
    ia = max((i for i, d in enumerate(eje) if d <= fecha_ancla and total[i] and parte[i]), default=None)
    if ia is None:
        return [None] * len(eje)
    Ta, Pa = total[ia], parte[ia]
    out = [None]
    for i in range(1, len(eje)):
        t0, t1, p0, p1 = total[i - 1], total[i], parte[i - 1], parte[i]
        if not (t0 and t1 and p0 and p1):
            out.append(None)
            continue
        w = w_ancla * (p0 / Pa) / (t0 / Ta)                   # peso de la parte al cierre anterior
        w = min(max(w, 0.0), 0.95)
        x = (t1 / t0 - w * (p1 / p0)) / (1 - w)
        out.append(math.log(x) if x > 0 else None)
    return out
