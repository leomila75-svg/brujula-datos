"""Diagnóstico 2 (23-dic-2026): identidad de los índices MSCI regionales de CNBC (EM Asia, Latam, Colombia, EMEA),
correlaciones con ETF de referencia y ficha MSCI de EMEA."""
import json, os, math
from comun import get, pdf_text
import fuentes as F

D = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "diagnostico")
out = {}
S = {}
for s in (".dMIAS00000NUS", ".dMIMS00000NUS", ".dMILA00000NUS", ".dMICO00000NUS", ".dMIEF00000NUS", ".dMICN00000NUS",
          ".dMIEE00000NUS", ".dMIME00000NUS", ".dMIEMA0000NUS", ".dMIEZ00000NUS", ".dMIEX00000NUS", ".dMIXC00000NUS",
          ".dMIAJ00000NUS", ".dMIZA00000NUS", ".dMITW00000NUS", ".dMIKR00000NUS", ".dMIIN00000NUS", ".dMIBR00000NUS",
          ".dMIMX00000NUS", ".dMISA00000NUS", ".MIMS00000PUS", ".MIAS00000PUS",
          "EEMA", "AAXJ", "ILF", "EMXC", "EZA", "EEM"):
    try:
        S[s] = F.cnbc_bars(s, beg="2015-01-01")
    except Exception as e:  # noqa
        S[s] = {}
out["n"] = {k: (len(v), max(v) if v else None, v[max(v)] if v else None) for k, v in S.items()}


def rets(s):
    ks = sorted(s)
    return {ks[i]: math.log(s[ks[i]] / s[ks[i - 1]]) for i in range(1, len(ks)) if s[ks[i - 1]] > 0}


def corr(a, b, lag=0):
    ra, rb = rets(a), rets(b)
    ks = sorted(set(ra) & set(rb))
    if lag:
        kb = sorted(rb)
        ix = {k: i for i, k in enumerate(kb)}
        pares = [(ra[k], rb[kb[ix[k] + lag]]) for k in ks if ix[k] + lag < len(kb)]
    else:
        pares = [(ra[k], rb[k]) for k in ks]
    if len(pares) < 50:
        return None
    x, y = zip(*pares)
    mx, my = sum(x) / len(x), sum(y) / len(y)
    cov = sum((a - mx) * (b - my) for a, b in pares)
    va, vb = sum((a - mx) ** 2 for a in x), sum((b - my) ** 2 for b in y)
    return round(cov / math.sqrt(va * vb), 3)


C = {}
for a in (".dMIAS00000NUS", ".dMIMS00000NUS", ".MIMS00000PUS", ".MIAS00000PUS"):
    for b in ("EEMA", "AAXJ"):
        if S.get(a) and S.get(b):
            C[f"{a}~{b}"] = (corr(S[a], S[b]), corr(S[a], S[b], 1))
for a, b in ((".dMILA00000NUS", "ILF"), (".dMIEF00000NUS", "EEM"), (".dMIEE00000NUS", "EZA")):
    if S.get(a) and S.get(b):
        C[f"{a}~{b}"] = (corr(S[a], S[b]), corr(S[a], S[b], 1))
out["corr"] = C
# Ajuste: r_EM ≈ wA r_A + wL r_L + resto (MCO simple con dos regresores) para ver qué índice de Asia cuadra.
fichas = {}
for nm in ("msci-emerging-markets-emea-index-usd-net.pdf", "msci-em-europe-middle-east-and-africa-index-usd-net.pdf",
           "msci-emerging-markets-europe-middle-east-and-africa-index-usd-net.pdf", "msci-em-emea-index-usd-net.pdf",
           "msci-emerging-markets-emea-net.pdf", "msci-emerging-markets-index-usd-net.pdf", "msci-colombia-index-usd-net.pdf",
           "msci-emerging-markets-asia-index-usd-net.pdf", "msci-em-asia-index-usd-net.pdf"):
    try:
        r = get("https://www.msci.com/documents/10199/255599/" + nm, tries=1, timeout=(10, 60))
        info = {"status": r.status_code}
        if r.status_code == 200 and r.content[:4] == b"%PDF":
            p = F.msci_parse(pdf_text(r.content, 3))
            info["parse"] = p and {k: p[k] for k in ("fecha", "titulo", "nombres", "filas", "paises")}
        fichas[nm] = info
    except Exception as e:  # noqa
        fichas[nm] = f"error {str(e)[:80]}"
out["fichas"] = fichas
with open(os.path.join(D, "v53b.json"), "w") as fh:
    json.dump(out, fh, ensure_ascii=False, indent=1, default=str)
print("ok")
