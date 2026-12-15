"""El mercado hoy: síntesis escrita con IA y audio con voz neuronal.

1. Reúne los movimientos del mercado (Yahoo Finance, cierres y precios del día), la agenda económica
   (datos/calendario.json) y titulares públicos de CNBC, Bloomberg, Investing.com y medios colombianos (RSS y
   Google Noticias).
2. Pide a un modelo de lenguaje (Gemini si hay clave; si no, un modelo abierto que corre en el mismo proceso) una
   síntesis propia en español para Global y para Colombia: qué pasó, por qué, qué implica para cada mercado, qué
   vigilar, con las fuentes. El texto es original: los titulares solo se citan y enlazan.
3. Convierte la locución a audio con Kokoro (voz neuronal de código abierto, Apache 2.0) y la publica en la rama
   «audio» (se reemplaza en cada corrida, para que el repositorio no crezca).
4. Escribe datos/mercado_hoy.json. Si algo falla, conserva el archivo anterior (la app usa su lectura por reglas).
"""
import datetime as dt
import html
import json
import os
import re
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

import requests

RAIZ = Path(__file__).resolve().parent.parent
SALIDA = RAIZ / "datos" / "mercado_hoy.json"
UA = {"User-Agent": "Mozilla/5.0 (brujula-de-mercado; +https://github.com/leomila75-svg/brujula-datos)"}
COT = dt.timezone(dt.timedelta(hours=-5))
VOZ = os.environ.get("VOZ", "ef_dora")  # Dora: voz femenina (elegida el 14-dic)
# Quién escribe: Gemini (gratis con una clave de Google AI Studio, si se guarda como secreto GEMINI_API_KEY) y, si no
# hay clave o falla, un modelo abierto (Qwen3 de 8.000 millones de parámetros) que corre dentro del mismo proceso de
# GitHub con llama.cpp, sin cuentas ni costo. GitHub Models, la opción gratuita prevista, fue retirado por GitHub.
PROVEEDORES = []
if os.environ.get("GEMINI_API_KEY"):
    PROVEEDORES += [{"nombre": m, "modelo": m, "url": "https://generativelanguage.googleapis.com/v1beta/openai/chat/completions",
                     "cab": {"Authorization": "Bearer " + os.environ["GEMINI_API_KEY"]}, "espera": 120} for m in ("gemini-2.5-flash", "gemini-2.0-flash")]
if os.environ.get("LLM_LOCAL"):
    PROVEEDORES.append({"nombre": os.environ.get("LLM_NOMBRE", "modelo abierto"), "modelo": "local",
                        "url": os.environ["LLM_LOCAL"].rstrip("/") + "/v1/chat/completions", "cab": {}, "espera": 1500})

