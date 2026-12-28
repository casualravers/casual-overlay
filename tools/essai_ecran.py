"""Essai de l'ecran de jeu du prototype Rust (#527) : de vrais clics dans la vraie page, et ce que devient la projection pendant ce temps.

    python tools/essai_ecran.py [--secondes 60] [--captures DOSSIER] [--dossier prototype-rust/target/release] [--sans-synchro]

Ouvre l'ecran de jeu (qui lance le moteur) avec 120 scenes fabriquees, le pilote par le protocole de debogage de WebView2 (aucun code d'essai dans le programme) et
observe le moteur par un second client du canal. Verifie : scenes, marques, delai du clic a l'image, 60 s de clics et de curseurs, ecran tue, fige puis relance, moteur
tue puis relance. Ne touche qu'aux programmes qu'il a lances. Rend 0 si tout passe.
"""
from __future__ import annotations

import argparse
import base64
import ctypes
import json
import os
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tools.essai_canal import CANAL, DELAI_MS, PLUS_MS, STROBE_S, Client, bibliotheque  # noqa: E402

EXPORT = ROOT / "prototype-rust" / "export"


class Page:
    """Client minimal du protocole de debogage (WebSocket, bibliotheque standard)."""

    def __init__(self, port: int, delai: float = 20.0) -> None:
        fin = time.perf_counter() + delai
        while True:
            try:
                pages = json.loads(urllib.request.urlopen(f"http://127.0.0.1:{port}/json", timeout=2).read())
                url = next(p["webSocketDebuggerUrl"] for p in pages if p["type"] == "page")
                break
            except (OSError, StopIteration):
                if time.perf_counter() > fin:
                    raise TimeoutError("la page de l'ecran de jeu ne repond pas") from None
                time.sleep(0.05)
        self.s = socket.create_connection(("127.0.0.1", port), timeout=20)
        self.s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        cle = base64.b64encode(os.urandom(16)).decode()
        self.s.sendall(f"GET /{url.split('/', 3)[3]} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: {cle}\r\nSec-WebSocket-Version: 13\r\n\r\n".encode())
        self.f = self.s.makefile("rb")
        while self.f.readline().strip():
            pass
        self.n = 0

    def appel(self, methode: str, **p) -> dict:
        self.n += 1
        corps = json.dumps({"id": self.n, "method": methode, "params": p}).encode()
        masque = os.urandom(4)
        taille = bytes([0x80 | len(corps)]) if len(corps) < 126 else bytes([0x80 | 126]) + struct.pack(">H", len(corps))
        self.s.sendall(b"\x81" + taille + masque + bytes(o ^ masque[i % 4] for i, o in enumerate(corps)))
        while True:
            m = json.loads(self._message())
            if m.get("id") == self.n:
                if "error" in m:
                    raise RuntimeError(m["error"])
                return m["result"]

    def _message(self) -> bytes:
        tout = b""
        while True:
            a, b = self.f.read(2)
            n = b & 0x7F
            if n == 126:
                n = struct.unpack(">H", self.f.read(2))[0]
            elif n == 127:
                n = struct.unpack(">Q", self.f.read(8))[0]
            corps = self.f.read(n)
            if a & 0x0F in (0, 1):
                tout += corps
                if a & 0x80:
                    return tout

    def js(self, expression: str):
        r = self.appel("Runtime.evaluate", expression=expression, returnByValue=True, awaitPromise=True)
        if "exceptionDetails" in r:
            raise RuntimeError(r["exceptionDetails"])
        return r["result"].get("value")

    def attendre(self, expression: str, delai: float = 10.0) -> None:
        fin = time.perf_counter() + delai
        while not self.js(expression):
            if time.perf_counter() > fin:
                raise TimeoutError(expression)
            time.sleep(0.02)

    def centre(self, selecteur: str) -> tuple[float, float]:
        return tuple(self.js(f"(() => {{ const r = document.querySelector({json.dumps(selecteur)}).getBoundingClientRect(); return [r.x + r.width / 2, r.y + r.height / 2]; }})()"))

    def souris(self, genre: str, x: float, y: float, bas: bool = False) -> None:
        self.appel("Input.dispatchMouseEvent", type=genre, x=x, y=y, button="left" if bas or genre != "mouseMoved" else "none", buttons=int(bas), clickCount=0 if genre == "mouseMoved" else 1)

    def cliquer(self, x: float, y: float) -> None:
        self.souris("mousePressed", x, y, True)
        self.souris("mouseReleased", x, y)

    def capture(self, fichier: Path) -> None:
        fichier.write_bytes(base64.b64decode(self.appel("Page.captureScreenshot", format="png")["data"]))


