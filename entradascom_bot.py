#!/usr/bin/env python3
"""
Bot de Telegram «EntradasCom Lucifer»: avisa de los eventos de entradas.com en las provincias de Castellón y
Valencia.

Fuente que vigila: la API pública de búsqueda de Eventim (la empresa de entradas.com),
public-api.eventim.com, que da todos los eventos publicados en entradas.com con su ciudad, recinto, fecha,
estado y enlace. Las páginas de www.entradas.com están protegidas contra robots y el bot NO las lee; por eso no
sabe la hora de apertura de la venta (esa la lee la app EntradasCom al abrir el enlace, como un navegador normal).

Avisos que manda:
  🆕 NUEVO EVENTO en entradas.com  -> aparece un evento nuevo en Castellón o Valencia, con el enlace «Comprar»
                                      (EntradasCom lo recoge: al abrirlo espera a la venta y entra sola)
  ❌ Evento cancelado
  🔄 Próximos eventos: información actualizada -> evento o fecha nueva, fecha cambiada, evento que ya no aparece,
                                      cambio de estado; con lo que ha cambiado y la lista completa

Uso:
  python entradascom_bot.py                 # una pasada (lo que hace GitHub Actions)
  python entradascom_bot.py --loop 120      # en bucle cada 120 s (para tu PC/servidor)
  python entradascom_bot.py --dry-run       # imprime los avisos en vez de enviarlos
  python entradascom_bot.py --test          # manda un mensaje de prueba a Telegram
  python entradascom_bot.py --get-chat-id   # te dice tu chat_id (escríbele antes al bot)
  python entradascom_bot.py --status        # manda la lista de próximos eventos
  python entradascom_bot.py --reenviar      # vuelve a mandar un aviso «NUEVO EVENTO» (para probar la app)

Variables de entorno:
  TELEGRAM_BOT_TOKEN   token que te da @BotFather
  TELEGRAM_OWNER_ID    chat_id del propietario: el bot es privado y SOLO le escribe a él (por defecto 854134820)
  PROVINCIAS           códigos de provincia que vigila, separados por comas (por defecto «12,46»)
  STATE_FILE           fichero de estado (por defecto state.json junto al script)
"""

import argparse
import hashlib
import html
import json
import os
import re
import sys
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlencode, urlparse
from zoneinfo import ZoneInfo

import requests

API = "https://public-api.eventim.com/websearch/search/api/exploration/v1/products"
BASE = {"webId": "web__entradas-com", "language": "es", "retail_partner": "ESS"}
WEB = "https://www.entradas.com"

PROVINCIAS = [p.strip() for p in os.environ.get("PROVINCIAS", "12,46").split(",") if p.strip()]
NOMBRE_PROV = {"12": "Castellón", "46": "Valencia"}
ZONA = " y ".join(NOMBRE_PROV.get(p, p) for p in PROVINCIAS)

TZ = ZoneInfo("Europe/Madrid")
HEADERS = {
    "User-Agent": "EntradasCom-Lucifer-bot/1.0 (avisos privados por Telegram)",
    "Accept": "application/json",
    "Accept-Language": "es-ES,es;q=0.9",
}
DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
DIAS_C = ["lun", "mar", "mié", "jue", "vie", "sáb", "dom"]
MESES = ["ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic"]
ESTADOS = {"Cancelled": "❌ cancelado", "SoldOut": "🔴 agotado", "Postponed": "⏸️ aplazado",
           "Rescheduled": "📅 cambio de fecha", "Moved": "📍 cambio de recinto"}

SCRIPT_DIR = Path(__file__).resolve().parent
STATE_FILE = Path(os.environ.get("STATE_FILE", SCRIPT_DIR / "state.json"))
MUNICIPIOS_FILE = SCRIPT_DIR / "municipios.txt"
CADA_CIUDADES_MIN = 30   # cada cuánto se busca si hay ciudades nuevas con eventos en entradas.com
RECLASIFICAR_DIAS = 30   # cada cuánto se vuelve a comprobar de qué provincia es cada ciudad
MAX_SESIONES = 8         # fechas que se enseñan con enlace en un aviso
MAX_LISTA = 150          # eventos que caben en la lista completa


# --------------------------------------------------------------------------- utilidades

