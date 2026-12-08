/* pdf-drafter gallery — presentation mode.
   Shows the selected IMAGE (image_hd, else image) of each page of the chosen deck full screen.
   Next: Enter · Space · → · ↓ · PageDown · click right / Previous: ← · ↑ · PageUp · Backspace · click left
   First/last: Home/End / Exit: Esc */
(function () {
  "use strict";
  var DECK_KEY = "deck"; // PDG.load/store add the per-workspace prefix pdfDrafter.<hash>.
  var ALL = "__all__";
  var list = [], idx = 0, root, img, msg, count;

  function G() { return window.PDG; }
  function t(k, v) { return G() ? G().t(k, v) : k; }

  function decks() { var D = G() && G().data(); return (D && D.decks) || []; }

  function slideFor(pageId) {
    var p = G().findPage(pageId);
    if (!p || !p.selected) return { missing: t("present.missing", { page: pageId }) };
    var a = G().findAttempt(p, p.selected);
    // 2x PNG (files.image_hd) when built, else the 1x one (DESIGN §12.5)
    var src = a && G().hdImage(a);
    if (!src) return { missing: t("present.noImage", { page: pageId, id: p.selected }) };
    return { page: pageId, id: a.id, src: G().bust(src) };
  }

  function slides(deckName) {
    var D = G() && G().data();
    if (!D) return [];
    if (deckName !== ALL) {
      var d = decks().filter(function (x) { return x.name === deckName; })[0];
      if (d) return (d.pages || []).map(slideFor);
    }
    return (D.pages || []).filter(function (p) { return p.selected; })
      .map(function (p) { return p.id; }).sort().map(slideFor);
  }

  function currentDeck() {
    var sel = document.getElementById("deck");
    return sel && sel.value ? sel.value : ALL;
  }

  function fillDeckSelect() {
    var sel = document.getElementById("deck");
    if (!sel) return;
    var want = sel.value || G().load(DECK_KEY) || "";
    sel.replaceChildren();
    var ds = decks();
    ds.forEach(function (d) {
      var o = document.createElement("option");
      o.value = d.name;
      o.textContent = d.title ? d.name + " · " + d.title : d.name;
      sel.appendChild(o);
    });
    var all = document.createElement("option");
    all.value = ALL;
    all.textContent = t("present.allSelected");
    sel.appendChild(all);
    var names = ds.map(function (d) { return d.name; }).concat([ALL]);
    sel.value = names.indexOf(want) >= 0 ? want : names[0];
    // with no decks the select has a single option: hide it
    sel.hidden = ds.length === 0;
  }

  function build() {
    root = document.createElement("div");
    root.id = "present";
    root.hidden = true;
    root.setAttribute("role", "dialog");
    img = document.createElement("img");
    img.alt = "";
    msg = document.createElement("div");
    msg.className = "present-msg";
    count = document.createElement("div");
    count.className = "present-count";
    root.appendChild(img); root.appendChild(msg); root.appendChild(count);
    document.body.appendChild(root);
    root.addEventListener("click", function (e) { go(e.clientX < window.innerWidth * 0.25 ? -1 : 1); });
    document.addEventListener("fullscreenchange", function () { if (!document.fullscreenElement && !root.hidden) stop(); });
    document.addEventListener("webkitfullscreenchange", function () { if (!document.webkitFullscreenElement && !root.hidden) stop(); });
    document.addEventListener("keydown", onKey, true);
  }

  function render() {
    var s = list[idx];
    root.setAttribute("aria-label", t("present.label"));
    if (s.src) {
      img.hidden = false; msg.hidden = true;
      img.src = s.src;
      img.alt = s.page + " " + s.id;
    } else {
      img.hidden = true; msg.hidden = false;
      img.removeAttribute("src");
      msg.textContent = s.missing;
    }
    count.textContent = (idx + 1) + " / " + list.length;
    var nx = list[idx + 1];
    if (nx && nx.src) { var pre = new Image(); pre.src = nx.src; }
  }

  function go(d) {
    var n = Math.max(0, Math.min(list.length - 1, idx + d));
    if (n !== idx) { idx = n; render(); }
  }

  function start() {
    if (!G() || !G().data()) return;
    var deck = currentDeck();
    list = slides(deck);
    if (!list.some(function (s) { return s.src; })) { window.alert(t("present.none")); return; }
    idx = 0;
    root.hidden = false;
    document.body.classList.add("presenting");
    render();
    var req = root.requestFullscreen || root.webkitRequestFullscreen;
    if (req) {
      try { var r = req.call(root); if (r && r.catch) r.catch(function () {}); } catch (e) { /* stay in-page */ }
    }
  }

  function stop() {
    root.hidden = true;
    document.body.classList.remove("presenting");
    if (document.fullscreenElement && document.exitFullscreen) document.exitFullscreen().catch(function () {});
    else if (document.webkitFullscreenElement && document.webkitExitFullscreen) document.webkitExitFullscreen();
  }

  function onKey(e) {
    if (!root || root.hidden) return;
    var k = e.key, handled = true;
    if (k === "Enter" || k === " " || k === "ArrowRight" || k === "ArrowDown" || k === "PageDown") go(1);
    else if (k === "ArrowLeft" || k === "ArrowUp" || k === "PageUp" || k === "Backspace") go(-1);
    else if (k === "Home") { idx = 0; render(); }
    else if (k === "End") { idx = list.length - 1; render(); }
    else if (k === "Escape") stop();
    else handled = false;
    if (handled) { e.preventDefault(); e.stopPropagation(); }
  }

  document.addEventListener("pdg:render", function () {
    if (!root) build();
    fillDeckSelect();
  });

  document.addEventListener("DOMContentLoaded", function () {
    if (!root) build();
    var btn = document.getElementById("present-btn");
    if (btn) btn.addEventListener("click", function () { btn.blur(); start(); });
    var sel = document.getElementById("deck");
    if (sel) sel.addEventListener("change", function () { G().store(DECK_KEY, sel.value); });
  });
})();