def processus(pid: int) -> list[dict]:
    """Le programme `pid` et ses descendants, moteur a part (l'ecran de jeu a pu le lancer)."""
    r = subprocess.run(["powershell", "-NoProfile", "-Command",
                        "Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId,Name,@{n='Mo';e={$_.PrivatePageCount/1MB}},@{n='Cpu';e={($_.KernelModeTime+$_.UserModeTime)/1e7}} | ConvertTo-Json"],
                       capture_output=True, text=True, check=True)
    tous = json.loads(r.stdout)
    garde, suite = [p for p in tous if p["ProcessId"] == pid], [pid]
    while suite:
        parent = suite.pop()
        for p in tous:
            if p["ParentProcessId"] == parent and p["Name"] != "casual-proto.exe" and p not in garde:
                garde.append(p)
                suite.append(p["ProcessId"])
    return garde


def figer(pids: list[int], oui: bool) -> None:
    k, n = ctypes.windll.kernel32, ctypes.windll.ntdll
    k.OpenProcess.restype = ctypes.c_void_p
    for pid in pids:
        h = ctypes.c_void_p(k.OpenProcess(0x0800, False, pid))        # PROCESS_SUSPEND_RESUME
        if h:
            (n.NtSuspendProcess if oui else n.NtResumeProcess)(h)
            k.CloseHandle(h)


def scenes_illustrees(dossier: Path) -> list[dict]:
    """La bibliotheque fabriquee, avec des vignettes tirees des images de reference. Une scene sur dix n'en a pas."""
    from PIL import Image
    (dossier / "previews").mkdir()
    images = sorted((EXPORT / "reference").glob("*.png"))
    scenes = bibliotheque()
    for i, s in enumerate(scenes):
        if i % 10 != 9 and images:
            nom = f"essai{i:03d}.jpg"
            Image.open(images[i % len(images)]).convert("RGB").resize((240, 135)).save(dossier / "previews" / nom, quality=80)
            s["preview"] = nom
    scenes[5]["overlay"] = {**scenes[5]["overlay"], "cell_on": 1.0, "melt_on": 1.0}
    scenes[8]["bg"] = "video"
    return scenes