def log(*a):
    print(datetime.now(TZ).strftime("%Y-%m-%d %H:%M:%S"), *a, flush=True)


def esc(s):
    return html.escape(str(s or ""), quote=False)


def parse_iso(s):
    if not s:
        return None
    try:
        d = datetime.fromisoformat(str(s).replace("Z", "+00:00"))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def fmt_dia(dt):
    d = dt.astimezone(TZ)
    return f"{DIAS[d.weekday()]} {d.day} {MESES[d.month - 1]} {d.year}"


def fmt_dt(dt):
    return f"{fmt_dia(dt)} a las {dt.astimezone(TZ):%H:%M} h"


def fmt_corto(dt):
    d = dt.astimezone(TZ)
    return f"{DIAS_C[d.weekday()]} {d.day} {MESES[d.month - 1]} {d:%H:%M}"


def normal(s):
    """Para comparar nombres de ciudades: sin tildes, en minúsculas y sin artículos."""
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    s = re.sub(r"\(.*?\)", " ", s)
    s = re.sub(r"\b(l|la|el|els|les|los|las)\b'?", " ", s.replace("'", " "))
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


# --------------------------------------------------------------------------- API de Eventim

def api(params, reintentos=3):
    q = urlencode(list(BASE.items()) + list(params), doseq=True)
    ultimo = None
    for i in range(reintentos):
        try:
            r = requests.get(f"{API}?{q}", headers=HEADERS, timeout=30)
            if r.status_code == 200:
                return r.json()
            ultimo = f"HTTP {r.status_code}: {r.text[:200]}"
            if r.status_code == 400:
                break
        except (requests.RequestException, ValueError) as e:
            ultimo = str(e)
        time.sleep(3 * (i + 1))
    raise RuntimeError(f"La API de entradas.com no responde ({ultimo})")


def municipios():
    """{nombre normalizado: provincia} de los municipios de las provincias vigiladas."""
    out = {}
    if not MUNICIPIOS_FILE.exists():
        return out
    for linea in MUNICIPIOS_FILE.read_text(encoding="utf-8").splitlines():
        if not linea or linea.startswith("#") or ";" not in linea:
            continue
        prov, nombre = linea.split(";", 1)
        for parte in nombre.split("/"):
            m = re.match(r"^(.*), (l'|la|el|els|les)$", parte.strip())
            variantes = [parte, f"{m.group(2)} {m.group(1)}"] if m else [parte]
            for v in variantes:
                out.setdefault(normal(v), prov)
    # Nombres en castellano que no salen en la lista oficial en valenciano
    for nombre, prov in (("Valencia", "46"), ("Castellón", "12"), ("Castellon de la Plana", "12"),
                         ("Villarreal", "12"), ("Gandía", "46"), ("Játiva", "46"), ("Sagunto", "46"),
                         ("Benicasim", "12"), ("Burriana", "12"), ("Peñíscola", "12"), ("Vinaroz", "12"),
                         ("Alcira", "46"), ("Onteniente", "46"), ("Alboraya", "46"), ("Puerto de Sagunto", "46")):
        out.setdefault(normal(nombre), prov)
    return out


def provincia_por_cp(cp):
    cp = str(cp or "").strip()
    return cp[:2] if re.fullmatch(r"\d{5}", cp) else None


def clasificar_ciudad(nombre, munis):
    """Provincia de una ciudad de entradas.com: por el código postal de sus eventos; si no, por el nombre."""
    if "," not in nombre:
        try:
            datos = api([("top", 10), ("city_names", nombre)])
            cps = [provincia_por_cp(((p.get("typeAttributes") or {}).get("liveEntertainment") or {})
                                    .get("location", {}).get("postalCode"))
                   for p in datos.get("products") or []]
            cps = [c for c in cps if c]
            if cps:
                return max(set(cps), key=cps.count)
        except RuntimeError as e:
            log(f"No se pudo clasificar «{nombre}»: {e}")
            return None
    return munis.get(normal(nombre), "")


