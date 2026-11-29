"""Diagnóstico 4: rutas internas de SUAMECA (TES), cobertura en Wayback de fichas MSCI
(índice principal y variantes que lo traen como comparador), FactSet 2016-2017, COLCAP en CNBC
e IPC del BIS."""
import io, json, re, time, datetime as dt, os
import requests, urllib3

urllib3.disable_warnings()
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/126 Safari/537.36"}
T = (10, 45)
OUT = {"generado": dt.datetime.utcnow().isoformat(timespec="seconds") + "Z"}


def get(url, **kw):
    h = dict(UA); h.update(kw.pop("headers", {}))
    return requests.get(url, headers=h, timeout=kw.pop("timeout", T), **kw)


def step(name):
    def deco(fn):
        t0 = time.time()
        try:
            OUT[name] = fn()
        except Exception as e:  # noqa
            OUT[name] = {"error": f"{type(e).__name__}: {e}"[:300]}
        print(f"{name}: {time.time() - t0:.1f}s", flush=True)
        save()
        return fn
    return deco


def save():
    os.makedirs("diagnostico", exist_ok=True)
    with open("diagnostico/fuentes4.json", "w") as fh:
        json.dump(OUT, fh, ensure_ascii=False, indent=1, default=str)


# ------------------------------------------------------------------ SUAMECA
@step("suameca_rutas")
def _():
    out = {}
    for app in ("https://suameca.banrep.gov.co/descarga-multiple-de-datos/",
                "https://suameca.banrep.gov.co/estadisticas-economicas/"):
        r = get(app, verify=False)
        scripts = re.findall(r'src="([^"]+\.js)"', r.text)
        found = set()
        for s in scripts:
            u = s if s.startswith("http") else app + s.lstrip("/")
            try:
                js = get(u, verify=False, timeout=(10, 60)).text
            except Exception:
                continue
            found |= set(re.findall(r"RestService/([A-Za-z]+)", js))
            found |= {m for m in re.findall(r'"(/?[a-zA-Z\-]+-back/[^"]{3,120})"', js)}
            found |= {m for m in re.findall(r"(https?://[a-z\.]*banrep[a-z\.]*/[^\"'\s]{3,120})", js)}
        out[app] = {"scripts": scripts[:10], "rutas": sorted(found)[:120]}
    base = "https://suameca.banrep.gov.co/estadisticas-economicas-back/rest/estadisticaEconomicaRestService/"
    r = get(base + "consultaSerieActiva?idSeries=640001", verify=False)
    out["serieActiva_640001"] = {"status": r.status_code, "head": r.text[:1500]}
    return out


# ------------------------------------------------------------------ CNBC COLCAP
@step("cnbc_colcap")
def _():
    out = {}
    for s in (".COLCAP", "COLO"):
        u = f"https://ts-api.cnbc.com/harmony/app/bars/{s}/1D/20160101000000/20261127000000/adjusted/EST5EDT.json"
        b = get(u).json().get("barData", {}).get("priceBars", [])
        out[s] = {"n": len(b), "desde": b[0]["tradeTime"][:8] if b else None,
                  "hasta": b[-1]["tradeTime"][:8] if b else None, "ultimo": b[-1]["close"] if b else None}
    return out


# ------------------------------------------------------------------ BIS IPC
@step("bis_ipc")
def _():
    u = ("https://stats.bis.org/api/v1/data/WS_LONG_CPI/M.US+XM+CN+CO+JP+GB+CA+SE+CH+IN+KR+BR+ZA+MX+ID.628"
         "/all?format=csv&startPeriod=2024-01")
    r = get(u, timeout=(10, 60))
    lines = r.text.splitlines()
    last = {}
    hdr = lines[0].split(",") if lines else []
    ia, it, iv = hdr.index("REF_AREA"), hdr.index("TIME_PERIOD"), hdr.index("OBS_VALUE")
    for l in lines[1:]:
        p = l.split(",")
        if len(p) > iv:
            last[p[ia]] = (p[it], p[iv])
    return {"status": r.status_code, "n": len(lines), "ultimo": last}


