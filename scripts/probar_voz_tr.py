"""Diagnóstico 2: muestras de voces Piper en MP3, índices de retorno total en CNBC y EFFR histórica (NY Fed)."""
import json, os, subprocess, sys, time
sys.path.insert(0, os.path.dirname(__file__))
from comun import get
import fuentes as F

out = {"tr": {}, "voces": {}}
subprocess.run([sys.executable, "-m", "pip", "install", "-q", "lameenc"], check=False)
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
        import wave, lameenc
        with wave.open(wav) as w:
            enc = lameenc.Encoder()
            enc.set_bit_rate(96); enc.set_in_sample_rate(w.getframerate()); enc.set_channels(w.getnchannels()); enc.set_quality(2)
            datos = enc.encode(w.readframes(w.getnframes())) + enc.flush()
        open(mp3, "wb").write(datos)
        out["voces"][nom] = {"modelo_mb": round(tam / 1e6, 1), "seg_total": sint, "mp3": mp3}
    except Exception as e:  # noqa
        out["voces"][nom] = {"error": str(e)[:300]}
    print(nom, out["voces"][nom], flush=True)

json.dump(out, open("diagnostico/voz_tr.json", "w"), ensure_ascii=False, indent=1)
