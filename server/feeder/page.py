"""The view-only status page."""

import base64
import hmac
import html
import json
import os
import re
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from feeder import DAY, SETTINGS, check_settings, read_settings

STYLE = """
:root{color-scheme:light dark;--page:#f4f4f1;--card:#fcfcfb;--ink:#0b0b0b;--soft:#52514e;
--line:#e1e0d9;--blue:#2a78d6;--track:#dbe8f8;--good:#0ca30c;--warn:#fab219;--bad:#d03b3b}
@media(prefers-color-scheme:dark){:root{--page:#0d0d0d;--card:#1a1a19;--ink:#fff;
--soft:#c3c2b7;--line:#2c2c2a;--blue:#3987e5;--track:#1d2f47}}
*{box-sizing:border-box}
body{font:15px/1.45 system-ui,sans-serif;background:var(--page);color:var(--ink);
max-width:60rem;margin:0 auto;padding:1.25rem 1rem 3rem}
h1{font-size:1.5rem;margin:0}h2{font-size:1rem;margin:2rem 0 .6rem}
header{display:flex;flex-wrap:wrap;gap:.75rem;align-items:center;justify-content:space-between}
.pill{display:inline-block;margin-top:.8rem;background:var(--card);border:1px solid var(--line);border-radius:99px;padding:.3rem .8rem}
.pill i{display:inline-block;width:.6rem;height:.6rem;border-radius:50%;margin-right:.45rem}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:.75rem}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(8rem,1fr));gap:.6rem;margin-top:1rem}
.tiles b{display:block;font-size:1.7rem;font-weight:600}
small,.soft{color:var(--soft)}
.row{display:flex;gap:.8rem;align-items:center;margin-bottom:.5rem}
.row>div{flex:1;min-width:0}
img{width:3.2rem;aspect-ratio:2/3;object-fit:cover;border-radius:6px;background:var(--track);flex:none}
.big img{width:6rem}
.bar{height:8px;border-radius:4px;background:var(--track);overflow:hidden;margin:.35rem 0}
.bar span{display:block;height:100%;background:var(--blue);border-radius:4px}
.covers{display:grid;grid-template-columns:repeat(auto-fill,minmax(6.5rem,1fr));gap:.6rem}
.covers img{width:100%}
.covers div{font-size:.85rem;overflow:hidden}
.days{display:grid;grid-template-columns:repeat(7,1fr);gap:2px;text-align:center}
.days .col{height:7rem;display:flex;flex-direction:column;justify-content:flex-end;align-items:center}
.days .col span{width:1.5rem;background:var(--blue);border-radius:4px 4px 0 0}
.days .base{border-top:1px solid var(--line);padding-top:.25rem}
.bad{color:var(--bad)}
details{margin-top:1rem}summary{cursor:pointer;font-weight:600}
form{display:grid;grid-template-columns:repeat(auto-fit,minmax(13rem,1fr));gap:.7rem;margin-top:.7rem}
label{display:block;font-size:.85rem;color:var(--soft)}
input,button{font:inherit;padding:.4rem .6rem;border-radius:8px;border:1px solid var(--line);
background:var(--page);color:var(--ink);width:100%}
button{background:var(--blue);color:#fff;border:0;cursor:pointer;align-self:end}
#offline{color:var(--bad)}
"""

LABELS = {
    "daily_cap": "Chapitres par jour (maximum)",
    "delay": "Délai entre deux chapitres (secondes)",
    "min_delay": "Délai minimum après accélération (secondes)",
    "min_free_gb": "Arrêt si l'espace libre passe sous (Go)",
}

