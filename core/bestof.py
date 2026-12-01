"""Best of des medias recus en fin de soiree (issue #106) : logique pure (dossier de la soiree, choix et duree des medias, commande ffmpeg,
reglage de la musique). Stdlib seulement : les fichiers et ffmpeg sont dans `engine/bestof.py`.

Le montage : les medias recus (doodles et photos du site) sont gardes sur disque pendant la soiree ; un bouton les assemble en une video
verticale 9:16 sur une musique choisie par l'utilisateur. Chaque photo a un fond flou (la photo agrandie et floutee) et la photo nette par-dessus : plus
de bandes noires. Les doodles, textes et emojis (medias detoures) sont poses PAR-DESSUS les photos, repartis regulierement (#283). La duree cible se
regle de 30 s a 3 min. Aucune moderation : seule la duree cible peut ecarter des medias, de facon reguliere, jamais selon leur contenu.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import re
from pathlib import Path

SETTINGS_NAME = "bestof.json"
SLOT_MIN_S = 1.5              # duree minimale d'une diapo dans le montage
SLOT_MAX_S = 8.0              # et maximale (peu de medias : on ne s'attarde pas)
BATCH = 30                    # diapos encodees par commande ffmpeg au plus ...
BATCH_INPUTS = 40             # ... et 40 ENTREES ffmpeg au plus (photo + surcouches) : la ligne de commande de Windows est limitee, le montage se fait par lots
TARGET_MIN, TARGET_MAX, TARGET_STEP, TARGET_DEFAULT = 30, 180, 5, 60     # duree cible de la video, en secondes
OVERLAY_SHARE = 0.10          # part de pixels transparents au-dela de laquelle un media est une surcouche (meme seuil que core.doodles.CUTOUT_SHARE)
MAX_OVERLAYS = 6              # surcouches par photo au plus
GROUP_SIZE = 4                # surcouches par diapo quand il n'y a pas de photo
OVERLAY_W = (0.22, 0.38)      # largeur d'une surcouche, en part de la largeur du cadre
OVERLAY_MAX_H = 0.26          # et hauteur maximale, en part de la hauteur
OVERLAY_FADE_S = 0.3
BLUR_DIV = 6                  # le fond est floute a 1/6 de la taille (rapide) puis agrandi
BG_COLOR = "0x0a0f24"         # fond d'une diapo sans photo
ROLLOVER_H = 6                # une soiree qui passe minuit reste la meme jusqu'a 6 h du matin
FADE_S = 0.35                 # fondu d'entree et de sortie de chaque media
END_FADE_S = 1.5              # fondu final de la musique
SIZE = (720, 1280)            # vertical HD (comme l'enregistrement par defaut : pret pour TikTok / Instagram)
FPS = 30
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg")


def settings_path() -> Path:
    return Path.home() / ".audio2wave" / SETTINGS_NAME


def clamp_target(value) -> int:
    """Duree cible valide (30 a 180 s, par pas de 5) ; valeur illisible = 60 s."""
    try:
        v = float(value)
    except (TypeError, ValueError):
        return TARGET_DEFAULT
    if v != v:
        return TARGET_DEFAULT
    v = min(max(v, TARGET_MIN), TARGET_MAX)
    return int(round(v / TARGET_STEP) * TARGET_STEP)


def load_settings(path: Path | None = None) -> dict:
    """Reglages du best of (`{"music": chemin, "target_s": duree cible}`). Fichier absent ou illisible = valeurs par defaut, jamais d'exception."""
    out = {"music": "", "target_s": TARGET_DEFAULT}
    try:
        data = json.loads((path or settings_path()).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return out
    if isinstance(data, dict):
        if isinstance(data.get("music"), str):
            out["music"] = data["music"].strip()
        if "target_s" in data:
            out["target_s"] = clamp_target(data["target_s"])
    return out


def save_settings(settings: dict, path: Path | None = None) -> bool:
    target = path or settings_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps({"music": str(settings.get("music", "")), "target_s": clamp_target(settings.get("target_s", TARGET_DEFAULT))},
                                     ensure_ascii=False, indent=1), encoding="utf-8")
        return True
    except OSError:
        return False


def evening_key(timestamp: float) -> str:
    """« AAAA-MM-JJ » de la soiree a laquelle appartient cet instant (heure locale ; avant 6 h on est encore la veille)."""
    return (_dt.datetime.fromtimestamp(timestamp) - _dt.timedelta(hours=ROLLOVER_H)).strftime("%Y-%m-%d")


