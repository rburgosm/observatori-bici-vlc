"""Serie mensual de uso de la web (pendiente 117): prueba de uso para la memoria.

Pide a Umami (estadisticas.observatoribicivlc.org) las cifras del mes anterior completo y añade una fila a
data/processed/uso_mensual.csv (si el mes ya está, no hace nada). Además apunta los miembros del canal de Telegram
(scripts/telegram_publicar.py --subscriptors) si hay telegram.env.

Configuración: ~/.config/observatori/umami.env (o $OBSERVATORI_UMAMI_ENV), permisos 600, nunca en el repo:
  UMAMI_URL=https://estadisticas.observatoribicivlc.org
  UMAMI_USER=...            (mejor un usuario de solo lectura con acceso al sitio)
  UMAMI_PASS=...
  UMAMI_WEBSITE=63d73d64-23d6-4de9-99ae-60f66a166f5c

Uso: .venv/bin/python -I scripts/uso_mensual.py [--mes AAAA-MM] [--prova]
  --prova  enseña la fila sin escribirla.
Lo lanza cada mes deploy/systemd/observatori-uso.timer (día 1). Escribe sin commit: se revisa y se confirma a mano.

Nota: los visitantes de EE. UU. son casi todos robots; la columna útil es la de España (incluye las visitas del autor).
"""
import argparse
import csv
import datetime as dt
import json
import os
import subprocess
import sys
import urllib.parse
import urllib.request
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
CSV = ROOT / "data/processed/uso_mensual.csv"
ENV = Path(os.environ.get("OBSERVATORI_UMAMI_ENV", Path.home() / ".config/observatori/umami.env"))
TZ = ZoneInfo("Europe/Madrid")
COLS = ["mes", "visitantes", "visitas", "paginas_vistas", "visitantes_es", "visitas_es", "paginas_vistas_es",
        "rebotes", "paginas_mas_vistas_es", "origenes_utm", "buscadores", "fecha_extraccion", "nota"]


def leer_env(ruta):
    if not ruta.exists():
        sys.exit(f"Falta {ruta} (ver la cabecera de este script).")
    if ruta.stat().st_mode & 0o077:
        sys.exit(f"{ruta} tiene que tener permisos 600.")
    env = {}
    for linea in ruta.read_text().splitlines():
        if "=" in linea and not linea.lstrip().startswith("#"):
            k, v = linea.split("=", 1)
            env[k.strip()] = v.strip()
    return env


def pedir(url, token=None, datos=None):
    h = {"Content-Type": "application/json", "Accept": "application/json", "User-Agent": "observatori-uso/1.0"}
    if token:
        h["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, data=json.dumps(datos).encode() if datos else None, headers=h)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def limites(mes):
    a, m = map(int, mes.split("-"))
    ini = dt.datetime(a, m, 1, tzinfo=TZ)
    fin = dt.datetime(a + (m == 12), m % 12 + 1, 1, tzinfo=TZ)
    return int(ini.timestamp() * 1000), int(fin.timestamp() * 1000)


def fila(env, mes):
    base = env["UMAMI_URL"].rstrip("/")
    tok = pedir(base + "/api/auth/login", datos={"username": env["UMAMI_USER"], "password": env["UMAMI_PASS"]})["token"]
    s, e = limites(mes)
    w = env["UMAMI_WEBSITE"]

    def q(ruta, **extra):
        par = {"startAt": s, "endAt": e, **extra}
        return pedir(f"{base}/api/websites/{w}/{ruta}?{urllib.parse.urlencode(par)}", tok)

    def lista(xs, n=6):
        return "; ".join(f"{x['x']} {x['y']}" for x in xs[:n])

    st, es = q("stats"), q("stats", country="ES")
    utm = [x for x in q("metrics", type="query", limit=20) if x["x"].startswith("utm_source=")]
    return {
        "mes": mes, "visitantes": st["visitors"], "visitas": st["visits"], "paginas_vistas": st["pageviews"],
        "visitantes_es": es["visitors"], "visitas_es": es["visits"], "paginas_vistas_es": es["pageviews"],
        "rebotes": st["bounces"],
        "paginas_mas_vistas_es": lista(q("metrics", type="path", limit=10, country="ES")),
        "origenes_utm": "; ".join(f"{x['x'].split('=', 1)[1]} {x['y']}" for x in utm),
        "buscadores": lista(q("metrics", type="referrer", limit=10)),
        "fecha_extraccion": dt.date.today().isoformat(),
        "nota": "Umami, mes completo en hora de Madrid (automático). EE. UU. casi todo robots; usar la cifra de España.",
    }


def main():
    ap = argparse.ArgumentParser()
    hoy = dt.date.today()
    anterior = (hoy.replace(day=1) - dt.timedelta(days=1)).strftime("%Y-%m")
    ap.add_argument("--mes", default=anterior)
    ap.add_argument("--prova", action="store_true")
    a = ap.parse_args()
    ya = set()
    if CSV.exists():
        with CSV.open() as f:
            ya = {r["mes"] for r in csv.DictReader(f)}
    if a.mes in ya and not a.prova:
        print(f"{a.mes} ya está en {CSV.name}; no hago nada.")
    else:
        r = fila(leer_env(ENV), a.mes)
        if a.prova:
            print(json.dumps(r, ensure_ascii=False, indent=1))
        else:
            nuevo = not CSV.exists()
            with CSV.open("a", newline="") as f:
                wr = csv.DictWriter(f, fieldnames=COLS)
                if nuevo:
                    wr.writeheader()
                wr.writerow(r)
            print(f"Añadido {a.mes}: {r['visitantes_es']} visitantes desde España ({r['visitantes']} en total).")
    if not a.prova and (Path.home() / ".config/observatori/telegram.env").exists():
        subprocess.run([sys.executable, "-I", str(ROOT / "scripts/telegram_publicar.py"), "--subscriptors"], check=False)


if __name__ == "__main__":
    main()