ACTIVOS = [  # (código Yahoo, nombre, tipo, id en la app)
    ("^GSPC", "S&P 500", "acc", "spy"), ("^NDX", "Nasdaq 100", "acc", "qqq"), ("^STOXX50E", "Euro Stoxx 50", "acc", "ezu"), ("^N225", "Nikkei 225", "acc", "ewj"),
    ("EEM", "Emergentes (EEM)", "acc", "eem"), ("EMXC", "Emergentes sin China (EMXC)", "acc", "emxc"), ("MCHI", "China (MCHI)", "acc", "mchi"),
    ("ILF", "Latinoamérica (ILF)", "acc", "ilf"), ("COLO", "Colombia (COLO)", "acc", "colo"),
    ("^VIX", "VIX", "vix", ""), ("^TNX", "Tesoro EE.UU. 10 años", "tasa", "dgs10"), ("DX-Y.NYB", "Dólar (DXY)", "fx", "broad"), ("COP=X", "Dólar/peso colombiano", "fx", "usdcop"),
    ("BZ=F", "Petróleo Brent", "cmd", "brent"), ("GC=F", "Oro", "cmd", "gold"), ("HG=F", "Cobre", "cmd", "copper"), ("BTC-USD", "Bitcoin", "cmd", "btc"),
]
RSS = [  # (medio, url, ámbito)
    ("CNBC", "https://www.cnbc.com/id/100003114/device/rss/rss.html", "global"),
    ("CNBC", "https://www.cnbc.com/id/20910258/device/rss/rss.html", "global"),
    ("CNBC", "https://www.cnbc.com/id/10000664/device/rss/rss.html", "global"),
    ("Bloomberg", "https://feeds.bloomberg.com/markets/news.rss", "global"),
    ("Investing.com", "https://www.investing.com/rss/news_25.rss", "global"),
    ("Investing.com", "https://www.investing.com/rss/news.rss", "global"),
    ("Google Noticias", "https://news.google.com/rss/search?q=mercados+OR+bolsa+OR+Fed+OR+Wall+Street+when:1d&hl=es-419&gl=US&ceid=US:es-419", "global"),
    ("Google Noticias", "https://news.google.com/rss/search?q=(d%C3%B3lar+OR+TES+OR+Colcap+OR+%22Banco+de+la+Rep%C3%BAblica%22+OR+inflaci%C3%B3n)+Colombia+when:1d&hl=es-419&gl=CO&ceid=CO:es-419", "colombia"),
    ("Google Noticias", "https://news.google.com/rss/search?q=site:larepublica.co+OR+site:valoraanalitik.com+OR+site:portafolio.co+when:1d&hl=es-419&gl=CO&ceid=CO:es-419", "colombia"),
]


def log(*a):
    print(*a, flush=True)


# ------------------------------------------------------------------ mercado
def num(x, d, signo=False):
    t = f"{abs(x):,.{d}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return (("+" if x > 0 else "−" if x < 0 else "") if signo else ("−" if x < 0 else "")) + t


def cotizaciones():
    out = []
    for sym, nombre, tipo, ida in ACTIVOS:
        try:
            r = requests.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{requests.utils.quote(sym)}",
                             params={"range": "1mo", "interval": "1d"}, headers=UA, timeout=20)
            j = r.json()["chart"]["result"][0]
            c = [x for x in j["indicators"]["quote"][0]["close"] if x is not None]
            meta = j["meta"]
            last = meta.get("regularMarketPrice") or c[-1]
            prev = meta.get("chartPreviousClose") if len(c) < 2 else c[-2]
            if c and abs(c[-1] - last) / max(1e-9, abs(last)) > 1e-6:
                prev = c[-1]  # el último cierre ya es de ayer: hoy va en curso
            wk = c[-6] if len(c) >= 6 else c[0]
            mo = c[0]
            # Texto ya en formato colombiano (coma decimal, signo explícito) para que el modelo lo copie sin errores.
            if tipo == "tasa":  # rendimiento en %: los cambios van en puntos básicos
                out.append(f"[{ida}] {nombre}: {num(last, 2)} %; hoy {num((last - prev) * 100, 0, True)} pb, 5 días {num((last - wk) * 100, 0, True)} pb, 1 mes {num((last - mo) * 100, 0, True)} pb")
            else:
                out.append(f"[{ida or '-'}] {nombre}: {num(last, 2)}; hoy {num((last / prev - 1) * 100, 2, True)} %, 5 días {num((last / wk - 1) * 100, 1, True)} %, 1 mes {num((last / mo - 1) * 100, 1, True)} %")
        except Exception as e:  # noqa: BLE001
            log("cotización", sym, e)
        time.sleep(0.4)
    return out


