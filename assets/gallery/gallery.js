/* pdf-drafter gallery.
   Reads window.DRAFTER (data.js, DESIGN §7.1). With <meta name="drafter-token"> the page is in
   live mode: buttons call /api/* and reload /api/data. Without it, buttons copy an instruction
   for the agent to the clipboard. No external libraries. */
(function () {
  "use strict";

  var I18N = window.DRAFTER_I18N;
  var VIEWS = ["html", "image", "report"];
  var SIZES = ["50", "100", "150", "200"];
  var SORTS = ["desc", "asc"];
  // short names; stored as pdfDrafter.<workspace root hash>.<name> (DESIGN §12.7)
  var KEY = { size: "thumbSize", sort: "roundOrder", lang: "lang" };
  var OPEN_DEFAULT = 2; // rounds expanded by default (highest numbers)

  var D = null;          // data object
  var sample = false;    // true when showing dev/sample-data.js
  var token = "";
  var stale = false;     // live: /api/ping reports another workspace root → actions blocked
  var lang = "en";
  var state = {
    group: null, pageId: null, sort: "desc", openRounds: null,
    list: [], idx: -1, view: "html", modalPage: null, modalId: null,
    space: "slides", settings: false, settingsBack: "", slideId: null, currentStyle: false, previewTheme: ""
  };

  /* ---------- small helpers ---------- */
  var $ = function (s, el) { return (el || document).querySelector(s); };
  function t(key, vars) { return I18N.t(lang, key, vars); }
  function h(tag, attrs, children) {
    var el = document.createElement(tag);
    if (attrs) Object.keys(attrs).forEach(function (k) {
      var v = attrs[k];
      if (v == null || v === false) return;
      if (k === "class") el.className = v;
      else if (k === "text") el.textContent = v;
      else if (k.slice(0, 2) === "on") el.addEventListener(k.slice(2), v);
      else el.setAttribute(k, v === true ? "" : v);
    });
    (children || []).forEach(function (c) {
      if (c == null || c === false) return;
      el.appendChild(typeof c === "string" ? document.createTextNode(c) : c);
    });
    return el;
  }
  // localStorage is per workspace: file and live mode of one workspace share values, other workspaces do not.
  function hash32(str) { // FNV-1a, 8 hex digits
    var x = 0x811c9dc5;
    for (var i = 0; i < str.length; i++) { x ^= str.charCodeAt(i); x = Math.imul(x, 0x01000193) >>> 0; }
    return ("0000000" + x.toString(16)).slice(-8);
  }
  function normRoot(r) { return r ? String(r).replace(/\/+$/, "") : ""; }
  function nsKey(name) { return "pdfDrafter." + hash32(normRoot(ws().root)) + "." + name; }
  function store(name, v) { try { localStorage.setItem(nsKey(name), v); } catch (e) { /* blocked: ignore */ } }
  function load(name) {
    try {
      var k = nsKey(name), v = localStorage.getItem(k);
      if (v == null) { // one-time copy of the pre-d1.2 global key (pdfDrafter.<name>)
        v = localStorage.getItem("pdfDrafter." + name);
        if (v != null) localStorage.setItem(k, v);
      }
      return v;
    } catch (e) { return null; }
  }
  function pad2(n) { return String(n).padStart(2, "0"); }
  function fmtTime(s) { return s ? String(s).replace("T", " ").slice(0, 16) : ""; }
  function fmtSize(n) {
    if (n == null) return null;
    if (n < 1024) return n + " B";
    if (n < 1048576) return (n / 1024).toFixed(0) + " KB";
    return (n / 1048576).toFixed(2) + " MB";
  }
  function bust(src) {
    if (!src || /^data:/.test(src) || !D || !D.generated) return src;
    return src + (src.indexOf("?") < 0 ? "?" : "&") + "v=" + encodeURIComponent(D.generated);
  }
  function ph(text) { return h("div", { class: "placeholder", text: text }); }
  function onActivate(el, fn) {
    el.addEventListener("click", fn);
    el.addEventListener("keydown", function (e) {
      if (e.target !== el) return;
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fn(e); }
    });
  }
  function isField(el) {
    return el && (el.tagName === "INPUT" || el.tagName === "TEXTAREA" || el.tagName === "SELECT" || el.isContentEditable);
  }

  /* ---------- data helpers ---------- */
  function ws() { return (D && D.workspace) || {}; }
  function size() {
    var s = ws().size || {};
    return { w: Number(s.width) || 1920, h: Number(s.height) || 1080 };
  }
  function pages() { return (D && D.pages) || []; }
  function sheets() { return (D && D.sheets) || []; }
  function library() { return D && D.library; }
  function shared() { return (D && D.shared) || null; }
  function findPage(id) { return pages().concat(sheets()).find(function (p) { return p.id === id; }) || null; }
  function isSheet(p) { return sheets().includes(p); }
  function spacePages() { return state.space === "library" ? sheets() : pages(); }
  function pageGroup(p) { return p.group || (p.id ? p.id.replace(/[0-9]+$/, "") : ""); }
  function groupIds() {
    var names = ws().groups || {};
    var ids = Object.keys(names);
    pages().forEach(function (p) { var g = pageGroup(p); if (ids.indexOf(g) < 0) ids.push(g); });
    return ids.filter(function (g) { return groupPages(g).length; });
  }
  function groupName(g) { var n = (ws().groups || {})[g]; return n || g.toUpperCase(); }
  function groupPages(g) { return pages().filter(function (p) { return pageGroup(p) === g; }); }
  function latestOf(list) {
    var best = null;
    list.forEach(function (p) { if (!best || (p.latest || "") > (best.latest || "")) best = p; });
    return best;
  }
  function rounds(p) { return p.rounds || []; }
  function allAttempts(p) {
    var out = [];
    rounds(p).forEach(function (r) { (r.attempts || []).forEach(function (a) { out.push(a); }); });
    return out;
  }
  function findAttempt(p, id) { return allAttempts(p).filter(function (a) { return a.id === id; })[0] || null; }
  function roundOf(p, a) { return rounds(p).filter(function (r) { return r.round === a.round; })[0] || null; }
  function orderedRounds(p) {
    var rs = rounds(p).slice().sort(function (x, y) { return x.round - y.round; });
    if (state.sort === "desc") rs.reverse();
    return rs;
  }
  function flat(p) {
    var out = [];
    orderedRounds(p).forEach(function (r) { (r.attempts || []).forEach(function (a) { out.push(a); }); });
    return out;
  }
  function defaultOpenRounds(p) {
    var nums = rounds(p).map(function (r) { return r.round; }).sort(function (x, y) { return y - x; });
    return new Set(nums.slice(0, OPEN_DEFAULT));
  }
  function lastRound(p) {
    var n = null;
    rounds(p).forEach(function (r) { if (n == null || r.round > n) n = r.round; });
    return n;
  }
  function roundLabel(n, short) {
    if (n === 0) return short ? t("round.baseShort") : t("round.base");
    return t(short ? "round.short" : "round.title", { n: pad2(n) });
  }

  function isSel(p, a) { return !!p.selected && p.selected === a.id; }
  function inLin(p, a) { return (p.lineage || []).indexOf(a.id) >= 0; }
  function isSup(p, a) { return (p.superseded || []).indexOf(a.id) >= 0; }
  function failed(a) { return a.status === "failed" || (a.build && a.build.ok === false); }
  function openFb(a) { return (a.feedback || []).filter(function (f) { return f.status === "open"; }); }
  function files(a) { return a.files || {}; }
  // large view (IMAGE tab, presentation): the 2x PNG when built, else the 1x one. Thumbnails keep files.image.
  function hdImage(a) { var f = files(a); return f.image_hd || f.image || null; }
  function available(a, v) {
    if (v === "report") return a.report_text != null || !!files(a).report;
    if (v === "image") return !!hdImage(a);
    return v === "html" ? !!(files(a).standalone || files(a).html) : !!files(a)[v];
  }
  function producerLine(a) {
    var pr = a.producer || {};
    return [pr.agent, pr.model, pr.effort].filter(Boolean).join(" · ");
  }
  // translated label for a data value; unknown values fall back to the raw value, never "key.xxx"
  function tVal(prefix, v, fallback) {
    if (v == null || v === "") return fallback;
    var k = prefix + v, s = t(k);
    return s === k ? String(v) : s;
  }
  function statusText(s) { return tVal("status.", s, "?"); }
  // build checks that did not pass; data from an older tool only lists their names
  function buildChecks(a) {
    var b = a.build || {};
    if (b.checks) return b.checks;
    return (b.errors || []).map(function (n) { return { name: n, status: "fail" }; })
      .concat((b.warnings || []).map(function (n) { return { name: n, status: "warn" }; }));
  }
  function checkName(n) { var k = "check." + n + ".name", s = t(k); return s === k ? n : s; }
  function checkTitle(a, status, names) {
    var byName = {};
    buildChecks(a).forEach(function (c) { if (c.status === status) byName[c.name] = c; });
    return names.map(function (n) {
      var c = byName[n] || {};
      var msg = c.message || (c.items || [])[0];
      return checkName(n) + (msg ? ": " + msg : "");
    }).join("\n");
  }

  /* ---------- live / static actions ---------- */
  function readToken() {
    var m = document.querySelector('meta[name="drafter-token"]');
    return m ? (m.getAttribute("content") || "").trim() : "";
  }
  function isLive() { return !!token; }

  function api(path, body) {
    return fetch(path, {
      method: body ? "POST" : "GET",
      headers: body ? { "Content-Type": "application/json", "X-Drafter-Token": token } : { "X-Drafter-Token": token },
      body: body ? JSON.stringify(body) : undefined,
      cache: "no-store"
    }).then(function (res) {
      return res.json().catch(function () { return { ok: false, error: "HTTP " + res.status }; })
        .then(function (j) {
          if (!res.ok && j && j.ok !== false && !j.pages) j = { ok: false, error: "HTTP " + res.status };
          return j;
        });
    });
  }

  function refreshData() {
    return api("/api/data").then(function (j) {
      if (j && j.pages) { D = j; renderAll(); }
      else toast(t("toast.error", { msg: errText(j) }));
    }).catch(function (e) { toast(t("toast.error", { msg: errText(e) })); });
  }

  // message from an API response or exception; never "null"/"undefined"/"[object Object]"
  function errText(x) {
    if (x == null) return "?";
    if (typeof x === "string") return x || "?";
    var m = x.error != null ? x.error : x.message;
    if (m == null || m === "") return "?";
    return typeof m === "string" ? m : JSON.stringify(m);
  }

  function sq(s) { return "'" + String(s).replace(/'/g, "'\\''") + "'"; }
  // paths in printed commands: forward slashes and double quotes on every OS (DESIGN §14.2)
  function dq(s) { return '"' + String(s).replace(/\\/g, "/") + '"'; }
  function drafterCmd() {
    var py = D && D.skill && D.skill.drafter_py;
    if (!py) return null;
    var exe = D.skill.python ? dq(D.skill.python) : "python3";
    return exe + " " + dq(py);
  }
  // engine of a build: chrome / edge / chromium share Blink; "webkit" = built before 3.0
  function otherEngine(a) { return !!(a.build && a.build.ok && a.build.engine === "webkit"); }
  function engineText(a) {
    var b = a.build || {};
    return b.engine ? (b.engine + (b.engine_version ? " " + b.engine_version : "") + (b.os ? " · " + b.os : "")) : "";
  }
  function instruction(kind, o) {
    var line, args;
    if (kind === "select") {
      line = "pdf-drafter: select " + o.page + " " + o.attempt + (o.note ? " (note: " + o.note + ")" : "");
      args = ["select", o.page, o.attempt].concat(o.note ? ["--note", sq(o.note)] : []);
    } else if (kind === "unselect") {
      line = "pdf-drafter: unselect " + o.page;
      args = ["unselect", o.page];
    } else if (kind === "feedback") {
      line = "pdf-drafter: feedback " + o.page + " " + o.attempt + " \"" + o.text + "\"";
      args = ["feedback", "add", o.page, o.attempt, sq(o.text)];
    } else {
      line = "pdf-drafter: feedback dismiss " + o.id;
      args = ["feedback", "dismiss", o.id];
    }
    var dc = drafterCmd();
    if (!dc) return line;
    var cmd = dc + " " + args.join(" ");
    var root = ws().root;
    return line + "\n" + (root ? "cd " + dq(root) + " && " : "") + cmd;
  }

  var API_PATH = { select: "/api/select", unselect: "/api/unselect", feedback: "/api/feedback", dismiss: "/api/feedback/dismiss" };
  function act(kind, o) {
    if (isLive() && stale) { toast(t("stale.blocked")); return Promise.resolve(); }
    if (isLive()) {
      return api(API_PATH[kind], o).then(function (j) {
        if (j && j.ok) { toast(t("toast.saved")); return refreshData(); }
        toast(t("toast.error", { msg: errText(j) }));
      }).catch(function (e) { toast(t("toast.error", { msg: errText(e) })); });
    }
    copyInstruction(instruction(kind, o));
    return Promise.resolve();
  }
  function copyInstruction(text) {
    copyText(text).then(function (ok) {
      if (ok) toast(t("toast.copied"), text);
      else showCopy(text);
    });
  }

  /* ---------- file mode: action buttons look disabled but still copy (DESIGN §12.7) ---------- */
  // Not the disabled attribute: the button must stay clickable (copy) and hoverable (tooltip).
  function offTip() { return t("file.tip", { cmd: serveCommand() }); }
  function offAttrs(attrs) {
    if (isLive()) return attrs;
    attrs.class = (attrs.class ? attrs.class + " " : "") + "is-off";
    attrs["aria-disabled"] = "true";
    attrs["data-tip"] = offTip();
    attrs.title = ""; // empty, not absent: keeps the card's native title from showing over our tooltip
    return attrs;
  }
  function offButton(attrs) { return h("button", offAttrs(attrs)); }

  function copyText(text) {
    function fallback() {
      var ta = h("textarea", { style: "position:fixed;left:-9999px;top:0", "aria-hidden": "true" });
      ta.value = text;
      document.body.appendChild(ta);
      ta.select();
      var ok = false;
      try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
      ta.remove();
      return ok;
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text).then(function () { return true; }, function () { return fallback(); });
    }
    return Promise.resolve(fallback());
  }

  var toastTimer = null;
  // sticky: stays until the next toast (export in progress)
  function toast(msg, detail, sticky) {
    var el = $("#toast");
    // replaceChildren() turns non-Node arguments (null, undefined) into text, so pass Nodes only.
    var kids = [h("div", { text: msg == null ? "" : String(msg) })];
    if (detail != null && detail !== "") kids.push(h("pre", { text: String(detail) }));
    el.replaceChildren.apply(el, kids);
    el.hidden = false;
    clearTimeout(toastTimer);
    if (!sticky) toastTimer = setTimeout(function () { el.hidden = true; }, detail ? 6000 : 2500);
  }

  /* ---------- small dialog (note / feedback / copy fallback) ---------- */
  var dlgCb = null;
  function openDialog(o, cb) {
    $("#dlg-title").textContent = o.title;
    $("#dlg-label").textContent = o.label || "";
    $("#dlg-label").hidden = !o.label;
    var ta = $("#dlg-text");
    ta.value = o.value || "";
    ta.readOnly = !!o.readOnly;
    ta.hidden = !!o.noText;
    $("#dlg-ok").textContent = o.ok || t("dlg.ok");
    $("#dlg-cancel").textContent = o.cancel || t("dlg.cancel");
    $("#dlg-cancel").hidden = !!o.noCancel;
    dlgCb = function (v) {
      if (o.required && !v.trim()) { toast(t("toast.empty")); return false; }
      if (cb) cb(v);
      return true;
    };
    $("#dlg").hidden = false;
    setTimeout(function () { if (o.noText) $("#dlg-ok").focus(); else { ta.focus(); if (o.readOnly) ta.select(); } }, 0);
  }
  function closeDialog() { $("#dlg").hidden = true; dlgCb = null; }
  function dialogOpen() { return !$("#dlg").hidden; }
  function showCopy(text) {
    openDialog({ title: t("dlg.copy"), label: t("toast.copyFail"), value: text, readOnly: true, ok: t("dlg.close"), noCancel: true }, null);
  }

  function askSelect(p, a, note) {
    if (note != null) return act("select", { page: p.id, attempt: a.id, note: note });
    openDialog({ title: t("dlg.select", { page: p.id, id: a.id }), label: t("dlg.note") }, function (v) {
      act("select", { page: p.id, attempt: a.id, note: v.trim() });
    });
  }
  function askUnselect(p) {
    openDialog({ title: t("dlg.unselect", { page: p.id }), noText: true }, function () { act("unselect", { page: p.id }); });
  }
  function askFeedback(p, a) {
    openDialog({ title: t("dlg.feedback", { page: p.id, id: a.id }), label: t("dlg.text"), required: true }, function (v) {
      act("feedback", { page: p.id, attempt: a.id, text: v.trim() });
    });
  }

  /* ---------- export (DESIGN §12.3) ---------- */
  var EXPORT_KINDS = ["pdf", "zip_selected", "zip_all"];
  var exporting = false;
  // deck of the presentation select; "All selected pages" or no decks → "main"
  function exportDeck() {
    var sel = $("#deck"), v = sel ? sel.value : "";
    var names = ((D && D.decks) || []).map(function (d) { return d.name; });
    return v && names.indexOf(v) >= 0 ? v : "main";
  }
  // command that starts the live gallery, shown in the disabled export button's tooltip
  function serveCommand() {
    var dc = drafterCmd(), root = ws().root;
    if (!dc) return "python3 <skill>/scripts/drafter.py serve --open";
    return (root ? "cd " + dq(root) + " && " : "") + dc + " serve --open";
  }
  function setExporting(on) {
    exporting = on;
    $("#export-box").classList.toggle("busy", on);
    $("#export-box").setAttribute("aria-busy", on ? "true" : "false");
    Array.prototype.forEach.call($("#export-box").querySelectorAll("button"), function (b) { b.disabled = on; });
  }
  // file mode: sentence for the agent + the command (DESIGN §12.3, §12.7)
  function exportInstruction(kind, deck) {
    var line, args;
    if (kind === "pdf") {
      line = "pdf-drafter: export pdf " + deck;
      args = ["export", "pdf", "--deck", sq(deck), "--out", sq(deck + ".pdf")];
    } else if (kind === "zip_selected") {
      line = "pdf-drafter: export zip --selected " + deck;
      args = ["export", "zip", "--deck", sq(deck), "--out", sq(deck + "-selected.zip")];
    } else {
      line = "pdf-drafter: export zip --all";
      args = ["export", "zip", "--all", "--out", sq("all-versions.zip")];
    }
    var dc = drafterCmd();
    if (!dc) return line;
    var root = ws().root;
    return line + "\n" + (root ? "cd " + dq(root) + " && " : "") + dc + " " + args.join(" ");
  }
  function doExport(kind) {
    closeExportMenu();
    if (EXPORT_KINDS.indexOf(kind) < 0 || exporting) return;
    var deck = exportDeck();
    if (!isLive()) { copyInstruction(exportInstruction(kind, deck)); return; }
    if (stale) { toast(t("stale.blocked")); return; }
    setExporting(true);
    toast(t("export.busy", { what: t("export.kind." + kind) }), null, true);
    api("/api/export", { kind: kind, deck: deck }).then(function (j) {
      if (j && j.ok && j.download) {
        // no save dialog on this system: the browser downloads the file (one-time link)
        var link = document.createElement("a");
        link.href = j.download; link.download = j.name || ""; document.body.appendChild(link);
        link.click(); link.remove();
        toast(t("export.downloaded"), j.name || "");
      }
      else if (j && j.ok) toast(t("export.done"), j.path || "");
      else if (j && j.cancelled) toast(t("export.cancelled"));
      else if (j && Array.isArray(j.missing) && j.missing.length)
        toast(t("export.missing", { deck: deck }), j.missing.join(", ") + (j.error ? "\n" + errText(j) : ""));
      else toast(t("toast.error", { msg: errText(j) }));
    }).catch(function (e) {
      toast(t("toast.error", { msg: errText(e) }));
    }).then(function () { setExporting(false); });
  }
  function exportMenuOpen() { return !$("#export-menu").hidden; }
  // File mode: the export button and menu items look disabled, explain on hover and copy on click.
  // ▾ itself still opens the menu (it only chooses; nothing is written).
  function renderExportState() {
    var off = !isLive(), tip = off ? offTip() : "";
    $("#export-box").classList.toggle("is-off", off);
    Array.prototype.forEach.call(document.querySelectorAll("#export-btn, #export-menu [data-export]"), function (b) {
      b.classList.toggle("is-off", off);
      if (off) { b.setAttribute("aria-disabled", "true"); b.setAttribute("data-tip", tip); b.removeAttribute("title"); }
      else {
        b.removeAttribute("aria-disabled"); b.removeAttribute("data-tip");
        if (b.id === "export-btn") b.title = t("export.title");
      }
    });
  }
  function openExportMenu() {
    $("#export-menu").hidden = false;
    $("#export-more").setAttribute("aria-expanded", "true");
    var first = $("#export-menu [role=menuitem]");
    if (first) first.focus();
  }
  function closeExportMenu(refocus) {
    if (!exportMenuOpen()) return;
    $("#export-menu").hidden = true;
    $("#export-more").setAttribute("aria-expanded", "false");
    if (refocus) $("#export-more").focus();
  }

  /* ---------- hover/focus tooltip for [data-tip] (file mode buttons, mode badge) ---------- */
  var tipFor = null;
  function showTip(el) {
    var tip = $("#tip"), text = el.getAttribute("data-tip");
    if (!tip || !text) return;
    tipFor = el;
    tip.textContent = text;
    tip.hidden = false;
    el.setAttribute("aria-describedby", "tip");
    var r = el.getBoundingClientRect(), tw = tip.offsetWidth, th = tip.offsetHeight;
    var vw = document.documentElement.clientWidth, vh = document.documentElement.clientHeight;
    var x = Math.min(Math.max(8, r.left), vw - tw - 8);
    var y = r.bottom + 6;
    if (y + th > vh - 8 && r.top - th - 6 > 8) y = r.top - th - 6;
    tip.style.left = Math.max(8, x) + "px";
    tip.style.top = y + "px";
  }
  function hideTip() {
    var tip = $("#tip");
    if (tip) tip.hidden = true;
    if (tipFor) tipFor.removeAttribute("aria-describedby");
    tipFor = null;
  }
  function bindTips() {
    function on(e) {
      var el = e.target.closest && e.target.closest("[data-tip]");
      if (el && el !== tipFor) showTip(el);
    }
    function off(e) {
      if (!tipFor) return;
      var to = e.relatedTarget;
      if (to && tipFor.contains(to)) return;
      hideTip();
    }
    document.addEventListener("mouseover", on);
    document.addEventListener("mouseout", off);
    document.addEventListener("focusin", on);
    document.addEventListener("focusout", off);
    document.addEventListener("click", function () { hideTip(); }, true);
    window.addEventListener("scroll", hideTip, true);
  }

  /* ---------- live: old tab protection (DESIGN §12.7) ---------- */
  // On focus, ask the server which workspace it serves. If it is not the one this page shows,
  // the tab is stale (another workspace's server took the port): warn and block every action.
  var pingBusy = false;
  function checkServer() {
    if (!isLive() || pingBusy) return;
    var mine = normRoot(ws().root);
    if (!mine) return;
    pingBusy = true;
    fetch("/api/ping", { cache: "no-store" }).then(function (res) { return res.json(); }).then(function (j) {
      var theirs = j && j.workspace_root != null ? normRoot(j.workspace_root) : null;
      if (theirs == null) return;           // unknown answer: do not guess
      setStale(theirs !== mine, theirs);
    }).catch(function () { /* server unreachable: actions will show their own error */ })
      .then(function () { pingBusy = false; });
  }
  var staleRoot = null;
  function setStale(on, theirs) {
    stale = on;
    staleRoot = theirs;
    document.body.classList.toggle("stale", on);
    var band = $("#stale");
    band.hidden = !on;
    if (on) band.replaceChildren(h("b", { text: t("stale.title") }), h("span", { text: " " + t("stale.body", { root: theirs || "?" }) }));
  }

  /* ---------- hash: #<page> or #<page>/<attempt> ---------- */
  function parseHash() {
    var raw;
    try { raw = decodeURIComponent((location.hash || "").replace(/^#/, "")); } catch (_) { return null; }
    if (!raw) return null;
    var parts = raw.split("/").filter(Boolean);
    var p = findPage(parts[0]);
    if (!p) return null;
    return { page: p, attempt: parts[1] ? findAttempt(p, parts[1]) : null };
  }
  function writeHash() {
    if (state.settings) return;
    var s = "#" + (state.modalId && state.modalPage ? state.modalPage + "/" + state.modalId :
      (state.pageId || (state.space === "library" ? "library" : "")));
    if (location.hash === s) return;
    try { history.replaceState(null, "", s); } catch (e) { location.hash = s; }
  }

  /* ---------- static strings ---------- */
  function applyStatic() {
    document.documentElement.lang = lang;
    document.querySelectorAll("[data-i18n]").forEach(function (el) { el.textContent = t(el.getAttribute("data-i18n")); });
    document.querySelectorAll("[data-i18n-title]").forEach(function (el) { el.title = t(el.getAttribute("data-i18n-title")); });
    document.querySelectorAll("[data-i18n-aria]").forEach(function (el) { el.setAttribute("aria-label", t(el.getAttribute("data-i18n-aria"))); });
  }

  /* ---------- top bar ---------- */
  function renderTop() {
    var title = ws().title || "";
    document.title = "pdf-drafter" + (title ? " · " + title : "");
    $("#ws-title").textContent = title ? " · " + title : "";
    var b = $("#mode-badge"), bm = sample ? "sample" : isLive() ? "live" : "file";
    b.className = "mode-badge " + bm;
    var kids = [h("span", { text: t("badge." + bm) })];
    if (bm === "live") kids.unshift(h("span", { class: "dot", "aria-hidden": "true" }));
    b.replaceChildren.apply(b, kids);
    b.setAttribute("data-tip", t("badge." + bm + ".tip", { cmd: serveCommand() }));
    b.setAttribute("aria-label", t("badge." + bm) + ". " + t("badge." + bm + ".tip", { cmd: serveCommand() }));
    $("#gen").textContent = D && D.generated ? t("gen", { time: fmtTime(D.generated), version: D.tool_version || "" }) : "";
    var sz = size();
    document.documentElement.style.setProperty("--ar", sz.w + " / " + sz.h);
    $("#spaces").hidden = !library() || state.settings;
    if (state.settings) $("#groups").hidden = true;
    setSeg("#spaces", "data-space", state.space);
    $(".actions").hidden = state.settings || state.space === "library";
    renderExportState();
    if (stale) setStale(true, staleRoot); // re-translate the band after a language change
  }

  function renderGroups() {
    var box = $("#groups");
    box.replaceChildren();
    var ids = state.space === "slides" && !state.settings ? groupIds() : [];
    box.hidden = ids.length === 0;
    ids.forEach(function (g) {
      var on = g === state.group;
      box.appendChild(h("button", {
        type: "button", role: "tab", "aria-selected": on ? "true" : "false", class: on ? "on" : null, "data-group": g
      }, [groupName(g), h("span", { class: "n", text: String(groupPages(g).length) })]));
    });
  }

  function renderNav() {
    var nav = $("#nav-pages");
    nav.replaceChildren();
    if (state.space === "slides" && !state.group) return;
    var inLibrary = state.space === "library";
    var heading = inLibrary ? h("button", { type: "button", class: "library-back",
      text: t("spaces.library"), onclick: function () { changeSpace("library"); } }) :
      h("div", { class: "nav-name", text: groupName(state.group) });
    nav.appendChild(h("div", { class: "nav-head" }, [heading]));
    var ul = h("ul", { class: "nav-list" });
    (inLibrary ? orderedSheets() : groupPages(state.group)).forEach(function (p) {
      var on = p.id === state.pageId;
      var last = lastRound(p);
      var n = allAttempts(p).length;
      var fb = p.open_feedback || 0;
      ul.appendChild(h("li", null, [h("button", {
        type: "button", class: "nav-item" + (on ? " on" : ""), "data-page": p.id, "aria-current": on ? "page" : null,
        title: p.id + (inLibrary ? " " + sheetLabel(p) : p.title ? " " + p.title : "") + " · " + (p.selected ? t("nav.selected", { id: p.selected }) : t("nav.unselected")) +
          (fb ? " · " + t("nav.feedback", { n: fb }) : "")
      }, [
        h("span", { class: "nav-line" }, [
          h("b", { class: "nav-no", text: p.id }),
          h("span", { class: "nav-title", text: inLibrary ? sheetLabel(p) : p.title || "" }),
          fb ? h("span", { class: "nav-fb", text: "●" + fb, title: t("nav.feedback", { n: fb }) }) : null,
          h("span", { class: "nav-st " + (p.selected ? "ok" : "none"), text: p.selected ? "✓" : "·",
            title: p.selected ? t("nav.selected", { id: p.selected }) : t("nav.unselected") })
        ]),
        h("span", { class: "nav-sub", text: t("nav.drafts", { n: n }) + (last != null ? " · " + roundLabel(last, true) : "") })
      ])]));
    });
    nav.appendChild(ul);
  }

  /* ---------- page ---------- */
  function renderPage() {
    var root = $("#page");
    root.replaceChildren();
    root.classList.remove("library-view");
    var p = findPage(state.pageId);
    if (!p && state.space === "library") { renderLibrary(root); return; }
    if (!p) { root.appendChild(h("p", { class: "empty", text: D ? t("page.none") : t("data.missing") })); return; }

    root.appendChild(h("div", { class: "page-head" }, [
      h("h2", null, [p.id, p.title ? h("span", { class: "p-title", text: " " + (isSheet(p) ? sheetLabel(p) : p.title) }) : null]),
      p.brief ? h("a", { class: "brief-link", href: p.brief, target: "_blank", rel: "noopener", text: t("page.brief") }) : null
    ]));
    var fb = p.open_feedback || 0;
    root.appendChild(h("div", { class: "page-meta" }, [
      t("page.drafts", { n: allAttempts(p).length }) + " · " + t("page.rounds", { n: rounds(p).length }) + " · ",
      p.selected ? h("span", { class: "badge sel", text: t("badge.selected") + " " + p.selected }) : h("span", { class: "badge none", text: t("band.none") }),
      fb ? " · " : null,
      fb ? h("span", { class: "badge fb", text: t("page.openFeedback", { n: fb }) }) : null,
      p.latest ? " · " + t("page.latest", { time: fmtTime(p.latest) }) : null
    ]));

    if (p.selected) root.appendChild(selectedBand(p));

    if (!rounds(p).length) { root.appendChild(h("p", { class: "empty", text: t("page.noAttempts") })); return; }

    if (rounds(p).length > OPEN_DEFAULT) {
      var allOpen = rounds(p).every(function (r) { return state.openRounds.has(r.round); });
      root.appendChild(h("div", { class: "round-ctl" }, [h("button", {
        type: "button", id: "toggle-past", "data-all": allOpen ? "1" : "0",
        text: allOpen ? t("round.collapseAll") : t("round.expandAll")
      })]));
    }
    var list = h("div", { class: "rounds" });
    orderedRounds(p).forEach(function (r) { list.appendChild(roundEl(p, r)); });
    root.appendChild(list);
  }

  var SHEET_GROUPS = ["tpl", "cmp", "thm", "elm"];
  function orderedSheets() {
    return SHEET_GROUPS.flatMap(function (group) { return sheets().filter(function (p) { return pageGroup(p) === group; }); });
  }
  // A template sheet shows one template and no label of its own, so the gallery names it.
  function templateLabel(p, a) {
    if (pageGroup(p) !== "tpl" || !a) return "";
    return (a.sheet_items || []).map(function (i) { return i.name ? i.id + " · " + i.name : i.id; }).join(", ");
  }
  function sheetLabel(p) {
    return templateLabel(p, findAttempt(p, "r00-a") || allAttempts(p)[0]) || t("library." + pageGroup(p));
  }

  function renderLibrary(root) {
    root.classList.add("library-view");
    root.appendChild(h("div", { class: "page-head" }, [h("h2", { text: t("spaces.library") })]));
    var sh = shared();
    if (sh) root.appendChild(sharedHeader(sh));
    if (sh && sh.kind === "pinned") { renderPinnedPreviews(root, sh); return; }
    if (!sheets().length) {
      if (!(sh && sh.kind === "library" && sh.usage.length)) root.appendChild(h("p", { class: "empty", text: t("library.empty") }));
      if (sh && sh.kind === "library") root.appendChild(usageSection(sh));
      return;
    }
    var primary = h("div", { class: "sheet-primary" });
    root.appendChild(primary);
    SHEET_GROUPS.forEach(function (group, index) {
      var list = orderedSheets().filter(function (p) { return pageGroup(p) === group; });
      if (!list.length) return;
      var grid = h("div", { class: "sheet-grid" }, list.map(function (p) {
        var a = findAttempt(p, p.selected || "r00-a") || allAttempts(p)[0];
        var label = templateLabel(p, a);
        return h("article", { class: "sheet-tile" }, [
          a ? h("button", { class: "sheet-preview", type: "button",
            "aria-label": t("card.open", { page: p.id, id: a.id }),
            onclick: function () { openModal(p, a); } }, [
            imageBox("thumb", a, p.id, t("card.noImage"))]) : null,
          h("div", { class: "sheet-caption" }, [
            h("b", { class: "mono", text: p.id }),
            label ? h("span", { class: "sheet-name", text: label }) : null,
            a && revisionDiffers(p, a) ? revisionBadge() : null,
            h("button", { type: "button", class: "small", text: t("library.drafts"),
              onclick: function () { selectPage(p); writeHash(); } })
          ])
        ]);
      }));
      var heading = t("library." + group);
      if (index < 2) primary.appendChild(h("section", { class: "sheet-section" }, [h("h3", { text: heading }), grid]));
      else {
        var detail = h("details", { class: "sheet-section folded" }, [h("summary", { text: heading }), grid]);
        detail.open = !!(state.folded && state.folded[group]);
        detail.addEventListener("toggle", function () {
          state.folded = state.folded || {};
          state.folded[group] = detail.open;
        });
        root.appendChild(detail);
      }
    });
    if (sh && sh.kind === "library") root.appendChild(usageSection(sh));
  }

  /* ---------- shared library (d4.0) ---------- */
  function sharedHeader(sh) {
    var kids = [h("div", { class: "shared-name" }, [
      h("b", { text: sh.name }),
      h("span", { class: "mono", text: sh.kind === "pinned" ? t("shared.pinned", { release: sh.release }) :
        t("shared.latest", { release: sh.latest || t("shared.none") }) })])];
    if (sh.kind === "library" && sh.editing) {
      kids.push(h("p", { class: "shared-note", text: t("shared.editing", { by: sh.editing.by, since: fmtTime(sh.editing.since),
        reason: sh.editing.reason || "" }) }));
    }
    if (sh.kind === "pinned" && sh.newer) {
      kids.push(h("p", { class: "shared-note new", text: t("shared.newer", { release: sh.newer }) }));
      if (sh.update_command) kids.push(h("code", { class: "shared-cmd", text: sh.update_command }));
    }
    return h("div", { class: "shared-head" }, kids);
  }

  function groupLabel(g) { return t("library." + g) || g; }
  function renderPinnedPreviews(root, sh) {
    if (!sh.previews.length) { root.appendChild(h("p", { class: "empty", text: t("shared.noPreviews") })); return; }
    var primary = h("div", { class: "sheet-primary" });
    root.appendChild(primary);
    SHEET_GROUPS.forEach(function (group, index) {
      var list = sh.previews.filter(function (p) { return p.group === group; });
      if (!list.length) return;
      var grid = h("div", { class: "sheet-grid" }, list.map(function (p) {
        var label = (p.items || []).map(function (i) { return i.name ? i.id + " · " + i.name : i.id; }).join(", ");
        var cap = group === "tpl" ? label : (p.title || label);
        return h("article", { class: "sheet-tile" }, [
          h("button", { class: "sheet-preview", type: "button", "aria-label": p.sheet + " " + cap,
            onclick: function () { openLightbox({ image: p.image, title: p.sheet + " " + cap, lines: [label] }); } }, [
            h("div", { class: "thumb" }, [h("img", { src: p.image, alt: p.sheet, loading: "lazy" })])]),
          h("div", { class: "sheet-caption" }, [h("b", { class: "mono", text: p.sheet }),
            cap ? h("span", { class: "sheet-name", text: cap }) : null])
        ]);
      }));
      if (index < 2) primary.appendChild(h("section", { class: "sheet-section" }, [h("h3", { text: groupLabel(group) }), grid]));
      else {
        var detail = h("details", { class: "sheet-section folded" }, [h("summary", { text: groupLabel(group) }), grid]);
        detail.open = !!(state.folded && state.folded[group]);
        detail.addEventListener("toggle", function () { state.folded = state.folded || {}; state.folded[group] = detail.open; });
        root.appendChild(detail);
      }
    });
  }

  function usageSection(sh) {
    var box = h("section", { class: "usage-section" });
    box.appendChild(h("h3", { text: t("usage.title") }));
    box.appendChild(h("p", { class: "usage-note", text: t("usage.note") }));
    if (!sh.usage.length) { box.appendChild(h("p", { class: "empty", text: t("usage.empty") })); return box; }
    var filter = h("select", { class: "usage-filter", "aria-label": t("usage.filter") }, [
      h("option", { value: "", text: t("usage.all") })].concat((sh.usage_items || []).map(function (i) {
      return h("option", { value: i.kind + ":" + i.name, text: i.id + " · " + i.name }); })));
    filter.value = state.usageFilter || "";
    var grid = h("div", { class: "sheet-grid usage-grid" });
    function draw() {
      state.usageFilter = filter.value;
      var parts = filter.value.split(":");
      var list = sh.usage.filter(function (r) {
        if (!filter.value) return true;
        return parts[0] === "template" ? r.template === parts[1] : (r.components || []).indexOf(parts[1]) >= 0;
      });
      grid.replaceChildren.apply(grid, list.length ? list.map(function (r) {
        var lines = [t("usage.project") + ": " + (r.project || "") + " · " + r.page + " " + r.attempt,
          t("usage.release") + ": " + r.release + (r.theme ? " · " + r.theme : ""),
          t("usage.template") + ": " + (r.template || "-"),
          t("usage.components") + ": " + ((r.components || []).join(", ") || "-")];
        return h("article", { class: "sheet-tile usage-tile" }, [
          h("button", { class: "sheet-preview", type: "button", "aria-label": r.title || r.page,
            onclick: function () { openLightbox({ image: r.image, title: r.title || r.page, lines: lines }); } }, [
            h("div", { class: "thumb" }, [h("img", { src: r.image, alt: r.title || r.page, loading: "lazy" })])]),
          h("div", { class: "sheet-caption usage-caption" }, [
            h("b", { text: r.title || r.page }),
            h("span", { class: "sheet-name", text: (r.project || "") + " · " + String(r.at || "").slice(0, 10) }),
            r.template ? h("span", { class: "badge", text: r.template }) : null])
        ]);
      }) : [h("p", { class: "empty", text: t("usage.noMatch") })]);
    }
    filter.addEventListener("change", draw);
    box.appendChild(h("div", { class: "usage-bar" }, [h("label", { text: t("usage.filter") + " " }, [filter])]));
    box.appendChild(grid);
    draw();
    return box;
  }

  function openLightbox(info) {
    closeLightbox();
    var box = h("div", { class: "lightbox", id: "lightbox", role: "dialog", "aria-modal": "true", "aria-label": info.title || "" }, [
      h("div", { class: "lightbox-backdrop", onclick: closeLightbox }),
      h("div", { class: "lightbox-panel" }, [
        h("button", { type: "button", class: "close-btn", text: "✕", "aria-label": t("viewer.close"), onclick: closeLightbox }),
        h("img", { src: info.image, alt: info.title || "" }),
        h("div", { class: "lightbox-info" }, [h("b", { text: info.title || "" })].concat(
          (info.lines || []).filter(Boolean).map(function (l) { return h("div", { text: l }); })))
      ])
    ]);
    document.body.appendChild(box);
    state.lightbox = true;
  }
  function closeLightbox() {
    var box = document.getElementById("lightbox");
    if (box) box.remove();
    state.lightbox = false;
  }

  // A shared library working folder has no pages: open its Library space first.
  function startInLibrary() { return !!shared() && shared().kind === "library" && !pages().length && location.hash !== "#slides"; }

  function revisionDiffers(p, a) {
    return !!library() && isSel(p, a) && a.library_rev !== library().rev;
  }
  function revisionBadge() { return h("span", { class: "badge revision", text: t("library.differs") }); }

  function imageBox(cls, a, alt, emptyText) {
    var box = h("div", { class: cls });
    var src = a && files(a).image;
    if (src) {
      var img = h("img", { src: bust(src), alt: alt, loading: "lazy" });
      img.addEventListener("error", function () { box.replaceChildren(ph(t("card.imageFail"))); });
      box.appendChild(img);
    } else box.appendChild(ph(emptyText));
    return box;
  }

  function selectedBand(p) {
    var a = findAttempt(p, p.selected);
    var thumb = imageBox("thumb band-thumb", a, p.selected, a ? t("card.noImage") : t("band.missing"));
    if (a) {
      thumb.setAttribute("tabindex", "0");
      thumb.setAttribute("role", "button");
      thumb.title = t("band.open", { id: p.selected });
      onActivate(thumb, function () { openModal(p, a); });
    }
    var chain = null;
    var lin = p.lineage || [];
    if (lin.length > 1) {
      var items = [h("span", { class: "lab", text: t("band.lineage") + " " })];
      lin.forEach(function (id, i) {
        if (i) items.push(h("span", { class: "arr", text: " → " }));
        items.push(idButton(p, id));
      });
      chain = h("div", { class: "band-chain" }, items);
    }
    return h("section", { class: "band" }, [
      thumb,
      h("div", { class: "band-info" }, [
        h("div", { class: "band-top" }, [
          h("span", { class: "badge sel", text: t("band.selected") }),
          h("b", { class: "mono", text: p.selected }),
          a && revisionDiffers(p, a) ? revisionBadge() : null,
          a ? h("span", { class: "band-title", text: a.title || t("card.untitled") }) : null,
          offButton({ type: "button", class: "small band-unsel", text: t("act.unselect"), onclick: function () { askUnselect(p); } })
        ]),
        a ? h("div", { class: "band-meta", text: [producerLine(a), a.parent ? t("card.parent", { id: a.parent }) : null].filter(Boolean).join(" · ") }) : null,
        chain,
        p.selection_note ? h("div", { class: "band-note", text: p.selection_note }) : null,
        p.superseded && p.superseded.length ? h("div", { class: "band-meta", text: t("band.superseded", { ids: p.superseded.join(", ") }) }) : null
      ])
    ]);
  }

  function idButton(p, id) {
    var a = findAttempt(p, id);
    return h("button", { type: "button", class: "id-btn mono", text: id, disabled: !a, onclick: a ? function () { openModal(p, a); } : null });
  }

  function roundEl(p, r) {
    var open = state.openRounds.has(r.round);
    var atts = r.attempts || [];
    var base = r.round === 0 ? null : r.parent_summary ? t("round.parent", { ids: r.parent_summary }) : t("round.independent");
    var head = h("button", { type: "button", class: "round-head", "aria-expanded": open ? "true" : "false", "data-round": String(r.round) }, [
      h("span", { class: "caret", text: open ? "▾" : "▸" }),
      h("span", { class: "r-no" }, [
        h("span", { class: "r-full", text: roundLabel(r.round, false) }),
        h("span", { class: "r-short", text: roundLabel(r.round, true) })
      ]),
      h("span", { class: "r-n", text: " · " + t("round.count", { n: atts.length }) }),
      base ? h("span", { class: "r-base", text: " · " + base }) : null,
      r.first_request ? h("span", { class: "r-note", text: " · “" + r.first_request + "”", title: r.first_request }) : null
    ]);
    var body;
    if (open) {
      body = h("div", { class: "cards" });
      atts.forEach(function (a) { body.appendChild(card(p, a)); });
    } else {
      body = h("div", { class: "strip" });
      atts.forEach(function (a) { body.appendChild(miniThumb(p, a)); });
    }
    return h("div", { class: "round" + (open ? " open" : " closed") }, [head, body]);
  }

  function stateClasses(p, a) {
    return (isSel(p, a) ? " sel" : "") + (inLin(p, a) && !isSel(p, a) ? " lin" : "") +
      (isSup(p, a) ? " sup" : "") + (failed(a) ? " failed" : "");
  }

  function miniThumb(p, a) {
    var el = imageBox("mini" + stateClasses(p, a), a, a.id, a.id);
    el.setAttribute("tabindex", "0");
    el.setAttribute("role", "button");
    el.title = a.id + " — " + (a.title || t("card.untitled"));
    el.setAttribute("aria-label", t("card.open", { page: p.id, id: a.id }));
    onActivate(el, function (e) { e.stopPropagation(); openModal(p, a); });
    return el;
  }

  function badges(p, a) {
    var b = a.build || {};
    var warns = b.warnings || [], errs = b.errors || [];
    var fb = openFb(a).length;
    return [
      isSel(p, a) ? h("span", { class: "badge sel", text: t("badge.selected") }) : null,
      inLin(p, a) && !isSel(p, a) ? h("span", { class: "badge lin", text: t("badge.lineage") }) : null,
      isSup(p, a) ? h("span", { class: "badge sup", text: t("badge.superseded") }) : null,
      failed(a) ? h("span", { class: "badge bad", text: t("badge.failed") }) : null,
      otherEngine(a) ? h("span", { class: "badge engine", text: t("badge.engine"), title: t("badge.engine.title", { engine: engineText(a) }) }) : null,
      a.status === "pending" ? h("span", { class: "badge pend", text: t("badge.pending") }) : null,
      a.status === "needs-ui" ? h("span", { class: "badge ui", text: t("status.needs-ui") }) : null,
      revisionDiffers(p, a) ? revisionBadge() : null,
      fb ? h("span", { class: "badge fb", text: t("badge.feedback", { n: fb }), title: t("badge.feedback.title", { n: fb }) }) : null,
      errs.length ? h("span", { class: "badge err", text: t("badge.err", { n: errs.length }), title: t("badge.err.title", { list: checkTitle(a, "fail", errs) }) }) : null,
      warns.length ? h("span", { class: "badge warn", text: t("badge.warn", { n: warns.length }), title: t("badge.warn.title", { list: checkTitle(a, "warn", warns) }) }) : null
    ];
  }

  function card(p, a) {
    var thumb = imageBox("thumb", a, a.id, a.status === "pending" ? t("card.pending") : t("card.noImage"));
    var b = a.build || {};
    var foot = [h("span", { text: a.id })];
    if (a.parent) foot.push(h("span", { text: t("card.parent", { id: a.parent }) }));
    if (b.pdf_bytes != null) foot.push(h("span", { text: t("card.pdf", { size: fmtSize(b.pdf_bytes) }) }));
    if (a.created) foot.push(h("span", { text: fmtTime(a.created) }));

    var fbN = openFb(a).length;
    var mini = h("div", { class: "card-mini" }, [
      h("span", { class: "dot " + (failed(a) ? "failed" : a.status || ""), title: statusText(a.status) }),
      h("span", { class: "mini-id", text: a.id }),
      fbN ? h("span", { class: "mini-fb", text: "●" + fbN }) : null,
      isSel(p, a) ? h("span", { class: "mini-mark sel", text: "✓" }) : inLin(p, a) ? h("span", { class: "mini-mark lin", text: "•" }) : null
    ]);
    var tip = [a.id + " — " + (a.title || t("card.untitled")), producerLine(a), statusText(a.status),
      a.parent ? t("card.parent", { id: a.parent }) : null,
      isSel(p, a) ? t("badge.selected") : inLin(p, a) ? t("badge.lineage") : null,
      isSup(p, a) ? t("badge.superseded") : null,
      fbN ? t("badge.feedback.title", { n: fbN }) : null].filter(Boolean).join("\n");

    var acts = h("div", { class: "card-acts" }, [
      isSel(p, a)
        ? h("span", { class: "act-done", text: t("act.selected") })
        : offButton({ type: "button", class: "small", text: t("act.select"), title: t("act.select.title"),
          disabled: failed(a) || a.status === "pending" || a.status === "needs-ui" ? true : null,
          onclick: function (e) { e.stopPropagation(); askSelect(p, a); } }),
      offButton({ type: "button", class: "small", text: t("act.feedback"), title: t("act.feedback.title"),
        onclick: function (e) { e.stopPropagation(); askFeedback(p, a); } })
    ]);

    var pr = a.producer || {};
    var el = h("div", { class: "card" + stateClasses(p, a), tabindex: "0", role: "button", title: tip,
      "aria-label": t("card.open", { page: p.id, id: a.id }) }, [
      thumb,
      mini,
      h("div", { class: "card-body" }, [
        h("div", { class: "card-top" }, [
          h("span", { class: "slot", text: (a.slot || "?").toUpperCase() + (a.variant ? "·" + a.variant : "") }),
          pr.model || pr.agent ? h("span", { class: "chip mono", text: pr.model || pr.agent }) : null,
          pr.effort ? h("span", { class: "chip", text: pr.effort }) : null
        ].concat(badges(p, a), [a.status === "needs-ui" && !failed(a) ? null :
          h("span", { class: "status " + (failed(a) ? "failed" : a.status || ""), text: statusText(failed(a) ? "failed" : a.status) })])),
        h("div", { class: "card-title", text: a.title || t("card.untitled") }),
        a.summary ? h("div", { class: "card-summary", text: a.summary }) : null,
        (b.errors || []).length ? h("div", { class: "card-summary errtext", text: b.errors.map(checkName).join(" · ") }) : null,
        h("div", { class: "card-foot" }, foot),
        acts
      ])
    ]);
    onActivate(el, function () { openModal(p, a); });
    return el;
  }

  /* ---------- navigation ---------- */
  function selectPage(p) {
    var changed = state.pageId !== p.id;
    state.space = isSheet(p) ? "library" : "slides";
    if (state.space === "slides") state.slideId = p.id;
    state.group = pageGroup(p);
    state.pageId = p.id;
    if (changed || !state.openRounds) state.openRounds = defaultOpenRounds(p);
    renderTop();
    renderGroups();
    renderNav();
    renderPage();
    if (changed) window.scrollTo(0, 0);
  }

  function changeSpace(space, updateHash = true) {
    if (!$("#modal").hidden) closeModal();
    state.space = space;
    if (space === "slides") {
      var previous = pages().find(function (page) { return page.id === state.slideId; }) || latestOf(pages());
      if (previous) selectPage(previous);
      else { state.pageId = null; state.group = null; }
    } else {
      state.pageId = null;
      state.group = null;
      state.openRounds = null;
    }
    if (updateHash) writeHash();
    renderAll();
  }

  function applyHash() {
    if (location.hash === "#settings") {
      state.settings = true;
      if (!$("#modal").hidden) closeModal();
      renderAll();
      $("#settings-title").focus();
      return;
    }
    var wasSettings = state.settings;
    state.settings = false;
    var tg = parseHash();
    if (tg) {
      selectPage(tg.page);
      if (tg.attempt) openModal(tg.page, tg.attempt);
      else if (!$("#modal").hidden) closeModal();
      renderAll();
    } else {
      changeSpace(library() && (location.hash === "#library" || startInLibrary()) ? "library" : "slides", false);
    }
    if (wasSettings && $("#modal").hidden) $("#settings-open").focus();
  }

  function renderAll() {
    applyStatic();
    renderTop();
    $("#layout").hidden = state.settings;
    $("#settings").hidden = !state.settings;
    if (state.settings) renderSettings();
    else {
      var p = spacePages().find(function (page) { return page.id === state.pageId; });
      if (!p && state.space === "slides") p = latestOf(pages());
      if (p) {
        if (state.openRounds && p.id === state.pageId) {
          var known = state.knownRounds || [];
          rounds(p).forEach(function (r) {
            if (!known.includes(r.round) && defaultOpenRounds(p).has(r.round)) state.openRounds.add(r.round);
          });
        }
        selectPage(p);
        state.knownRounds = rounds(p).map(function (r) { return r.round; });
      } else {
        state.pageId = null; state.group = null;
        renderGroups(); renderNav(); renderPage();
      }
      if (!$("#modal").hidden) {
        var mp = findPage(state.modalPage);
        var ma = mp && findAttempt(mp, state.modalId);
        if (ma) openModal(mp, ma); else closeModal();
      }
    }
    $("#size").value = document.documentElement.getAttribute("data-thumb");
    setSeg("#sort", "data-sort", state.sort);
    $("#lang").value = lang;
    syncTopHeight();
    document.dispatchEvent(new CustomEvent("pdg:render"));
  }

  /* ---------- size, sort, language ---------- */
  function setSeg(sel, attr, v) {
    Array.prototype.forEach.call($(sel).children, function (b) {
      var on = b.getAttribute(attr) === v;
      b.classList.toggle("on", on);
      b.setAttribute("aria-pressed", on ? "true" : "false");
    });
  }
  function setSize(v, save) {
    if (SIZES.indexOf(v) < 0) v = "150";
    document.documentElement.setAttribute("data-thumb", v);
    $("#size").value = v;
    if (save) store(KEY.size, v);
  }
  function setSort(v, save) {
    if (SORTS.indexOf(v) < 0) v = "desc";
    state.sort = v;
    setSeg("#sort", "data-sort", v);
    if (save) store(KEY.sort, v);
  }
  function setLang(v, save) {
    if (I18N.langs.indexOf(v) < 0) v = "en";
    lang = v;
    if (save) store(KEY.lang, v);
  }

  /* ---------- settings page ---------- */
  function closeSettings() {
    if (state.settingsBack && window.history.state && window.history.state.drafterSettings) {
      history.back();
    } else {
      location.hash = state.settingsBack || (state.space === "library" ? "#library" : "#" + (state.pageId || ""));
    }
  }

  function settingSection(label, rows) {
    return h("section", { class: "settings-section" }, [
      h("h3", { text: t(label) }), h("div", { class: "settings-grid" }, rows)
    ]);
  }

  function configInstruction(key, value) {
    var raw = typeof value === "string" ? value : JSON.stringify(value);
    var args = key + (raw.startsWith("-") ? " -- " : " ") + sq(raw);
    var line = "pdf-drafter: config set " + args;
    var dc = drafterCmd();
    if (!dc) return line;
    return line + "\ncd " + dq(ws().root) + " && " + dc + " config set " + args;
  }

  function settingInput(tag, attrs, key, value, read) {
    var input = h(tag, attrs);
    input.value = value == null ? "" : value;
    input.addEventListener("input", function () {
      state.settingsDraft = state.settingsDraft || {};
      state.settingsDraft[key] = read(input);
    });
    return input;
  }

  function renderSettings() {
    var form = $("#settings-form");
    var original = (D && D.settings) || {};
    var draft = state.settingsDraft || {};
    var current = function (key, fallback) { return key in draft ? draft[key] : (original[key] ?? fallback); };

    function field(key, label, control, get) {
      return h("div", { class: "setting-row" + (isLive() ? "" : " read-only") }, [
        h("label", { for: control.id, text: t(label) }),
        h("div", { class: "setting-value" }, [control, isLive() ? null : offButton({
          type: "button", text: t("settings.copy"), "aria-label": t("settings.copyField", { label: t(label) }),
          onclick: function () { copyInstruction(configInstruction(key, get())); }
        })])
      ]);
    }
    function select(key, label, choices, fallback, typed) {
      var id = "setting-" + key;
      var el = h("select", { id: id }, choices.map(function (choice) {
        return h("option", { value: choice[0], text: choice[1] });
      }));
      el.value = String(current(key, fallback));
      var get = typeof typed === "function" ? function () { return typed(el.value); }
        : function () { return typed ? el.value === "true" : el.value; };
      el.addEventListener("change", function () {
        state.settingsDraft = state.settingsDraft || {};
        state.settingsDraft[key] = get();
      });
      return field(key, label, el, get);
    }
    var rounds = current("round_defaults", {});
    var slots = h("input", { id: "settings-slots", type: "number", min: 1, max: 26, step: 1,
      placeholder: "1–26", inputmode: "numeric" });
    slots.value = rounds.slots || "";
    var producers = h("div", { class: "settings-producers" });
    var roles = Object.assign({}, rounds.producers || {});
    function roundValue() {
      var value = {};
      if (slots.value) value.slots = Number(slots.value);
      if (Object.keys(roles).length) value.producers = roles;
      return value;
    }
    function changeRounds() {
      state.settingsDraft = state.settingsDraft || {};
      state.settingsDraft.round_defaults = roundValue();
    }
    function producerInputs() {
      var last = Object.keys(roles).reduce(function (index, name) { return Math.max(index, name.charCodeAt(0) - 96); }, 0);
      var count = Math.max(1, Math.min(26, Number(slots.value) || 0), last);
      producers.replaceChildren();
      for (var index = 0; index < count; index++) {
        const name = String.fromCharCode(97 + index);
        var id = "setting-slot-" + name;
        var text = h("input", { id: id, type: "text", value: roles[name] || "" });
        text.addEventListener("input", function (e) {
          if (e.target.value.trim()) roles[name] = e.target.value;
          else delete roles[name];
          changeRounds();
        });
        producers.appendChild(h("div", { class: "settings-producer" }, [
          h("label", { for: id, text: t("settings.producer", { slot: name.toUpperCase() }) }), text
        ]));
      }
    }
    producerInputs();
    slots.addEventListener("change", function () { changeRounds(); producerInputs(); });
    var agent = settingInput("input", { id: "settings-ui-agent", type: "text" }, "ui_agent",
      current("ui_agent", ""), function (el) { return el.value; });
    var work = [
      select("gallery_mode", "settings.gallery", [["live", t("settings.live")], ["file", t("settings.file")]], "live"),
      field("round_defaults", "settings.slots", slots, roundValue),
      h("div", { class: "settings-wide" }, [producers]),
      field("ui_agent", "settings.uiAgent", agent, function () { return agent.value; })
    ];
    var themes = (library() || {}).themes || [];
    var lib = [];
    if (themes.length) lib.push(select("library.default_theme", "settings.theme",
      themes.map(function (theme) { return [theme, theme]; }), (library() || {}).default_theme));
    if (shared() && shared().kind === "pinned") lib.push(select("library.record_usage", "settings.recordUsage",
      [["true", t("settings.on")], ["false", t("settings.off")]], true, function (v) { return v === "true"; }));
    lib.push(select("checks.library", "settings.check", [["warn", t("settings.warn")], ["off", t("settings.off")]], "warn"));
    lib.push(select("checks.type3_fonts", "settings.type3",
      [["true", t("settings.on")], ["false", t("settings.off")], ["allow-outlines", t("settings.allowOutlines")]],
      true, function (v) { return v === "true" ? true : v === "false" ? false : v; }));
    lib.push(select("ui_visual_review", "settings.uiReview",
      [["false", t("settings.off")], ["true", t("settings.on")]], false, true));
    var review = [select("visual_review", "settings.reviewBy",
      [["user", t("settings.user")], ["agent", t("settings.agent")]], "user")];
    var refs = (D && D.references) || [];
    var info = [["settings.title", ws().title], ["settings.size", size().w + " × " + size().h + " px"],
      ["settings.root", ws().root], ["settings.version", D && D.tool_version],
      ["settings.refs", refs.map(function (ref) { return ref.name; }).join(", ")],
      ["settings.themes", themes.join(", ")]];
    var nodes = [settingSection("settings.work", work)];
    nodes.push(settingSection("spaces.library", lib));
    nodes.push(settingSection("settings.review", review));
    nodes.push(settingSection("settings.info", info.map(function (item) {
      return h("div", { class: "setting-row" }, [h("span", { class: "setting-info-label", text: t(item[0]) }),
        h("span", { class: "setting-info-value", text: item[1] || "—" })]);
    })));
    if (isLive()) nodes.push(h("button", { class: "primary", id: "settings-save", type: "submit", text: t("settings.save") }));
    else nodes.unshift(h("p", { class: "settings-file-note", text: t("settings.fileNote") }));
    form.replaceChildren.apply(form, nodes);
  }

  function saveSettings(e) {
    e.preventDefault();
    if (!isLive()) return;
    if (stale) { toast(t("stale.blocked")); return; }
    var original = (D && D.settings) || {};
    var draft = state.settingsDraft || {};
    var changes = {};
    Object.keys(draft).forEach(function (key) {
      if (JSON.stringify(draft[key]) !== JSON.stringify(original[key])) changes[key] = draft[key];
    });
    if (!Object.keys(changes).length) return;
    var button = $("#settings-save");
    button.disabled = true;
    api("/api/settings", changes).then(function (result) {
      if (!result || !result.ok) { toast(t("toast.error", { msg: errText(result) })); return; }
      state.settingsDraft = {};
      toast(t("toast.saved"));
      return refreshData();
    }).catch(function (err) { toast(t("toast.error", { msg: errText(err) })); })
      .finally(function () { button.disabled = false; });
  }

  /* ---------- viewer ---------- */
  function openModal(p, a) {
    var wasOpen = !$("#modal").hidden;
    if (state.modalPage !== p.id || state.modalId !== a.id) {
      state.currentStyle = false;
      state.previewTheme = "";
    }
    state.modalPage = p.id;
    state.list = flat(p);
    state.idx = state.list.indexOf(a);
    if (state.idx < 0) { state.list = allAttempts(p); state.idx = state.list.indexOf(a); }
    $("#m-body").replaceChildren();
    $("#modal").hidden = false;
    if (!wasOpen) document.body.style.overflow = "hidden";
    show();
  }

  function closeModal() {
    $("#modal").hidden = true;
    $("#m-body").replaceChildren();
    $("#m-foot").replaceChildren();
    $("#m-foot").removeAttribute("data-draft");
    resetFoot();
    document.body.style.overflow = "";
    state.modalId = null;
    state.modalPage = null;
    writeHash();
  }

  function relButton(p, id) {
    var a = findAttempt(p, id);
    var label = id + (a && isSel(p, a) ? " ✓" : "");
    return h("button", { type: "button", class: "id-btn mono", text: label, disabled: !a, "data-goto": a ? id : null });
  }

  function show() {
    var a = state.list[state.idx];
    var p = findPage(state.modalPage);
    if (!a || !p) return;
    state.modalId = a.id;
    writeHash();
    var view = state.view;
    if (!available(a, view)) {
      var alt = VIEWS.filter(function (v) { return available(a, v); })[0];
      if (alt) view = alt;
    }
    var template = isSheet(p) ? templateLabel(p, a) : "";
    $("#m-title").textContent = p.id + " · " + a.id + " — " +
      [template, a.title === template ? "" : a.title || t("card.untitled")].filter(Boolean).join(" — ");
    var r = roundOf(p, a);
    var atts = r ? r.attempts || [] : [];
    var pos = r ? t("viewer.pos", { round: roundLabel(r.round, true), i: atts.indexOf(a) + 1, n: atts.length, j: state.idx + 1, m: state.list.length })
      : (state.idx + 1) + " / " + state.list.length;
    var b = a.build || {};
    $("#m-sub").textContent = [producerLine(a), statusText(failed(a) ? "failed" : a.status),
      b.pdf_bytes != null ? t("card.pdf", { size: fmtSize(b.pdf_bytes) }) : null, pos,
      isSel(p, a) ? t("badge.selected") : inLin(p, a) ? t("badge.lineage") : null,
      isSup(p, a) ? t("badge.superseded") : null,
      revisionDiffers(p, a) ? t("library.differs") : null,
      otherEngine(a) ? t("badge.engine") : null,
      engineText(a) || null].filter(Boolean).join(" · ");

    var rel = $("#m-rel");
    rel.replaceChildren();
    rel.appendChild(h("span", { class: "lab", text: t("viewer.parent") + " " }));
    rel.appendChild(a.parent ? relButton(p, a.parent) : h("span", { class: "none", text: t("viewer.none") }));
    rel.appendChild(h("span", { class: "lab", text: "  " + t("viewer.children") + " " }));
    var kids = a.children || [];
    if (kids.length) kids.forEach(function (id) { rel.appendChild(relButton(p, id)); });
    else rel.appendChild(h("span", { class: "none", text: t("viewer.none") }));
    if ((a.refs || []).length) {
      rel.appendChild(h("span", { class: "lab", text: "  " + t("viewer.refs") + " " }));
      a.refs.forEach(function (id) { rel.appendChild(relButton(p, id)); });
    }

    $("#m-prev").disabled = state.idx <= 0;
    $("#m-next").disabled = state.idx >= state.list.length - 1;

    Array.prototype.forEach.call($("#m-tabs").children, function (btn) {
      var v = btn.getAttribute("data-view");
      btn.disabled = !available(a, v);
      btn.classList.toggle("on", v === view);
      btn.setAttribute("aria-selected", v === view ? "true" : "false");
    });

    var pdf = $("#m-pdf");
    if (files(a).pdf) { pdf.href = files(a).pdf; pdf.removeAttribute("aria-disabled"); }
    else { pdf.removeAttribute("href"); pdf.setAttribute("aria-disabled", "true"); }

    var switchStyle = $("#m-current"), themeSelect = $("#m-theme");
    switchStyle.hidden = view !== "html" || !files(a).standalone || !files(a).html;
    switchStyle.textContent = t(state.currentStyle ? "viewer.builtStyle" : "viewer.currentStyle");
    switchStyle.title = t(state.currentStyle ? "viewer.builtStyle.tip" : "viewer.currentStyle.tip");
    switchStyle.setAttribute("aria-pressed", state.currentStyle ? "true" : "false");
    var themes = (library() || {}).themes || [];
    themeSelect.hidden = view !== "html" || !isSheet(p) || pageGroup(p) === "thm" || themes.length < 2;
    themeSelect.replaceChildren.apply(themeSelect, [h("option", { value: "", text: t("library.previewTheme") })]
      .concat(themes.map(function (theme) { return h("option", { value: theme, text: theme }); })));
    themeSelect.value = state.previewTheme;
    renderBody(a, view);
    renderFoot(p, a);
    fitHtml(); // the foot's height depends on the draft and sets the room left for the page
  }

  function renderBody(a, view) {
    var body = $("#m-body");
    body.replaceChildren();
    if (!available(a, view)) {
      body.appendChild(ph(a.status === "pending" ? t("viewer.pending") : t("viewer.noFile")));
      return;
    }
    if (view === "image") {
      body.appendChild(h("img", { class: "png-view", src: bust(hdImage(a)), alt: a.id }));
    } else if (view === "html") {
      var sz = size();
      var source = state.currentStyle ? files(a).html : files(a).standalone || files(a).html;
      if (state.previewTheme && source) source += "?theme=" + encodeURIComponent(state.previewTheme);
      var frame = h("iframe", { src: source, title: a.id + " HTML", style: "width:" + sz.w + "px;height:" + sz.h + "px" });
      body.appendChild(h("div", { class: "html-stage" }, [frame]));
      fitHtml();
    } else {
      var b = a.build || {};
      var box = h("div", { class: "report-wrap" });
      var info = [];
      if (a.build) {
        info.push(h("div", { class: "build-line " + (b.ok === false ? "bad" : "ok"), text: b.ok === false ? t("viewer.buildFail") : t("viewer.buildOk") }));
        if ((b.errors || []).length) info.push(h("div", { class: "build-list bad", text: t("viewer.errors") + ": " + b.errors.map(checkName).join(", ") }));
        if ((b.warnings || []).length) info.push(h("div", { class: "build-list warn", text: t("viewer.warnings") + ": " + b.warnings.map(checkName).join(", ") }));
      }
      if (files(a).report) info.push(h("a", { class: "report-link", href: files(a).report, target: "_blank", rel: "noopener", text: t("viewer.reportLink") }));
      if (info.length) box.appendChild(h("div", { class: "build-box" }, info));
      box.appendChild(h("pre", { class: "report-view", text: a.report_text != null ? a.report_text : t("viewer.noReport") }));
      body.appendChild(box);
    }
  }

  /* ---------- the foot grows as it is scrolled: scrolling down takes height from the page above until
     the page is at half size; scrolling up from the top of the foot gives it back ---------- */
  var grow = { by: 0, base: 0, max: 0 };

  function resetFoot() {
    var foot = $("#m-foot");
    grow.by = 0;
    foot.style.height = foot.style.maxHeight = "";
  }

  // dy > 0 is a scroll down. Returns true when the scroll went into resizing, not into the content.
  function resizeFoot(dy) {
    var foot = $("#m-foot"), body = $("#m-body");
    if (dy > 0) {
      if (!grow.by) {
        var sz = size(), room = body.clientHeight;
        grow.base = foot.offsetHeight;
        grow.max = room - Math.min(room, body.clientWidth * sz.h / sz.w) / 2;
      }
      var d = Math.min(dy, grow.max - grow.by);
      if (d <= 0) return false;
      grow.by += d;
    } else {
      if (!dy || !grow.by || foot.scrollTop > 0) return false;
      grow.by = Math.max(0, grow.by + dy);
    }
    if (grow.by) foot.style.height = foot.style.maxHeight = (grow.base + grow.by) + "px";
    else resetFoot();
    fitHtml();
    return true;
  }

  function bindFootResize() {
    var foot = $("#m-foot"), lastY = null;
    foot.addEventListener("wheel", function (e) {
      if (e.ctrlKey) return; // pinch zoom
      if (resizeFoot(e.deltaMode === 1 ? e.deltaY * 16 : e.deltaY)) e.preventDefault();
    }, { passive: false });
    foot.addEventListener("touchstart", function (e) { lastY = e.touches[0].clientY; }, { passive: true });
    foot.addEventListener("touchmove", function (e) {
      var y = e.touches[0].clientY;
      if (lastY != null && resizeFoot(lastY - y)) e.preventDefault();
      lastY = y;
    }, { passive: false });
  }

  /* ---------- "About this draft": what it is, who made it, and what its checks found ---------- */
  function aboutBox(p, a) {
    var rows = [];
    function row(label, value) {
      if (!value) return;
      rows.push(h("dt", { text: t(label) }), h("dd", { text: value }));
    }
    row("about.page", p.id + (p.title ? " — " + p.title : ""));
    row("about.draft", a.id + " — " + (a.title || t("card.untitled")));
    row("about.summary", a.summary);
    var res = a.resolved_producer;
    row("about.assigned", a.assigned_producer);
    if (res) row("about.resolved", res.ok ? res.model_id + " · " + t("about.effort", { effort: res.effort })
      : t("about.unresolved", { reason: res.note }));
    row("about.producer", producerLine(a));
    row("about.theme", a.theme);
    row("about.parent", a.parent);
    row("about.library", a.library_rev);
    return h("div", { class: "foot-about" }, [
      h("div", { class: "foot-h", text: t("about.title") }),
      h("dl", { class: "about-list" }, rows),
      h("div", { class: "foot-h", text: t("about.checks") })
    ].concat(checkResults(a)));
  }

  var CHECK_ICON = { fail: "✕", warn: "⚠", info: "ℹ" };
  function checkResults(a) {
    if (!a.build) return [h("div", { class: "check-none", text: t("about.notBuilt") })];
    var list = buildChecks(a);
    var order = { fail: 0, warn: 1, info: 2 };
    list = list.slice().sort(function (x, y) { return order[x.status] - order[y.status]; });
    var out = [];
    if (!list.some(function (c) { return c.status !== "info"; })) {
      var summary = list.length ? "about.noWarningsOrErrors" : "about.allPassed";
      out.push(h("div", { class: "check-ok", text: "✓ " + t(summary) }));
    }
    if (list.length) out.push(h("ul", { class: "check-list" }, list.map(checkRow)));
    return out;
  }

  function checkRow(c) {
    var key = "check." + c.name + ".desc", desc = t(key);
    var items = c.items || [];
    return h("li", { class: "check " + c.status }, [
      h("div", { class: "check-head" }, [
        h("span", { class: "check-icon", "aria-hidden": "true", text: CHECK_ICON[c.status] || "⚠" }),
        h("span", { class: "check-name", text: checkName(c.name) }),
        h("span", { class: "check-status", text: tVal("check.status.", c.reference ? "reference" : c.status, "") })
      ]),
      desc === key ? null : h("div", { class: "check-desc", text: desc }),
      c.message ? h("div", { class: "check-msg", text: c.message }) : null,
      items.length ? h("details", { class: "check-items" }, [
        h("summary", { text: t("about.details", { n: items.length + (c.more || 0) }) }),
        h("ul", null, items.map(function (i) { return h("li", { text: i }); })),
        c.more ? h("div", { class: "check-more", text: t("about.more", { n: c.more }) }) : null
      ]) : null
    ]);
  }

  function renderFoot(p, a) {
    var foot = $("#m-foot");
    var key = p.id + "/" + a.id, moved = foot.getAttribute("data-draft") !== key;
    foot.replaceChildren();
    foot.setAttribute("data-draft", key);
    // feedback
    var list = h("ul", { class: "fb-list" });
    var fbs = a.feedback || [];
    if (!fbs.length) list.appendChild(h("li", { class: "fb-empty", text: t("viewer.noFeedback") }));
    fbs.forEach(function (f) {
      list.appendChild(h("li", { class: "fb-item " + (f.status || "") }, [
        h("span", { class: "fb-st", text: tVal("fb.", f.status, t("fb.open")) }),
        h("span", { class: "fb-text", text: f.text }),
        h("span", { class: "fb-at", text: (f.id ? f.id + " · " : "") + fmtTime(f.at) }),
        f.status === "open" ? offButton({ type: "button", class: "small", text: t("act.dismiss"),
          onclick: function () { act("dismiss", { id: f.id }); } }) : null
      ]));
    });
    var ta = h("textarea", { id: "fb-text", rows: "2", placeholder: t("viewer.feedbackPh"), "aria-label": t("viewer.feedbackPh") });
    // the text field stays usable in file mode: its text goes into the copied sentence
    var add = offButton({ type: "button", class: "small", text: t("act.add"), onclick: function () {
      var v = ta.value.trim();
      if (!v) { toast(t("toast.empty")); ta.focus(); return; }
      if (isLive() && stale) { toast(t("stale.blocked")); return; }
      act("feedback", { page: p.id, attempt: a.id, text: v });
      if (isLive()) ta.value = "";
    } });
    var fbBox = h("div", { class: "foot-fb" }, [
      h("div", { class: "foot-h", text: t("viewer.feedback") }), list,
      h("div", { class: "fb-add" }, [ta, add])
    ]);
    // selection
    var selBox;
    if (isSel(p, a)) {
      selBox = h("div", { class: "foot-sel" }, [
        h("div", { class: "foot-h", text: t("viewer.selection") }),
        h("span", { class: "badge sel", text: t("act.selected") }),
        p.selection_note ? h("div", { class: "band-note", text: t("viewer.selectedNote", { note: p.selection_note }) }) : null,
        offButton({ type: "button", class: "small", text: t("act.unselect"), onclick: function () { askUnselect(p); } })
      ]);
    } else {
      var note = h("input", { type: "text", id: "sel-note", placeholder: t("viewer.notePh"), "aria-label": t("viewer.notePh") });
      selBox = h("div", { class: "foot-sel" }, [
        h("div", { class: "foot-h", text: t("viewer.selection") }),
        note,
        offButton({ type: "button", class: "primary", text: t("act.select"), title: t("act.select.title"),
          disabled: failed(a) || a.status === "pending" || a.status === "needs-ui" ? true : null,
          onclick: function () { askSelect(p, a, note.value.trim()); } })
      ]);
    }
    foot.appendChild(fbBox);
    foot.appendChild(aboutBox(p, a));
    foot.appendChild(selBox);
    if (moved) { resetFoot(); foot.scrollTop = 0; }
  }

  function fitHtml() {
    var stage = $("#m-body .html-stage");
    if (!stage) return;
    var frame = stage.querySelector("iframe");
    var sz = size();
    var w = stage.clientWidth, hgt = stage.clientHeight;
    var s = Math.min(w / sz.w, hgt / sz.h);
    frame.style.transform = "scale(" + s + ")";
    frame.style.left = Math.max(0, (w - sz.w * s) / 2) + "px";
    frame.style.top = Math.max(0, (hgt - sz.h * s) / 2) + "px";
  }

  function move(d) {
    var n = state.idx + d;
    if (n < 0 || n >= state.list.length) return;
    state.idx = n;
    show();
  }
  // ↑/↓: previous/next round in display order, always to that round's first draft (no memory).
  function moveRound(d) {
    var p = findPage(state.modalPage), a = state.list[state.idx];
    if (!p || !a) return;
    var rs = orderedRounds(p).filter(function (r) { return (r.attempts || []).length; });
    var i = -1;
    rs.forEach(function (r, k) { if ((r.attempts || []).indexOf(a) >= 0) i = k; });
    if (i < 0) return;
    var r = rs[i + d];
    if (r) goto(r.attempts[0].id);
  }
  function goto(id) {
    var n = -1;
    state.list.forEach(function (a, i) { if (a.id === id) n = i; });
    if (n < 0) return;
    state.idx = n;
    show();
  }

  // the sidebar sticks under the top bar, whose height changes when it wraps
  function syncTopHeight() {
    var top = $("#top");
    if (top) document.documentElement.style.setProperty("--top-h", top.offsetHeight + "px");
  }

  /* ---------- start ---------- */
  function boot() {
    D = window.DRAFTER || null;
    token = readToken();
    setSize(load(KEY.size) || "150", false);
    setSort(load(KEY.sort) || "desc", false);
    setLang(load(KEY.lang) || ws().lang || "en", false);

    $("#spaces").addEventListener("click", function (e) {
      var b = e.target.closest("[data-space]");
      if (b) changeSpace(b.dataset.space);
    });
    $("#settings-open").addEventListener("click", function () {
      state.settingsBack = location.hash;
      state.settingsDraft = {};
      history.pushState({ drafterSettings: true }, "", "#settings");
      applyHash();
    });
    $("#settings-close").addEventListener("click", closeSettings);
    $("#settings-form").addEventListener("submit", saveSettings);
    $("#m-current").addEventListener("click", function () {
      state.currentStyle = !state.currentStyle;
      if (!state.currentStyle) state.previewTheme = "";
      show();
    });
    $("#m-theme").addEventListener("change", function (e) {
      state.previewTheme = e.target.value;
      state.currentStyle = !!state.previewTheme;
      show();
      $("#m-theme").focus();
    });
    $("#groups").addEventListener("click", function (e) {
      var b = e.target.closest("[data-group]");
      if (!b) return;
      var g = b.getAttribute("data-group");
      if (g === state.group) return;
      var p = latestOf(groupPages(g));
      if (p) { selectPage(p); writeHash(); }
    });
    $("#nav").addEventListener("click", function (e) {
      var b = e.target.closest("[data-page]");
      if (!b) return;
      var p = findPage(b.getAttribute("data-page"));
      if (p) { selectPage(p); writeHash(); }
    });
    $("#page").addEventListener("click", function (e) {
      var head = e.target.closest(".round-head");
      if (head) {
        var n = Number(head.getAttribute("data-round"));
        if (state.openRounds.has(n)) state.openRounds.delete(n); else state.openRounds.add(n);
        renderPage();
        return;
      }
      var tog = e.target.closest("#toggle-past");
      if (tog) {
        var p = findPage(state.pageId);
        state.openRounds = tog.getAttribute("data-all") === "1" ? defaultOpenRounds(p) : new Set(rounds(p).map(function (r) { return r.round; }));
        renderPage();
      }
    });
    $("#size").addEventListener("change", function (e) { setSize(e.target.value, true); });
    $("#sort").addEventListener("click", function (e) {
      var b = e.target.closest("[data-sort]");
      if (!b || b.getAttribute("data-sort") === state.sort) return;
      setSort(b.getAttribute("data-sort"), true);
      renderPage();
      if (!$("#modal").hidden) { var mp = findPage(state.modalPage), ma = mp && findAttempt(mp, state.modalId); if (ma) openModal(mp, ma); }
    });
    $("#lang").addEventListener("change", function (e) {
      if (e.target.value === lang) return;
      setLang(e.target.value, true);
      renderAll();
    });
    $("#m-prev").addEventListener("click", function () { move(-1); });
    $("#m-next").addEventListener("click", function () { move(1); });
    $("#m-rel").addEventListener("click", function (e) {
      var b = e.target.closest("[data-goto]");
      if (b) goto(b.getAttribute("data-goto"));
    });
    document.querySelectorAll("[data-close]").forEach(function (b) { b.addEventListener("click", closeModal); });
    $("#m-tabs").addEventListener("click", function (e) {
      var b = e.target.closest("[data-view]");
      if (b && !b.disabled) { state.view = b.getAttribute("data-view"); show(); }
    });
    $("#dlg-form").addEventListener("submit", function (e) {
      e.preventDefault();
      var cb = dlgCb;
      if (!cb || cb($("#dlg-text").value) !== false) closeDialog();
    });
    document.querySelectorAll("[data-dlg-cancel]").forEach(function (b) { b.addEventListener("click", closeDialog); });
    $("#toast").addEventListener("click", function () { $("#toast").hidden = true; });
    $("#export-btn").addEventListener("click", function () { doExport("pdf"); });
    $("#export-more").addEventListener("click", function (e) {
      e.stopPropagation();
      if (exportMenuOpen()) closeExportMenu(); else openExportMenu();
    });
    $("#export-menu").addEventListener("click", function (e) {
      var b = e.target.closest("[data-export]");
      if (b) doExport(b.getAttribute("data-export"));
    });
    $("#export-menu").addEventListener("keydown", function (e) {
      var items = Array.prototype.slice.call($("#export-menu").querySelectorAll("[role=menuitem]"));
      var i = items.indexOf(document.activeElement);
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault(); e.stopPropagation();
        var n = (i + (e.key === "ArrowDown" ? 1 : -1) + items.length) % items.length;
        items[n].focus();
      } else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closeExportMenu(true); }
      else if (e.key === "Tab") closeExportMenu();
    });
    document.addEventListener("click", function (e) {
      if (exportMenuOpen() && !e.target.closest("#export-box")) closeExportMenu();
    });

    document.addEventListener("keydown", function (e) {
      if (dialogOpen()) {
        if (e.key === "Escape") { e.preventDefault(); closeDialog(); }
        return;
      }
      if (state.lightbox) {
        if (e.key === "Escape") { e.preventDefault(); closeLightbox(); }
        return;
      }
      if (state.settings && e.key === "Escape") { e.preventDefault(); closeSettings(); return; }
      if ($("#modal").hidden) return;
      if (isField(e.target)) {
        if (e.key === "Escape") e.target.blur();
        return;
      }
      if (e.key === "Escape") closeModal();
      else if (e.key === "ArrowLeft") { e.preventDefault(); move(-1); }
      else if (e.key === "ArrowRight") { e.preventDefault(); move(1); }
      else if (e.key === "ArrowUp") { e.preventDefault(); moveRound(-1); }
      else if (e.key === "ArrowDown") { e.preventDefault(); moveRound(1); }
    });
    window.addEventListener("hashchange", applyHash);
    bindTips();
    if (isLive()) {
      window.addEventListener("focus", checkServer);
      document.addEventListener("visibilitychange", function () { if (!document.hidden) checkServer(); });
    }
    bindFootResize();
    window.addEventListener("resize", function () { resetFoot(); fitHtml(); syncTopHeight(); });
    syncTopHeight();

    applyHash();
    if (!location.hash) writeHash();
    if (isLive()) refreshData().then(checkServer);
  }

  // public surface for present.js
  window.PDG = {
    data: function () { return D; },
    t: t,
    bust: bust,
    findPage: findPage,
    findAttempt: findAttempt,
    pageGroup: pageGroup,
    isField: isField,
    load: load,
    store: store,
    modalOpen: function () { return !$("#modal").hidden; },
    hdImage: hdImage,
    dialogOpen: dialogOpen
  };

  function start() {
    if (window.DRAFTER) { boot(); return; }
    // Development: no data.js next to index.html → try the bundled sample.
    var s = document.createElement("script");
    s.src = "dev/sample-data.js";
    s.onload = function () { sample = !!window.DRAFTER; boot(); };
    s.onerror = function () { boot(); };
    document.head.appendChild(s);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
