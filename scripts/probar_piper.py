"""Diagnóstico: CORS de los archivos de la voz neuronal (Piper) y copia del modelo en la rama «modelos» para probar."""
import json, os, subprocess, sys
sys.path.insert(0, os.path.dirname(__file__))
from comun import get
O = "https://brujula-de-mercado.netlify.app"
U = {
 "modelo": "https://huggingface.co/diffusionstudio/piper-voices/resolve/main/es/es_MX/claude/high/es_MX-claude-high.onnx",
 "modelo_json": "https://huggingface.co/diffusionstudio/piper-voices/resolve/main/es/es_MX/claude/high/es_MX-claude-high.onnx.json",
 "ald": "https://huggingface.co/diffusionstudio/piper-voices/resolve/main/es/es_MX/ald/medium/es_MX-ald-medium.onnx",
 "ort_js": "https://cdnjs.cloudflare.com/ajax/libs/onnxruntime-web/1.18.0/ort.wasm.min.js",
 "ort_wasm": "https://cdnjs.cloudflare.com/ajax/libs/onnxruntime-web/1.18.0/ort-wasm-simd.wasm",
 "ort_jsd": "https://cdn.jsdelivr.net/npm/onnxruntime-web@1.18.0/dist/ort-wasm-simd.wasm",
 "phon_wasm": "https://cdn.jsdelivr.net/npm/@diffusionstudio/piper-wasm@1.0.0/build/piper_phonemize.wasm",
 "phon_data": "https://cdn.jsdelivr.net/npm/@diffusionstudio/piper-wasm@1.0.0/build/piper_phonemize.data",
 "piper_esm": "https://cdn.jsdelivr.net/npm/@diffusionstudio/vits-web@1.0.3/dist/piper-DeOu3H9E.js",
}
out = {}
for k, u in U.items():
    try:
        r = get(u, tries=1, headers={"Origin": O}, stream=True, timeout=(10, 120))
        out[k] = {"status": r.status_code, "acao": r.headers.get("Access-Control-Allow-Origin"), "final": r.url[:90],
                  "len": r.headers.get("Content-Length"), "cache": r.headers.get("Cache-Control"), "hist": [h.status_code for h in r.history]}
        r.close()
    except Exception as e:  # noqa
        out[k] = {"error": str(e)[:200]}
    print(k, out[k], flush=True)
os.makedirs("diagnostico", exist_ok=True)
json.dump(out, open("diagnostico/piper.json", "w"), indent=1)
# copia del modelo en una rama aparte (solo para pruebas locales de Claude)
d = "/tmp/modelos"; os.makedirs(d, exist_ok=True)
for k in ("modelo", "modelo_json"):
    r = get(U[k], timeout=(10, 300)); open(os.path.join(d, U[k].split("/")[-1]), "wb").write(r.content)
cmds = f"""cd {d} && git init -q && git checkout -q -b modelos && git add . && git -c user.name=brujula-bot -c user.email=brujula-bot@users.noreply.github.com commit -q -m "Modelo de voz para pruebas" &&
git remote add origin "$(cd {os.getcwd()} && git remote get-url origin)" && git -c http.extraheader="$(cd {os.getcwd()} && git config --get http.https://github.com/.extraheader)" push -q -f origin modelos"""
print(subprocess.run(cmds, shell=True, capture_output=True, text=True))
