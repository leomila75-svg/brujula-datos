"""Alertas de riesgo (idea 14): VIX y volatilidad del S&P 500.

Reglas (decididas el 1-dic-2026, Leonardo puede cambiarlas):
- VIX ≥ 20: vigilar; VIX ≥ 30: alerta.
- Salto del VIX de 4 puntos o más frente al cierre anterior.
- (23-dic-2026, Leonardo) Una sola referencia de volatilidad: el VIX (volatilidad implícita de las opciones del
  S&P 500 a 1 mes). Se quitó el aviso de volatilidad realizada, que no coincidía con el VIX y confundía.

Salida pública (sin datos personales): datos/alertas.json. Si existen los secretos VAPID_PRIVATE y PUSH_SUB en GitHub,
además envía una notificación al teléfono cuando aparece una alerta nueva (no repite la misma alerta el mismo día).
"""
import json, math, os, datetime as dt
import requests
from comun import get, leer, guardar, log, RAIZ
import fuentes as F

UMBRAL = {"vigilar": 20.0, "alerta": 30.0, "salto": 4.0, "pctl_vol": 80.0}
# Apple rechaza (403 BadJwtToken) contactos que no son una dirección real; se usa la dirección https de la app.
CONTACTO = "https://fastidious-kleicha-ca92d1.netlify.app"
# Clave pública VAPID de la app (es pública: está también en js/config.js). Sirve para comprobar el secreto.
VAPID_PUBLIC = "BDnOO9AqOrMvqvTlw6DPlPw3OgjzMKmul6lleDdeUK44VLKQYknuZEyD82bPhgVwVMbdKSW-BuJguyLXZ5t227Q"


def vix_historia():
    t = get("https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv", timeout=(10, 60)).text.splitlines()
    out = {}
    for ln in t[1:]:
        p = ln.split(",")
        if len(p) >= 5:
            m, d, y = p[0].split("/")
            out[f"{y}-{m}-{d}"] = float(p[4])
    return out


def vol_spx():
    L = leer("largos.json", {})
    s = L.get("SPXTR") or {}
    ks = sorted(s)
    r = [math.log(s[b] / s[a]) for a, b in zip(ks[:-1], ks[1:]) if s[a] and s[b]]
    if len(r) < 1300:
        return None, None
    vols = [math.sqrt(sum(x * x for x in r[i - 21:i]) / 21 * 252) * 100 for i in range(len(r) - 1260, len(r) + 1)]
    hoy = vols[-1]
    pctl = sum(1 for v in vols if v <= hoy) / len(vols) * 100
    return round(hoy, 1), round(pctl)


def clave_ok(priv):
    """Comprueba, sin mostrarla, que la clave privada del secreto corresponde a VAPID_PUBLIC."""
    try:
        import base64
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives import serialization
        b = base64.urlsafe_b64decode(priv + "=" * (-len(priv) % 4))
        k = ec.derive_private_key(int.from_bytes(b, "big"), ec.SECP256R1())
        pub = k.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
        return base64.urlsafe_b64encode(pub).rstrip(b"=").decode() == VAPID_PUBLIC
    except Exception:  # noqa
        return False


NETLIFY_API = "https://api.netlify.com/api/v1"


def suscripciones():
    """Suscripciones a notificaciones: las del secreto PUSH_SUB (registro manual) y las que llegan al formulario privado
    «alertas» del sitio en Netlify (registro automático desde Ajustes) con el código de invitación correcto (secreto
    INVITE_CODE). Para leer el formulario se usa un token personal de Netlify (secreto NETLIFY_TOKEN)."""
    subs = []
    raw = (os.environ.get("PUSH_SUB") or "").strip()
    if raw:
        try:
            j = json.loads(raw)
            subs += [(s, None) for s in (j if isinstance(j, list) else [j])]
        except Exception as e:  # noqa
            log("PUSH_SUB no es un JSON válido:", e)
    tok, inv = os.environ.get("NETLIFY_TOKEN", "").strip(), os.environ.get("INVITE_CODE", "").strip().upper()
    sitio = os.environ.get("NETLIFY_SITE", "fastidious-kleicha-ca92d1.netlify.app").strip()
    if tok and inv:
        try:
            h = {"Authorization": f"Bearer {tok}"}
            forms = requests.get(f"{NETLIFY_API}/sites/{sitio}/forms", headers=h, timeout=30).json()
            fid = next((f["id"] for f in forms if f.get("name") == "alertas"), None)
            if fid:
                envios = requests.get(f"{NETLIFY_API}/forms/{fid}/submissions?per_page=100", headers=h, timeout=30).json()
                ok = 0
                for e in envios:
                    d = e.get("data") or {}
                    if str(d.get("codigo", "")).strip().upper() != inv:
                        continue
                    try:
                        subs.append((json.loads(d.get("suscripcion") or ""), e.get("id")))
                        ok += 1
                    except Exception:  # noqa
                        pass
                log(f"formulario de Netlify: {len(envios)} envíos, {ok} con el código de invitación correcto")
            else:
                log("formulario «alertas» no encontrado en Netlify (¿falta activar la detección de formularios?)")
        except Exception as e:  # noqa
            log("no se pudo leer el formulario de Netlify:", e)
    vistos, out = set(), []
    for s, sid in subs:
        ep = (s or {}).get("endpoint")
        if ep and ep not in vistos:
            vistos.add(ep)
            out.append((s, sid))
    return out