def agenda():
    try:
        c = json.loads((RAIZ / "datos" / "calendario.json").read_text())
    except Exception:  # noqa: BLE001
        return []
    hoy = dt.datetime.now(COT)
    out = []
    for e in c.get("eventos", []):
        try:
            f = dt.datetime.fromisoformat(e["fecha"])
        except Exception:  # noqa: BLE001
            continue
        if -1 <= (f - hoy).total_seconds() / 86400 <= 3:
            out.append({"fecha": f.strftime("%Y-%m-%d %H:%M"), "region": e.get("region"), "evento": e.get("titulo"), "impacto": e.get("impacto"),
                        "pronostico": e.get("pronostico"), "anterior": e.get("anterior"), "ultimo": e.get("ultimo")})
    return out[:14]


def titulares():
    vistos, out = set(), []
    ahora = dt.datetime.now(dt.timezone.utc)
    for medio, url, ambito in RSS:
        try:
            r = requests.get(url, headers=UA, timeout=20)
            r.raise_for_status()
            raiz = ET.fromstring(r.content)
        except Exception as e:  # noqa: BLE001
            log("rss", medio, url[:60], e)
            continue
        n = 0
        for it in raiz.iter("item"):
            t = html.unescape((it.findtext("title") or "").strip())
            link = (it.findtext("link") or "").strip()
            fuente = medio
            src = it.find("source")
            if medio == "Google Noticias" and src is not None and src.text:
                fuente = src.text.strip()
                t = re.sub(r"\s+-\s+[^-]+$", "", t)
            desc = re.sub(r"<[^>]+>", " ", html.unescape(it.findtext("description") or ""))
            desc = re.sub(r"\s+", " ", desc).strip()[:160]
            pub = it.findtext("pubDate") or ""
            try:
                fp = dt.datetime.strptime(pub[:25].strip(), "%a, %d %b %Y %H:%M:%S")
                fp = fp.replace(tzinfo=dt.timezone.utc)
                if (ahora - fp).total_seconds() > 36 * 3600:
                    continue
                hora = fp.astimezone(COT).strftime("%d/%m %H:%M")
            except Exception:  # noqa: BLE001
                hora = ""
            k = re.sub(r"\W+", " ", t.lower())[:70]
            if not t or k in vistos:
                continue
            vistos.add(k)
            out.append({"id": len(out) + 1, "medio": fuente, "titulo": t, "resumen": desc if desc and desc.lower() != t.lower() else "", "hora": hora, "url": link, "ambito": ambito})
            n += 1
            if n >= (14 if ambito == "global" else 12):
                break
    return out


# ------------------------------------------------------------------ modelo de lenguaje (GitHub Models)
SISTEMA = """Eres el estratega jefe de mercados de una administradora de pensiones en Colombia. Escribes «El mercado hoy» para clientes de pensiones voluntarias e inversionistas: claro, sobrio, en español de Colombia, sin jerga innecesaria, en tercera persona y sin recomendar comprar o vender nada.
Reglas:
- Conecta las noticias con los movimientos: qué pasó, por qué pasó (las noticias o datos que lo explican) y qué implica para cada mercado.
- Usa solo las cifras de MOVIMIENTOS (cópialas tal como están, con coma decimal) y los hechos de TITULARES y AGENDA. No inventes cifras, fechas, causas ni declaraciones. Si algo no está en los datos, no lo afirmes.
- Atribuye una causa solo si un titular la explica; si no, di que el movimiento acompaña a otro o que no hay una causa clara.
- Ignora titulares que no tengan relación con los mercados financieros o la economía.
- «vigilar» sale de la AGENDA (con su día) o de riesgos concretos de los titulares.
- Escribe con tus propias palabras: no copies frases de los titulares. Cita las fuentes por su número.
- Responde SOLO con un objeto JSON válido, sin texto adicional."""

