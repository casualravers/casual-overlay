"""Essai du canal de commandes du prototype Rust (#538) : un client sans interface pilote la projection et mesure ce qu'elle devient.

    python tools/essai_canal.py [--secondes 60] [--exe prototype-rust/target/release/casual-proto.exe] [--sans-synchro]

Lance le moteur avec 120 scenes fabriquees, puis mesure : l'image au repos et sous un flot de commandes sans arret (meme scene), le delai entre « affiche cette scene »
et l'image changee, l'arret du strobe quand le client qui le tient est tue. Rend 0 si tout passe. Le moteur lance ici est ferme a la fin ; aucun autre n'est touche.
A lancer session Windows ouverte : verrouillee, toute fenetre tombe a 4 images/s.
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CANAL = Path(tempfile.gettempdir()) / "casual-proto" / "canal.json"
PLUS_MS, DELAI_MS, STROBE_S = 25.0, 100.0, 1.0          # criteres 4, 5 et 6 de #538


def bibliotheque(n: int = 120) -> list[dict]:
    """`n` scenes tirees des cas fabriques, sous d'autres noms et d'autres couleurs."""
    import tools.export_prototype as ex
    base = [ex.scene_fabriquee(*c) for c in ex.CAS if not c[0].startswith(("son-", "salle-", "coral-fin"))]
    return [{**base[i % len(base)], "name": f"essai {i + 1:03d}", "fond": {**base[i % len(base)]["fond"], "bg_color1": f"#{(i * 2039) % 0xFFFFFF:06x}"}} for i in range(n)]


class Client:
    def __init__(self) -> None:
        c = json.loads(CANAL.read_text(encoding="utf-8"))
        self.pid = c["pid"]
        self.s = socket.create_connection(("127.0.0.1", c["port"]), timeout=5)
        self.s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        self.reste = b""
        self.dire({"jeton": c["jeton"]})

    def dire(self, message: dict) -> None:
        self.s.sendall(json.dumps(message).encode() + b"\n")

    def cmd(self, nom: str, **corps) -> None:
        self.dire({"cmd": nom, **corps})

    def lire(self, delai: float):
        """Le prochain message, ou None apres `delai` secondes."""
        fin = time.perf_counter() + delai
        while b"\n" not in self.reste:
            reste = fin - time.perf_counter()
            if reste <= 0:
                return None
            self.s.settimeout(reste)
            try:
                lu = self.s.recv(65536)
            except (TimeoutError, socket.timeout):
                return None
            if not lu:
                raise ConnectionError("le moteur a ferme le canal")
            self.reste += lu
        ligne, self.reste = self.reste.split(b"\n", 1)
        return json.loads(ligne)

    def attendre(self, genre: str, delai: float = 5.0, **voulu):
        fin = time.perf_counter() + delai
        while (reste := fin - time.perf_counter()) > 0:
            m = self.lire(reste)
            if m and m["type"] == genre and all(m.get(k) == v for k, v in voulu.items()):
                return m
        raise TimeoutError(f"pas de message « {genre} » en {delai} s")

    def mesurer(self) -> dict:
        self.cmd("mesure")
        return self.attendre("mesure")


def tenir_le_strobe() -> None:
    """Processus a part, tue par l'essai : il tient le strobe jusqu'au bout."""
    c = Client()
    while True:
        c.cmd("strobe", down=True)
        time.sleep(0.2)


def main() -> int:
    ap = argparse.ArgumentParser(description="Essai du canal du prototype Rust")
    ap.add_argument("--secondes", type=float, default=60.0)
    ap.add_argument("--exe", type=Path, default=ROOT / "prototype-rust" / "target" / "release" / "casual-proto.exe")
    ap.add_argument("--sans-synchro", action="store_true", help="n'attend pas l'ecran")
    ap.add_argument("--plein-ecran", action="store_true")
    ap.add_argument("--micro", help="ouvre aussi cette entree (defaut : aucune)")
    ap.add_argument("--tenir-strobe", action="store_true", help=argparse.SUPPRESS)
    args = ap.parse_args()
    if args.tenir_strobe:
        tenir_le_strobe()
    if CANAL.exists():
        sys.exit(f"Un moteur a deja ouvert le canal ({CANAL}) : ferme-le, ou supprime ce fichier s'il n'y en a plus.")
    resultats: list[tuple[bool, str]] = []

    def note(bon: bool, texte: str) -> None:
        resultats.append((bon, texte))
        print(f"  [{'OK' if bon else 'ECHEC'}] {texte}", flush=True)

    with tempfile.TemporaryDirectory() as dossier:
        fichier = Path(dossier) / "scenes.json"
        fichier.write_text(json.dumps({"version": 1, "scenes": bibliotheque()}), encoding="utf-8")
        options = ["--sans-synchro"] * args.sans_synchro + ["--plein-ecran"] * args.plein_ecran + (["--micro", args.micro] if args.micro else [])
        sortie = open(Path(dossier) / "moteur.txt", "w+", encoding="utf-8", errors="replace")       # un fichier : un tuyau jamais lu finirait par bloquer le moteur
        moteur = subprocess.Popen([str(args.exe), str(fichier), "--canal", "--attente", *options], stdout=sortie)
        try:
            fin = time.perf_counter() + 15
            while not CANAL.exists() and time.perf_counter() < fin:
                time.sleep(0.05)
            c = Client()
            etat = c.attendre("etat", 15)["etat"]
            note(len(etat["set"]["scenes"]) == 120 and not etat["projection"], f"etat recu : {len(etat['set']['scenes'])} scenes, projection fermee")
            print("    " + (Path(dossier) / "moteur.txt").read_text(encoding="utf-8", errors="replace").splitlines()[0], flush=True)
            c.cmd("projection", on=True)
            fin = time.perf_counter() + 5
            while not c.attendre("etat")["etat"]["projection"] and time.perf_counter() < fin:
                pass
            time.sleep(1.5)

            # delai d'affichage : 120 scenes, chacune une premiere fois
            delais = []
            for i in [*range(1, 120), 0]:
                t = time.perf_counter()
                c.cmd("scene", index=i)
                c.attendre("affichee", index=i)
                delais.append((time.perf_counter() - t) * 1000.0)
                time.sleep(0.05)
            delais.sort()
            note(delais[-1] < DELAI_MS, f"scene affichee en {delais[60]:.0f} ms (mediane), {delais[-1]:.0f} ms au pire sur 120")

            c.cmd("scene", index=7)
            c.attendre("affichee", index=7)
            time.sleep(1.0)
            c.mesurer()
            time.sleep(min(args.secondes, 15.0))
            repos = c.mesurer()
            debut, envoyees = time.perf_counter(), 0
            while time.perf_counter() - debut < args.secondes:
                for cle in ("fx_master", "bg_master", "overlay_master"):
                    c.cmd("master", key=cle, value=0.5 + 0.5 * ((envoyees * 7) % 100) / 100.0)
                    envoyees += 1
                if envoyees % 300 == 0:
                    c.cmd("panic")
                if envoyees % 30 == 0:
                    while c.lire(0.0005) is not None:       # l'etat publie se lit aussi, comme le ferait une interface
                        pass
            charge = c.mesurer()
            for nom, m in (("repos", repos), ("sous commandes", charge)):
                print(f"    {nom:15s} {m['images']} images en {m['duree']:.0f} s, mediane {m['mediane']:.1f} ms, p99 {m['p99']:.1f}, pire {m['pire']:.1f}")
            note(charge["images"] > 100 and charge["pire"] <= repos["pire"] + PLUS_MS, f"{envoyees} commandes en {args.secondes:.0f} s : image la plus longue {charge['pire']:.1f} ms, {repos['pire']:.1f} au repos")

            # un client tue pendant un strobe tenu
            tueur = subprocess.Popen([sys.executable, __file__, "--tenir-strobe"], env=os.environ)
            fin = time.perf_counter() + 10
            while not c.attendre("etat", 10)["etat"]["strobe"] and time.perf_counter() < fin:
                pass
            tueur.kill()
            t = time.perf_counter()
            while c.attendre("etat", 5)["etat"]["strobe"]:
                pass
            arret = time.perf_counter() - t
            c.mesurer()
            time.sleep(1.0)
            note(arret < STROBE_S and c.mesurer()["images"] > 1, f"client tue pendant un strobe tenu : strobe arrete en {arret * 1000:.0f} ms, la projection continue")
            c.cmd("quitter")
            note(moteur.wait(5) == 0 and not CANAL.exists(), "le moteur se ferme proprement et retire son fichier de canal")
        finally:
            if moteur.poll() is None:
                moteur.kill()
                moteur.wait(5)
            sortie.close()
    return 0 if all(bon for bon, _ in resultats) else 1


if __name__ == "__main__":
    sys.exit(main())