def safe_name(name: str) -> str:
    """Nom de fichier sur : le nom du bucket peut venir de n'importe qui, il ne sort jamais du dossier de la soiree."""
    base = re.split(r"[\\/]", str(name))[-1]
    base = re.sub(r"[^A-Za-z0-9._-]", "_", base).lstrip(".")
    return base or "media"


def out_name(key: str) -> str:
    return f"best-of-{key}.mp4"


def kind_of(transparent_share: float) -> str:
    """`overlay` (doodle, texte, emoji : plus de OVERLAY_SHARE de pixels transparents) ou `photo`."""
    return "overlay" if float(transparent_share) > OVERLAY_SHARE else "photo"


def spread(items: list, k: int) -> list:
    """`k` elements espaces regulierement (premier et dernier compris, ordre conserve) ; tous si `k` >= leur nombre, aucun si `k` <= 0."""
    n = len(items)
    if k <= 0:
        return []
    if k >= n:
        return list(items)
    if k == 1:
        return [items[0]]
    return [items[round(i * (n - 1) / (k - 1))] for i in range(k)]


def plan(photos: list, overlays: list, target_s: float) -> tuple[list, float]:
    """(diapos, duree d'une diapo). Une diapo = `{"photo": chemin ou None, "overlays": [chemins]}`. Une diapo par photo, avec ses surcouches reparties
    regulierement (la photo i recoit `[i*N//P, (i+1)*N//P)`, au plus MAX_OVERLAYS) ; sans photo, les surcouches sont groupees par GROUP_SIZE. La duree
    d'une diapo = cible / nombre de diapos, entre SLOT_MIN_S et SLOT_MAX_S ; trop de diapos pour la cible : sous-ensemble regulier (premiere et derniere gardees)."""
    target = clamp_target(target_s)
    max_slides = max(1, int(target // SLOT_MIN_S))
    photos, overlays = list(photos), list(overlays)
    if photos:
        photos = spread(photos, max_slides)
        overlays = spread(overlays, len(photos) * MAX_OVERLAYS)
        n, p = len(overlays), len(photos)
        slides = [{"photo": ph, "overlays": overlays[i * n // p:(i + 1) * n // p]} for i, ph in enumerate(photos)]
    elif overlays:
        overlays = spread(overlays, max_slides * GROUP_SIZE)
        slides = [{"photo": None, "overlays": overlays[i:i + GROUP_SIZE]} for i in range(0, len(overlays), GROUP_SIZE)]
    else:
        return [], 0.0
    return slides, min(max(target / len(slides), SLOT_MIN_S), SLOT_MAX_S)


def overlay_layout(name: str, k: int, n: int, slot_s: float, size: tuple[int, int] = SIZE) -> dict:
    """Place la surcouche `k` (sur `n`) d'une diapo de `slot_s` secondes : `w` (largeur px), `max_h`, centre (`cx`, `cy`) en px, `t` (instant d'apparition).
    Deterministe : la graine est le nom du fichier (le meme dossier donne toujours le meme montage). Bandes haute et basse du cadre (le centre est a la photo)."""
    w_px, h_px = size
    seed = int(hashlib.md5(str(name).encode("utf-8", "replace")).hexdigest(), 16)
    wf = OVERLAY_W[0] + (OVERLAY_W[1] - OVERLAY_W[0]) * ((seed >> 8) % 1000) / 999.0
    band = ((seed >> 20) + k) % 2
    cy = (0.10 + 0.18 * ((seed >> 28) % 1000) / 999.0) if band == 0 else (0.72 + 0.18 * ((seed >> 28) % 1000) / 999.0)
    cx = 0.2 + 0.6 * ((seed >> 40) % 1000) / 999.0
    return {"w": round(wf * w_px), "max_h": round(OVERLAY_MAX_H * h_px), "cx": round(cx * w_px), "cy": round(cy * h_px), "t": round(slot_s * (0.08 + 0.42 * k / max(n, 1)), 3)}


def batches(slides: list, max_slides: int = BATCH, max_inputs: int = BATCH_INPUTS) -> list:
    """Diapos coupees en lots d'une commande ffmpeg : au plus `max_slides` diapos et `max_inputs` entrees (photo + surcouches) par lot, au moins une diapo."""
    out, cur, used = [], [], 0
    for s in slides:
        need = (1 if s.get("photo") else 0) + len(s.get("overlays", ()))
        if cur and (len(cur) >= max(1, max_slides) or used + need > max_inputs):
            out.append(cur)
            cur, used = [], 0
        cur.append(s)
        used += need
    if cur:
        out.append(cur)
    return out


def segment_command(ffmpeg: str, slides: list, out: str, slot_s: float, size: tuple[int, int] = SIZE, fps: int = FPS, fade_s: float = FADE_S) -> list[str]:
    """Un lot de diapos -> un segment video SANS son. Photo : fond = la photo agrandie jusqu'a couvrir le cadre, recadree, floutee et assombrie ; photo
    nette (jamais deformee) au centre ; surcouches (PNG a transparence) en fondu d'apparition par-dessus. Diapo sans photo : surcouches sur fond sombre.
    Fondu d'entree et de sortie de la diapo, puis concat."""
    w, h = size
    fade = min(fade_s, slot_s / 3.0)
    ofade = min(OVERLAY_FADE_S, slot_s / 6.0)
    cmd = [ffmpeg, "-y", "-loglevel", "error"]
    parts, labels, idx = [], [], 0

    def add_input(path: str) -> int:
        nonlocal idx
        cmd.extend(["-loop", "1", "-framerate", str(fps), "-t", f"{slot_s:.3f}", "-i", path])
        idx += 1
        return idx - 1

    for si, slide in enumerate(slides):
        ovs = list(slide.get("overlays", ()))
        if slide.get("photo"):
            src = add_input(slide["photo"])
            parts.append(f"[{src}:v]format=rgb24,split=2[bga{si}][fga{si}]")
            parts.append(f"[bga{si}]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},scale={w // BLUR_DIV}:{h // BLUR_DIV},gblur=sigma=3,"
                         f"scale={w}:{h},eq=brightness=-0.10:saturation=1.15[bg{si}]")
            parts.append(f"[fga{si}]scale={w}:{h}:force_original_aspect_ratio=decrease[fg{si}]")
            parts.append(f"[bg{si}][fg{si}]overlay=(W-w)/2:(H-h)/2:format=auto[base{si}]")
        else:
            parts.append(f"color=c={BG_COLOR}:s={w}x{h}:r={fps}:d={slot_s:.3f}[base{si}]")
        cur = f"base{si}"
        for k, ov in enumerate(ovs):
            lay = overlay_layout(os.path.basename(ov), k, len(ovs), slot_s, size)
            oi = add_input(ov)
            parts.append(f"[{oi}:v]format=rgba,scale=w='min({lay['w']},{lay['max_h']}*iw/ih)':h=-2,fade=t=in:st={lay['t']:.3f}:d={ofade:.3f}:alpha=1[ov{si}_{k}]")
            nxt = f"mix{si}_{k}"
            parts.append(f"[{cur}][ov{si}_{k}]overlay=x='max(0,min(W-w,{lay['cx']}-w/2))':y='max(0,min(H-h,{lay['cy']}-h/2))':format=auto[{nxt}]")
            cur = nxt
        parts.append(f"[{cur}]setsar=1,fps={fps},format=yuv420p,fade=t=in:st=0:d={fade:.3f},fade=t=out:st={slot_s - fade:.3f}:d={fade:.3f}[v{si}]")
        labels.append(f"[v{si}]")
    parts.append("".join(labels) + f"concat=n={len(slides)}:v=1:a=0[v]")
    return cmd + ["-filter_complex", ";".join(parts), "-map", "[v]", "-an",
                  "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p", "-g", str(fps),
                  "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", out]

def concat_list(segments: list[str]) -> str:
    """Contenu du fichier de liste de l'assembleur `concat` de ffmpeg (chemins entre apostrophes, barres obliques)."""
    return "".join("file '" + s.replace("\\", "/").replace("'", "'\\''") + "'\n" for s in segments)


def join_command(ffmpeg: str, list_file: str, music: str, out: str, total_s: float, loop_music: bool, fps: int = FPS) -> list[str]:
    """Assemble les segments (video copiee telle quelle) et pose la musique : rejouee en boucle si la video est plus longue, fondu final, duree exacte."""
    cmd = [ffmpeg, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", list_file]
    if loop_music:
        cmd += ["-stream_loop", "-1"]
    cmd += ["-i", music, "-map", "0:v", "-map", "1:a", "-c:v", "copy",
            "-af", f"afade=t=out:st={max(0.0, total_s - END_FADE_S):.3f}:d={END_FADE_S}", "-t", f"{total_s:.3f}",
            "-c:a", "aac", "-b:a", "320k", "-ar", "48000", "-movflags", "+faststart", out]
    return cmd