ESQUEMA = """{
 "titular": "una frase de máximo 14 palabras que diga la causa principal y el efecto",
 "resumen": "2 o 3 frases (máximo 60 palabras) con lo esencial",
 "parrafos": ["qué pasó (cifras clave)", "por qué (las noticias o datos detrás)", "qué implica"],
 "implicaciones": [{"mercado": "nombre corto", "texto": "una o dos frases"}],
 "vigilar": ["evento o riesgo concreto de los próximos días (máximo 3)"],
 "fuentes": [números de los titulares usados],
 "porque": [{"id": "código entre corchetes de MOVIMIENTOS (por ejemplo spy)", "texto": "por qué se movió hoy, en máximo 25 palabras, respetando el signo de su variación de hoy (si es + subió, si es − bajó); si ningún titular lo explica, di que acompañó al mercado o que no hay una causa clara"}] (los 6 a 8 activos con movimientos más notables; solo en el enfoque GLOBAL; en COLOMBIA deja la lista vacía),
 "locucion": "el mismo análisis escrito para ser escuchado en unos 90 segundos (220 a 260 palabras): frases cortas, sin abreviaturas ni siglas difíciles (di «Estados Unidos», «puntos básicos», «el índice S and P quinientos»), cifras redondeadas a un decimal y escritas como se dicen (por ejemplo, «uno coma cinco por ciento»), sin listas ni paréntesis, con una apertura del tipo «Esto es El mercado hoy» y un cierre breve"
}"""


EN = set("the and of to in is on for with as by at from that this are was be has have its will but after amid stocks shares rise rises fall falls higher lower market markets says".split())
ES = set("el la los las de del y en que por con para se una un su al es como más sube baja mercado mercados dólar tasas".split())


def ingles(t):
    w = re.findall(r"[a-záéíóúñ]+", t.lower())
    return sum(x in EN for x in w) > sum(x in ES for x in w)


def coherente(x, mov):
    """Descarta un «por qué se movió» que contradice el signo del movimiento del día (p. ej., «cayó» si subió)."""
    linea = next((m for m in mov if m.startswith(f"[{x['id']}]")), "")
    m = re.search(r"hoy ([+−-])", linea)
    if not m:
        return True
    sube = m.group(1) == "+"
    t = x["texto"].lower()
    baja_txt = re.search(r"\b(cay|baj|perdi|cae|retroced|se desvaloriz|se debilit)", t)
    sube_txt = re.search(r"\b(subi|sube|gan[oó]|avanz|repunt|se valoriz|se fortalec)", t)
    if sube and baja_txt and not sube_txt:
        return False
    if not sube and sube_txt and not baja_txt:
        return False
    return True


