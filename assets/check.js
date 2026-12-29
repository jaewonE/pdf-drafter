// pdf-drafter DOM check. Injected by the renderer (render.py, CDP) after fonts and images are ready.
// Do not link this file from a page; the build injects it.
// Defines window.__drafterCheck(opts) -> Promise<result>
//   opts:   {width, height, min_font_px, word_break}
//   result: {overflow: [], min_font: [], word_break: [], blur: [], scroll: {w, h}, text_chars, resources: [],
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

  function checkWordBreak(node, el, res, counts) {
    var raw = node.nodeValue;
    if (!/[가-힣]{2}/.test(raw) || el.closest("svg text")) return;
    var range = document.createRange();
    range.selectNodeContents(node);
    if (range.getClientRects().length < 2) return;
    var style = getComputedStyle(el);
    if (style.writingMode !== "horizontal-tb" || !parseFloat(style.fontSize)) return;
    var fill = readColor(style.webkitTextFillColor);
    if (fill && !fill[3] && !style.backgroundClip.includes("text")) return;
    for (var cur = el; cur; cur = cur.parentElement) {
      var cs = getComputedStyle(cur);
      if (cs.rotate !== "none" && cs.rotate !== "0deg") return;
      if (cs.transform !== "none") {
        var matrix = new DOMMatrixReadOnly(cs.transform);
        if (matrix.b || matrix.c || matrix.m13 || matrix.m23 || matrix.a < 0 || matrix.d < 0) return;
      }
    }
    var previous = null;
    for (var i = 0; i < raw.length; i++) {
      if (!/[가-힣]/.test(raw[i])) {
        previous = null;
        continue;
      }
      range.setStart(node, i);
      range.setEnd(node, i + 1);
      var rect = range.getBoundingClientRect();
      if (!rect.width || !rect.height) {
        previous = null;
        continue;
      }
      if (previous && Math.abs(rect.top - previous.top) > 0.5) {
        var detail = raw.slice(Math.max(0, i - 8), i) + "/" + raw.slice(i, i + 8);
        res.word_break.push({ selector: path(el), detail: detail.trim(), text: raw.trim().slice(0, 40) });
        counts.word_break++;
      }
      previous = rect;
    }
  }

  // Let Chromium convert computed CSS colors to sRGB, including wide-gamut colors.
  var colorContext;
  var colors = new Map();
  function readColor(value) {
    if (colors.has(value)) return colors.get(value);
    if (!CSS.supports("color", value)) return null;
    if (!colorContext) {
      var canvas = document.createElement("canvas");
      canvas.width = canvas.height = 1;
      colorContext = canvas.getContext("2d", { willReadFrequently: true });
    }
    colorContext.clearRect(0, 0, 1, 1);
    colorContext.fillStyle = value;
    colorContext.fillRect(0, 0, 1, 1);
    var rgba = Array.from(colorContext.getImageData(0, 0, 1, 1).data);
    colors.set(value, rgba);
    return rgba;
  }

  function opacity(el) {
    var alpha = 1;
    for (var cur = el; cur; cur = cur.parentElement) alpha *= Number(getComputedStyle(cur).opacity);
    return alpha;
  }

  function closestName(el, attr) {
    var owner = el.closest("[" + attr + "]");
    return owner ? owner.getAttribute(attr) : "";
  }

  function collectText(exceptions, baseSheet) {
    var texts = new Map();
    var walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    var range = document.createRange();
    for (var node = walker.nextNode(); node; node = walker.nextNode()) {
      var el = node.parentElement;
      var text = node.nodeValue.trim();
      if (!text || !el || !visible(el) || el.closest("script,style,title,noscript")) continue;
      if (baseSheet && el.closest(".sheet > h1, .sheet-id")) continue;
      range.selectNodeContents(node);
      var rects = Array.from(range.getClientRects()).filter(function (r) { return r.width && r.height; });
      if (!rects.length) continue;
      if (texts.has(el)) {
        texts.get(el).rects.push(...rects);
        continue;
      }
      var cs = getComputedStyle(el);
      var svg = !!el.closest("svg text");
      var color = readColor(svg ? cs.fill : cs.webkitTextFillColor);
      var alpha = opacity(el) * (svg ? Number(cs.fillOpacity) : 1);
      if (!alpha || !parseFloat(cs.fontSize)) continue;
      if (color && !color[3]) {
        if (!cs.backgroundClip.includes("text")) continue;
        color = null;
      }
      if (color) alpha *= color[3] / 255;
      var px = parseFloat(cs.fontSize) * (svg ? svgScale(el) : 1);
      var component = closestName(el, "data-component");
      var selector = path(el);
      texts.set(el, {
        selector: selector, text: text.slice(0, 40), rects: rects, color: color, alpha: alpha,
        component: component, template: component ? "" : closestName(el, "data-template"),
        large: px >= 24 || (px >= 18.66 && Number(cs.fontWeight) >= 700),
        accepted: exceptions.some(function (part) { return selector.includes(part); })
      });
    }
    return texts;
  }

  var contrastTexts;
  window.__drafterHideText = function (exceptions, baseSheet) {
    contrastTexts = collectText(exceptions, baseSheet);
    var style = document.createElement("style");
    var hide = "transition:none!important;-webkit-text-fill-color:transparent!important;" +
               "-webkit-text-stroke-color:transparent!important;text-shadow:none!important";
    style.textContent = "*,*::before,*::after,*::marker{" + hide + "}" +
                        "svg text,svg tspan,svg textPath{fill:none!important;stroke:none!important}";
    document.head.appendChild(style);
    // Inline important declarations outrank the stylesheet.
    contrastTexts.forEach(function (_, el) {
      el.style.setProperty("transition", "none", "important");
      ["-webkit-text-fill-color", "-webkit-text-stroke-color", "text-shadow"].forEach(function (key) {
        el.style.setProperty(key, key === "text-shadow" ? "none" : "transparent", "important");
      });
      if (el.closest("svg text")) {
        el.style.setProperty("fill", "none", "important");
        el.style.setProperty("stroke", "none", "important");
      }
    });
  };

  function hex(rgb) {
    return "#" + rgb.map(function (v) { return Math.round(v).toString(16).padStart(2, "0"); }).join("");
  }

  function luminance(rgb) {
    var linear = rgb.map(function (v) {
      v /= 255;
      return v <= 0.04045 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
    });
    return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2];
  }

  function sample(text, pixels, width, height) {
    var samples = [];
    text.rects.forEach(function (rect) {
      for (var row = 0; row < 3; row++) {
        var y = Math.floor(rect.top + rect.height * (row + 0.5) / 3);
        if (y < 0 || y >= height) continue;
        for (var col = 0; col < 9; col++) {
          var x = Math.floor(rect.left + rect.width * (col + 0.5) / 9);
          if (x < 0 || x >= width) continue;
          var pos = (y * width + x) * 4;
          var bg = [pixels[pos], pixels[pos + 1], pixels[pos + 2]];
          var blended = bg.map(function (v, i) { return v + (text.color[i] - v) * text.alpha; });
          var a = luminance(bg) + 0.05, b = luminance(blended) + 0.05;
          samples.push({ bg: hex(bg), ratio: Math.max(a, b) / Math.min(a, b) });
        }
      }
    });
    samples.sort(function (a, b) { return a.ratio - b.ratio; });
    return samples[Math.floor(samples.length * 0.1)];
  }

  window.__drafterContrast = async function (png) {
    var img = new Image();
    img.src = "data:image/png;base64," + png;
    await img.decode();
    var canvas = document.createElement("canvas");
    canvas.width = img.naturalWidth;
    canvas.height = img.naturalHeight;
    var ctx = canvas.getContext("2d");
    ctx.drawImage(img, 0, 0);
    var pixels = ctx.getImageData(0, 0, canvas.width, canvas.height).data;
    var groups = new Map(), unverified = 0;
    contrastTexts.forEach(function (text) {
      var point = text.color && sample(text, pixels, canvas.width, canvas.height);
      if (!point) {
        unverified++;
        return;
      }
      var need = text.large ? 3 : 4.5;
      if (point.ratio >= need) return;
      var rgb = text.color.slice(0, 3);
      if (text.alpha < 1) rgb.push(text.alpha * 255);
      var fg = hex(rgb);
      var key = JSON.stringify([text.component, text.template, fg, point.bg, text.large, text.accepted]);
      var group = groups.get(key);
      if (group) {
        group.count++;
        group.ratio = Math.min(group.ratio, point.ratio);
      } else {
        groups.set(key, { selector: text.selector, component: text.component, template: text.template,
                          fg: fg, bg: point.bg, ratio: point.ratio, need: need, large: text.large,
                          count: 1, text: text.text });
      }
    });
    var items = Array.from(groups.values()).sort(function (a, b) { return a.ratio - b.ratio; }).slice(0, 200);
    items.forEach(function (item) { item.ratio = Math.round(item.ratio * 100) / 100; });
    return { items: items, checked: contrastTexts.size, unverified: unverified };
  };

  window.__drafterCheck = async function (opts) {
    opts = opts || {};
    var W = opts.width || window.innerWidth;
    var H = opts.height || window.innerHeight;
    var minFont = opts.min_font_px || 0;
    var res = { overflow: [], min_font: [], word_break: [], blur: [], resources: [] };
    var counts = { overflow: 0, min_font: 0, word_break: 0, blur: 0 };

    var pages = Array.prototype.slice.call(document.querySelectorAll(".page"));
    if (opts.library_sheet) pages = pages.filter(function (page) {
      return !page.parentElement.closest(".page");
    });
    res.page_count = pages.length;
    if (opts.single_page && pages.length === 1) {
      var box = pages[0].getBoundingClientRect();
      if (Math.abs(box.left) > 1 || Math.abs(box.top) > 1 ||
          Math.abs(box.width - W) > 1 || Math.abs(box.height - H) > 1) {
        res.page_box = {
          kind: "page_box",
          detail: ".page (left, top, width, height) in px: (" +
            [box.left, box.top, box.width, box.height].join(", ") +
            "), expected (0, 0, " + W + ", " + H + "). Check the base rules in layouts.css."
        };
      }
    }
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
      if (opts.word_break) checkWordBreak(node, el, res, counts);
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
    res.counts = counts;
    if (opts.library) {
      var catalog = opts.library;
      var findings = res.library = [];
      function warn(kind, el, detail) {
        findings.push({ kind: kind, selector: path(el), detail: detail });
      }
      document.querySelectorAll(".page").forEach(function (page) {
        var theme = page.getAttribute("data-theme");
        if (!catalog.themes.includes(theme)) {
          var problem = theme ? "unknown theme: " + theme : "missing data-theme";
          warn("theme", page, problem + "; available themes: " + (catalog.themes.join(", ") || "none"));
        }
      });
      if (opts.library_sheet) return res;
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
    return res;
  };
})();