# ------------------------------------------------------------------ MSCI Wayback
UUIDS = {
    "EMU": ["7395c222-b136-4372-baa7-a4480d7d003c", "df026570-503f-4787-963b-128ac34010b7",
            "32798bd1-7370-451a-a740-eb31dc40adcd", "14d76463-8492-4ba7-9fff-10a988d67cdf",
            "a4e0ecb2-2899-44ed-a315-fa6e57d43130", "a8c8c545-c42c-4137-88be-922ba81878a0",
            "781997fd-f664-4a94-a1e5-8f943523c143", "71a4ca9a-754d-46cb-a901-9d782931775a",
            "48e1bfe8-5af2-4304-bdf1-e98b0c136940", "8508a1c3-f721-48f1-afc6-a15d095ac70b",
            "8835c87b-017b-41ef-b455-ae35e2f03484", "724f080f-8595-403c-838b-c4f587ecc775",
            "8f81f849-0399-4f76-8f74-2cfe7e5f1fca", "836d1647-816d-44b8-9e62-f99951582aec",
            "fe358c87-a557-4d2a-b1d2-f0c0c96bbdbb", "589f3f16-33b4-430f-9152-bd3ca34595d0",
            "32835be6-bdcc-4549-8737-a1227851b482", "bbc20658-316d-40e5-aa1e-d2c6022bca48",
            "90efe26e-fd16-418b-b43b-0d8670b03cc6", "7a760d48-8914-7ec4-dc34-5b5665865512",
            "aa7c2733-b15c-42cc-8e16-0bc3df5e4ba5", "63de652f-dd43-4e78-9417-4f092c853ba0"],
    "China": ["e67c4c7b-b016-4e59-a460-b42574cde2e6", "9249c230-ad71-44e6-9788-25c45cd56106",
              "99fc47ae-0b1f-fcf5-47b6-91b3abfa8679", "75f73c6a-43cc-0e33-e14b-c389d7acc0d1",
              "97fad85e-b877-4597-80f3-f17a592b502c", "b39c7f2f-21c7-4fb6-9fa3-d0a19babcf17",
              "a2f3125e-56f3-48bf-8aa5-66f780ee4cb3", "be0a68cd-8c8b-4c54-9419-9fc55a44b7f2",
              "8a960593-99bf-4e89-a93d-1e1b15e8c982", "48fade10-3f04-4896-82a2-ca8594bae221",
              "865563d8-581a-4818-b4a5-436eaf5bb7cc", "01d7b3fe-1f9e-4347-9073-7af51fd02ec0",
              "2da7d324-61aa-49eb-8787-1866ebf453d3", "db0bcd1c-9f3b-4735-b30a-5e23b668ff86"],
    "EM_ACWI": ["c0db0a48-01f2-4ba9-ad01-226fd5678111", "a71b65b5-d0ea-4b5c-a709-24b1213bc3c5",
                "aad764ed-657c-4399-8be0-89320ad12547", "8d97d244-4685-4200-a24c-3e2942e3adeb",
                "6b27a137-519a-4bfe-a0bf-43be067b7462"],
    "Colombia": ["6386f1c9-ab47-4185-8196-4f0d0ab3d3cc", "3be2c686-0fc9-445e-bd6a-ca2f1fa581a0"],
}


def cdx_months(url):
    q = ("http://web.archive.org/cdx/search/cdx?url=" + url + "&fl=timestamp,mimetype&filter=statuscode:200"
         "&output=json&collapse=timestamp:6")
    for k in range(3):
        try:
            r = get(q, timeout=(10, 60))
            if r.status_code == 200:
                rows = r.json()[1:] if r.text.strip() else []
                return sorted({x[0][:6] for x in rows if "pdf" in x[1] or x[1] in ("unk", "application/octet-stream")})
        except Exception:
            pass
        time.sleep(4 * (k + 1))
    return None


@step("msci_cobertura")
def _():
    out = {}
    for grp, ids in UUIDS.items():
        per, union = {}, set()
        for uid in ids:
            ms = set()
            for host in ("msci.com", "support.msci.com"):
                m = cdx_months(f"{host}/documents/10199/{uid}")
                if m:
                    ms |= set(m)
                time.sleep(1.2)
            per[uid[:8]] = len(ms)
            union |= ms
        yrs = {}
        for m in union:
            yrs[m[:4]] = yrs.get(m[:4], 0) + 1
        out[grp] = {"meses_union": len(union), "desde": min(union) if union else None,
                    "por_anio": dict(sorted(yrs.items())), "por_uuid": per}
    return out


# ------------------------------------------------------------------ FactSet archivo
@step("factset_archivo")
def _():
    out = {}
    for k, pref, fr, to in (("websitefiles", "factset.com/websitefiles/PDFs/earningsinsight/", "2016", "2017"),
                            ("hubfs_insight", "insight.factset.com/hubfs/Resources%20Section/Research%20Desk/Earnings%20Insight/", "2016", "2018")):
        q = ("http://web.archive.org/cdx/search/cdx?url=" + pref + "&matchType=prefix&fl=timestamp,original"
             f"&filter=statuscode:200&from={fr}&to={to}&collapse=urlkey&output=json&limit=3000")
        rows = []
        for kk in range(3):
            try:
                r = get(q, timeout=(10, 90))
                rows = r.json()[1:]
                break
            except Exception:
                time.sleep(5)
        names = sorted({x[1].rsplit("/", 1)[-1] for x in rows if "nsight_" in x[1]})
        out[k] = {"n": len(names), "primeros": names[:8], "ultimos": names[-5:]}
        if names:
            pick = [x for x in rows if re.search(r"(_11\.1\d\.16|_1118|_111816)", x[1])] or rows[:1]
            ts, url = pick[0]
            time.sleep(1)
            rr = get(f"https://web.archive.org/web/{ts}id_/{url}", timeout=(10, 90))
            txt = ""
            if b"%PDF" in rr.content[:10]:
                from pypdf import PdfReader
                rd = PdfReader(io.BytesIO(rr.content))
                txt = "\n".join((p.extract_text() or "") for p in rd.pages[:8])
            i = txt.find("P/E ratio")
            out[k]["lectura"] = {"url": url, "pdf": b"%PDF" in rr.content[:10],
                                 "pe": re.findall(r"forward 12-month P/E ratio[^.]{0,90}?(\d+\.\d)", txt)[:3],
                                 "trozo": txt[max(0, i - 150):i + 200]}
        time.sleep(2)
    return out


print("total listo", flush=True)
