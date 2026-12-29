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
  Build the page from one template and components (`data-component`). `page.css` may only place and size things (using tokens and layout variables); it must not restyle library items or introduce colors, fonts or font sizes. Never edit `library/`; ask through `lib request` instead. A project that uses a shared library has a checked copy there, and the paths above stay the same.
- Do not include a check script; `build` injects its own.
- Images go in `assets/` and are referenced relatively.
- Fill `meta.json` → `title` (short name for the draft), `summary` (one sentence on the layout idea), `producer` (`agent`, `model`, `effort` as known). Leave other fields alone.
- Write `REPORT.md`: layout intent; where each brief request is reflected; how you followed your slot's direction (one line); deviations and why; build result line; reusable components worth promoting to `shared/` ("shared candidates"; with a library, use `lib request` instead). Put questions for the user first, under "Questions".

## Build

```bash
python3 "<skill>/scripts/drafter.py" build "<attempt folder>"     # Windows: py -3 …
```
Repeat until exit code 0. Do not open the rendered PNG/PDF unless the workspace sets `visual_review` to `agent`; the user reviews visually.

## Hard limits (build check)

- **Exact size, one page.** Nothing may overflow the page box or create scroll. One PDF page.
- **No network.** No `http(s)://` URLs in HTML or CSS: no web fonts, CDNs, remote images or scripts. Requests are blocked and fail the build.
- **Minimum font size** as set in `drafter.json` (`min_font_px`, default 16). Exceptions only when the user approved them; they are recorded in `meta.json` → `exceptions` by the orchestrator.
- **Embedded vector fonts.** Fonts must be embedded. Bitmap Type 3 fonts (color emoji, symbols drawn as images) and fonts without a text mapping **fail** the build. Vector Type 3 fonts with a text mapping only **warn**: Chrome on macOS embeds the system Korean font (Apple SD Gothic Neo) this way; it prints fine but can look different on another OS, so prefer local font files via `@font-face` (relative URLs). For Korean text, put the font files in `library/fonts/` (or `shared/fonts/` without a library) instead of relying on the system default. Draw symbols that fonts lack (⟲, custom arrows, emoji) as inline SVG.
- **No page rules of your own.** Do not add `@page` rules or `@media print` styles; the build sets the page size and prints backgrounds. Style the page for the screen at the fixed size.

## Strong recommendations (warnings)

- No blurred `box-shadow`, `filter`, or `backdrop-filter`: they rasterize in PDF and can show as gray boxes. Use borders or unblurred shadows.
- Shrink screenshots to about twice their displayed width (`drafter image fit <in> --width <px> --out <out>`) and crop to the part that matters; tiny downscaled screenshots become unreadable. JPEG photos are stored losslessly in the PDF and grow; keep them at display size ×2 at most.
- Draw charts and diagrams with inline SVG or HTML/CSS, not images of charts. Arrowheads must touch node borders.
- **Contrast (build check, warning).** Text needs 4.5:1 against what is behind it, large text (24 px, or 18.66 px bold) 3:1. The build measures the rendered pixels, so text on photos and gradients counts too. Fix warnings by moving the text, choosing another component variant or token, or calming the area behind it. Contrast shown as `info` comes from the library or could not be measured: leave it.
- **Words split across lines (build check, warning).** A line must not break inside a Korean word.
- Korean text: `word-break: keep-all`; break titles intentionally with `<br>`; fix lines where a single word wraps alone.
- Keep the number of font sizes on one page small (about four, excluding labels and captions).
- Use semantic colors consistently and never rely on color alone; label it.
- Placeholder text in references ("TODO", "Form A") and sample text in library components and templates (a document name in a header, example figures) are not real content: replace every sample text, or delete the part when the brief has no copy for it. Use the brief's copy; if missing, say so in REPORT.md instead of inventing it.

## Library warnings (when a library is enabled)

`build` reports these as warnings, not failures: missing or unknown `data-template`, unknown `data-component`, slot content without `data-component`, literal colors / font families / font sizes, inline `style` other than layout variables, stylesheets other than `library/library.css` and `page.css`. Remove them with existing library items, or file a `lib request` and wait for the UI agent's answer. Do not finish with unexplained library warnings.
