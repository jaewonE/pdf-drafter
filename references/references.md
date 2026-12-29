# Style references

The user may give templates or examples whose style the work should follow: images, PDFs, HTML pages or presentations. They become the source of the design library ([library.md](library.md)). References are **style sources only**; they are never imported as pages.

Command prefix below: `drafter` = `python3 "<skill>/scripts/drafter.py"` (Windows: `py -3 "<skill>/scripts/drafter.py"`).

## 1. Formats

The skill prepares four formats. Anything else (Figma exports, Word files, videos, websites by URL…) is accepted too, but the agent analyzes it directly with its own abilities; the skill has no tools for it.

| Format | `ref prep` produces | Exact values in `facts.json` |
|---|---|---|
| Image (png, jpg, gif, webp, avif, bmp; heic on macOS) | `pages/p01.png` scaled to the page width | Size only |
| PDF | No page images: **read the PDF directly** (agents can open PDFs) | Embedded font names, page size, page count |
| HTML (a local file or folder) | Rendered PNG of each `.page`/`section`, or of the whole document at page size | CSS custom properties, most-used computed fonts, colors and font sizes |
| Presentation (.pptx, .ppt, .key) | Converted to PDF with the first converter found (macOS: PowerPoint, Keynote, LibreOffice; Windows: PowerPoint, LibreOffice), then read the converted PDF directly (`references/<name>/converted.pdf`). If none is installed, `ref prep` exits 2 and asks the user for a PDF export. | `.pptx`: theme colors and fonts (`ppt/theme/theme1.xml`), slide layout names |

`facts.json` values are exact. When an analysis and `facts.json` disagree, `facts.json` wins.

## 2. Steps

1. `drafter ref add <file…> [--name business-blue]` copies each file to `references/<name>/original.<ext>`. Originals are read-only from then on.
2. `drafter ref prep [<name>]` writes `pages/` and `facts.json`.
3. **Contact sheets.** When one image holds several slides (a thumbnail grid), the analyst crops them first: `drafter ref crop <name> p01 --rect x,y,w,h [--rect …]` writes `p01-1.png`, `p01-2.png`… Analyze the crops, not the grid.
4. **Analysis.** One producer per reference writes `references/<name>/ANALYSIS.md` (prompt: `drafter ref prompt <name>`). For one small reference (one file, about 10 pages or fewer) the UI agent does the analysis itself instead.
5. **Integration.** The UI agent builds or extends the library from all analyses ([library.md](library.md) §4).

References added after setup follow the same steps. Values that conflict with the existing themes become a new theme; new elements and components join the shared catalog.

## 3. ANALYSIS.md

Describe what each visual part is **for**, then define a clean version of it. References are often low-resolution, compressed or cropped; do not copy their defects.

```markdown
# business-blue — analysis

- Source: original.jpg (3×3 contact sheet, 740×437), crops p01-1 … p01-9
- facts.json: none (image)

## Overall
One paragraph: mood, density, how color and shape lead the eye.

## Theme
| Seen | Purpose | Defined as |
|---|---|---|
| Large dark-blue diagonal planes on the cover | Strong opening, motion to the right | Cover background: two flat blues (#0b3f73, #0b5394) cut at 30° |
| Blurry thin rule under titles | Separates title band from body | 2 px rule in --color-primary |
| Compressed blue gradient behind charts | Depth on accent panels | Two-stop linear gradient, opaque colors |
| Heading: heavy geometric sans, all caps | Confident section titles | --font-heading: Montserrat 700, uppercase, letter-spacing 0.02em |

## Elements
| Seen | Purpose | Defined as |
| Circle with letter A/B/C | Orders a short list | Letter badge: 56 px circle, --color-primary fill, white heading font |

## Components
| Seen | Purpose | Built from |
| Badge + title + two lines in a rounded card | One objective | E letter badge + title + body + card frame |

## Layouts and templates
| Seen | Purpose | Defined as |
| Title band, four equal colored columns | Four parallel items (SWOT) | Title band over 4 columns, slots title/col1…col4 |

## Signature
| Motif | Seen on | Used where / not where | Must keep |
|---|---|---|---|
| Dark-blue diagonal cut across the top corner | p01-1, p01-4, p01-9 | Cover and section pages / not behind tables or charts | yes |
| Letter badge as the only filled shape in a list | p01-2, p01-6 | Ordered lists / not on single cards | |

## Avoid
- Blue on body text or behind long paragraphs → dark gray text on white; blue for shapes and headings.
- More than one diagonal per page → one diagonal, straight edges elsewhere.

## Not reused
- Stock photos and icon artwork (replaced by placeholders / drawn equivalents).
```

Rules:

- Every row goes **Seen → Purpose → Defined as**. The definition is what the library will use.
- **Correct, don't copy:** blur, JPEG artifacts, banding, cut-off text and misalignment come from the reference's quality, not its design. Define the intended clean version (straight edges, flat or clean two-stop fills, aligned grid).
- **Decide values; do not mark or ask.** When a value cannot be read exactly (a color, a size, a spacing, which similar font), choose the best value and write it down as final. No "estimated" labels, no questions. This is the skill's one exception to asking when unsure, so the user does not spend attention on template setup.
- **Resources are not values.** If the style depends on something that must exist (a specific font file, a logo the user said to use), check that it is available. If not, list it under "Needs from user"; the orchestrator asks the user.
- **Signature:** 3–7 motifs that repeat and make the style recognizable: a shape, a way to emphasize, a rhythm, a way to place titles. `Seen on` names the pages or crops where you saw it. No page to name means it is not an observation: delete the row. Mark `Must keep` only when the style would no longer be recognizable without it.
- **Avoid:** what this style visibly never does, or what the reference itself forbids. Write each as something a person can judge by looking at a page, then `→` and the alternative. Leave out taste words ("clean", "modern") and general advice that fits any style.
- Do not take photos, illustrations, logos or icon artwork from references. Describe them and define drawn or placeholder equivalents.
- Name the element, component and template candidates with short kebab-case names; the UI agent assigns IDs.
