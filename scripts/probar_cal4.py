"""Diagnóstico (23-dic-2026): calendario de FXStreet con datos observados (estructura completa)."""
import json, os, requests
os.makedirs("diagnostico", exist_ok=True)
H = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
     "Accept": "application/json", "Referer": "https://www.fxstreet.com/", "Origin": "https://www.fxstreet.com"}
u = "https://calendar-api.fxstreet.com/en/api/v1/eventDates/2026-12-14T00:00:00Z/2026-12-23T23:59:59Z"
r = requests.get(u, headers=H, timeout=60)
j = r.json()
print(r.status_code, len(j))
paises = {}
for x in j:
    paises[x.get("countryCode")] = paises.get(x.get("countryCode"), 0) + 1
print(paises)
sel = [x for x in j if x.get("countryCode") in ("US", "EMU", "DE", "CN", "CO", "BR", "MX", "JP", "UK") and x.get("volatility") in ("HIGH", "MEDIUM")]
json.dump({"n": len(j), "paises": paises, "muestra": j[:3], "sel": sel}, open("diagnostico/cal4.json", "w"), ensure_ascii=False, indent=1)
