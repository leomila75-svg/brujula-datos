"""Utilidades comunes del proceso de datos de Brújula de Mercado."""
import io, json, os, re, time, datetime as dt
import requests, urllib3

urllib3.disable_warnings()
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CRUDOS = os.path.join(RAIZ, "datos", "crudos")
UA = {"User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
                    "(KHTML, like Gecko) Chrome/126 Safari/537.36",
      "Accept-Language": "es-CO,es;q=0.9,en;q=0.8"}
INICIO = "2015-06-01"   # 10 años + margen para ventanas móviles
_S = requests.Session()


def log(*a):
    print(time.strftime("%H:%M:%S"), *a, flush=True)


def get(url, tries=3, timeout=(10, 45), pausa=3, **kw):
    """GET con reintentos. Devuelve la respuesta (lanza la última excepción si todo falla)."""
    h = dict(UA); h.update(kw.pop("headers", {}))
    err = None
    for k in range(tries):
        try:
            r = _S.get(url, headers=h, timeout=timeout, **kw)
            if r.status_code in (429, 500, 502, 503, 504):
                raise requests.HTTPError(f"HTTP {r.status_code}")
            return r
        except Exception as e:  # noqa
            err = e
            time.sleep(pausa * (k + 1))
    raise err


def pdf_text(content, pages=6):
    from pypdf import PdfReader
    rd = PdfReader(io.BytesIO(content))
    return "\n".join((p.extract_text() or "") for p in rd.pages[:pages])


def leer(nombre, defecto=None):
    p = os.path.join(CRUDOS, nombre)
    if not os.path.exists(p):
        return defecto
    with open(p) as fh:
        return json.load(fh)


def guardar(nombre, obj):
    os.makedirs(CRUDOS, exist_ok=True)
    p = os.path.join(CRUDOS, nombre)
    with open(p, "w") as fh:
        json.dump(obj, fh, ensure_ascii=False, separators=(",", ":"), sort_keys=True)


# ---------------------------------------------------------------- series {fecha: valor}
def fusionar(base, nuevo):
    """Une dos series {fecha: valor}; lo nuevo manda."""
    out = dict(base or {})
    out.update({k: v for k, v in (nuevo or {}).items() if v is not None})
    return dict(sorted(out.items()))


def desde(serie, d0=INICIO):
    return {k: v for k, v in serie.items() if k >= d0}


def ultimo(serie):
    if not serie:
        return None, None
    k = max(serie)
    return k, serie[k]


def hoy():
    return dt.date.today().isoformat()


def fecha(s):
    return dt.date.fromisoformat(s[:10])


def asof(serie_ordenada, d):
    """Último valor con fecha <= d en una lista ordenada [(fecha, valor)]."""
    import bisect
    keys = [k for k, _ in serie_ordenada]
    i = bisect.bisect_right(keys, d) - 1
    return serie_ordenada[i][1] if i >= 0 else None


def mes_anterior(d):
    d = fecha(d) if isinstance(d, str) else d
    return (d.replace(day=1) - dt.timedelta(days=1))
