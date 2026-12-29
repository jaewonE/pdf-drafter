// Measure local HTML style sources after the renderer settles fonts and images.
window.__drafterReference = function () {
  const visible = el => {
    const box = el.getBoundingClientRect();
    const style = getComputedStyle(el);
    return box.width > 0 && box.height > 0 && style.visibility !== "hidden" && style.display !== "none";
  };
  let sections = Array.from(document.querySelectorAll(".page")).filter(visible);
  if (!sections.length) sections = Array.from(document.querySelectorAll("section")).filter(visible);
  let candidates = [];
  for (const selector of [".page", "section", ".slide"]) {
    candidates = Array.from(document.querySelectorAll(selector))
      .filter(el => !el.parentElement?.closest(selector));
    if (candidates.length) break;
  }
  const shown = candidates.filter(el => {
    if (!visible(el)) return false;
    let opacity = 1;
    for (let node = el; node; node = node.parentElement) {
      opacity *= Number(getComputedStyle(node).opacity);
    }
    return opacity > 0;
  });
  const counts = candidates.length >= 2 ? {total: candidates.length, visible: shown.length} : undefined;
  const boxes = sections.map(el => {
    const r = el.getBoundingClientRect();
    return [r.left + scrollX, r.top + scrollY, r.width, r.height];
  });
  const vars = new Set();
  const values = {};
  const cites = {};
  function readStyle(style, label) {
    for (const key of Array.from(style || [])) {
      if (key.startsWith("--")) {
        vars.add(key);
        if (!cites[key]) cites[key] = {};
        cites[key][label] = style.getPropertyValue(key).trim();
      }
    }
  }
  function readRules(rules) {
    for (const rule of Array.from(rules || [])) {
      readStyle(rule.style, rule.selectorText || rule.cssText.split("{")[0].trim());
      try { readRules(rule.cssRules || (rule.styleSheet && rule.styleSheet.cssRules)); } catch (_) {}
    }
  }
  for (const sheet of document.styleSheets) {
    try { readRules(sheet.cssRules); } catch (_) {}
  }
  const fonts = new Map(), colors = new Map(), sizes = new Map();
  function count(map, value) { if (value) map.set(value, (map.get(value) || 0) + 1); }
  for (const el of document.querySelectorAll("body, body *")) {
    readStyle(el.style, el.id ? "#" + el.id : el.localName);
    if (!visible(el)) continue;
    const s = getComputedStyle(el);
    const ownText = Array.from(el.childNodes).some(n => n.nodeType === 3 && n.textContent.trim());
    if (ownText) {
      count(fonts, s.fontFamily);
      count(sizes, s.fontSize);
      count(colors, s.color);
    }
    if (s.backgroundColor !== "rgba(0, 0, 0, 0)") count(colors, s.backgroundColor);
  }
  const rootStyle = getComputedStyle(document.documentElement);
  for (const key of vars) {
    const root = rootStyle.getPropertyValue(key).trim();
    values[key] = { root, declarations: cites[key] };
  }
  const top = map => Array.from(map, ([value, count]) => ({ value, count }))
    .sort((a, b) => b.count - a.count || a.value.localeCompare(b.value)).slice(0, 20);
  return { sections: counts, boxes, css_variables: values, fonts: top(fonts), colors: top(colors), font_sizes: top(sizes) };
};
