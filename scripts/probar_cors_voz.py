"""Diagnóstico: (1) CORS de Finnhub, Twelve Data y datos.gov.co para llamarlos directo desde el teléfono;
(2) muestras de voces neuronales abiertas y gratuitas (Piper) en español, para que Leonardo las escuche."""
import json, os, subprocess, sys, time
sys.path.insert(0, os.path.dirname(__file__))
from comun import get

out = {"cors": {}, "voces": {}}
ORIGEN = "https://brujula-de-mercado.netlify.app"
for nombre, u in (("finnhub", "https://finnhub.io/api/v1/quote?symbol=SPY&token=invalida"),
                  ("twelvedata", "https://api.twelvedata.com/quote?symbol=EUR/USD&apikey=demo"),
                  ("datos.gov.co", "https://www.datos.gov.co/resource/32sa-8pi3.json?$limit=1"),
                  ("fred", "https://api.stlouisfed.org/fred/series/observations?series_id=DGS10&api_key=x&file_type=json"),
                  ("yahoo", "https://query1.finance.yahoo.com/v8/finance/chart/SPY?range=5d&interval=1d"),
                  ("raw.githubusercontent", "https://raw.githubusercontent.com/leomila75-svg/brujula-datos/main/datos/estado.json")):
    try:
        r = get(u, tries=1, headers={"Origin": ORIGEN})
        out["cors"][nombre] = {"status": r.status_code, "acao": r.headers.get("Access-Control-Allow-Origin"),
                               "vary": r.headers.get("Vary")}
    except Exception as e:  # noqa
        out["cors"][nombre] = {"error": str(e)[:200]}
    print(nombre, out["cors"][nombre], flush=True)

# ---------- Voces Piper
TEXTO = ("Lectura del día. El apetito por riesgo mejora: las bolsas de Estados Unidos suben cerca de uno por ciento "
         "y la volatilidad baja. Mientras tanto, el petróleo cae uno coma dos por ciento, a sesenta y tres dólares el barril, "
         "y eso alivia la inflación esperada. En Colombia, el dólar baja a cuatro mil trescientos veinte pesos, "
         "y los TES a diez años se mantienen en trece coma uno por ciento. Para vigilar: el dato de empleo del viernes "
         "en Estados Unidos y la reunión del Banco de la República.")
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "piper-tts"], check=False)
os.makedirs("diagnostico/voz", exist_ok=True)
HF = "https://huggingface.co/rhasspy/piper-voices/resolve/main/es/"
VOCES = ["es_MX/claude/high/es_MX-claude-high", "es_MX/ald/medium/es_MX-ald-medium",
         "es_ES/davefx/medium/es_ES-davefx-medium", "es_ES/sharvard/medium/es_ES-sharvard-medium",
         "es_AR/daniela/high/es_AR-daniela-high"]
for ruta in VOCES:
    nom = ruta.split("/")[-1]
    t = time.time()
    try:
        for ext in (".onnx", ".onnx.json"):
            r = get(HF + ruta + ext, timeout=(10, 300))
            if r.status_code != 200:
                raise RuntimeError(f"HTTP {r.status_code} {ext}")
            open(nom + ext, "wb").write(r.content)
        tam = os.path.getsize(nom + ".onnx")
        wav = f"/tmp/{nom}.wav"
        p = subprocess.run([sys.executable, "-m", "piper", "-m", nom + ".onnx", "-f", wav], input=TEXTO.encode(),
                           capture_output=True)
        if p.returncode != 0 or not os.path.exists(wav):
            p = subprocess.run(["piper", "--model", nom + ".onnx", "--output_file", wav], input=TEXTO.encode(),
                               capture_output=True)
        if not os.path.exists(wav):
            raise RuntimeError((p.stderr or b"").decode()[-300:])
        sint = round(time.time() - t, 1)
        mp3 = f"diagnostico/voz/{nom}.mp3"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", wav, "-codec:a", "libmp3lame", "-b:a", "96k", mp3], check=True)
        out["voces"][nom] = {"modelo_mb": round(tam / 1e6, 1), "seg_total": sint, "mp3": mp3}
    except Exception as e:  # noqa
        out["voces"][nom] = {"error": str(e)[:300]}
    print(nom, out["voces"][nom], flush=True)

json.dump(out, open("diagnostico/cors_voz.json", "w"), ensure_ascii=False, indent=1)