def pedir(ambito, mov, agen, heads):
    foco = ("GLOBAL: mercados de Estados Unidos, Europa, Asia y emergentes, tasas, dólar y materias primas; menciona Colombia solo si es relevante."
            if ambito == "global" else
            "COLOMBIA: peso colombiano (dólar/peso), TES, acciones colombianas (COLCAP, GXG), Banco de la República, inflación y petróleo; conecta con lo que pasa afuera.")
    hs = [h for h in heads if h["ambito"] == ambito] + ([h for h in heads if h["ambito"] == "global"][:8] if ambito == "colombia" else [])
    hs = hs[:16]
    datos = {
        "fecha_hora_colombia": dt.datetime.now(COT).strftime("%A %d de %B de %Y, %H:%M"),
        "enfoque": foco,
        "MOVIMIENTOS": mov,
        "AGENDA": agen,
        "TITULARES": [{"n": h["id"], "medio": h["medio"], "hora": h["hora"], "titulo": h["titulo"], "resumen": h["resumen"]} for h in hs],
    }
    prompt = (f"Datos:\n{json.dumps(datos, ensure_ascii=False)}\n\nEscribe El mercado hoy con este esquema JSON:\n{ESQUEMA}\n\n"
              "IMPORTANTE: escribe TODOS los textos en español de Colombia. Muchos titulares están en inglés: no los copies, "
              "explica su contenido en español con tus palabras. Solo los nombres propios y de índices quedan como son.")
    ultimo = None
    for prov in PROVEEDORES:
        for intento in range(2):
            try:
                cuerpo = {"model": prov["modelo"], "messages": [{"role": "system", "content": SISTEMA}, {"role": "user", "content": prompt}],
                          "temperature": 0.2, "max_tokens": 3000, "response_format": {"type": "json_object"}}
                if prov["modelo"] == "local":
                    cuerpo["chat_template_kwargs"] = {"enable_thinking": False}  # Qwen3: responde sin «pensar» en voz alta
                r = requests.post(prov["url"], headers={"Content-Type": "application/json", **prov["cab"]}, json=cuerpo, timeout=prov["espera"])
                if r.status_code == 429:
                    ultimo = f"{prov['nombre']}: límite de uso (429)"
                    log("modelo", ultimo)
                    break
                if r.status_code >= 400 or "json" not in r.headers.get("content-type", ""):
                    raise ValueError(f"HTTP {r.status_code} {r.headers.get('content-type', '')} · {r.text[:240]!r}")
                txt = r.json()["choices"][0]["message"]["content"]
                txt = re.sub(r"<think>.*?</think>", "", txt, flags=re.S)
                txt = re.sub(r"^```(json)?|```$", "", txt.strip()).strip()
                j = json.loads(txt)
                if not j.get("titular") or not j.get("locucion"):
                    raise ValueError("respuesta incompleta")
                if ingles(j["titular"] + " " + j.get("resumen", "") + " " + j["locucion"][:400]):
                    raise ValueError("respondió en inglés: " + j["titular"][:80])
                usados = {int(x) for x in j.get("fuentes", []) if str(x).isdigit()}
                j["fuentes"] = [{"n": h["id"], "medio": h["medio"], "titulo": h["titulo"], "url": h["url"], "hora": h["hora"]} for h in hs if h["id"] in usados][:8]
                ids = {a[3] for a in ACTIVOS if a[3]}
                j["porque"] = [{"id": str(x.get("id", "")).strip("[] ").lower(), "texto": str(x.get("texto", "")).strip()}
                               for x in (j.get("porque") or []) if isinstance(x, dict)]
                j["porque"] = [x for x in j["porque"] if x["id"] in ids and x["texto"] and coherente(x, mov)][:10]
                j["modelo"] = prov["nombre"]
                return j
            except Exception as e:  # noqa: BLE001
                ultimo = f"{prov['nombre']}: {e}"
                log("modelo", ultimo)
                if "HTTP 4" in str(e):
                    break
                time.sleep(4)
    raise RuntimeError(ultimo or "sin modelo")


# ------------------------------------------------------------------ voz (Kokoro)
def a_voz(textos):
    """textos: {nombre: texto}. Devuelve {nombre: (ruta mp3, segundos)} en una carpeta temporal."""
    from kokoro import KPipeline  # noqa: PLC0415
    import numpy as np  # noqa: PLC0415
    import soundfile as sf  # noqa: PLC0415
    pipe = KPipeline(lang_code="e")
    try:  # acento latinoamericano (seseo) en lugar del de España
        from misaki.espeak import EspeakG2P  # noqa: PLC0415
        pipe.g2p = EspeakG2P(language="es-419")
    except Exception as e:  # noqa: BLE001
        log("es-419 no disponible:", e)
    out = {}
    carpeta = Path("/tmp/voz")
    carpeta.mkdir(exist_ok=True)
    for nombre, (texto, voz) in textos.items():
        partes = [a for _, _, a in pipe(texto, voice=voz, speed=1.0, split_pattern=r"\n+")]
        if not partes:
            continue
        pausa = np.zeros(int(24000 * 0.25), dtype=np.float32)
        audio = np.concatenate([np.concatenate([np.asarray(p, dtype=np.float32), pausa]) for p in partes])
        wav, mp3 = carpeta / f"{nombre}.wav", carpeta / f"{nombre}.mp3"
        sf.write(wav, audio, 24000)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-ac", "1", "-b:a", "64k", str(mp3)], check=True)
        out[nombre] = (mp3, round(len(audio) / 24000, 1))
    return out