def ciudades(state, now, forzar=False):
    """Ciudades de entradas.com que están en las provincias vigiladas (se guardan en el estado)."""
    cs = state.setdefault("ciudades", {})
    t = parse_iso(state.get("ciudades_ts"))
    if forzar or not t or now - t >= timedelta(minutes=CADA_CIUDADES_MIN) or not cs:
        datos = api([("top", 1)])
        nombres = [i.get("value") for f in datos.get("facets") or [] if f.get("name") == "cities"
                   for i in f.get("facetItems") or [] if i.get("value")]
        if not nombres:
            raise RuntimeError("La API de entradas.com no trae la lista de ciudades: puede que haya cambiado")
        munis = None
        for n in nombres:
            c = cs.get(n)
            if c and (parse_iso(c.get("ts")) or now) > now - timedelta(days=RECLASIFICAR_DIAS):
                continue
            munis = munis if munis is not None else municipios()
            prov = clasificar_ciudad(n, munis)
            if prov is not None:
                cs[n] = {"p": prov, "ts": now.isoformat()}
                if prov in PROVINCIAS:
                    log(f"Ciudad vigilada: {n} ({NOMBRE_PROV.get(prov, prov)})")
        state["ciudades_ts"] = now.isoformat()
    return sorted(n for n, c in cs.items() if c.get("p") in PROVINCIAS and "," not in n)


def limpiar_enlace(link, path=""):
    link = link or (WEB + path if path else "")
    if not link:
        return ""
    u = urlparse(link)
    return f"https://{u.netloc or 'www.entradas.com'}{u.path}"


def normaliza(p):
    le = (p.get("typeAttributes") or {}).get("liveEntertainment") or {}
    loc = le.get("location") or {}
    inicio = parse_iso(le.get("startDate"))
    if not p.get("productId") or not inicio:
        return None
    cats = [c.get("name") for c in p.get("categories") or [] if c.get("name")]
    top = [c.get("name") for c in p.get("categories") or [] if c.get("name") and not c.get("parentCategory")]
    artista = next((a.get("name") for a in p.get("attractions") or [] if a.get("name")), "")
    return {
        "id": str(p["productId"]),
        "grupo": str(p.get("productGroupId") or p["productId"]),
        "nombre": re.sub(r"\s+", " ", str(p.get("name") or artista or p["productId"])).strip(),
        "inicio": inicio.isoformat(),
        "recinto": re.sub(r"\s+", " ", str(loc.get("name") or "")).strip(),
        "ciudad": str(loc.get("city") or "").strip(),
        "cp": str(loc.get("postalCode") or "").strip(),
        "estado": str(p.get("status") or "Available"),
        "categoria": (top or cats or [""])[0],
        "enlace": limpiar_enlace(p.get("link"), ((p.get("url") or {}).get("path") or "")),
    }


def get_eventos(state, now, forzar=False):
    """Eventos de entradas.com en las provincias vigiladas: {productId: evento} (solo los que no han pasado)."""
    nombres = ciudades(state, now, forzar)
    if not nombres:
        raise RuntimeError(f"No hay ninguna ciudad de {ZONA} en entradas.com: puede que la API haya cambiado")
    out = {}
    for i in range(0, len(nombres), 20):   # de 20 en 20 ciudades por consulta
        lote = nombres[i:i + 20]
        pagina, paginas = 1, 1
        # Ojo: con «top» la API no pagina; sin él, cada página trae lo que ella decide y se sigue hasta la última.
        while pagina <= paginas and pagina <= 60:
            datos = api([("page", pagina), ("sort", "DateAsc")] + [("city_names", n) for n in lote])
            paginas = int(datos.get("totalPages") or 1)
            if not datos.get("products"):
                break
            for p in datos.get("products") or []:
                e = normaliza(p)
                if not e or e["ciudad"] not in lote:
                    continue
                prov = provincia_por_cp(e["cp"])
                if prov and prov not in PROVINCIAS:
                    continue
                if parse_iso(e["inicio"]) > now - timedelta(hours=6):
                    out[e["id"]] = e
            pagina += 1
    return out, nombres


def clave(e):
    """Un «evento» para los avisos: la misma producción en el mismo recinto (agrupa sus fechas o sesiones)."""
    return f"{e['grupo']}|{normal(e['recinto'])}"


def agrupar(eventos):
    g = {}
    for e in sorted(eventos.values(), key=lambda x: (x["inicio"], x["id"])):
        g.setdefault(clave(e), []).append(e)
    return g


# --------------------------------------------------------------------------- telegram