# only the blocks that changed are replaced, so nothing flashes
SCRIPT = """
const live = document.getElementById('live'), offline = document.getElementById('offline');
async function refresh() {
  try {
    const reply = await fetch('/live', {signal: AbortSignal.timeout(15000)});
    if (!reply.ok) throw new Error(reply.status);
    const next = document.createElement('div');
    next.innerHTML = await reply.text();
    const blocks = [...next.children];
    if (blocks.length !== live.children.length) live.replaceChildren(...blocks);
    else blocks.forEach((block, i) => {
      if (live.children[i].outerHTML !== block.outerHTML) live.children[i].replaceWith(block);
    });
    offline.hidden = true;
  } catch (error) {
    offline.hidden = false;
  }
  setTimeout(refresh, 3000);
}
setTimeout(refresh, 3000);

const form = document.querySelector('form'), result = document.getElementById('result');
form.addEventListener('submit', async event => {
  event.preventDefault();
  const values = Object.fromEntries([...new FormData(form)].map(([k, v]) => [k, Number(v)]));
  try {
    const reply = await fetch('/settings', {method: 'POST',
      headers: {'Content-Type': 'application/json'}, body: JSON.stringify(values)});
    result.textContent = reply.ok ? '✓ Enregistré' : '✕ Valeur refusée';
  } catch (error) {
    result.textContent = '✕ Pas enregistré';
  }
});
"""


def size(bytes_):
    if bytes_ < 10**9:
        return f"{bytes_ // 10**6} Mo"
    return f"{bytes_ / 10**9:.1f} Go".replace(".", ",")



def text(value):
    return html.escape(str(value))


def cover(manga_id):
    return f"<img src=/cover/{int(manga_id)} alt=''>"


