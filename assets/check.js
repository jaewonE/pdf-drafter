// pdf-drafter DOM check. Injected by the renderer (render.py, CDP) after fonts and images are ready.
// Do not link this file from a page; the build injects it.
// Defines window.__drafterCheck(opts) -> Promise<result>
//   opts:   {width, height, min_font_px}
//   result: {overflow: [], min_font: [], blur: [], scroll: {w, h}, text_chars, resources: [],
//            page_count, counts}
(function () {
  var LIMIT = 50;

  function describe(el) {
    if (!el || el.nodeType !== 1) return "";
    var s = el.tagName.toLowerCase();
    if (el.id) s += "#" + el.id;
    var cls = typeof el.className === "string" ? el.className : (el.className && el.className.baseVal) || "";
    cls = cls.trim().split(/\s+/).filter(Boolean).slice(0, 3);
    if (cls.length) s += "." + cls.join(".");
    return s;
  }

  function path(el) {
    var parts = [];
    var cur = el;
    while (cur && cur.nodeType === 1 && parts.length < 4) {
      parts.unshift(describe(cur));
      if (cur.id || cur.classList.contains("page")) break;
      cur = cur.parentElement;
    }
    return parts.join(" > ");
  }

  function visible(el) {
    for (var cur = el; cur && cur.nodeType === 1; cur = cur.parentElement) {
      var cs = getComputedStyle(cur);
      if (cs.display === "none" || cs.visibility === "hidden" || cs.visibility === "collapse") return false;
      if (parseFloat(cs.opacity) === 0) return false;
    }
    return true;
  }

  function round1(x) { return Math.round(x * 10) / 10; }

  // Effective scale for SVG content (viewBox scaling changes rendered glyph size).
  function svgScale(el) {
    if (!el.getScreenCTM) return 1;
    var m = el.getScreenCTM();
    if (!m) return 1;
    return Math.sqrt(Math.abs(m.a * m.d - m.b * m.c)) || 1;
  }

  function blurOf(value) {
    // box-shadow / text-shadow: "rgba(...) 0px 2px 8px 0px, ..." -> any blur radius > 0
    if (!value || value === "none") return 0;
    var max = 0;
    value.replace(/rgba?\([^)]*\)/g, "").split(",").forEach(function (part) {
      var nums = (part.match(/-?[\d.]+px/g) || []).map(parseFloat);
      if (nums.length >= 3 && nums[2] > max) max = nums[2];
    });
    return max;
  }

  window.__drafterCheck = async function (opts) {
    opts = opts || {};
    var W = opts.width || window.innerWidth;
    var H = opts.height || window.innerHeight;
    var minFont = opts.min_font_px || 0;
    var res = { overflow: [], min_font: [], blur: [], resources: [] };
    var counts = { overflow: 0, min_font: 0, blur: 0 };

    var pages = Array.prototype.slice.call(document.querySelectorAll(".page"));
    if (opts.library_sheet) pages = pages.filter(function (page) {
      return !page.parentElement.closest(".page");
    });
    res.page_count = pages.length;
    var roots = pages.length ? pages : [document.body];

    // overflow: elements outside the page box, clipped scroll overflow, document larger than W x H
    var de = document.documentElement;
    res.scroll = { w: Math.max(de.scrollWidth, document.body ? document.body.scrollWidth : 0),
                   h: Math.max(de.scrollHeight, document.body ? document.body.scrollHeight : 0) };
    if (res.scroll.w > W + 1 || res.scroll.h > H + 1) {
      counts.overflow++;
      res.overflow.push({ selector: "document", kind: "scroll", detail: res.scroll.w + "x" + res.scroll.h + " > " + W + "x" + H });
    }
    roots.forEach(function (root) {
      var r = root === document.body ? { left: 0, top: 0, right: W, bottom: H } : root.getBoundingClientRect();
      if (root !== document.body && (r.right > W + 1 || r.bottom > H + 1 || r.left < -1 || r.top < -1)) {
        counts.overflow++;
        res.overflow.push({ selector: path(root), kind: "page", detail: "page box " + round1(r.width) + "x" + round1(r.height) + " exceeds " + W + "x" + H });
      }
      root.querySelectorAll("*").forEach(function (el) {
        if (el.closest("svg") && el.tagName.toLowerCase() !== "svg") return;
        var tag = el.tagName.toLowerCase();
        if (tag === "script" || tag === "style" || tag === "template") return;
        var b = el.getBoundingClientRect();
        if (!b.width && !b.height) return;
        var out = b.left < r.left - 1 || b.right > r.right + 1 || b.top < r.top - 1 || b.bottom > r.bottom + 1;
        var cs = getComputedStyle(el);
        var clip = cs.overflow !== "visible" && cs.display !== "inline" &&
                   (el.scrollHeight > el.clientHeight + 2 || el.scrollWidth > el.clientWidth + 2);
        if ((out || clip) && visible(el)) {
          counts.overflow++;
          if (res.overflow.length < LIMIT) {
            res.overflow.push({ selector: path(el), kind: out ? "outside" : "clipped",
              detail: out ? ("box " + round1(b.left) + "," + round1(b.top) + " " + round1(b.width) + "x" + round1(b.height))
                          : ("scroll " + el.scrollWidth + "x" + el.scrollHeight + " > " + el.clientWidth + "x" + el.clientHeight) });
          }
        }
      });
    });

    // min_font: visible text nodes with computed (and SVG-scaled) font size below the limit
    var seen = new Set();
    var walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    var textChars = 0;
    for (var node = walker.nextNode(); node; node = walker.nextNode()) {
      var text = node.nodeValue.replace(/\s+/g, " ").trim();
      if (!text) continue;
      var el = node.parentElement;
      if (!el) continue;
      var tag = el.tagName.toLowerCase();
      if (tag === "script" || tag === "style" || tag === "title" || tag === "noscript") continue;
      if (!visible(el)) continue;
      textChars += text.length;
      if (!minFont || seen.has(el)) continue;
      seen.add(el);
      var px = parseFloat(getComputedStyle(el).fontSize);
      if (el.closest("svg")) px = px * svgScale(el);
      if (px < minFont - 0.05) {
        counts.min_font++;
        if (res.min_font.length < LIMIT) {
          res.min_font.push({ selector: path(el), px: round1(px), text: text.slice(0, 40) });
        }
      }
    }
    res.text_chars = textChars;

    // blur_effects: blurred shadows, filter, backdrop-filter
    document.querySelectorAll("*").forEach(function (el) {
      var cs = getComputedStyle(el);
      var found = [];
      var bs = blurOf(cs.boxShadow);
      if (bs > 0) found.push("box-shadow blur " + bs + "px");
      var ts = blurOf(cs.textShadow);
      if (ts > 0) found.push("text-shadow blur " + ts + "px");
      if (cs.filter && cs.filter !== "none") found.push("filter: " + cs.filter);
      var bf = cs.backdropFilter || cs.webkitBackdropFilter;
      if (bf && bf !== "none") found.push("backdrop-filter: " + bf);
      if (found.length) {
        counts.blur++;
        if (res.blur.length < LIMIT) res.blur.push({ selector: path(el), detail: found.join("; ") });
      }
    });

    // runtime resources that resolved to external URLs (they are blocked by the renderer)
    var urls = new Set();
    function note(u) {
      if (!u) return;
      try {
        var x = new URL(u, location.href);
        if (/^(https?|wss?):$/.test(x.protocol)) urls.add(x.href);
      } catch (e) {}
    }
    document.querySelectorAll("[src],[srcset],link[href],image,use,object[data],video[poster]").forEach(function (el) {
      note(el.getAttribute("src"));
      note(el.getAttribute("data"));
      note(el.getAttribute("poster"));
      if (el.tagName.toLowerCase() === "link") note(el.getAttribute("href"));
      var h = el.getAttribute("href") || el.getAttribute("xlink:href");
      if (el.tagName.toLowerCase() === "image" || el.tagName.toLowerCase() === "use") note(h);
      var ss = el.getAttribute("srcset");
      if (ss) ss.split(",").forEach(function (p) { note(p.trim().split(/\s+/)[0]); });
    });
    document.querySelectorAll("*").forEach(function (el) {
      var cs = getComputedStyle(el);
      [cs.backgroundImage, cs.listStyleImage, cs.borderImageSource, cs.maskImage || cs.webkitMaskImage].forEach(function (v) {
        if (!v || v === "none") return;
        var re = /url\(\s*["']?([^"')]+)["']?\s*\)/g, m;
        while ((m = re.exec(v))) note(m[1]);
      });
    });
    try {
      Array.prototype.forEach.call(document.styleSheets, function (sheet) {
        var rules;
        try { rules = sheet.cssRules; } catch (e) { return; }
        Array.prototype.forEach.call(rules || [], function (rule) {
          var t = rule.cssText || "";
          if (rule.type === 3 /* import */) note(rule.href);
          if (rule.type === 5 /* font-face */) {
            var re = /url\(\s*["']?([^"')]+)["']?\s*\)/g, m;
            while ((m = re.exec(t))) note(m[1]);
          }
        });
      });
    } catch (e) {}
    performance.getEntriesByType("resource").forEach(function (e) { note(e.name); });
    res.resources = Array.from(urls).slice(0, LIMIT);
    if (opts.library) {
      var catalog = opts.library;
      var findings = res.library = [];
      function warn(kind, el, detail) {
        findings.push({ kind: kind, selector: path(el), detail: detail });
      }
      pages.forEach(function (page) {
        var template = page.getAttribute("data-template");
        if (!template || !catalog.templates.includes(template)) {
          warn("template", page, template ? "unknown template: " + template : "missing data-template");
        }
        page.querySelectorAll("[data-template]").forEach(function (inner) {
          warn("template", inner, "use exactly one template on the page root");
        });
        page.querySelectorAll("[data-component]").forEach(function (el) {
          var name = el.getAttribute("data-component");
          if (!catalog.components.includes(name)) warn("component", el, "unknown component: " + name);
        });
        page.querySelectorAll("[data-slot]").forEach(function (slot) {
          if (slot.hasAttribute("data-component")) return;
          var naked = Array.from(slot.childNodes).some(function (node) {
            if (node.nodeType === 3) return node.nodeValue.trim() !== "";
            if (node.nodeType === 1) return !node.hasAttribute("data-component");
            return false;
          });
          if (naked) warn("slot-content", slot, "slot content needs data-component");
        });
      });
      var allowed = catalog.styles.map(function (href) { return new URL(href, location.href).href; });
      document.querySelectorAll('link[rel~="stylesheet" i]').forEach(function (link) {
        if (!allowed.includes(link.href)) warn("stylesheet", link, "unapproved stylesheet: " + link.getAttribute("href"));
      });
      catalog.color_candidates.forEach(function (item) {
        if (item.words.some(function (word) { return CSS.supports("color", word); })) {
          findings.push({ kind: item.kind, selector: item.selector, detail: item.detail });
        }
      });
    }
    res.counts = counts;
    return res;
  };
})();
