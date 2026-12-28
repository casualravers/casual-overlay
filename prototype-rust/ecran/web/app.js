"use strict";
// L'ecran de jeu. Il n'a pas de memoire : tout ce qu'il montre vient de l'etat publie par le moteur, donc une page relancee retrouve tout.
const { invoke, Channel } = window.__TAURI__.core;
const $ = (id) => document.getElementById(id);
const MASTERS = ["fx_master", "bg_master", "overlay_master"];
const REDIRE_MS = 250; // le moteur lache un strobe qui n'est pas redit en 600 ms : page figee ou tuee, il s'eteint seul

let etat = null;      // dernier etat du moteur
let demandee = null;  // scene cliquee, pas encore a l'ecran
let cartes = [];
let signature = "";
const vignettes = new Map(); // rang -> image (data:), ou null

const cmd = (nom, corps) => invoke("envoyer", { message: { cmd: nom, ...corps } }).catch(() => {});
const texte = (el, t) => { if (el.textContent !== t) el.textContent = t; };

// ---- scenes
const visibles = new IntersectionObserver((entrees) => {
  for (const e of entrees) {
    if (!e.isIntersecting) continue;
    visibles.unobserve(e.target);
    demanderVignette(Number(e.target.dataset.i));
  }
}, { root: $("scenes"), rootMargin: "200px" });

function demanderVignette(i) {
  if (vignettes.has(i) || !etat.set.scenes[i].t) return;
  vignettes.set(i, null);
  cmd("vignette", { index: i });
}

function poserVignette(el, i) {
  const image = vignettes.get(i);
  el.style.backgroundImage = image ? `url("${image}")` : "";
}

function construire(scenes) {
  visibles.disconnect();
  vignettes.clear();
  cartes = scenes.map((s) => {
    const b = document.createElement("button");
    b.dataset.i = s.i;
    const vignette = document.createElement("div");
    vignette.className = "vignette";
    const nom = document.createElement("b");
    nom.textContent = s.n;
    const note = document.createElement("small");
    note.textContent = String(s.i + 1).padStart(3, "0") + (s.m.length ? `  ! ${s.m.length} MISSING` : "");
    if (s.m.length) note.className = "manque";
    b.title = s.m.length ? `${s.n}\nPas encore montre :\n- ${s.m.join("\n- ")}` : s.n;
    b.append(vignette, nom, note);
    return b;
  });
  $("scenes").replaceChildren(...cartes);
  cartes.forEach((c) => visibles.observe(c));
}

const suivante = () => (etat.set.active + 1) % etat.set.scenes.length;

function choisir(i) {
  demandee = i;
  cmd("scene", { index: i });
  marquer();
}

function marquer() {
  const s = suivante();
  cartes.forEach((c, i) => {
    const classe = i === etat.set.active ? "on" : i === demandee ? "demandee" : i === s ? "suivante" : "";
    if (c.className !== classe) c.className = classe;
  });
}

function montrer(bloc, i) {
  demanderVignette(i);
  poserVignette(bloc.querySelector(".vignette"), i);
  texte(bloc.querySelector("b"), etat.set.scenes[i].n);
}

// ---- masters : une seule commande en route a la fois par curseur, toujours la derniere valeur
const curseurs = MASTERS.map((cle) => {
  const el = $(cle);
  const c = { cle, el, sortie: el.parentNode.querySelector("output"), enRoute: false, attend: false, gesteA: -1e9 };
  c.peindre = () => {
    el.style.setProperty("--p", `${100 * el.value / el.max}%`);
    texte(c.sortie, `${Math.round(el.value * 100)}%`);
  };
  c.envoyer = async () => {
    c.gesteA = performance.now();
    c.peindre();
    if (c.enRoute) { c.attend = true; return; }
    c.enRoute = true;
    do {
      c.attend = false;
      await cmd("master", { key: cle, value: Number(el.value) });
    } while (c.attend);
    c.enRoute = false;
  };
  el.addEventListener("input", c.envoyer);
  el.addEventListener("dblclick", () => { el.value = 1; c.envoyer(); });
  c.peindre();
  return c;
});

