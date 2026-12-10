"""Noms affiches de l'interface (#269) : table unique des libelles, en anglais technique.

Python pur. Les NOMS (onglets, curseurs, boutons, titres, noms d'effets) viennent d'ici ; les infobulles et les messages restent
en francais. Les cles de reglages (`holo_wobble`, `sto_*`...) et les valeurs enregistrees dans les scenes (`labyrinthe`,
`stochastique`...) ne changent pas : seul l'affichage change.

`RENAMED` : (cle, nom affiche, anciens noms francais). Les anciens noms servent au test qui interdit qu'un ancien libelle revienne
dans `gui/`, et de memoire de ce qui a ete renomme.
"""
from __future__ import annotations

RENAMED: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    # effets et composition
    ("fx.wobble", "Wobble", ("Ondulation",)),
    ("fx.ripple", "Ripple", ("Onde de choc",)),
    ("fx.chroma", "Chroma", ("Aberration chromatique", "Aberration")),
    ("fx.trails", "Trails", ("Trainee",)),
    ("fx.warp", "Warp", ("Deform",)),
    ("fx.pixelate", "Pixelate", ("Pixel",)),
    ("fx.symmetry", "Symmetry", ("Symetrie",)),
    ("fx.mirrors", "Mirrors", ("Miroirs",)),
    ("fx.mirror_l", "Mirror L", ("Miroir gauche",)),
    ("fx.mirror_t", "Mirror T", ("Miroir haut",)),
    ("fx.mirror_lr", "Mirror L-R", ("Miroir G-D",)),
    ("fx.mirror_tb", "Mirror T-B", ("Miroir H-B",)),
    ("fx.mirror_glitch", "Mirror glitch (hits)", ("Miroir glitch (frappes)",)),
    ("fx.hue_cycle", "Hue cycle", ("Cycle teinte",)),
    ("fx.audio_hue", "Audio hue", ("Teinte audio",)),
    ("fx.hue", "Hue", ("Teinte",)),
    ("fx.hue_a", "Hue A", ("Teinte A",)),
    ("fx.hue_b", "Hue B", ("Teinte B",)),
    ("fx.beat_hue", "Beat hue", ("Teinte au rythme",)),
    ("fx.breath_overlay", "Breath overlay", ("Resp. overlay",)),
    ("fx.breath_bg", "Breath BG", ("Resp. fond",)),
    ("fx.pulse", "Pulse", ("Pulsation",)),
    ("fx.lightning", "Lightning", ("Foudre",)),
    ("fx.dark", "Dark", ("Sombre",)),
    ("fx.holo_halo", "Holo halo", ("Halo holographique",)),
    ("fx.acid_melt", "Acid melt", ("Fonte acide", "Fonte du logo")),
    ("fx.cells", "Cells", ("Cellules",)),
    ("fx.logo_aura", "Logo aura", ("Aura du logo",)),
    # phases du morceau
    ("vj.build_up", "Build-up", ("Montee",)),
    ("vj.break", "Break", ("Cassure",)),
    # garde-fous
    ("ui.lock", "Lock", ("Verrou",)),
    ("ui.panic", "Panic", ("Panique",)),
    ("ui.panic_caps", "PANIC", ("PANIQUE",)),
    # onglets et zones
    ("tab.routing", "Routing", ("Routage",)),
    ("tab.sound", "Sound", ("Son",)),
    ("tab.recall", "Recall", ("Rappel",)),
    ("tab.display", "Display", ("Affichage",)),
    ("tab.history", "History", ("Historique",)),
    ("tab.memories", "Memories", ("Memoires",)),
    ("ui.audio_input", "Audio input", ("Entree audio",)),
    ("ui.lead", "Lead", ("Avance",)),
    ("ui.sync", "Sound / image sync", ("Synchro son / image",)),
    ("ui.library", "Library", ("Bibliotheque",)),
    ("ui.library_caps", "LIBRARY", ("BIBLIOTHEQUE",)),
    ("ui.stage_mode", "Stage mode", ("Mode scene",)),
    ("ui.brain", "Brain", ("Cerveau",)),
    # zones
    ("ui.background", "Background", ("Fond",)),
    ("ui.background_caps", "BACKGROUND", ("FOND",)),
    ("ui.generated_bg", "Generated background", ("Fond genere",)),
    ("ui.auto_phases", "Auto phases", ("Phases auto",)),
    # fonds generes (les valeurs enregistrees `labyrinthe` / `stochastique` ne changent pas)
    ("bg.coral", "Coral", ("Labyrinthe",)),
    ("bg.noise_field", "Noise field", ("Stochastique",)),
    # courbes d'automation du Noise field (#338) : nom de l'editeur de courbe
    ("auto.nf_size", "Noise field: dot size", ("Stochastique : taille des points",)),
    ("auto.nf_regular", "Noise field: regularity", ("Stochastique : regularite",)),
    ("auto.nf_vary", "Noise field: size variation", ("Stochastique : variation de taille",)),
    ("auto.nf_density", "Noise field: density", ("Stochastique : densite",)),
    ("auto.nf_soft", "Noise field: softness", ("Stochastique : douceur",)),
    ("auto.nf_rainbow", "Noise field: rainbow", ("Stochastique : arc-en-ciel",)),
    ("auto.nf_border", "Noise field: border", ("Stochastique : bordure",)),
    ("auto.nf_tex_scale", "Noise field: texture scale", ("Stochastique : finesse de la texture",)),
    ("auto.nf_tex_contrast", "Noise field: texture contrast", ("Stochastique : contraste de la texture",)),
    ("auto.nf_front_angle", "Noise field: front angle", ("Stochastique : direction du front",)),
    ("auto.nf_front_curve", "Noise field: front curve", ("Stochastique : courbure du front",)),
    ("auto.nf_front_rough", "Noise field: front roughness", ("Stochastique : irregularite du front",)),
)

LABELS: dict[str, str] = {key: new for key, new, _old in RENAMED}
OLD_NAMES: dict[str, str] = {old: key for key, _new, olds in RENAMED for old in olds}


def label(key: str) -> str:
    """Nom affiche de `key` ; une cle inconnue leve KeyError (le test la trouve avant l'utilisateur)."""
    return LABELS[key]
