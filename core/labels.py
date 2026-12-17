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
("cell.style.bubbles", "Bubbles", ()),
("cell.style.glass", "Stained glass", ()),
("cell.style.nuclei", "Nuclei", ()),
("cell.style.hive", "Honeycomb", ()),
("melt.style.acid", "Acid", ()),
("melt.style.wax", "Wax", ()),
("melt.style.glitch", "Glitch", ()),
("melt.style.ash", "Ash", ()),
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
    ("ui.generated_bg", "Generative", ("Generatif",)),
    ("ui.auto_phases", "Auto phases", ("Phases auto",)),
    # fonds generes (les valeurs enregistrees `labyrinthe` / `stochastique` ne changent pas)
    ("bg.coral", "Coral", ("Labyrinthe",)),
    ("bg.noise_field", "Noise field", ("Stochastique",)),
    ("bg.rainbow", "Rainbow", ("Arc-en-ciel",)),
    ("bg.test_bench", "Fixed checker (80 px)", ("Damier fixe 80 px",)),
    ("bg.checker", "Checker", ("Damier",)),
    ("bg.checker_style", "Checker style", ("Style du damier",)),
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
    # noms des blocs Noise field et Coral (curseurs, listes, cases) : seuls les NOMS, les infobulles restent en francais
    ("nf.dot_size", "Dot size", ("Taille des points",)),
    ("nf.regularity", "Regularity", ("Regularite",)),
    ("nf.size_steps", "Size steps", ("Paliers de taille",)),
    ("nf.size_variation", "Size variation", ("Variation de taille",)),
    ("nf.density", "Density", ("Densite",)),
    ("nf.softness", "Softness", ("Douceur",)),
    ("nf.rainbow", "Rainbow", ()),
    ("nf.border_size", "Border size", ("Taille de bordure",)),
    ("nf.border_color", "Border color", ("Couleur de bordure",)),
    ("nf.spot_texture", "Spot texture", ("Texture de la tache",)),
    ("nf.tex_fineness", "Texture fineness", ("Finesse de la texture",)),
    ("nf.tex_contrast", "Texture contrast", ("Contraste de la texture",)),
    ("nf.wave_interval", "Wave interval", ("Intervalle des vagues",)),
    ("nf.wave_bars", "Bars between waves", ("Mesures entre vagues",)),
    ("nf.wave_front", "Wave front", ("Front de la vague",)),
    ("nf.front_direction", "Front direction", ("Direction du front",)),
    ("nf.front_curve", "Front curve", ("Courbure du front",)),
    ("nf.front_roughness", "Front roughness", ("Irregularite du front",)),
    ("nf.front_origin", "Front origin", ("Origine du front",)),
    ("nf.sync_wave", "Sync wave to bar (BPM)", ("Caler la vague sur la mesure (BPM)",)),
    ("nf.invert", "Invert (color 2 on color 1)", ("Inverser (couleur 2 sur couleur 1)",)),
    ("coral.shape", "Shape", ()),
    ("coral.pattern_size", "Pattern size", ("Taille du motif",)),
    ("coral.pattern_speed", "Pattern speed", ("Vitesse du motif",)),
    ("coral.layer_offset", "Layer offset", ("Ecart des couches",)),
    ("coral.variety", "Variety", ("Variete",)),
    ("coral.void", "Void", ("Vide",)),
    ("coral.spawns", "Spawns", ("Apparitions",)),
    ("coral.drift", "Drift", ("Derive",)),
    ("coral.layer_thickness", "Layer thickness", ("Epaisseur des couches",)),
    ("coral.smoothness", "Smoothness", ("Fluidite",)),
    ("coral.freedom", "Freedom", ("Liberte",)),
    ("coral.mask", "Mask", ("Masque",)),
    ("coral.mask_preview", "Mask preview", ("Apercu du masque",)),
    ("coral.mask_zones", "Mask zones", ("Zones du masque",)),
    ("coral.mask_size", "Mask size", ("Taille du masque",)),
    ("coral.mask_angle", "Mask angle", ("Angle du masque",)),
    ("coral.mask_softness", "Mask softness", ("Douceur du masque",)),
    ("coral.mask_drift", "Mask drift", ("Derive du masque",)),
    ("coral.instant", "Instant colonization", ("Colonisation instantanee",)),
    ("coral.density_map", "Density map", ()),
    ("coral.density_amount", "Density amount", ("Intensite de la densite",)),
    ("coral.density_reach", "Density reach", ("Portee de la densite",)),
    ("coral.focus_count", "Focus count", ("Nombre de foyers",)),
    ("coral.density_drift", "Density drift", ("Derive de la densite",)),
    ("coral.only_against", "Only against pattern", ("Seulement contre le motif",)),
    # fenetre de courbe d'automation (#349)
    ("curve.gesture", "Gesture", ()),
    ("curve.g_sec", "Free loop", ()),
    ("curve.g_bars", "Bars loop", ()),
    ("curve.g_gate", "Phrase hit", ()),
    ("curve.cycle", "Cycle", ()),
    ("curve.loop", "Loop", ()),
    ("curve.phrase", "Phrase", ()),
    ("curve.hit_on", "Hit on", ()),
    ("curve.shape", "Shape", ()),
    ("curve.tools", "Tools", ()),
    ("curve.sine", "Sine", ("Sinus",)),
    ("curve.triangle", "Triangle", ()),
    ("curve.square", "Square", ()),
    ("curve.saw", "Saw", ("Dents de scie",)),
    ("curve.random", "Random", ()),
