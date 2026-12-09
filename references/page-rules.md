# Page rules (for producers)

These rules apply to every draft. The workspace's own `rules/` files add design rules on top; when they conflict, the workspace rules win, except for the hard limits marked **(build check)**.

## Files

- Work only inside your attempt folder: `pages/<page>/attempts/<attempt>/`. Everything else (`shared/`, `rules/`, `refs/`, other attempts, `drafter.json`, `state.json`) is read-only.
- `index.html` contains exactly one `<section class="page">`. Link styles in this order, with paths relative to the attempt folder:
  ```html
  <link rel="stylesheet" href="../../../../shared/styles/tokens.css">
  <link rel="stylesheet" href="../../../../shared/styles/base.css">
  <link rel="stylesheet" href="page.css">
  ```
  Override shared styles in `page.css`; never edit `shared/`.
- **When the workspace has a design library** (`drafter.json` → `library.enabled`), link only the library and your own CSS, and follow [library.md](library.md):
  ```html
  <link rel="stylesheet" href="../../../../library/library.css">
  <link rel="stylesheet" href="page.css">
  <section class="page" data-theme="blue" data-template="title-4col"> … </section>
  ```
  Build the page from one template and components (`data-component`). `page.css` may only place and size things (using tokens and layout variables); it must not restyle library items or introduce colors, fonts or font sizes. Never edit `library/`; ask through `lib request` instead.
- Do not include a check script; `build` injects its own.
- Images go in `assets/` and are referenced relatively.
- Fill `meta.json` → `title` (short name for the draft), `summary` (one sentence on the layout idea), `producer` (`agent`, `model`, `effort` as known). Leave other fields alone.
- Write `REPORT.md`: layout intent; where each brief request is reflected; deviations and why; build result line; reusable components worth promoting to `shared/` ("shared candidates"; with a library, use `lib request` instead). Put questions for the user first, under "Questions".

## Build

```bash
python3 "<skill>/scripts/drafter.py" build "<attempt folder>"
```
Repeat until exit code 0. Do not open the rendered PNG/PDF unless the workspace sets `visual_review` to `agent`; the user reviews visually.

## Hard limits (build check)

- **Exact size, one page.** Nothing may overflow the page box or create scroll. One PDF page.
- **No network.** No `http(s)://` URLs in HTML or CSS: no web fonts, CDNs, remote images or scripts. Requests are blocked and fail the build.
- **Minimum font size** as set in `drafter.json` (`min_font_px`, default 16). Exceptions only when the user approved them; they are recorded in `meta.json` → `exceptions` by the orchestrator.
- **Embedded vector fonts.** No Type 3 fonts. Use local font files via `@font-face`. Draw symbols that fonts lack (⟲, custom arrows, emoji) as inline SVG; color emoji become bitmaps.
- **No semi-transparent gradients.** WebKit drops gradient alpha in PDF: `transparent` stops turn black and `rgba(…, 0.16)` stops become opaque. Use opaque colors pre-blended with the background (`linear-gradient(#fff 62%, #ede8f6 62%)`), a flat `rgba()` background, or `box-shadow: inset 0 -14px 0 rgba(…)` for highlighter underlines.

## Strong recommendations (warnings)

- No blurred `box-shadow`, `filter`, or `backdrop-filter`: they rasterize in PDF and can show as gray boxes. Use borders or unblurred shadows.
- Shrink screenshots to about twice their displayed width (`sips -Z <px> in --out out`) and crop to the part that matters; tiny downscaled screenshots become unreadable. JPEG photos are stored losslessly in the PDF and grow; keep them at display size ×2 at most.
- Draw charts and diagrams with inline SVG or HTML/CSS, not images of charts. Arrowheads must touch node borders.
- Korean text: `word-break: keep-all`; break titles intentionally with `<br>`; fix lines where a single word wraps alone.
- Keep the number of font sizes on one page small (about four, excluding labels and captions).
- Use semantic colors consistently and never rely on color alone; label it.
- Placeholder text in references ("TODO", "Form A") is not real content. Use the brief's copy; if missing, say so in REPORT.md instead of inventing it.

## Library warnings (when a library is enabled)

`build` reports these as warnings, not failures: missing or unknown `data-template`, unknown `data-component`, slot content without `data-component`, literal colors / font families / font sizes, inline `style` other than layout variables, stylesheets other than `library/library.css` and `page.css`. Remove them with existing library items, or file a `lib request` and wait for the UI agent's answer. Do not finish with unexplained library warnings.