# Bot PRIVADO: los avisos solo van al chat del propietario. Aunque otra persona encuentre el bot y
# pulse «Iniciar», nunca recibe nada (el bot no contesta a nadie). Se puede cambiar con TELEGRAM_OWNER_ID.
PROPIETARIO = os.environ.get("TELEGRAM_OWNER_ID", "").strip() or "854134820"


def trozos(text, limite=3900):
    """Telegram no admite mensajes de más de 4096 caracteres: se parten por líneas (cada línea cierra sus etiquetas)."""
    out, actual = [], ""
    for linea in text.split("\n"):
        if actual and len(actual) + len(linea) + 1 > limite:
            out.append(actual)
            actual = linea
        else:
            actual = f"{actual}\n{linea}" if actual else linea
    if actual:
        out.append(actual)
    return out


def send(text, dry_run=False):
    if len(text) > 3900:
        ok = True
        for t in trozos(text):
            ok &= send(t, dry_run)
            time.sleep(0.5)
        return ok
    if dry_run:
        print("\n----- AVISO -----\n" + html.unescape(re.sub(r"<[^>]+>", "", text)) + "\n-----------------")
        return True
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        log("Falta TELEGRAM_BOT_TOKEN")
        return False
    for intento in range(3):
        try:
            r = requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                              json={"chat_id": PROPIETARIO, "text": text, "parse_mode": "HTML",
                                    "disable_web_page_preview": True}, timeout=30)
            if r.status_code == 429:   # demasiados mensajes seguidos: Telegram dice cuánto esperar
                time.sleep(int((r.json().get("parameters") or {}).get("retry_after", 5)) + 1)
                continue
            if not r.ok:
                log("Error de Telegram:", r.status_code, r.text[:300])
            return r.ok
        except requests.RequestException as e:
            log("Error de Telegram:", e)
            time.sleep(3)
    return False


def comprar(url):
    return f"🎟️ Comprar: <a href=\"{html.escape(url)}\">{esc(url)}</a>"


def lugar(e):
    return f"{e['recinto']} · {e['ciudad']}" if e["recinto"] else e["ciudad"]


def fechas(sesiones):
    """Texto de las fechas de un evento: una fecha, o «N fechas, del … al …»."""
    ini = parse_iso(sesiones[0]["inicio"])
    if len(sesiones) == 1:
        return fmt_dt(ini)
    fin = parse_iso(sesiones[-1]["inicio"])
    return f"{len(sesiones)} fechas, del {fmt_dia(ini)} al {fmt_dia(fin)}"


def cabecera(sesiones):
    e = sesiones[0]
    lineas = [f"🎫 <b>{esc(e['nombre'])}</b>",
              f"🏟️ {esc(lugar(e))}",
              f"📅 {esc(fechas(sesiones))}"]
    if e.get("categoria"):
        lineas.append(f"🏷️ {esc(e['categoria'])}")
    return "\n".join(lineas)


def lista_sesiones(sesiones):
    if len(sesiones) <= 1:
        return ""
    lineas = [f"• <a href=\"{html.escape(s['enlace'])}\">{esc(fmt_corto(parse_iso(s['inicio'])))}</a>"
              + (f" · {ESTADOS[s['estado']]}" if s["estado"] in ESTADOS else "")
              for s in sesiones[:MAX_SESIONES]]
    if len(sesiones) > MAX_SESIONES:
        lineas.append(f"… y {len(sesiones) - MAX_SESIONES} fechas más")
    return "\n".join(lineas) + "\n\n"


def aviso_nuevo(sesiones, titulo="NUEVO EVENTO en entradas.com", extra=""):
    abiertas = [s for s in sesiones if s["estado"] != "Cancelled"] or sesiones
    return (f"🆕 <b>{titulo}</b>\n{extra}\n{cabecera(sesiones)}\n\n{lista_sesiones(sesiones)}"
            f"Ábrelo con EntradasCom: si la venta aún no ha abierto, la app espera a la hora de apertura y entra "
            f"sola hasta la elección de entradas. Las entradas y el pago, tú.\n\n{comprar(abiertas[0]['enlace'])}"
            ).replace("\n\n\n", "\n\n")


