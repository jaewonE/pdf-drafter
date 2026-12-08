# Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `doctor`: `swiftc` not found / `xcrun: error` | Xcode Command Line Tools missing | `xcode-select --install`, then rerun `doctor` |
| `python3` opens an install dialog | Same: macOS `python3` is part of the Command Line Tools | Install them, or use another Python ≥ 3.9 (Command Line Tools are still needed for `swiftc`) |
| First build is slow | The WebKit renderer is being compiled into `~/Library/Caches/pdf-drafter/` | Normal, once per skill version. Builds of other versions unused for 30 days are removed automatically |
| `drafter.json not found` | Command run outside a workspace | `cd` into the workspace, or run `init` |
| `format_version` mismatch | Workspace made by another skill version | `drafter migrate` (a backup is written first) |
| `overflow` errors | Content larger than the page box | Reduce content or spacing; the error lists selectors and sizes |
| `external_requests` error | `http(s)://` URL in HTML/CSS | Download the asset into `assets/` or `shared/` and link it relatively |
| `type3_fonts` error | Symbol or font that WebKit embeds as Type 3 | Use a local TrueType/OpenType font; draw the symbol as SVG |
| `min_font_px` error | Text below the minimum | Enlarge, or ask the user to approve an exception |
| Black or solid box behind highlighted text (`gradient_alpha`) | Gradient with transparent or rgba stops; WebKit PDF ignores gradient alpha | Use opaque pre-blended colors, a flat rgba background, or an inset box-shadow |
| Gray box around a shadow in the PDF | Blurred shadow or filter | Remove blur (warning `blur_effects`) |
| Text missing in the PDF | Font not loaded before capture | Use local fonts; avoid `font-display: swap` with remote fonts (remote fonts are blocked anyway) |
| Deck PDF is large | Photos re-encoded losslessly by WebKit | `deck build --compress`, or shrink images in `assets/` |
| Gallery buttons only copy text | Gallery opened as a file (read-only mode) | Paste the copied line to the agent, or run `serve --open` for live buttons |
| `round new` says the slot exists | Another session added attempts | It picks the next free slot automatically; check `status` |
