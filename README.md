# diagramkit

Sequence diagrams and HLD (architecture) diagrams from a small JSON/YAML spec.
One spec in, four files out: **`.excalidraw`**, **`.svg`**, **`.png`**, **`.drawio`**.

- Pure Python. No internet, no Graphviz, no Node needed.
- Own layout engine: zones on a grid, nodes in a grid inside each zone, orthogonal arrows of at most 3 segments
  that go from box side to box side, labels on white boxes, collision check against boxes, manual waypoints (`via`).
- Palette: blue, green, orange, purple, gray (+ yellow, red). Themes: `default`, `mono` (print friendly), `dark`, or your own.
- Icons: 19 generic built-in pictograms (`icon: builtin:database`), plus real logos from a local path or URL
  (the examples show NGINX, Redis, PostgreSQL, Kafka, Prometheus; see `examples/logos/NOTICE.md`).
- Landscape / portrait: `--orientation` re-flows a diagram to the page shape you want, and `convert` flips an existing file.
- Ships as a Claude Code Skill (`SKILL.md`).

## Install

### As a Claude skill (marketplace)

This skill is in the [claude-skills](https://github.com/rifqioe/claude-skills) marketplace.

From a terminal (PowerShell, Terminal, bash), for Claude Code and the desktop app's Code tab:

```bash
claude plugin marketplace add rifqioe/claude-skills
claude plugin install diagram-kit@claude-skills
```

On Windows, if `claude` is not recognized, use `& "$HOME\.local\bin\claude.exe"` instead of `claude`. Inside a Claude Code session in the terminal, the same works as `/plugin marketplace add rifqioe/claude-skills` and `/plugin install diagram-kit@claude-skills`. More detail: [claude-skills install guide](https://github.com/rifqioe/claude-skills#install).

Claude apps (claude.ai, desktop): Customize > Plugins > Add > Add marketplace, enter `rifqioe/claude-skills`, then install `diagram-kit`.

The skill runs the Python code in this repo straight from the plugin folder (`python run.py ...`). It only needs Python 3.9+.
On first use Claude runs `run.py doctor`, which lists what is missing (PyYAML for YAML specs, `resvg-py` for PNG) and the one
`pip install --user` line that fixes it. JSON specs and the `.excalidraw`, `.svg` and `.drawio` outputs work with plain Python.

### Python package

```bash
pip install .            # from a clone; installs PyYAML + resvg-py (PNG renderer, prebuilt wheels)
pip install ".[cairo]"   # optional: cairosvg as alternative PNG backend (needs the Cairo library)
```

PNG backends are tried in this order: `resvg-py`, `cairosvg`, then (optional) Node + `sharp` when the env var
`DIAGRAMKIT_SHARP` points to the sharp module. If none works the other three formats are still written and a warning is printed.
The PNG renderer needs at least one system font (Arial, Helvetica, Liberation Sans or DejaVu Sans).

## CLI

```bash
diagramkit seq examples/login-sequence.yaml -o out/
diagramkit hld examples/checkout-hld.yaml   -o out/
diagramkit drawio some.excalidraw                  # convert any diagramkit .excalidraw to .drawio
diagramkit hld spec.yaml -o out/ -r portrait       # lay out for a portrait page (or -r landscape)
diagramkit convert out/x.excalidraw portrait       # re-lay out an existing diagramkit file (landscape <-> portrait)
diagramkit icons                                   # list built-in icons
diagramkit doctor                                  # check PyYAML, PNG renderer and fonts; prints the fix
python run.py hld spec.yaml -o out/                # same CLI from a clone, without pip install
```

Options for `seq` and `hld`: `-r landscape|portrait|auto`, `-n NAME`, `-f excalidraw,svg,png,drawio`, `-t default|mono|dark`, `--scale 2`, `--strict`
(exit code 2 on warnings such as an edge crossing a box). `python -m diagramkit ...` works too.

## Sequence spec

```yaml
title: Login
subtitle: optional
theme: default            # default | mono | dark | {base: dark, colors: {blue: ["#fill", "#stroke"]}}
gap: 235                  # optional; auto-sized from labels when omitted
participants:
  - {id: usr, label: "User\n(Browser)", color: blue}     # or just a string id
  - {id: api, label: "API", color: green}
steps:
  - divider: "1. Sign in"
  - "usr->api: POST /login"            # solid arrow
  - "api-->usr: 200 + token"           # dashed arrow (reply)
  - {msg: {from: api, to: api, label: "audit"}}   # self message
  - note: "Rate limited"               # note over one or more participants
    over: [api]
    color: yellow                      # any palette color
  - frame: "alt  wrong password"       # frame (alt / loop / opt ...); nest freely
    over: [usr, api]                   # optional: derived from the steps inside
    steps:
      - "api-->usr: 401"
```

Step kinds: `divider`, `msg` (string, `{from,to,label,dashed}` or `[from,to,label]`), `note`, `frame`.

## HLD spec

```yaml
title: Checkout Platform
columns: 3                       # zone grid columns (default min(#zones, 3))
layout: {node_gap_x: 60, node_gap_y: 64, zone_gap_x: 120, zone_gap_y: 110}   # optional
zones:
  - {id: edge, label: "Zone A - Edge", color: blue, row: 0, col: 0, cols: 2}  # cols = node columns inside the zone
  - {id: ext, label: "External", color: gray, frame: false}                   # frame: false = invisible group
nodes:
  - {id: gw, zone: edge, label: "API Gateway", colspan: 2}
  - {id: db, zone: edge, label: "PostgreSQL", color: purple, icon: icons/pg.svg, dashed: false}
  - {id: x, zone: edge, label: "Spanning note", row: 1, col: 0, align: left, w: 300, h: 80}
edges:
  - "gw->db: persist"                   # a->b: label ; a-->b: label = dashed
  - {from: gw, to: db, label: "x", dashed: true, arrow: both,    # arrow: end | both | none
     from_side: bottom, to_side: top,                            # optional side override
     via: [[400, 300], [400, 500]]}                              # optional waypoints, absolute canvas coords
legend: {blue: "Existing", green: "New"}   # optional; or a list of {color, label, dashed}
```

### Dense, document-style HLDs

For tender or design documents where every box carries a short description, zones hold zones, and the page has column
titles and text panels. Full example: [`examples/family-wifi-hld.yaml`](examples/family-wifi-hld.yaml).

```yaml
headers:                                   # dark bands above the zones
  - {label: Channels, zones: [channels]}
zones:
  - {id: channels, label: Channels, frame: false}
  - {id: zone_a, parent: channels, label: "Zone A - Parent device", color: blue}        # zone inside a zone
  - {id: app, parent: zone_a, label: "Host App (existing)", desc: "login & session",    # a box that holds boxes
     fill: true, align: center, color: blue}
  - {id: core, label: "Zone C - Platform", note: "Cloud-hosted", cols: 3, color: green}  # note: right of the header
  - {id: stores, parent: core, label: "Data stores", frame: label, row: 3, col: 1, colspan: 2, color: purple}
nodes:
  - {id: mini, zone: app, label: "Miniapp", desc: "pairing, policy, reports", dashed: true, color: green}
  - {id: gw, zone: core, label: "API GATEWAY", vertical: true, solid: true, row: 0, col: 0, rowspan: 4}
  - {id: policy, zone: core, label: "Policy Management", desc: "app, time and web policies"}
edges:
  - "mini->gw: token"
  - "gw->stores"                           # an edge may end on a zone border
panels:                                    # text boxes under the diagram
  - {title: Security controls, color: gray, text: ["**Parent:** token validated at the gateway."]}
  - {title: Assumptions, color: yellow, weight: 1.3, text: ["**1. Sync:** self-hosted, data stays in region."]}
```

- `desc`: small text under a bold title; it wraps to the box width.
- `rowspan` / `colspan`: for nodes and child zones. `vertical: true` turns the text 90 degrees (bars); `solid: true` fills the
  box with its stroke color and writes white text.
- `parent`: nests a zone in a cell of its parent's grid. `fill: true` draws it as a solid filled box; `frame: label` shows only
  its caption; `desc` and `note` add a description under and a bold note right of the zone title.
- In `.drawio` a described node is one box with an HTML label (bold title + small description), vertical bars use draw.io's
  vertical text, and panel text keeps its bold runs. Excalidraw has no bold, so the `.excalidraw` shows the same text unbolded.

![dense hld](examples/out/family-wifi-hld.png)

- Zones without `row`/`col` flow left to right, top to bottom. Nodes without `row`/`col` flow inside their zone
  (`cols` columns). `colspan` makes a node span several columns.
- Colors: palette name, `"#rrggbb"` (fill is derived) or `[fill, stroke]`.
- Icons: `icon:` is a path (relative to the spec file) or an `http(s)` URL (svg, png, jpg). A failed icon is a warning, not an error.
- Compact by default: tight gaps, a zone shorter than its grid cell spreads its rows over the cell (`layout: {fill_rows: false}` turns
  that off), and facing boxes with only a narrow gap still get a direct line. A spec where every zone has `row`/`col` is never re-flowed
  by `--orientation`; leave positions open to let diagramkit pick the grid.
- Line hops: where a horizontal edge crosses another edge, it bends into a small arc (`jumps: arc`, default). Set `jumps: none`
  to turn it off, `jump_size: 7` to change the radius. In `.drawio` this maps to draw.io's own `jumpStyle=arc`.
- Routing: edges keep clear of boxes and zone borders where space allows. Each edge picks the side pair with the cleanest route (straight, L, Z or U). Edges that share a box side
  get separate ports; parallel edges get separate lanes. Warnings are printed for any edge that still crosses a box or
  any label that overlaps a box; fix with `from_side`/`to_side` or `via`.

## Icons

**Automatic by default.** A node without `icon` gets one chosen from its label: a real product logo when the label names a known
product (nginx, postgres, redis, kafka, grafana, keycloak, react, dify, ...), otherwise a built-in pictogram matched on words such as
`database`, `user`, `gateway`, `queue`. Logos come from the Simple Icons CDN on first use and are cached under
`~/.cache/diagramkit/logos` (`DIAGRAMKIT_OFFLINE=1` = cache only; offline or unknown names fall back to a pictogram, silently).
Opt out with `icon: none` on a node or `icons: none` in the spec. An explicit `icon:` always wins.

```yaml
nodes:
  - {id: db,  zone: data, label: "PostgreSQL", icon: "builtin:database"}   # built-in, drawn in the theme text color
  - {id: web, zone: edge, label: "Storefront", icon: "icons/web.svg"}      # your file (relative to the spec)
  - {id: r,   zone: data, label: "Redis",      icon: "https://cdn.simpleicons.org/redis"}   # URL, fetched at render time
```

Built-in names: run `diagramkit icons` (user, browser, mobile, server, database, cache, queue, gateway, cloud, lock,
shield, bell, mail, chart, monitor, api, payment, settings, key). They are original MIT pictograms.
Brand logos are not part of the package. The examples use five real product logos (NGINX, Redis, PostgreSQL, Apache Kafka,
Prometheus) kept in `examples/logos/` with `NOTICE.md` (owners, sources, trademark notice); they are **not** covered by this
project's MIT license. For other logos supply your own file or URL and check the owner's brand rules.
Formats: svg, png, jpg. A missing or unreachable icon only produces a warning.

## Landscape and portrait

- `-r portrait` / `-r landscape` (or `orientation:` in the spec) picks the layout whose page shape fits best.
  HLD: tries the grid as written, transposed, and re-flowed with fewer/more zone columns; zones whose nodes have no explicit
  `row`/`col` also get their node columns re-flowed. Among fits it prefers layouts with short hops between connected zones.
  Sequence: lane spacing is tuned (messages and participant names wrap to fit).
- `diagramkit convert FILE.excalidraw portrait|landscape` re-renders an existing file. It works because diagramkit stores
  the spec inside the `.excalidraw` file (extra top-level key `diagramkit`, ignored by Excalidraw). Files that were hand-edited
  in Excalidraw and re-saved lose that key; render from the spec again in that case.
- Pin positions you care about with explicit `row`/`col`; those are kept as written inside a zone.

## Examples

`examples/` has two sequence specs (YAML and JSON) and two HLD specs (a compact one and a dense, document-style one). Rendered outputs are in `examples/out/`.

![checkout hld](examples/out/checkout-hld.png)

Same spec with `-r portrait`:

![checkout hld portrait](examples/out/checkout-hld-portrait.png)

## Python API

```python
from diagramkit import seq, hld
from diagramkit.core import load_spec, write_outputs
d = hld.build(load_spec("spec.yaml"), "my-diagram")
write_outputs(d, "out/", formats=("svg", "png", "drawio"))
print(d.warnings)
```

## Development

```bash
pip install -e ".[dev]" && pytest
```

## License

MIT for the code and built-in icons. Logos in `examples/logos/` are third-party trademarks, see `examples/logos/NOTICE.md`.