def moment(at, now):
    """'aujourd'hui à 14:05 (dans 2 h 10 min)'"""
    day = time.strftime("%d/%m", time.localtime(at))
    if day == time.strftime("%d/%m", time.localtime(now)):
        day = "aujourd'hui"
    elif day == time.strftime("%d/%m", time.localtime(now + DAY)):
        day = "demain"
    else:
        day = "le " + day
    hours, minutes = divmod(int(max(0, at - now)) // 60 + 1, 60)
    wait = f"{hours} h {minutes:02} min" if hours else f"{minutes} min"
    return f"{day} à {time.strftime('%H:%M', time.localtime(at))} (dans {wait})"


def status_line(view, forced, now):
    """(colour, words)"""
    wait = max(0, int(view["not_before"] - now))
    limits = view["settings"]
    if view["free"] < limits["min_free_gb"] * 10**9:
        return "bad", "Arrêté : disque presque plein"
    if forced:
        return "blue", "Téléchargements forcés en premier"
    if view["pending"]:
        return "blue", "Téléchargement en cours"
    if view["fails"] and wait:
        return "warn", f"En pause après un échec, reprise {moment(view['not_before'], now)}"
    if view["sent"] >= limits["daily_cap"]:
        return "warn", "Limite du jour atteinte"
    held = [s["held_until"] for s in view["series"] if s["held"] and s["remaining"]]
    if not view["upcoming"] and held:
        resume = max(min(held), view["not_before"])
        return "warn", f"En attente, reprise {moment(resume, now)}"
    if not view["upcoming"]:
        return "good", "Tout est téléchargé"
    return "good", f"Prochain dans {wait // 60} min {wait % 60} s"


def queue_rows(items, big=False):
    out = []
    for item in items:
        done = int((item.get("progress") or 0) * 100)
        failed = item["state"] == "ERROR"
        label = "<span class=bad>✕ échec</span>" if failed else f"{done} %"
        out.append(
            f"<div class='card row{' big' if big else ''}'>{cover(item['manga']['id'])}<div>"
            f"<b>{text(item['manga']['title'])}</b><br>{text(item['chapter']['name'])}"
            f"<div class=bar><span style=width:{done}%></span></div>{label}</div></div>"
        )
    return "".join(out)


def day_chart(days):
    top = max([ok for _, ok, _ in days] + [1])
    columns = []
    for day, ok, failed in days:
        errors = f"<br><span class=bad>✕ {failed}</span>" if failed else ""
        columns.append(
            f"<div title='{day} : {ok} téléchargés, {failed} échecs'>"
            f"<div class=col><small>{ok}</small>"
            f"<span style=height:{ok * 80 // top}%></span></div>"
            f"<div class=base><small>{day[8:]}/{day[5:7]}{errors}</small></div></div>"
        )
    return f"<div class='card days'>{''.join(columns)}</div>"


def series_cards(view, now):
    per_day = min(view["settings"]["daily_cap"], DAY / view["interval"])
    remaining = [s["remaining"] for s in view["series"] if not s["held"]]
    out = []
    for s in view["series"]:
        if s["held"]:
            resume = max(s["held_until"], view["not_before"])
            left = f"en attente après un problème, prochain téléchargement {moment(resume, now)}"
            last = next((e for e in view["errors"] if e["manga"] == s["id"]), None)
            if last:
                left += f". Cause : {text(last['chapter'])}, {text(last['reason'])}"
        elif not s["remaining"]:
            left = "✓ complet"
        else:
            slots = sum(min(other, s["remaining"]) for other in remaining)
            left = f"environ {slots / per_day:.1f} jours restants"
        percent = 100 * s["downloaded"] // s["total"] if s["total"] else 0
        out.append(
            f"<div class='card row'>{cover(s['id'])}<div><b>{text(s['title'])}</b>"
            f"<div class=bar><span style=width:{percent}%></span></div>"
            f"{s['downloaded']} / {s['total']} chapitres · {percent} % · "
            f"<span class=soft>{left}</span></div></div>"
        )
    return "".join(out) or "<p class=soft>Aucune série suivie.</p>"


def error_rows(errors):
    out = []
    for e in errors:
        when = time.strftime("%d/%m à %H:%M", time.localtime(e["at"]))
        out.append(
            f"<div class='card row'>{cover(e['manga']) if e['manga'] else ''}<div>"
            f"<b>{text(e['title'])}</b> · {text(e['chapter'])}<br>"
            f"<span class=bad>✕ {text(e['reason'])}</span><br><small>{when}</small></div></div>"
        )
    return "".join(out) or "<p class=soft>✓ Aucune erreur enregistrée.</p>"


def render_live(view, queue, now):
    """The part that refreshes. `queue` is None when Suwayomi did not answer."""
    if view is None:
        return "<p>Démarrage en cours.</p>"
    if queue is None:
        return "<p>Suwayomi ne répond pas.</p>"
    ours = [i for k, i in queue.items() if k == view["pending"]]
    forced = [i for k, i in queue.items() if k != view["pending"]]
    colour, words = status_line(view, [i for i in forced if i["state"] != "ERROR"], now)
    _, today_ok, today_failed = view["days"][-1]
    week_failed = sum(failed for _, _, failed in view["days"])
    limits = view["settings"]
    # one chapter per tick at most, so very short delays do not go faster than 5 s
    pace = int(min(limits["daily_cap"], DAY / max(view["interval"], 5)))
    tiles = [
        ("Téléchargés aujourd'hui", today_ok, f"{view['total_ok']} au total"),
        (
            "Erreurs aujourd'hui",
            today_failed,
            f"{week_failed} sur 7 jours · {view['total_failed']} au total",
        ),
        (
            "Demandes sur 24 h",
            view["sent"],
            f"limite {limits['daily_cap']} · rythme actuel {pace} par jour",
        ),
        ("Place des téléchargements", size(view["used"]), f"disque de {size(view['size'])}"),
        ("Espace libre", size(view["free"]), f"arrêt sous {limits['min_free_gb']} Go"),
    ]
    queued = {}  # series -> [title, chapter names], in download order
    for manga, title, name in view["upcoming"]:
        queued.setdefault(manga, [title, []])[1].append(name)
    nexts = "".join(
        f"<div>{cover(manga)}<br><b>{text(title)}</b><br><span class=soft>{text(names[0])}"
        + (f"<br>puis {len(names) - 1} autres" if len(names) > 1 else "")
        + "</span></div>"
        for manga, (title, names) in queued.items()
    )
    return (
        f"<div><span class=pill><i style=background:var(--{colour})></i>{words}</span></div>"
        + "<div class=tiles>"
        + "".join(
            f"<div class=card><small>{label}</small><b>{value}</b><small>{note}</small></div>"
            for label, value, note in tiles
        )
        + "</div><section><h2>En cours</h2>"
        + (queue_rows(ours, big=True) or "<p class=soft>Rien pour le moment.</p>")
        + "</section>"
        + (f"<section><h2>Forcés ({len(forced)})</h2>{queue_rows(forced)}</section>" if forced else "")
        + f"<section><h2>Ensuite</h2><div class=covers>{nexts}</div>"
        + ("" if nexts else "<p class=soft>Rien de prévu pour le moment.</p>")
        + "</section>"
        + f"<section><h2>Séries</h2>{series_cards(view, now)}</section>"
        + f"<section><h2>7 derniers jours</h2>{day_chart(view['days'])}</section>"
        + f"<section><h2>Dernières erreurs</h2>{error_rows(view['errors'])}</section>"
        + f"<p><small>Plan mis à jour il y a {int(now - view['updated'])} s</small></p>"
    )


def settings_form(settings):
    fields = "".join(
        f"<div><label for={name}>{LABELS[name]}</label><input type=number required "
        f"id={name} name={name} value={settings[name]} min={low} max={high}></div>"
        for name, (_, low, high) in SETTINGS.items()
    )
    return (
        f"<details><summary>Réglages</summary><form class=card>{fields}"
        "<button>Enregistrer</button><p id=result role=status></p></form>"
        "<small>Le délai repart de la valeur choisie, raccourcit d'un cran après chaque "
        "journée sans échec jusqu'au minimum, et remonte après un échec. Trop vite, "
        "la source peut bloquer le serveur.</small></details>"
    )


def render(view, queue, settings, now):
    return (
        "<!doctype html><html lang=fr><meta charset=utf-8>"
        "<meta name=viewport content='width=device-width'><title>Téléchargements</title>"
        f"<style>{STYLE}</style><h1>Téléchargements</h1>"
        f"{settings_form(settings)}<p id=offline hidden>Connexion perdue.</p>"
        f"<div id=live>{render_live(view, queue, now)}</div><script>{SCRIPT}</script>"
    )


def serve(board, api, user, password, settings_path, changed, port=8000):
    expected = b"Basic " + base64.b64encode(f"{user}:{password}".encode())
    lock = threading.Lock()  # the Api token cache is not shared between requests
    covers = {}

    class Handler(BaseHTTPRequestHandler):
        def allowed(self):
            given = self.headers.get("Authorization", "").encode()
            if hmac.compare_digest(given, expected):
                return True
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="downloads"')
            self.end_headers()
            return False

        def fail(self, code):
            self.send_response(code)
            self.end_headers()

        def do_POST(self):
            if not self.allowed():
                return
            if self.path != "/settings":
                return self.fail(404)
            # another site cannot send this type without a preflight we never answer
            if self.headers.get("Content-Type") != "application/json":
                return self.fail(415)
            try:
                length = int(self.headers.get("Content-Length", 0))
                if not 0 < length <= 1000:
                    raise ValueError("length")
                values = check_settings(json.loads(self.rfile.read(length)))
            except ValueError:
                return self.fail(400)
            with lock:
                with open(settings_path + ".tmp", "w") as file:
                    json.dump(values, file)
                os.replace(settings_path + ".tmp", settings_path)
            changed.set()
            self.reply("application/json", b"{}", "no-store")

        def do_GET(self):
            if not self.allowed():
                return
            match = re.fullmatch(r"/cover/(\d{1,9})", self.path)
            if match:
                self.send_cover(int(match[1]))
                return
            try:
                with lock:
                    queue, _ = api.queue()
            except (OSError, RuntimeError):
                queue = None
            view, now = board.get("view"), time.time()
            if self.path == "/live":
                body = render_live(view, queue, now)
            else:
                body = render(view, queue, read_settings(settings_path), now)
            body = body.encode()
            self.reply("text/html; charset=utf-8", body, "no-store")

        def send_cover(self, manga_id):
            if manga_id not in covers:
                try:
                    with lock:
                        covers[manga_id] = api.cover(manga_id)
                except (OSError, RuntimeError):
                    return self.fail(404)
            self.reply(*covers[manga_id], "private, max-age=86400")

        def reply(self, kind, body, cache):
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", cache)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("", port), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