def aviso_cancelado(e):
    return (f"❌ <b>Evento cancelado en entradas.com</b>\n\n🎫 <b>{esc(e['nombre'])}</b>\n🏟️ {esc(lugar(e))}\n"
            f"📅 {esc(fmt_dt(parse_iso(e['inicio'])))}\n🔗 {esc(e['enlace'])}")


# --------------------------------------------------------------------------- estado

def load_json(path):
    if path.exists():
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return {}


def save_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")


# --------------------------------------------------------------------------- lista de próximos eventos
# Se guarda una foto de cada fecha (sesión) próxima. Cuando cambia (fecha nueva, fecha quitada de la web, otra hora o
# recinto, otro estado), el bot manda «🔄 … información actualizada» con lo que ha cambiado y la lista completa.
# Las fechas que ya han pasado salen de la foto sin avisar. Para no avisar por un fallo puntual de la web, el cambio
# tiene que verse en dos lecturas seguidas.

def foto(eventos):
    return {k: {"n": e["nombre"], "i": e["inicio"], "r": lugar(e), "s": e["estado"], "u": e["enlace"],
                "g": clave(e)} for k, e in eventos.items()}


def foto_viva(f, now):
    return {k: v for k, v in (f or {}).items() if (parse_iso(v.get("i")) or now) > now}


def firma(f):
    return hashlib.sha1(json.dumps(sorted((k, v["i"], v["r"], v["s"]) for k, v in f.items()),
                                   ensure_ascii=False).encode()).hexdigest()[:12]


def linea_sesion(v, con_enlace=True):
    t = esc(fmt_corto(parse_iso(v["i"])))
    if con_enlace and v.get("u"):
        t = f"<a href=\"{html.escape(v['u'])}\">{t}</a>"
    return t + (f" · {ESTADOS[v['s']]}" if v.get("s") in ESTADOS else "")


def lista_completa(ahora, titulo):
    grupos = {}
    for k, v in ahora.items():
        grupos.setdefault(v["g"], []).append(v)
    orden = sorted(grupos.values(), key=lambda vs: (min(x["i"] for x in vs), vs[0]["n"]))
    lineas = [f"📋 <b>{titulo} ({len(orden)} eventos)</b>"]
    for vs in orden[:MAX_LISTA]:
        vs = sorted(vs, key=lambda x: x["i"])
        ini, fin = parse_iso(vs[0]["i"]), parse_iso(vs[-1]["i"])
        if len(vs) == 1:
            cuando = linea_sesion(vs[0])
        else:
            cuando = (f"{len(vs)} fechas: <a href=\"{html.escape(vs[0]['u'])}\">{esc(fmt_dia(ini))}</a> → "
                      f"{esc(fmt_dia(fin))}")
            canc = sum(1 for x in vs if x["s"] == "Cancelled")
            if canc:
                cuando += f" ({canc} canceladas)"
        lineas.append(f"• <b>{esc(vs[0]['n'])}</b> · {esc(vs[0]['r'])}\n   {cuando}")
    if len(orden) > MAX_LISTA:
        lineas.append(f"… y {len(orden) - MAX_LISTA} eventos más")
    return lineas


