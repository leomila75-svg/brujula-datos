"""Diagnóstico (28-dic-2026): fuente pública del bono de Taiwán a 10 años (TPEx, bolsa de bonos de Taipéi)."""
import json, os, re, requests
UA = {"User-Agent": "Mozilla/5.0 (brujula-de-mercado)"}
os.makedirs("diagnostico", exist_ok=True)
out = []
def p(*a):
    s = " ".join(str(x) for x in a); print(s); out.append(s)
try:
    sw = requests.get("https://www.tpex.org.tw/openapi/swagger.json", headers=UA, timeout=40).json()
    for path, v in sw.get("paths", {}).items():
        d = json.dumps(v, ensure_ascii=False)
        if re.search(r"(?i)bond|債|殖利率|benchmark|指標", path + d):
            p("PATH", path, "|", (v.get("get") or {}).get("summary", "")[:120])
except Exception as e:
    p("swagger", e)
for u in ["https://www.tpex.org.tw/openapi/v1/bond_ISSBD5_data", "https://www.tpex.org.tw/openapi/v1/tpex_bond_benchmark",
          "https://www.tpex.org.tw/web/bond/tradeinfo/govbond/GovBondDaily_result.php?l=en-us&d=2026/12/24",
          "https://www.tpex.org.tw/web/bond/publish/govbond_benchmark/benchmark_result.php?l=en-us&d=2026/12/24"]:
    try:
        r = requests.get(u, headers=UA, timeout=40)
        p("URL", u, r.status_code, r.headers.get("content-type"), r.text[:600].replace("\n", " "))
    except Exception as e:
        p("URL", u, e)
open("diagnostico/taiwan.txt", "w").write("\n".join(out))
