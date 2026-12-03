---
name: diagram-kit
description: Generate sequence diagrams and HLD / architecture diagrams from a JSON or YAML spec, output as .excalidraw, .svg, .png and .drawio. Use when the user asks for a sequence diagram, flow between services, HLD, architecture diagram, or a draw.io / Excalidraw file from a description.
---

# diagramkit

## Setup (first use in a session)

No install of the package is needed. Run it from this skill's base directory (the folder that holds this SKILL.md):

```bash
python "<skill dir>/run.py" doctor
```

Below, `diagramkit` means `python "<skill dir>/run.py"` (or plain `diagramkit` if `diagramkit --version` works).

- `doctor` prints what works and one `pip install --user ...` line for anything missing. Run that line once, with the
  user's OK if installing is not clearly fine in this environment. Do not `pip install` the skill folder itself.
- Missing PyYAML: write the spec as `.json` instead (same keys). It needs nothing beyond Python.
- Missing PNG renderer: `.excalidraw`, `.svg` and `.drawio` are still written; look at the SVG instead and tell the user
  the PNG was skipped.
- No Python at all: say so, and give the spec file so the user can render it later.

Commands: `seq` and `hld` render a spec, `convert` flips a rendered file, `drawio` converts an `.excalidraw`,
`icons` lists built-in icons, `doctor` checks the setup.

## Workflow

1. Write a spec file (YAML or JSON). Full format: see `README.md`. Examples: `examples/*.yaml|json`.
2. Run `diagramkit seq spec.yaml -o out/` (sequence) or `diagramkit hld spec.yaml -o out/` (architecture). Add `--strict`
   to fail on warnings.
3. **Look at the PNG** (read the image) and fix the spec until it is tidy. Print warnings are real problems:
   - `crosses box` / `no legal route`: set `from_side`/`to_side` on the edge, add `via: [[x, y], ...]`,
     or move nodes (`row`/`col`, `colspan`) so connected nodes are neighbours.
   - `label ... overlaps`: shorten the label or increase `layout.node_gap_x/node_gap_y`.
4. Page shape: add `-r portrait` or `-r landscape` to `seq`/`hld`, or flip an existing diagram with
   `diagramkit convert out/x.excalidraw portrait`.
5. Give the user the files from `out/` (`.excalidraw` opens in excalidraw.com, `.drawio` in diagrams.net).

## Defaults (use them on the first render)

Do not set `layout`, `icon` or `columns` tuning up front. The defaults are already compact, and nodes get an icon automatically:
real product logos for known products (nginx, postgres, redis, kafka, grafana, keycloak, dify, ...), generic pictograms otherwise.
Write only zones, nodes (with labels that name the real product, e.g. "PostgreSQL", "NGINX") and edges, render, then look at the PNG.
Only add `icon:`, `layout:`, `row`/`col` or `from_side` when the first render needs it. Opt out: `icon: none`, `icons: none`.
For a layout without empty bands: pin every zone with `row`/`col`, give each row zones of similar height (same node count), and
use `colspan` for a single wide node. Short zones stretch to the row height by themselves.

## Spec cheat sheet

Sequence: `participants` (id, label, color) + `steps`:
`"a->b: label"` solid, `"a-->b: label"` dashed, `{divider: "..."}`, `{note: "...", over: [a,b], color: yellow}`,
`{frame: "alt  label", steps: [...]}` (nestable). Self message: `a->a`.

HLD: `zones` (id, label, color, row, col, cols, frame) + `nodes` (id, zone, label, color, icon, dashed, colspan, row, col)
+ `edges` (`"a->b: label"` or `{from,to,label,dashed,arrow,from_side,to_side,via}`) + optional `legend`.

HLD options: `jumps: arc|none` (line hops at crossings, default arc), `jump_size`, `orientation`.

Dense, document-style HLDs (see `examples/family-wifi-hld.yaml`):
- Node `desc:` adds a small description under a bold title. Write one line; it wraps to the box.
- `rowspan` (nodes and child zones) next to `colspan`. A gateway or bus bar: `vertical: true, solid: true, rowspan: N`.
- Nested zones: `parent: <zone id>` puts a zone in a cell of its parent's grid (with `row`/`col`/`colspan`/`rowspan`).
  A box that holds boxes: a child zone with `fill: true` (solid, filled) plus `desc` and `align: center`.
  A sub-group with only a caption: `frame: label`. Zone `note:` puts bold text at the right of the zone header.
- Edges may point at a zone id: the arrow ends on the zone border.
- `headers: [{label, zones: [ids], color}]`: dark bands above the zones (column titles).
- `panels: [{title, text: [lines], color, weight, dashed}]`: text boxes under the diagram; `**bold**` runs in the text.
- Quote YAML labels that contain a comma or colon inside `{...}`: `label: "PIN, Override"`.

Colors: blue, green, orange, purple, gray, yellow, red. Themes: `-t default|mono|dark`.

## Rules of thumb

- Use neutral, generic names unless the user supplies real ones. Never invent customer or company names.
- One role per color (e.g. blue = existing, green = new, purple = data, orange = devices/clients, gray = external).
- Keep labels short (2-4 words) on edges; put detail in notes (sequence) or node text (HLD).
- Icons are automatic (see Defaults). To override: `icon: builtin:<name>` (see `diagramkit icons`) for generic pictograms. Real logos: `icon: path/to/logo.svg` or a URL; `examples/logos/` has five sample logos (see NOTICE.md). Do not bundle new brand logos into the package without the user's say-so.
- PNG needs `resvg-py` or `cairosvg` (`doctor` says which is missing).