def enviar(titulo, cuerpo):
    priv = os.environ.get("VAPID_PRIVATE")
    subs = suscripciones()
    if not priv or not subs:
        return "sin suscripción (faltan VAPID_PRIVATE o suscriptores)"
    from pywebpush import webpush, WebPushException
    priv = priv.strip().strip('"').strip("'")
    log(f"clave privada: {len(priv)} caracteres; corresponde a la clave pública de la app: {'sí' if clave_ok(priv) else 'NO'}")
    res = []
    tok = os.environ.get("NETLIFY_TOKEN", "").strip()
    for s, sid in subs:
        try:
            webpush(subscription_info=s, data=json.dumps({"title": titulo, "body": cuerpo, "url": "./#riesgo"}),
                    vapid_private_key=priv, vapid_claims={"sub": CONTACTO}, ttl=6 * 3600)
            res.append("ok")
        except WebPushException as e:  # noqa
            code = getattr(getattr(e, "response", None), "status_code", None)
            res.append(f"error {code}")
            if code in (404, 410) and sid and tok:  # suscripción vencida: se borra del formulario
                try:
                    requests.delete(f"{NETLIFY_API}/submissions/{sid}", headers={"Authorization": f"Bearer {tok}"}, timeout=30)
                except Exception:  # noqa
                    pass
        except Exception as e:  # noqa
            res.append(f"error: {e}"[:120])
    return res


def n(x, d=1):
    return f"{x:.{d}f}".replace(".", ",")


def revisar():
    hist = vix_historia()
    ks = sorted(hist)
    cierre_ant = hist[ks[-1]]
    vivo = None
    try:
        q = F.cnbc_ultimo([".VIX"])
        if ".VIX" in q:
            vivo = q[".VIX"]
    except Exception as e:  # noqa
        log("alertas: VIX en vivo", e)
    fecha_v, vix = (vivo if vivo and vivo[0] else (ks[-1], cierre_ant))
    previo = cierre_ant if fecha_v > ks[-1] else hist[ks[-2]]
    salto = round(vix - previo, 2)
    # Percentil del VIX frente a sus últimos 5 años (cierres diarios de CBOE), para dar contexto.
    h5 = [hist[k] for k in ks if k >= (dt.date.today() - dt.timedelta(days=1826)).isoformat()]
    pctl = round(sum(1 for v in h5 if v <= vix) / len(h5) * 100) if h5 else None
    estado = "alerta" if vix >= UMBRAL["alerta"] else "vigilar" if vix >= UMBRAL["vigilar"] else "calma"
    mensajes = []
    if estado == "alerta":
        mensajes.append(("vix_alerta", f"VIX en {n(vix)}: volatilidad alta (umbral {UMBRAL['alerta']:.0f})."))
    elif estado == "vigilar":
        mensajes.append(("vix_vigilar", f"VIX en {n(vix)}: por encima de {UMBRAL['vigilar']:.0f}, para vigilar."))
    if salto >= UMBRAL["salto"]:
        mensajes.append(("vix_salto", f"El VIX sube {n(salto)} puntos frente al cierre anterior ({n(previo)})."))
    # Notifica solo alertas nuevas del día (y cuando el estado empeora)
    est = leer("alertas_estado.json", {})
    hoy = dt.date.today().isoformat()
    enviadas = set(est.get(hoy, []))
    nuevas = [(k, m) for k, m in mensajes if k not in enviadas]
    envio = None
    if nuevas:
        titulo = "Brújula: alerta de volatilidad" if estado == "alerta" or any(k == "vix_salto" for k, _ in nuevas) else "Brújula: para vigilar"
        envio = enviar(titulo, " ".join(m for _, m in nuevas))
        est[hoy] = sorted(enviadas | {k for k, _ in nuevas})
        est = dict(sorted(est.items())[-30:])
        guardar("alertas_estado.json", est)
    p = os.path.join(RAIZ, "datos", "alertas.json")
    prev = json.load(open(p)) if os.path.exists(p) else {}
    registro = prev.get("registro", [])
    if nuevas:
        registro = ([{"fecha": dt.datetime.utcnow().isoformat(timespec="minutes") + "Z", "mensajes": [m for _, m in nuevas]}] + registro)[:30]
    out = {"v": 1, "generado": dt.datetime.utcnow().isoformat(timespec="seconds") + "Z", "umbral": UMBRAL,
           "vix": vix, "vix_fecha": fecha_v, "vix_previo": previo, "salto": salto, "pctl_vix": pctl,
           "estado": estado, "mensajes": [m for _, m in mensajes], "registro": registro,
           "fuente": "CBOE (VIX, cierres) y CNBC (VIX en vivo)"}
    with open(p, "w") as fh:
        json.dump(out, fh, ensure_ascii=False, separators=(",", ":"))
    return {"vix": vix, "estado": estado, "nuevas": len(nuevas), "envio": envio}


if __name__ == "__main__":
    if os.environ.get("PRUEBA") == "true":
        print("prueba:", enviar("Brújula de Mercado", "Prueba: las notificaciones de alertas de riesgo funcionan en este teléfono."))
    print(revisar())
