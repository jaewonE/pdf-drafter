/* Development sample for the pdf-drafter gallery (DESIGN §7.1 contract).
   index.html loads it only when data.js is missing. Images and HTML are generated
   data: URIs so the sample works without any workspace files; PDF and REPORT.md
   links point to paths that do not exist here. Not shipped into _gallery/. */
(function () {
  "use strict";
  var W = 1920, H = 1080;
  var PALETTE = ["#2f5bd3", "#1f7a4d", "#a86a00", "#8a3ffc", "#b42318", "#0e7490", "#4b5563"];

  // scale 2 = the out/page@2x.png stand-in (files.image_hd): twice the pixel size and an "@2x" mark
  function svg(page, id, title, n, scale) {
    var c = PALETTE[n % PALETTE.length];
    var k = scale || 1;
    var s = '<svg xmlns="http://www.w3.org/2000/svg" width="' + W * k + '" height="' + H * k + '" viewBox="0 0 ' + W + " " + H + '">' +
      '<rect width="100%" height="100%" fill="#fafafa"/>' +
      '<rect x="0" y="0" width="' + W + '" height="140" fill="' + c + '"/>' +
      '<text x="80" y="96" font-family="Helvetica, Arial, sans-serif" font-size="64" font-weight="700" fill="#fff">' + page + " · " + id + "</text>" +
      '<text x="80" y="330" font-family="Helvetica, Arial, sans-serif" font-size="88" font-weight="700" fill="#1c1c1e">' + title + "</text>" +
      '<rect x="80" y="420" width="' + (600 + (n * 137) % 900) + '" height="36" rx="6" fill="#dcdcde"/>' +
      '<rect x="80" y="480" width="' + (500 + (n * 211) % 1000) + '" height="36" rx="6" fill="#dcdcde"/>' +
      '<rect x="80" y="600" width="760" height="360" rx="16" fill="none" stroke="' + c + '" stroke-width="8"/>' +
      '<circle cx="' + (1300 + (n * 53) % 300) + '" cy="760" r="' + (120 + (n * 17) % 100) + '" fill="' + c + '" opacity="0.25"/>' +
      (k > 1 ? '<text x="' + (W - 80) + '" y="96" text-anchor="end" font-family="Helvetica, Arial, sans-serif" font-size="40" font-weight="700" fill="#fff">@2x</text>' : "") +
      "</svg>";
    return "data:image/svg+xml;charset=utf-8," + encodeURIComponent(s);
  }
  function html(page, id, title, n) {
    var c = PALETTE[n % PALETTE.length];
    var s = "<!doctype html><html><head><meta charset='utf-8'><style>" +
      "html,body{margin:0}.page{width:" + W + "px;height:" + H + "px;background:#fafafa;font-family:Helvetica,Arial,sans-serif;position:relative;overflow:hidden}" +
      "header{background:" + c + ";color:#fff;height:140px;display:flex;align-items:center;padding:0 80px;font-size:64px;font-weight:700}" +
      "h1{font-size:88px;margin:110px 80px 40px}p{font-size:36px;margin:0 80px;color:#444;max-width:1400px}" +
      "</style></head><body><section class='page'><header>" + page + " · " + id + " (HTML)</header><h1>" + title +
      "</h1><p>Sample HTML view of attempt " + id + ". The real gallery loads pages/" + page + "/attempts/" + id + "/index.html.</p></section></body></html>";
    return "data:text/html;charset=utf-8," + encodeURIComponent(s);
  }

  var CHECK_SAMPLES = {
    blur_effects: ["", ["div.card · box-shadow blur 12px"]],
    min_font_px: ["below 16px", ["p.caption · 12px · 'Source: internal survey'", "span.tag · 14px · 'beta'"]],
    external_requests: ["", ["index.html: https://fonts.example.com/inter.css"]],
    overflow: ["9 found (showing 7)", ["div.diagram · outside · 40px past the right edge", "p.note · clipped",
      "li:nth-child(1) · clipped", "li:nth-child(2) · clipped", "li:nth-child(3) · clipped"], 2],
    type3_fonts: ["a system font was written as Type 3 outlines: use a local font file (library/fonts/)",
      ["Type 3 font (Type3) with vector outlines (text stays selectable)"]]
  };
  function sampleCheck(name, status) {
    var s = CHECK_SAMPLES[name] || ["", []];
    return { name: name, status: status, message: s[0], items: s[1], more: s[2] || 0 };
  }

  var counter = 0;
  function attempt(page, o) {
    var n = counter++;
    var base = "../pages/" + page + "/attempts/" + o.id + "/";
    var m = /^r(\d{2})-([a-z])(?:-([a-z0-9]+))?$/.exec(o.id);
    var status = o.status || "done";
    var built = status === "done" || (status === "failed" && o.image !== false);
    return {
      id: o.id, round: Number(m[1]), slot: m[2], variant: m[3] || null,
      parent: o.parent || null, refs: o.refs || [], children: o.children || [],
      title: o.title || "", summary: o.summary || "",
      producer: o.producer || { agent: "claude-code", model: "sonnet", effort: "medium" },
      created: o.created, status: status,
      theme: "default", library_rev: "20261208T100000",
      assigned_producer: o.assigned || null, resolved_producer: o.resolved || null,
      build: status === "pending" ? null : {
        ok: status === "done", warnings: o.warnings || [], errors: o.errors || [],
        checks: (o.errors || []).map(function (c) { return sampleCheck(c, "fail"); })
          .concat((o.warnings || []).map(function (c) { return sampleCheck(c, "warn"); })),
        pdf_bytes: status === "done" ? 180000 + n * 7919 : null
      },
      files: {
        html: status === "pending" && !o.html ? null : html(page, o.id, o.title || o.id, n),
        image: built && status === "done" ? svg(page, o.id, o.title || o.id, n) : null,
        // DESIGN §12.5: round 01 and earlier were "built before d1.1" and have no 2x PNG (tests the fallback)
        image_hd: built && status === "done" && Number(m[1]) >= 2 ? svg(page, o.id, o.title || o.id, n, 2) : null,
        pdf: status === "done" ? base + "out/page.pdf" : null,
        report: o.report === false ? null : base + "REPORT.md"
      },
      report_text: o.report === false ? null : (o.report || "# REPORT " + page + " " + o.id + "\n\n## Intent\n" + (o.summary || "-") +
        "\n\n## Requests\n- Title on top: reflected in header\n\n## Build\npython3 drafter.py build → exit 0"),
      feedback: o.feedback || []
    };
  }

  window.DRAFTER = {
    tool_version: "1.0.0-dev",
    generated: "2026-12-08T14:30:00+09:00",
    workspace: {
      title: "Sample portfolio",
      root: "/Users/example/work/sample-portfolio",
      size: { width: W, height: H },
      lang: "en",
      groups: { p: "Portfolio", e: "Experiments" }
    },
    skill: { drafter_py: "/Users/example/.agents/skills/pdf-drafter/scripts/drafter.py" },
    mode: "static",
    decks: [
      { name: "main", title: "Sample portfolio", pages: ["p01", "p02"], output: "sample_portfolio.pdf", latest: "../decks/main/sample_portfolio.pdf" },
      { name: "short", title: "Cover only", pages: ["p01"], output: "cover.pdf", latest: null }
    ],
    pages: [
      {
        id: "p01", group: "p", title: "Cover", brief: "../pages/p01/BRIEF.md",
        selected: "r03-b", selection_note: "Cleanest title hierarchy; keep the blue header.",
        lineage: ["r01-a", "r02-b", "r03-b"], superseded: ["r02-a"], open_feedback: 1,
        latest: "2026-12-08T11:20:00+09:00",
        rounds: [
          { round: 1, parent_summary: null, first_request: "A calm cover with the project name and one line.", attempts: [
            attempt("p01", { id: "r01-a", title: "Centered title", summary: "Large centered title, thin rule below.", children: ["r02-a", "r02-b"], created: "2026-12-06T10:00:00+09:00" }),
            attempt("p01", { id: "r01-b", title: "Left-aligned grid", summary: "Twelve-column grid, title top-left.", created: "2026-12-06T10:05:00+09:00", producer: { agent: "codex", model: "sol", effort: "medium" } }),
            attempt("p01", { id: "r01-c", title: "Photo background", summary: "Full-bleed photo with dark overlay.", created: "2026-12-06T10:07:00+09:00", warnings: ["blur_effects", "type3_fonts"],
              assigned: "Anthropic Claude Sonnet (claude), effort medium",
              resolved: { ok: true, cli: "claude", model_id: "sonnet", effort: "medium", note: "" } })
          ] },
          { round: 2, parent_summary: "r01-a", first_request: "Keep r01-a but make the title bigger.", attempts: [
            attempt("p01", { id: "r02-a", parent: "r01-a", title: "Bigger title", summary: "Title at 120px, subtitle under it.", created: "2026-12-07T09:00:00+09:00" }),
            attempt("p01", { id: "r02-b", parent: "r01-a", refs: ["r01-b"], children: ["r03-a", "r03-b", "r03-b-full"], title: "Bigger title + grid", summary: "Mixes the r01-b grid into r01-a.", created: "2026-12-07T09:04:00+09:00" })
          ] },
          { round: 3, parent_summary: "r02-b", first_request: "Put the title on top, add a blue header band.", attempts: [
            attempt("p01", { id: "r03-a", parent: "r02-b", title: "Header band, compact", summary: "Blue header band, compact body.", created: "2026-12-08T10:00:00+09:00",
              feedback: [{ id: "f0003", text: "Header is too tall.", at: "2026-12-08T10:30:00+09:00", status: "dismissed" }] }),
            attempt("p01", { id: "r03-b", parent: "r02-b", children: ["r04-a"], title: "Header band, airy", summary: "Blue header band, more white space.", created: "2026-12-08T10:02:00+09:00",
              feedback: [{ id: "f0004", text: "Move the date to the bottom right.", at: "2026-12-08T11:00:00+09:00", status: "open" }] }),
            attempt("p01", { id: "r03-b-full", parent: "r02-b", title: "Header band, airy (full bleed)", summary: "Variant of r03-b without margins.", created: "2026-12-08T10:10:00+09:00" })
          ] },
          { round: 4, parent_summary: "r03-b", first_request: "Try a version with the logo on the right.", attempts: [
            attempt("p01", { id: "r04-a", parent: "r03-b", title: "Logo right", summary: "Logo moved to the header's right edge.", created: "2026-12-08T11:20:00+09:00" }),
            attempt("p01", { id: "r04-b", parent: "r03-b", status: "pending", created: "2026-12-08T11:20:00+09:00", report: false })
          ] }
        ]
      },
      {
        id: "p02", group: "p", title: "Problem and approach", brief: "../pages/p02/BRIEF.md",
        selected: null, selection_note: null, lineage: [], superseded: [], open_feedback: 2,
        latest: "2026-12-07T16:00:00+09:00",
        rounds: [
          { round: 1, parent_summary: null, first_request: "Two columns: the problem on the left, our approach on the right.", attempts: [
            attempt("p02", { id: "r01-a", title: "Two columns", summary: "Even split with an arrow between columns.", children: ["r02-a"], created: "2026-12-07T13:00:00+09:00",
              feedback: [{ id: "f0001", text: "The arrow head does not touch the box.", at: "2026-12-07T14:00:00+09:00", status: "applied" }] }),
            attempt("p02", { id: "r01-b", title: "Diagram first", summary: "Flow diagram with captions.", created: "2026-12-07T13:02:00+09:00", warnings: ["blur_effects", "min_font_px"] }),
            attempt("p02", { id: "r01-c", title: "Remote font", summary: "Uses a web font (fails the external request check).", status: "failed", created: "2026-12-07T13:03:00+09:00",
              errors: ["external_requests", "overflow"], report: "# REPORT p02 r01-c\n\nBuild failed: external_requests (https://fonts.example.com), overflow (.diagram)." })
          ] },
          { round: 2, parent_summary: "r01-a", first_request: "Fix the arrow; make the right column a numbered list.", attempts: [
            attempt("p02", { id: "r02-a", parent: "r01-a", title: "Numbered approach", summary: "Right column becomes a 1-2-3 list.", created: "2026-12-07T16:00:00+09:00",
              feedback: [
                { id: "f0005", text: "Use the same blue as the cover.", at: "2026-12-07T17:00:00+09:00", status: "open" },
                { id: "f0006", text: "Numbers should be 48px.", at: "2026-12-07T17:01:00+09:00", status: "open" }
              ] })
          ] }
        ]
      },
      {
        id: "e01", group: "e", title: "Dense table test", brief: "../pages/e01/BRIEF.md",
        selected: null, selection_note: null, lineage: [], superseded: [], open_feedback: 0,
        latest: "2026-12-05T09:00:00+09:00",
        rounds: [
          { round: 0, parent_summary: null, first_request: null, attempts: [
            attempt("e01", { id: "r00-a", title: "Baseline", summary: "Imported baseline draft.", created: "2026-12-05T08:00:00+09:00", report: false })
          ] },
          { round: 1, parent_summary: null, first_request: "Fit a 12-row table without going under 16px.", attempts: [
            attempt("e01", { id: "r01-a", title: "Zebra rows", summary: "Alternating row colors, 18px text.", created: "2026-12-05T09:00:00+09:00" }),
            attempt("e01", { id: "r01-b", title: "Two tables", summary: "Split into two 6-row tables.", created: "2026-12-05T09:01:00+09:00" })
          ] }
        ]
      }
    ]
  };
})();