def publicar_audio(archivos):
    """Sube los mp3 a la rama «audio» (huérfana, se reemplaza en cada corrida) y devuelve el commit."""
    tmp = Path("/tmp/rama-audio")
    subprocess.run(["rm", "-rf", str(tmp)], check=True)
    tmp.mkdir()
    for nombre, (ruta, _) in archivos.items():
        (tmp / f"{nombre}.mp3").write_bytes(Path(ruta).read_bytes())
    (tmp / "README.md").write_text("Audio de «El mercado hoy» (se reemplaza en cada corrida).\n")
    remoto = subprocess.run(["git", "-C", str(RAIZ), "remote", "get-url", "origin"], capture_output=True, text=True, check=True).stdout.strip()
    cab = subprocess.run(["git", "-C", str(RAIZ), "config", "--get-all", "http.https://github.com/.extraheader"], capture_output=True, text=True).stdout.strip()
    g = ["git", "-C", str(tmp)]
    subprocess.run(g + ["init", "-q", "-b", "audio"], check=True)
    subprocess.run(g + ["config", "user.name", "brujula-bot"], check=True)
    subprocess.run(g + ["config", "user.email", "brujula-bot@users.noreply.github.com"], check=True)
    if cab:
        subprocess.run(g + ["config", "http.https://github.com/.extraheader", cab], check=True)
    subprocess.run(g + ["add", "-A"], check=True)
    subprocess.run(g + ["commit", "-q", "-m", "Audio " + dt.datetime.now(dt.timezone.utc).strftime("%F %H:%M")], check=True)
    subprocess.run(g + ["push", "-q", "-f", remoto, "audio"], check=True)
    return subprocess.run(g + ["rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()


# ------------------------------------------------------------------ principal
def main():
    t0 = time.time()
    previo = json.loads(SALIDA.read_text()) if SALIDA.exists() else {}
    mov = cotizaciones()
    agen = agenda()
    heads = titulares()
    log(f"movimientos {len(mov)} · agenda {len(agen)} · titulares {len(heads)}")
    for m in mov:
        log("  ", m)
    if len(mov) < 6 or len(heads) < 6:
        log("datos insuficientes: se conserva el archivo anterior")
        return 0
    res = {"v": 1, "generado": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "fuentes_rss": sorted({h["medio"] for h in heads})}
    for ambito in ("global", "colombia"):
        try:
            res[ambito] = pedir(ambito, mov, agen, heads)
            log(ambito, "·", res[ambito]["modelo"], "·", res[ambito]["titular"])
        except Exception as e:  # noqa: BLE001
            log(ambito, "sin síntesis:", e)
            if previo.get(ambito):
                res[ambito] = previo[ambito]
                res[ambito]["viejo"] = True
    if not res.get("global") and not res.get("colombia"):
        return 0
    try:
        textos = {k: (res[k]["locucion"], VOZ) for k in ("global", "colombia") if res.get(k) and not res[k].get("viejo")}
        if os.environ.get("MUESTRAS") == "1" and res.get("global"):
            for v in ("ef_dora", "em_alex", "em_santa"):
                textos[f"muestra_{v}"] = (res["global"]["locucion"], v)
        if textos:
            arch = a_voz(textos)
            sha = publicar_audio(arch)
            res["audio"] = {k: {"url": f"https://raw.githubusercontent.com/leomila75-svg/brujula-datos/{sha}/{k}.mp3", "seg": s} for k, (_, s) in arch.items()}
            res["voz"] = VOZ
    except Exception as e:  # noqa: BLE001
        log("audio no disponible:", e)
    res["seg"] = round(time.time() - t0, 1)
    SALIDA.write_text(json.dumps(res, ensure_ascii=False, indent=1))
    log("listo en", res["seg"], "s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