def main() -> int:
    ap = argparse.ArgumentParser(description="Essai de l'ecran de jeu du prototype Rust")
    ap.add_argument("--secondes", type=float, default=60.0)
    ap.add_argument("--dossier", type=Path, default=ROOT / "prototype-rust" / "target" / "release")
    ap.add_argument("--captures", type=Path, help="y ecrit des images de l'ecran de jeu")
    ap.add_argument("--port", type=int, default=9347)
    ap.add_argument("--sans-synchro", action="store_true", help="le moteur n'attend pas l'ecran")
    args = ap.parse_args()
    if CANAL.exists():
        sys.exit(f"Un moteur a deja ouvert le canal ({CANAL}) : ferme-le, ou supprime ce fichier s'il n'y en a plus.")
    resultats: list[bool] = []

    def note(bon: bool, texte: str) -> None:
        resultats.append(bon)
        print(f"  [{'OK' if bon else 'ECHEC'}] {texte}", flush=True)

    env = {**os.environ, "WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS": f"--remote-debugging-port={args.port}"}
    ecran = None
    moteurs: set[int] = set()

    with tempfile.TemporaryDirectory() as d:
        dossier = Path(d)
        fichier = dossier / "scenes.json"
        fichier.write_text(json.dumps({"version": 1, "scenes": scenes_illustrees(dossier)}), encoding="utf-8")

        def ouvrir() -> tuple[subprocess.Popen, Page, float]:
            t = time.perf_counter()
            p = subprocess.Popen([str(args.dossier / "casual-ecran.exe"), str(fichier), *["--sans-synchro"] * args.sans_synchro], env=env)
            page = Page(args.port)
            page.attendre("document.querySelectorAll('#scenes button').length === 120", 20)
            return p, page, time.perf_counter() - t

        def observer(delai: float = 15.0) -> tuple[Client, dict]:
            fin = time.perf_counter() + delai
            while True:
                try:
                    c = Client()
                    etat = c.attendre("etat", 3)["etat"]
                    moteurs.add(c.pid)
                    return c, etat
                except (OSError, ValueError, TimeoutError):
                    if time.perf_counter() > fin:
                        raise
                    time.sleep(0.05)

        def jusqua(c: Client, vrai, delai: float = 5.0) -> dict:
            fin = time.perf_counter() + delai
            while time.perf_counter() < fin:
                e = c.attendre("etat", delai)["etat"]
                if vrai(e):
                    return e
            raise TimeoutError("etat attendu jamais publie")

        try:
            ecran, page, duree = ouvrir()
            c, etat = observer()
            note(not etat["projection"], f"ecran de jeu utilisable en {duree:.2f} s, moteur compris ; projection fermee")
            marques = page.js("document.querySelectorAll('#scenes .manque').length")
            attendu = sum(bool(s["m"]) for s in etat["set"]["scenes"])
            note(marques == attendu >= 2, f"{marques} scenes marquees incompletes, {attendu} selon le moteur")
            page.attendre("[...document.querySelectorAll('#scenes button')].slice(0, 9).every(b => b.firstElementChild.style.backgroundImage)")

            page.appel("Emulation.setDeviceMetricsOverride", width=980, height=640, deviceScaleFactor=1, mobile=False)
            tient = page.js("(() => { const a = document.querySelector('aside'), p = document.getElementById('panique').getBoundingClientRect(); return a.scrollHeight <= a.clientHeight && p.bottom <= innerHeight && p.right <= innerWidth; })()")
            page.appel("Emulation.clearDeviceMetricsOverride")
            large = page.js("innerWidth")
            page.attendre("innerWidth > 980")                 # la page se replace un peu apres : cliquer avant viserait l'ancienne place
            if large <= 980:
                print("    (la page a repris sa taille en retard)", flush=True)
            note(tient, "tout tient dans la plus petite fenetre permise (980 x 640)")

            page.cliquer(*page.centre("#projeter"))
            jusqua(c, lambda e: e["projection"])
            time.sleep(1.5)
            place = page.js("JSON.stringify([...document.querySelectorAll('header *, aside *')].map(e => { const r = e.getBoundingClientRect(); return e.tagName === 'SPAN' || e.tagName === 'B' || e.tagName === 'OPTION' ? 0 : [r.x, r.y, r.width, r.height]; }))")

            delais = []
            for i in [*range(1, 120), 0]:
                page.js(f"document.querySelector('#scenes button[data-i=\"{i}\"]').scrollIntoView({{block: 'nearest'}})")
                x, y = page.centre(f'#scenes button[data-i="{i}"]')
                t = time.perf_counter()
                page.cliquer(x, y)
                c.attendre("affichee", index=i)
                delais.append((time.perf_counter() - t) * 1000.0)
                time.sleep(0.05)
            delais.sort()
            note(delais[-1] < DELAI_MS, f"du clic a l'image : {delais[60]:.0f} ms (mediane), {delais[-1]:.0f} ms au pire sur 120 scenes")

            page.js("document.querySelector('#scenes button[data-i=\"7\"]').scrollIntoView({block: 'nearest'})")
            page.cliquer(*page.centre('#scenes button[data-i="7"]'))
            c.attendre("affichee", index=7)
            time.sleep(1.0)
            repos_s = min(args.secondes, 15.0)
            c.mesurer()
            avant, moteur_avant = processus(ecran.pid), processus(c.pid)
            time.sleep(repos_s)
            repos = c.mesurer()
            apres, moteur_apres = processus(ecran.pid), processus(c.pid)
            for nom, a, b in (("ecran de jeu", avant, apres), ("moteur", moteur_avant, moteur_apres)):
                cpu = (sum(p["Cpu"] for p in b) - sum(p["Cpu"] for p in a)) / repos_s * 100.0        # par exces : le releve lui-meme prend un peu de temps
                print(f"    {nom} au repos : {sum(p['Mo'] for p in b):.0f} Mo dans {len(b)} processus, {cpu:.0f} % d'un coeur", flush=True)

            # clics, curseurs et defilement sans arret, sur la meme scene
            curseurs = [page.js(f"(() => {{ const r = document.getElementById('{m}').getBoundingClientRect(); return [r.x, r.y + r.height / 2, r.width]; }})()") for m in ("fx_master", "bg_master", "overlay_master")]
            carte, panique, liste = page.centre('#scenes button[data-i="7"]'), page.centre("#panique"), page.centre("#scenes")
            c.mesurer()
            debut, gestes, clics = time.perf_counter(), 0, 0
            while time.perf_counter() - debut < args.secondes:
                x, y, largeur = curseurs[gestes % 3]
                page.souris("mousePressed", x + largeur / 2, y, True)
                for k in range(40):
                    page.souris("mouseMoved", x + largeur * (0.5 + 0.45 * (((k * 7) % 40) / 20 - 1)), y, True)
                page.souris("mouseReleased", x + largeur / 2, y)
                # la liste finit de defiler : on ne clique que si la carte est bien sous la souris, pour rester sur la meme scene
                if page.js(f"document.getElementById('scenes').scrollTop = 0, document.elementFromPoint({carte[0]}, {carte[1]}).closest('button')?.dataset.i === '7'"):
                    page.cliquer(*carte)
                    clics += 1
                if gestes % 5 == 0:
                    page.cliquer(*panique)
                page.appel("Input.dispatchMouseEvent", type="mouseWheel", x=liste[0], y=liste[1], deltaX=0, deltaY=2000 if gestes % 2 else -2000)
                gestes += 1
                while c.lire(0.0005) is not None:
                    pass
            charge = c.mesurer()
            for nom, m in (("repos", repos), ("sous les gestes", charge)):
                print(f"    {nom:15s} {m['images']} images en {m['duree']:.0f} s, mediane {m['mediane']:.1f} ms, p99 {m['p99']:.1f}, pire {m['pire']:.1f}")
            note(charge["images"] > 100 and charge["pire"] <= repos["pire"] + PLUS_MS, f"{gestes * 41} mouvements de curseur et {clics} clics de scene en {args.secondes:.0f} s : image la plus longue {charge['pire']:.1f} ms, {repos['pire']:.1f} au repos")
            meme = page.js("JSON.stringify([...document.querySelectorAll('header *, aside *')].map(e => { const r = e.getBoundingClientRect(); return e.tagName === 'SPAN' || e.tagName === 'B' || e.tagName === 'OPTION' ? 0 : [r.x, r.y, r.width, r.height]; }))")
            note(meme == place, "aucun bouton n'a bouge")
            note(clics > gestes / 2 and page.js("document.querySelector('#scenes .on').dataset.i") == "7", "toujours la meme scene : la mesure compare bien ce qu'elle dit")

            # ecran de jeu fige, puis tue, pendant un strobe tenu
            c.cmd("master", key="bg_master", value=0.65)
            time.sleep(1.0)
            strobe = page.centre("#strobe")
            page.souris("mousePressed", *strobe, True)
            jusqua(c, lambda e: e["strobe"])
            if args.captures:
                args.captures.mkdir(parents=True, exist_ok=True)
                page.capture(args.captures / "ecran-strobe.png")
            pids = [p["ProcessId"] for p in processus(ecran.pid)]
            figer(pids, True)
            t = time.perf_counter()
            jusqua(c, lambda e: not e["strobe"])
            arret = time.perf_counter() - t
            c.mesurer()
            time.sleep(3.0)
            fige = c.mesurer()
            figer(pids, False)
            note(arret < STROBE_S and fige["images"] > 10 and fige["pire"] <= repos["pire"] + PLUS_MS, f"ecran fige : strobe arrete en {arret * 1000:.0f} ms, projection continue (pire image {fige['pire']:.1f} ms)")
            page.souris("mouseReleased", *strobe)
            page.attendre("document.getElementById('lien').className === 'lien on'")

            page.souris("mousePressed", *strobe, True)
            jusqua(c, lambda e: e["strobe"])
            ecran.kill()
            t = time.perf_counter()
            jusqua(c, lambda e: not e["strobe"])
            arret = time.perf_counter() - t
            c.mesurer()
            time.sleep(5.0)
            sans = c.mesurer()
            note(arret < STROBE_S and sans["images"] > 10, f"ecran tue : strobe arrete en {arret * 1000:.0f} ms, projection continue (sans ecran de jeu : mediane {sans['mediane']:.1f} ms, pire {sans['pire']:.1f})")

            ecran, page, duree = ouvrir()
            vu = page.js("({ nom: document.querySelector('#active b').textContent, on: document.querySelector('#scenes .on').dataset.i, fond: document.getElementById('bg_master').value, projette: document.getElementById('projeter').textContent })")
            note(vu["on"] == "7" and vu["fond"] == "0.65" and "STOP" in vu["projette"] and vu["nom"] == "essai 008", f"ecran relance en {duree:.2f} s, il retrouve la scene, les masters et la projection : {vu}")
            if args.captures:
                time.sleep(1.0)
                page.capture(args.captures / "ecran.png")

            # moteur tue : l'ecran le dit et sait le relancer
            subprocess.run(["taskkill", "/F", "/PID", str(c.pid)], capture_output=True, check=True)
            page.attendre("!document.getElementById('absent').hidden")
            if args.captures:
                page.capture(args.captures / "moteur-arrete.png")
            CANAL.unlink(missing_ok=True)
            page.cliquer(*page.centre("#demarrer"))
            page.attendre("document.getElementById('absent').hidden", 15)
            c, etat = observer()
            note(len(etat["set"]["scenes"]) == 120, "moteur tue : l'ecran le signale, START ENGINE le relance")

            ecran.kill()
            c.cmd("quitter")
            fin = time.perf_counter() + 5
            while CANAL.exists() and time.perf_counter() < fin:
                time.sleep(0.05)
            note(not CANAL.exists(), "le moteur se ferme proprement")
            moteurs.discard(c.pid)
        finally:
            if ecran is not None and ecran.poll() is None:
                ecran.kill()
            for pid in moteurs:
                subprocess.run(["taskkill", "/F", "/PID", str(pid), "/FI", "IMAGENAME eq casual-proto.exe"], capture_output=True)
            if moteurs:                                           # tue, il n'a pas retire son fichier
                CANAL.unlink(missing_ok=True)
            time.sleep(0.5)
    return 0 if all(resultats) else 1


if __name__ == "__main__":
    sys.exit(main())