def mensaje_lista(antes, ahora, titulo):
    nuevos = [k for k in ahora if k not in antes]
    quitados = [k for k in antes if k not in ahora]
    cambiados = [k for k in ahora if k in antes and (ahora[k]["i"], ahora[k]["r"], ahora[k]["s"])
                 != (antes[k]["i"], antes[k]["r"], antes[k]["s"])]
    lineas = [f"🔄 <b>{titulo}: información actualizada</b>", ""]

    def por_evento(claves, fuente):
        g = {}
        for k in sorted(claves, key=lambda k: fuente[k]["i"]):
            g.setdefault(fuente[k]["g"], []).append(fuente[k])
        return sorted(g.values(), key=lambda vs: vs[0]["i"])

    for vs in por_evento(nuevos, ahora):
        lineas.append(f"🆕 <b>{esc(vs[0]['n'])}</b> · {esc(vs[0]['r'])}"
                      + (f": {len(vs)} fechas nuevas" if len(vs) > 1 else ": fecha nueva"))
        lineas += [f"   ➕ {linea_sesion(v)}" for v in vs[:MAX_SESIONES]]
        if len(vs) > MAX_SESIONES:
            lineas.append(f"   … y {len(vs) - MAX_SESIONES} más")
    for k in sorted(cambiados, key=lambda k: ahora[k]["i"]):
        a, b = antes[k], ahora[k]
        lineas.append(f"✏️ <b>{esc(b['n'])}</b>")
        if a["i"] != b["i"]:
            lineas.append(f"   📅 <s>{esc(fmt_corto(parse_iso(a['i'])))}</s> → {linea_sesion(b)}")
        if a["r"] != b["r"]:
            lineas.append(f"   🏟️ <s>{esc(a['r'])}</s> → {esc(b['r'])}")
        if a["s"] != b["s"] and a["i"] == b["i"]:
            lineas.append(f"   {linea_sesion(b)}" + ("" if b["s"] in ESTADOS else " · vuelve a estar disponible"))
    for vs in por_evento(quitados, antes):
        lineas.append(f"🗑️ <b>{esc(vs[0]['n'])}</b> · {esc(vs[0]['r'])}: "
                      + (f"{len(vs)} fechas ya no aparecen" if len(vs) > 1
                         else f"{esc(fmt_corto(parse_iso(vs[0]['i'])))} ya no aparece") + " en la web")
    lineas.append("")
    lineas += lista_completa(ahora, titulo)
    return "\n".join(lineas)


def cambios_lista(state, actual, now, titulo):
    """Mensaje con los cambios en la lista de próximos eventos, o None si no hay (o aún no se han confirmado)."""
    if "lista" not in state:
        state["lista"] = actual    # primera vez: se guarda sin avisar
        return None
    antes, ahora = foto_viva(state["lista"], now), foto_viva(actual, now)
    if firma(antes) == firma(ahora):
        state.pop("lista_pend", None)
        return None
    f = firma(ahora)
    if state.get("lista_pend") != f:
        state["lista_pend"] = f   # se confirma en la próxima lectura
        return None
    return mensaje_lista(antes, ahora, titulo)


# --------------------------------------------------------------------------- lógica principal

TITULO_LISTA = f"Próximos eventos en entradas.com ({ZONA})"


def check(dry_run=False, now=None):
    now = now or datetime.now(timezone.utc)
    state = load_json(STATE_FILE)
    first_run = not state.get("initialized")
    conocidos = set(state.get("eventos", []))       # claves de evento (producción + recinto) ya avisadas
    cancelados = set(state.get("cancelados", []))   # productId de fechas cuyo cancelado ya se avisó
    messages = []

    eventos, nombres = get_eventos(state, now, forzar=first_run)
    log(f"{len(eventos)} fechas próximas en {len(nombres)} ciudades de {ZONA}")
    grupos = agrupar(eventos)

    if not first_run:
        # 1) Evento nuevo (producción nueva en un recinto de la zona)
        for k, ses in sorted(grupos.items(), key=lambda x: x[1][0]["inicio"]):
            if k in conocidos:
                continue
            if all(s["estado"] == "Cancelled" for s in ses):
                conocidos.add(k)
                continue
            messages.append(aviso_nuevo(ses))
            conocidos.add(k)
        # 2) Fecha cancelada
        for e in sorted(eventos.values(), key=lambda x: x["inicio"]):
            if e["estado"] == "Cancelled" and e["id"] not in cancelados:
                cancelados.add(e["id"])
                if clave(e) in state.get("eventos", []):
                    messages.append(aviso_cancelado(e))

    # 3) Cambios en la lista de próximos eventos
    actual = foto(eventos)
    msg_lista = None
    if first_run:
        state["lista"] = actual
        conocidos = set(grupos)
        cancelados = {e["id"] for e in eventos.values() if e["estado"] == "Cancelled"}
        messages = [f"✅ <b>Bot de entradas.com activado ({ZONA})</b>\n"
                    f"Te avisaré de cada evento nuevo que publique entradas.com en {ZONA}, con el enlace «Comprar», "
                    f"y de los cambios y cancelaciones.\n\n" + "\n".join(lista_completa(foto_viva(actual, now),
                                                                                       TITULO_LISTA))]
    else:
        msg_lista = cambios_lista(state, actual, now, TITULO_LISTA)

    sent_ok = True
    for msg in messages:
        sent_ok &= send(msg, dry_run=dry_run)
        time.sleep(1)
    if msg_lista and send(msg_lista, dry_run=dry_run):
        state["lista"] = actual
        state.pop("lista_pend", None)
        messages.append(msg_lista)

    if sent_ok or dry_run:
        state.update({
            "initialized": True,
            # se recuerdan también los eventos que ya han pasado durante un tiempo, por si la API falla un rato
            "eventos": sorted(conocidos)[-6000:] if len(conocidos) > 6000 else sorted(conocidos),
            "cancelados": sorted(c for c in cancelados if c in eventos)[-3000:],
        })
    hb = parse_iso(state.get("heartbeat"))
    if not hb or now - hb > timedelta(days=7):
        state["heartbeat"] = now.isoformat()   # actividad semanal para que GitHub no pare la tarea
    if not dry_run:
        save_json(STATE_FILE, state)
    log(f"{len(messages)} aviso(s) {'impresos' if dry_run else 'enviados'}")
    return messages