// ---- strobe tenu
let tenu = null;
function tenir(e) {
  if (tenu || (e.type === "pointerdown" && e.button !== 0)) return;
  if (e.pointerId !== undefined) $("strobe").setPointerCapture(e.pointerId);
  const redire = () => cmd("strobe", { down: true });
  redire();
  tenu = setInterval(redire, REDIRE_MS);
  $("strobe").classList.add("tenu");
}
function lacher() {
  if (!tenu) return;
  clearInterval(tenu);
  tenu = null;
  cmd("strobe", { down: false });
  $("strobe").classList.remove("tenu");
}
$("strobe").addEventListener("pointerdown", tenir);
["pointerup", "pointercancel", "lostpointercapture", "blur"].forEach((ev) => $("strobe").addEventListener(ev, lacher));
$("strobe").addEventListener("keydown", (e) => { if (e.code === "Space" && !e.repeat) tenir(e); });
$("strobe").addEventListener("keyup", lacher);
window.addEventListener("blur", lacher);

// ---- ce que dit le moteur
function rendre(nouveau) {
  etat = nouveau;
  const sig = JSON.stringify(etat.set.scenes);
  if (sig !== signature) {
    signature = sig;
    construire(etat.set.scenes);
  }
  marquer();
  montrer($("active"), etat.set.active);
  montrer($("suivante"), suivante());
  const manque = etat.set.scenes[etat.set.active].m;
  texte($("manque"), manque.length ? `! ${manque.join(", ")}` : "");
  const maintenant = performance.now();
  for (const c of curseurs) {
    // sous la main, le curseur commande ; sinon il suit le moteur
    if (maintenant - c.gesteA > 600 && Number(c.el.value) !== etat.masters[c.cle]) {
      c.el.value = etat.masters[c.cle];
      c.peindre();
    }
  }
  projection(etat.projection);
  texte($("message"), etat.msg || (etat.projection ? "PROJECTING" : "READY - PROJECTION CLOSED"));
  const ecrans = etat.ecrans.map((e, i) => `${i + 1}  ${e.l}x${e.h}${e.principal ? "  MAIN" : ""}`);
  if ($("ecran").dataset.sig !== ecrans.join()) {
    $("ecran").dataset.sig = ecrans.join();
    $("ecran").replaceChildren(...ecrans.map((n, i) => new Option(n, i)));
  }
  $("ecran").value = etat.ecran ?? 0;
}

function projection(ouverte) {
  $("projeter").classList.toggle("on", ouverte);
  texte($("projeter").firstElementChild, ouverte ? "\u25A0 STOP" : "\u25B6 PROJECT");
}

function lien(present) {
  $("lien").classList.toggle("on", present);
  $("absent").hidden = present;
  $("projeter").disabled = !present;
  if (!present) {
    lacher();
    projection(false);
    texte($("message"), "STOPPED");
  }
}

const recevoir = {
  etat: (m) => rendre(m.etat),
  lien: (m) => lien(m.moteur),
  affichee: () => { demandee = null; },
  erreur: (m) => texte($("message"), m.message),
  vignette: (m) => {
    if (!m.data) return;
    vignettes.set(m.index, `data:image/jpeg;base64,${m.data}`);
    if (cartes[m.index]) poserVignette(cartes[m.index].firstElementChild, m.index);
    if (m.index === etat.set.active) montrer($("active"), m.index);
    if (m.index === suivante()) montrer($("suivante"), m.index);
  },
};

// ---- gestes
$("scenes").addEventListener("click", (e) => {
  const carte = e.target.closest("button");
  if (carte) choisir(Number(carte.dataset.i));
});
$("suivante").addEventListener("click", () => { if (etat) choisir(suivante()); });
$("panique").addEventListener("click", () => cmd("panic"));
$("projeter").addEventListener("click", () => { if (etat) cmd("projection", { on: !etat.projection }); });
$("ecran").addEventListener("change", (e) => cmd("ecran", { index: Number(e.target.value) }));
$("demarrer").addEventListener("click", () => invoke("demarrer").catch((e) => texte($("message"), String(e))));
document.addEventListener("contextmenu", (e) => e.preventDefault());

const page = new Channel();
page.onmessage = (m) => recevoir[m.type]?.(m);
invoke("brancher", { page });