("curve.stairs", "Stairs", ()),
("curve.pulses", "Pulses", ()),
    ("curve.invert", "Invert", ()),
    ("curve.fill", "Fill 0-100", ("Plein 0-100 %",)),
    ("curve.grid", "Grid", ()),
    ("curve.points", "Points", ()),
    ("curve.copy", "Copy", ()),
    ("curve.paste", "Paste", ()),
    ("curve.library", "Library", ()),
    ("curve.save_current", "Save current...", ()),
    ("curve.delete", "Delete", ()),
    ("curve.now", "Now", ()),
    ("curve.active", "Active", ()),
    ("curve.close", "Close", ()),
    ("curve.g_evt", "On event", ()),
    ("curve.trigger", "Trigger", ()),
    ("curve.length", "Length", ()),
    ("curve.retrigger", "Retrigger", ()),
    ("curve.mod", "Audio mod", ()),
    ("curve.source", "Source", ()),
    ("curve.mode", "Mode", ()),
    ("curve.depth", "Depth", ()),
    ("curve.kick", "Kick", ()),
    ("curve.drop", "Drop", ()),
    ("curve.build_up", "Build-up", ()),
    ("curve.snare", "Snare", ()),
    ("curve.bass", "Bass", ()),
    ("curve.mids", "Mids", ()),
    ("curve.highs", "Highs", ()),
    ("curve.hits", "Hits", ()),
    ("curve.all", "All", ()),
    ("curve.off", "Off", ()),
    ("curve.multiply", "Multiply", ()),
    ("curve.add", "Add", ()),
    ("route.automap", "Auto map", ()),
    ("route.undo", "Undo", ()),
    ("route.seed", "Seed", ()),
)

LABELS: dict[str, str] = {key: new for key, new, _old in RENAMED}
OLD_NAMES: dict[str, str] = {old: key for key, _new, olds in RENAMED for old in olds}


def label(key: str) -> str:
    """Nom affiche de `key` ; une cle inconnue leve KeyError (le test la trouve avant l'utilisateur)."""
    return LABELS[key]


def ellipsize(text: str, max_px: int, measure) -> str:
    """Texte tenant dans `max_px` : tel quel s'il tient, sinon le plus long debut qui, suivi de « ... » (ASCII), tient encore (#423). `measure(texte)` rend la
    largeur en pixels (en GUI : `tkinter.font.Font.measure`) ; l'espace laisse avant « ... » est retire (« Renfort... »). Largeur trop petite pour « ... » : « ... »."""
    text = str(text)
    if measure(text) <= max_px:
        return text
    lo, hi = 0, len(text)                      # plus grand prefixe dont prefixe + « ... » tient (la mesure croit avec le prefixe)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if measure(text[:mid] + "...") <= max_px:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo].rstrip() + "..."
