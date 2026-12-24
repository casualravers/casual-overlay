"use strict";
(function () {
  var $ = function (id) { return document.getElementById(id); };
  var session = "";
  try { session = sessionStorage.getItem("cr_session") || ""; } catch (e) { session = ""; }
  var last = null, abortSse = null, strobeTimer = null, wake = null;
  var target = "bg", quant = true;
  try { quant = sessionStorage.getItem("cr_quant") !== "0"; } catch (e) { /* valeur par defaut */ }
  // QUANTIZE regle le moment des pads ET du drop (#274) : ON = sur le prochain 1 de la grille, OFF = tout de suite, en temps reel
  function when() { return quant ? "next_one" : "now"; }

  function buzz(ms) { try { if (navigator.vibrate) navigator.vibrate(ms); } catch (e) { /* tant pis */ } }
  function keep(k, v) { try { sessionStorage.setItem(k, v); } catch (e) { /* rien */ } }

  function api(path, body) {
    return fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json", "Authorization": "Bearer " + session },
      body: JSON.stringify(body || {})
    }).then(function (r) {
      if (r.status === 401) { lost("Connection replaced or closed"); return null; }
      return null;
    }).catch(function () { setDot(false); reconnect(); });
  }

  // ---- connexion
  // lastEvent : instant du dernier bloc recu (etat ou ping, le serveur en envoie un toutes les 15 s) ; au-dela de STALE_MS le flux est
  // considere mort (Wi-Fi coupe, ecran verrouille) : on le rouvre avec la session deja ouverte et le bandeau rouge previent.
  var STALE_MS = 20000, lastEvent = 0, connected = false;
  function setDot(on) { connected = on; $("dot").className = "dot " + (on ? "on" : "off"); showOffline(); }
  function showOffline() {
    $("offline").hidden = !session || (connected && Date.now() - lastEvent < STALE_MS);
  }
  function reconnect() {
    if (!session) return;
    setTimeout(function () { if (session && (!connected || Date.now() - lastEvent >= STALE_MS)) openSse(); }, 0);
  }
  var openedAt = 0;
  setInterval(function () {
    if (session && connected && Date.now() - lastEvent >= STALE_MS) { setDot(false); openSse(); }
    else if (session && !connected && Date.now() - openedAt > 8000) openSse();       // tentative restee sans reponse
    showOffline();
  }, 1000);
  window.addEventListener("online", reconnect);
  function showLogin(msg) {
    $("app").hidden = true; $("login").hidden = false; $("loginmsg").textContent = msg || "";
  }
  function showApp() { $("login").hidden = true; $("app").hidden = false; }
  function lost(msg) {
    session = "";
    try { sessionStorage.removeItem("cr_session"); } catch (e) { /* rien */ }
    if (abortSse) abortSse.abort();
    setDot(false); showLogin(msg); $("offline").hidden = true;
  }
  function login(body) {
    return fetch("/api/login", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
      .then(function (r) {
        return r.json().then(function (j) {
          if (r.ok && j.session) {
            session = j.session;
            keep("cr_session", session);
            showApp(); openSse(); return;
          }
          showLogin(r.status === 429 ? "Too many tries, wait a bit" : (j.error || "Wrong code"));
        });
      }).catch(function () { showLogin("Computer unreachable (same Wi-Fi?)"); });
  }

  // ---- flux d'etat (SSE lu par fetch : EventSource ne sait pas envoyer d'en-tete)
  function openSse() {
    if (abortSse) abortSse.abort();
    var ctl = new AbortController();
    abortSse = ctl; openedAt = Date.now();
    fetch("/events", { headers: { "Authorization": "Bearer " + session }, signal: ctl.signal }).then(function (r) {
      if (r.status === 401) { lost("Connection closed"); return; }
      lastEvent = Date.now();
      setDot(true);
      var reader = r.body.getReader(), dec = new TextDecoder(), buf = "";
      function pump() {
        return reader.read().then(function (res) {
          if (res.done) throw new Error("fin");
          buf += dec.decode(res.value, { stream: true });
          var cut;
          while ((cut = buf.indexOf("\n\n")) >= 0) { lastEvent = Date.now(); showOffline(); onEvent(buf.slice(0, cut)); buf = buf.slice(cut + 2); }
          return pump();
        });
      }
      return pump();
    }).catch(function () {
      if (ctl.signal.aborted || !session) return;
      setDot(false);
      setTimeout(function () { if (session && abortSse === ctl) openSse(); }, 1500);
    });
  }
  function onEvent(block) {
    var name = "message", data = "";
    block.split("\n").forEach(function (l) {
      if (l.indexOf("event:") === 0) name = l.slice(6).trim();
      else if (l.indexOf("data:") === 0) data += l.slice(5).trim();
    });
    if (name === "state") { try { render(JSON.parse(data)); } catch (e) { /* trame illisible */ } }
    else if (name === "bye") lost("Another phone took over");
  }

  // ---- curseurs : valeur du PC en repere (orange) ; un doigt pose loin du repere ne bouge rien tant qu'il ne l'a pas franchi (« soft takeover »)
  function pct(v) { return Math.round(v * 100) + "%"; }
  var FADERS_LIVE = [["hue_master", "HUE", 0, 360, function (v) { return Math.round(v) + "°"; }], ["sensitivity", "KICK", 0.25, 4, function (v) { return v.toFixed(2); }],
                     ["react_master", "REACT", 0, 2, pct], ["fx_master", "FX", 0, 2, pct]];
  var FADERS_SETUP = [["overlay_master", "OVERLAY", 0, 1, pct], ["bg_master", "BG", 0, 1, pct], ["tempo", "TEMPO", 0, 2, pct], ["strobe_dark", "DARK", 0.05, 1, pct],
                      ["macro_energy", "ENERGY", 0, 1, pct], ["macro_chaos", "CHAOS", 0, 1, pct], ["macro_warmth", "WARMTH", 0, 1, pct],
                      ["macro_symmetry", "SYMMETRY", 0, 1, pct], ["macro_tightness", "TIGHTNESS", 0, 1, pct], ["macro_darkness", "DARKNESS", 0, 1, pct],
                      ["build_time", "BUILD TIME", 2, 60, function (v) { return Math.round(v) + " s"; }], ["drop_amount", "DROP POWER", 0, 1.5, pct]];
  var faders = {};
  function makeFader(box, cfg) {
    var key = cfg[0], lo = cfg[2], hi = cfg[3], fmt = cfg[4];
    var wrap = document.createElement("div"); wrap.className = "fader";
    var lab = document.createElement("div"); lab.className = "lab";
    var nm = document.createElement("span"); nm.textContent = cfg[1];
    var out = document.createElement("output"); lab.appendChild(nm); lab.appendChild(out);
    var fd = document.createElement("div"); fd.className = "fd";
    var fill = document.createElement("div"); fill.className = "fill";
    var pc = document.createElement("div"); pc.className = "pc"; pc.hidden = true;
    fd.appendChild(fill); fd.appendChild(pc); wrap.appendChild(lab); wrap.appendChild(fd); box.appendChild(wrap);
    var f = { cur: lo, active: false, engaged: false, side: 1, until: 0, timer: null, sent: 0 };
    faders[key] = f;
    function show(v, shown) { fill.style.width = (100 * (v - lo) / (hi - lo)) + "%"; out.textContent = fmt(shown === undefined ? v : shown); }
    f.show = function (v) { if (!f.active && Date.now() > f.until) { f.cur = v; show(v); pc.hidden = true; } };
    function valueAt(e) {
      var r = fd.getBoundingClientRect(), t = (e.clientX - r.left) / r.width;
      return lo + Math.min(1, Math.max(0, t)) * (hi - lo);
    }
    function send() { f.timer = null; f.sent = Date.now(); api("/api/master", { key: key, value: f.cur }); }
    function apply(v) {
      f.cur = v; show(v);
      var wait = 66 - (Date.now() - f.sent);
      if (wait <= 0) send(); else if (!f.timer) f.timer = setTimeout(send, wait);
    }
    fd.addEventListener("pointerdown", function (e) {
      e.preventDefault(); fd.setPointerCapture(e.pointerId);
      var v = valueAt(e);
      f.active = true; f.engaged = Math.abs(v - f.cur) <= 0.12 * (hi - lo); f.side = (v - f.cur) >= 0 ? 1 : -1;
      if (f.engaged) apply(v);
      else { pc.style.left = (100 * (f.cur - lo) / (hi - lo)) + "%"; pc.hidden = false; }
    });
    fd.addEventListener("pointermove", function (e) {
      if (!f.active) return;
      var v = valueAt(e);
      if (!f.engaged && (v - f.cur) * f.side <= 0) { f.engaged = true; pc.hidden = true; buzz(10); }
      if (f.engaged) apply(v);
    });
    function end() { if (!f.active) return; f.active = false; f.until = Date.now() + 600; if (f.timer) { clearTimeout(f.timer); send(); } pc.hidden = true; }
    ["pointerup", "pointercancel"].forEach(function (ev) { fd.addEventListener(ev, end); });
  }
  FADERS_LIVE.forEach(function (c) { makeFader($("faders-live"), c); });
  FADERS_SETUP.forEach(function (c) { makeFader($("faders-setup"), c); });

  // ---- memoires : dix boutons crees une fois
  var memBtns = [];
  for (var mi = 1; mi <= 10; mi++) {
    (function (n) {
      var b = document.createElement("button"), num = document.createElement("b"), nm = document.createElement("small");
      num.textContent = String(n); nm.textContent = "empty"; b.appendChild(num); b.appendChild(nm);
      b.addEventListener("click", function () { buzz(20); api("/api/memory", { slot: n }); });
      $("mems").appendChild(b); memBtns.push(nm);
    })(mi);
  }

  // ---- affichage
  function lines(el, text) {
    el.textContent = "";
    String(text || "").split(/\s\|\s|\n/).forEach(function (t) {
      t = t.trim(); if (!t || t === "-") return;
      var li = document.createElement("li"); li.textContent = t; el.appendChild(li);
    });
  }
  function padOn(st, fx) {
    if (fx === "halo" || fx === "lightning") return !!st.fx[fx];
    if (target === "logo") return !!st.fx.logo[fx];
    if (target === "both") return !!(st.fx.bg[fx] && st.fx.logo[fx]);
    return !!st.fx.bg[fx];
  }
  function render(st) {
    last = st;
    $("bpm").textContent = st.bpm ? String(st.bpm) : "--";
    $("phase").textContent = st.phase ? String(st.phase.label || st.phase.name || "-").toUpperCase() : "-";
    $("title").textContent = st.projection ? (st.set.name || "CASUAL REMOTE") : "PROJECTION CLOSED";
    var cells = $("bar8").children, n = st.bar ? st.bar.n : 0;
    $("barnum").firstChild.nodeValue = st.bar ? String(st.bar.n) : "--";
    for (var i = 0; i < cells.length; i++) cells[i].className = i < n ? "on" : "";
    // build / drop
    var p = Math.round(Math.min(Math.max(st.build, 0), 1) * 100), armedDrop = st.armed.indexOf("drop") >= 0;
    $("build-sub").textContent = st.build > 0 ? p + " %" : "START THE CLIMB";
    $("buildbar").style.height = p + "%";
    $("drop-sub").textContent = armedDrop ? "ARMED - TAP TO CANCEL" : (!quant ? "NOW" : (st.bar ? "ON NEXT 1" : "NOW - NO GRID"));
    $("drop").className = "huge red" + (armedDrop ? " armed" : "");
    // pads
    Array.prototype.forEach.call($("pads").children, function (b) {
      var fx = b.dataset.fx, armed = st.armed.indexOf(fx) >= 0;
      b.className = (padOn(st, fx) ? "on" : "") + (armed ? " armed" : "");
    });
    var qb = $("quant");
    qb.textContent = quant ? (st.bar ? "QUANTIZE ON 1" : "QUANTIZE: NO GRID") : "QUANTIZE OFF";
    qb.className = "chip-btn" + (quant ? (st.bar ? " on" : " warn") : "");
    // curseurs
    Object.keys(st.masters).forEach(function (k) { if (faders[k]) faders[k].show(st.masters[k]); });
    // scenes
    var box = $("scenes"), sig = JSON.stringify(st.set.scenes);
    if (box.dataset.sig !== sig) {
      box.dataset.sig = sig; box.textContent = "";
      st.set.scenes.forEach(function (sc) {
        var b = document.createElement("button");
        b.dataset.i = sc.i;
        if (sc.t) { var im = document.createElement("img"); im.className = "thumb"; im.alt = ""; b.appendChild(im); thumb(im, sc.i, sc.t); }
        var num = document.createElement("span"); num.className = "num"; num.textContent = String(sc.i + 1);
        b.appendChild(num); b.appendChild(document.createTextNode(sc.n));
        box.appendChild(b);
      });
    }
    Array.prototype.forEach.call(box.children, function (b) { b.className = (Number(b.dataset.i) === st.set.active) ? "on" : ""; });
    $("vj-toggle").textContent = st.vj.running ? "■ VJ" : "▶ VJ";
    $("vj-toggle").className = "big line" + (st.vj.running ? " lit" : "");
    $("lock").textContent = st.vj.locked ? "LOCK ●" : "LOCK";
    $("lock").className = "big line" + (st.vj.locked ? " lit" : "");
    $("rnd-mode").className = "big line" + (st.vj.random ? " lit" : "");
    $("remaining").textContent = st.vj.running ? st.vj.remaining : (st.vj.locked ? "SCENE LOCKED" : "VJ PAUSED");
    (st.memories || []).forEach(function (name, i) { if (memBtns[i]) memBtns[i].textContent = name || "empty"; });
    // setup
    Object.keys(st.autos).forEach(function (k) { var el = $("a-" + k); if (el) el.checked = !!st.autos[k]; });
    if (st.hue_beat) {
      if (document.activeElement !== $("hb-every")) $("hb-every").value = st.hue_beat.every;
      if (document.activeElement !== $("hb-mode")) $("hb-mode").value = st.hue_beat.mode;
    }
    lines($("v-phase"), st.voyants.phase); lines($("v-strobe"), st.voyants.strobe); lines($("v-sources"), st.voyants.sources);
    if (document.activeElement !== $("text")) $("text").value = st.text;
  }

  // ---- vignettes des scenes : une image par scene, recuperee avec le jeton (une a la fois), gardee tant que son fichier ne change pas
  var thumbCache = {}, thumbChain = Promise.resolve();
  function thumb(img, i, token) {
    var key = i + ":" + token;
    if (thumbCache[key]) { img.src = thumbCache[key]; return; }
    thumbChain = thumbChain.then(function () {
      return fetch("/thumb/" + i + ".jpg", { headers: { "Authorization": "Bearer " + session } }).then(function (r) { return r.ok ? r.blob() : null; }).then(function (b) {
        if (!b) { img.hidden = true; return; }
        thumbCache[key] = URL.createObjectURL(b); img.src = thumbCache[key];
      });
    }).catch(function () { img.hidden = true; });
  }

  // ---- commandes
  document.addEventListener("click", function (e) {
    var b = e.target.closest("button");
    if (!b) return;
    if (b.parentNode.id === "scenes") { buzz(20); api("/api/scene", { index: Number(b.dataset.i) }); }
    else if (b.dataset.tab) tab(b.dataset.tab);
  });
  function tab(name) {
    ["live", "scenes", "memory", "setup"].forEach(function (t) { $("tab-" + t).hidden = (t !== name); });
    Array.prototype.forEach.call(document.querySelectorAll("#tabs button"), function (b) { b.className = (b.dataset.tab === name) ? "on" : ""; });
    buzz(10);
  }
  function tap(id, fn) { $(id).addEventListener("click", function () { buzz(20); fn(); }); }
  tap("vj-toggle", function () { api("/api/vj", { action: "toggle" }); });
  tap("vj-next", function () { api("/api/vj", { action: "next" }); });
  tap("vj-back", function () { api("/api/vj", { action: "back" }); });
  tap("lock", function () { api("/api/lock"); });
  tap("save-scene", function () { api("/api/save"); });
  tap("rnd-mode", function () { api("/api/random", { action: "toggle" }); });
  tap("rnd-draw", function () { api("/api/random", { action: "draw" }); });
  tap("one", function () { api("/api/one"); });
  tap("send-text", function () { api("/api/text", { text: $("text").value }); });
  [["hb-every", "hue_beat_every"], ["hb-mode", "hue_beat_mode"]].forEach(function (p) {
    $(p[0]).addEventListener("change", function (e) { buzz(10); api("/api/choice", { key: p[1], value: e.target.value }); });
  });
  ["auto_phase", "strobe_auto", "bpm_auto", "hue_beat_on"].forEach(function (k) {
    $("a-" + k).addEventListener("change", function (e) { api("/api/auto", { key: k, value: e.target.checked }); });
  });

  // choix de la couche visee par les pads
  $("target").addEventListener("click", function (e) {
    var b = e.target.closest("button"); if (!b) return;
    target = b.dataset.target; buzz(10);
    Array.prototype.forEach.call($("target").children, function (x) { x.className = (x === b) ? "on" : ""; });
    if (last) render(last);
  });
  $("quant").addEventListener("click", function () { quant = !quant; keep("cr_quant", quant ? "1" : "0"); buzz(10); if (last) render(last); });

  // pads : bascule ; un pad arme pour le prochain 1 s'annule d'un second appui
  $("pads").addEventListener("click", function (e) {
    var b = e.target.closest("button"); if (!b || !last) return;
    var fx = b.dataset.fx;
    buzz(20);
    if (last.armed.indexOf(fx) >= 0) { api("/api/cancel", { what: fx }); return; }
    api("/api/fx", { fx: fx, on: !padOn(last, fx), target: target, at: when() });
  });

  // build : lance la montee ; drop : au prochain 1 (arme, un second appui annule) ou tout de suite
  tap("build", function () { if (!last || last.build <= 0) api("/api/build", { action: "start" }); });
  $("drop").addEventListener("click", function () {
    if (last && last.armed.indexOf("drop") >= 0) { buzz(20); api("/api/cancel", { what: "drop" }); return; }
    buzz([60, 40, 120]); api("/api/build", { action: "drop", at: when() });
  });
  $("drop").addEventListener("contextmenu", function (e) { e.preventDefault(); });

  // strobe maintenu : on renvoie « appui » toutes les 500 ms, l'ordi relache seul sans nouvelles
  var sb = $("strobe");
  function strobeOn(e) { e.preventDefault(); if (strobeTimer) return; sb.classList.add("held"); buzz(15); api("/api/strobe", { down: true }); strobeTimer = setInterval(function () { api("/api/strobe", { down: true }); }, 500); }
  function strobeOff() { if (!strobeTimer) return; clearInterval(strobeTimer); strobeTimer = null; sb.classList.remove("held"); api("/api/strobe", { down: false }); }
  sb.addEventListener("pointerdown", strobeOn);
  ["pointerup", "pointercancel", "pointerleave"].forEach(function (ev) { sb.addEventListener(ev, strobeOff); });
  document.addEventListener("visibilitychange", function () { if (document.hidden) strobeOff(); });
  sb.addEventListener("contextmenu", function (e) { e.preventDefault(); });

  // ---- ecran allume
  function keepAwake() {
    try { if (navigator.wakeLock && !document.hidden) navigator.wakeLock.request("screen").then(function (w) { wake = w; }, function () { /* refuse */ }); } catch (e) { /* non supporte */ }
  }
  // retour au premier plan (ecran deverrouille) : le flux a pu mourir sans erreur, on le rouvre s'il est silencieux depuis plus de 3 s
  document.addEventListener("visibilitychange", function () {
    if (document.hidden) return;
    keepAwake();
    if (session && (!connected || Date.now() - lastEvent > 3000)) { setDot(false); openSse(); }
  });

  // ---- demarrage
  $("go").addEventListener("click", function () { login({ code: $("code").value.replace(/\s+/g, "") }); });
  $("code").addEventListener("keydown", function (e) { if (e.key === "Enter") $("go").click(); });
  var m = /[#&]k=([A-Za-z0-9_-]+)/.exec(location.hash || "");
  if (m) { try { history.replaceState(null, "", location.pathname); } catch (e) { /* rien */ } login({ k: m[1] }); }
  else if (session) { showApp(); openSse(); }
  else showLogin("");
  keepAwake();
})();