# --------------------------------------------------------------------------- CLI

def get_chat_id():
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        sys.exit("Define TELEGRAM_BOT_TOKEN primero.")
    r = requests.get(f"https://api.telegram.org/bot{token}/getUpdates", timeout=30).json()
    chats = {}
    for u in r.get("result", []):
        c = (u.get("message") or {}).get("chat") or {}
        if c:
            chats[c["id"]] = c.get("first_name") or c.get("username")
    if not chats:
        print("No hay mensajes. Abre tu bot en Telegram, pulsa Iniciar / escribe 'hola' y vuelve a ejecutar.")
    for cid, name in chats.items():
        print(f"chat_id = {cid}   ({name})")


def status(dry_run=False):
    now = datetime.now(timezone.utc)
    state = load_json(STATE_FILE)
    eventos, _ = get_eventos(state, now)
    return send("\n".join(lista_completa(foto_viva(foto(eventos), now), TITULO_LISTA)), dry_run=dry_run)


def reenviar(dry_run=False):
    """Vuelve a mandar el aviso «NUEVO EVENTO» del próximo evento no cancelado (para probar la app)."""
    now = datetime.now(timezone.utc)
    state = load_json(STATE_FILE)
    eventos, _ = get_eventos(state, now)
    for ses in sorted(agrupar(eventos).values(), key=lambda s: s[0]["inicio"]):
        ses = [s for s in ses if s["estado"] != "Cancelled" and parse_iso(s["inicio"]) > now + timedelta(hours=2)]
        if ses:
            return send(aviso_nuevo(ses, extra="🔁 Reenvío del aviso para probar EntradasCom\n"), dry_run=dry_run)
    log("No hay ningún evento próximo")
    return False


def main():
    p = argparse.ArgumentParser(description=f"Avisos de entradas.com en {ZONA}")
    p.add_argument("--loop", type=int, metavar="SEG", help="repetir cada SEG segundos")
    p.add_argument("--dry-run", action="store_true", help="imprimir los avisos en vez de enviarlos")
    p.add_argument("--test", action="store_true", help="mandar un mensaje de prueba")
    p.add_argument("--get-chat-id", action="store_true", help="ver tu chat_id")
    p.add_argument("--status", action="store_true", help="mandar la lista de próximos eventos")
    p.add_argument("--reenviar", action="store_true", help="volver a mandar un aviso «NUEVO EVENTO»")
    a = p.parse_args()

    if a.get_chat_id:
        return get_chat_id()
    if a.test:
        ok = send(f"🧪 <b>Prueba de EntradasCom Lucifer</b>\nEl bot de entradas.com ({ZONA}) funciona.",
                  dry_run=a.dry_run)
        sys.exit(0 if ok else 1)
    if a.status:
        sys.exit(0 if status(a.dry_run) else 1)
    if a.reenviar:
        sys.exit(0 if reenviar(a.dry_run) else 1)
    if a.loop:
        while True:
            try:
                check(a.dry_run)
            except Exception as e:  # noqa: BLE001 - el bucle no se para por un error puntual
                log("Error:", e)
            time.sleep(a.loop)
    try:
        check(a.dry_run)
    except RuntimeError as e:
        log("Error:", e)
        sys.exit(1)


if __name__ == "__main__":
    main()
