"""HLD / architecture diagrams from a spec: zones on a grid, nodes in a grid inside each zone, auto-routed edges.

Zones can nest (`parent:`): a child zone takes a cell in its parent's grid like a node. Nodes and child zones can span
columns and rows (`colspan`, `rowspan`). Extras for dense, document-style HLDs: node descriptions (`desc`), vertical
bars (`vertical: true`), filled container zones (`fill: true`), zone descriptions and notes, column header bands
(`headers`) and text panels under the diagram (`panels`, with **bold** runs).
"""
from __future__ import annotations

import copy
import math
import re

from pathlib import Path

from .core import (Diagram, SpecError, arrow_el, base, block_width, box_with_text, get_theme, need, register_icon, text_el,
                   text_width, wrap_rich, wrap_text, wrap_words)
from .logos import auto_icon
from .route import EdgeIn, Router, add_jumps

_EDGE = re.compile(r"^\s*([\w.\-]+?)\s*(-->|->)\s*([\w.\-]+)\s*(?::\s*(.*))?$", re.S)
SIDES = ("top", "right", "bottom", "left")

# compact by default; `layout:` in the spec overrides any key. fill_rows spreads a short zone's rows over its grid cell.
LAYOUT = {"node_gap_x": 50, "node_gap_y": 58, "node_gap_y_tight": 24, "zone_gap_x": 50, "zone_gap_y": 52, "zone_pad": 20,
          "zone_header": 38, "margin": 40, "top": 80, "min_node_w": 140, "min_node_h": 52, "fill_rows": True,
          "desc_w": 210, "header_h": 26}
FS, DFS = 13, 11  # node title / description font sizes


def _cells(items, ncols, where, get_rc, get_span):
    """Assign (row, col) to items; explicit when given, else first free cell in row-major order.
    get_span returns (colspan, rowspan)."""
    used, pos = set(), {}

    def area(r, c, cs, rs):
        return {(r + i, c + k) for i in range(rs) for k in range(cs)}

    for it in items:
        r, c = get_rc(it)
        if (r is None) != (c is None):
            raise SpecError(f"{where} '{it['id']}': give both row and col, or neither")
        if r is not None:
            cs, rs = get_span(it)
            if c + cs > ncols:
                raise SpecError(f"{where} '{it['id']}': col {c} + span {cs} exceeds {ncols} columns")
            cells = area(r, c, cs, rs)
            if cells & used:
                raise SpecError(f"{where} '{it['id']}': grid cell already taken")
            used |= cells
            pos[it["id"]] = (r, c)
    for it in items:
        if it["id"] in pos:
            continue
        cs, rs = get_span(it)
        if cs > ncols:
            raise SpecError(f"{where} '{it['id']}': span {cs} exceeds {ncols} columns")
        r = 0
        while True:
            for c in range(ncols - cs + 1):
                cells = area(r, c, cs, rs)
                if not cells & used:
                    used |= cells
                    pos[it["id"]] = (r, c)
                    break
            if it["id"] in pos:
                break
            r += 1
    return pos


def _parse_edge(e, k):
    if isinstance(e, str):
        e = {"edge": e}
    if "edge" in e:
        m = _EDGE.match(e["edge"])
        if not m:
            raise SpecError(f"edges[{k}]: expected 'a->b: label' or 'a-->b: label', got {e['edge']!r}")
        d = {"from": m.group(1), "to": m.group(3), "label": (m.group(4) or "").strip(), "dashed": m.group(2) == "-->"}
        d.update({kk: v for kk, v in e.items() if kk != "edge"})
        return d
    return dict(e)


def _lines(t: str) -> int:
    return len(t.split("\n")) if t else 0


def build(spec: dict, name: str = "hld", theme=None, base_dir=".", orientation=None) -> Diagram:
    spec = copy.deepcopy(spec)
    src = {"kind": "hld", "spec": copy.deepcopy(spec), "base_dir": str(Path(base_dir).resolve())}
    th = get_theme(theme if theme is not None else spec.get("theme"))
    L = {**LAYOUT, **(spec.get("layout") or {})}
    headers = spec.get("headers") or []
    if headers:
        L["top"] += L["header_h"] + 14
    warnings: list[str] = []
    files: dict = {}

    # ------------------------------------------------------------------ ids, nesting
    zones = need(spec, "zones", "spec")
    nodes = need(spec, "nodes", "spec")
    zid = {}
    for k, z in enumerate(zones):
        i = str(need(z, "id", f"zones[{k}]"))
        if i in zid:
            raise SpecError(f"zones: duplicate id '{i}'")
        z["id"] = i
        fr = z.get("frame", True)
        z["_frame"] = "label" if str(fr).lower() == "label" else bool(fr)
        zid[i] = z
    for z in zones:
        p = z.get("parent")
        if p is not None:
            p = str(p)
            if p not in zid:
                raise SpecError(f"zone '{z['id']}': unknown parent '{p}'")
            z["parent"] = p
        seen, cur = set(), z
        while cur.get("parent"):
            if cur["id"] in seen:
                raise SpecError(f"zone '{z['id']}': parent chain loops")
            seen.add(cur["id"])
            cur = zid[cur["parent"]]
    top_zones = [z for z in zones if not z.get("parent")]
    nid = {}
    for k, n in enumerate(nodes):
        i = str(need(n, "id", f"nodes[{k}]"))
        if i in nid or i in zid:
            raise SpecError(f"nodes: duplicate id '{i}' (node and zone ids share one namespace)")
        n["id"] = i
        z = need(n, "zone", f"node '{i}'")
        if z not in zid:
            raise SpecError(f"node '{i}': unknown zone '{z}' (known: {', '.join(zid)})")
        nid[i] = n

    def top_of(i):
        z = zid[nid[i]["zone"]] if i in nid else zid.get(i)
        if z is None:
            return None
        while z.get("parent"):
            z = zid[z["parent"]]
        return z["id"]

    edges = [_parse_edge(e, k) for k, e in enumerate(spec.get("edges") or [])]

    # ------------------------------------------------------------------ node sizes
    sizes = {}
    for n in nodes:
        label = wrap_text(need(n, "label", f"node '{n['id']}'"))
        n["_label"] = label
        vertical = bool(n.get("vertical"))
        if vertical or str(n.get("icon", "")).lower() == "none":
            n["icon"] = None
        elif not n.get("icon") and str(spec.get("icons", "auto")).lower() != "none":
            n["icon"] = auto_icon(" ".join(str(n["label"]).split()))  # logo first, pictogram second
        icon = 52 if n.get("icon") else 0
        n["_desc"] = None
        if vertical:
            w = n.get("w") or _lines(label) * FS * 1.25 + 22
            h = n.get("h") or max(L["min_node_h"], block_width(label, FS) * 1.08 + 48)
        elif n.get("desc"):
            desc = wrap_text(str(n["desc"]))
            title_w = block_width(label, FS) * 1.08
            inner = (n["w"] - 24 - icon) if n.get("w") else max(title_w, min(block_width(desc, DFS), L["desc_w"]))
            w = n.get("w") or max(L["min_node_w"], inner + 24 + icon)
            n["_desc"] = wrap_words(desc, DFS, w - 24 - icon)
            h = n.get("h") or max(L["min_node_h"], _lines(label) * FS * 1.25 + 4 + _lines(n["_desc"]) * DFS * 1.25 + 22)
        else:
            w = n.get("w") or max(L["min_node_w"], block_width(label, FS) + 36 + icon)
            h = n.get("h") or max(L["min_node_h"], _lines(label) * FS * 1.25 + 30)
        sizes[n["id"]] = (w, h)

    # ------------------------------------------------------------------ per-zone grid (children before parents)
    def make_zlayout(cap=None):
        """Per-zone item grid. `cap` re-flows zones whose items have no explicit row/col to that many columns."""
        zl = {}

        def lay(z):
            if z["id"] not in zl:
                for c in zones:
                    if c.get("parent") == z["id"]:
                        lay(c)
                zl[z["id"]] = _zone_layout(z, cap, zl)
            return zl[z["id"]]

        for z in zones:
            lay(z)
        return zl

    def _zone_layout(z, cap, zl):
        items = [n for n in nodes if n["zone"] == z["id"]] + [c for c in zones if c.get("parent") == z["id"]]
        isize = {it["id"]: sizes[it["id"]] if it["id"] in nid else (zl[it["id"]]["w"], zl[it["id"]]["h"]) for it in items}
        ncols = int(z.get("cols", 1))
        if cap and not any(it.get("row") is not None or it.get("col") is not None for it in items):
            ncols = cap
        span = {it["id"]: (min(int(it.get("colspan", 1)), ncols), max(1, int(it.get("rowspan", 1)))) for it in items}
        pos = _cells(items, ncols, "item", lambda it: (it.get("row"), it.get("col")), lambda it: span[it["id"]])
        nrows = max([pos[i][0] + span[i][1] for i in pos] + [0])
        colw = [0.0] * ncols
        for it in items:
            if span[it["id"]][0] == 1:
                c = pos[it["id"]][1]
                colw[c] = max(colw[c], isize[it["id"]][0])
        # columns holding only vertical bars keep their own width when the zone is stretched
        fixed = [False] * ncols
        for c in range(ncols):
            cover = [it for it in items if pos[it["id"]][1] <= c < pos[it["id"]][1] + span[it["id"]][0]]
            fixed[c] = bool(cover) and all(it.get("vertical") and span[it["id"]][0] == 1 for it in cover)
        for c in range(ncols):
            colw[c] = colw[c] or (L["min_node_w"] if not fixed[c] else 40)
        for it in items:  # wide items: grow the spanned columns when too narrow
            sp = span[it["id"]][0]
            if sp > 1:
                c0 = pos[it["id"]][1]
                have = sum(colw[c0:c0 + sp]) + L["node_gap_x"] * (sp - 1)
                if isize[it["id"]][0] > have:
                    for c in range(c0, c0 + sp):
                        colw[c] += (isize[it["id"]][0] - have) / sp
        # rows joined by an edge keep the full gap (room for the line and its label); unlinked rows pack tighter
        linked = set()
        for d in edges:
            a, b = d.get("from"), d.get("to")
            if a in pos and b in pos:
                ra, rb = sorted((pos[a][0], pos[b][0]))
                linked.update(range(ra, rb))
        rowgap = [L["node_gap_y"] if r in linked else min(L["node_gap_y"], L["node_gap_y_tight"]) for r in range(max(nrows - 1, 0))]
        rowh = [0.0] * nrows
        for it in items:
            if span[it["id"]][1] == 1:
                r = pos[it["id"]][0]
                rowh[r] = max(rowh[r], isize[it["id"]][1])
        for it in items:  # tall items: grow the spanned rows when too short
            rs = span[it["id"]][1]
            if rs > 1:
                r0 = pos[it["id"]][0]
                have = sum(rowh[r0:r0 + rs]) + sum(rowgap[r0:r0 + rs - 1])
                if isize[it["id"]][1] > have:
                    for r in range(r0, r0 + rs):
                        rowh[r] += (isize[it["id"]][1] - have) / rs
        frame = z["_frame"]
        pad = L["zone_pad"] if frame is True else 0
        label = wrap_text(str(z.get("label", z["id"]))) if frame else ""
        note = wrap_text(str(z.get("note", ""))) if frame else ""
        cw = sum(colw) + L["node_gap_x"] * (ncols - 1)
        ch = sum(rowh) + sum(rowgap)
        head_w = (block_width(label, 15) * (1.08 if z.get("fill") else 1) + (block_width(note, 12) * 1.08 + 30 if note else 0)
                  + 40) if frame else 0
        wz = max(cw + 2 * pad, head_w)
        desc = wrap_words(wrap_text(str(z["desc"])), DFS, max(wz - 28, 120)) if frame and z.get("desc") else ""
        if frame is True:
            head = L["zone_header"] + (_lines(desc) * DFS * 1.25 + 4 if desc else 0)
        elif frame == "label":
            head = 26 + (_lines(desc) * DFS * 1.25 + 2 if desc else 0)
        else:
            head = 0
        return dict(pos=pos, colw=colw, rowh=rowh, rowgap=rowgap, pad=pad, head=head, w=wz, h=ch + head + pad, frame=frame,
                    items=items, span=span, fixed=fixed, label=label, note=note, desc=desc)

    zlayout = make_zlayout()

    # ------------------------------------------------------------------ top-level zones on the grid
    zcols = int(spec.get("columns") or min(len(top_zones), 3) or 1)
    explicit = _cells(top_zones, max(zcols, max([int(z.get("col", 0)) + 1 for z in top_zones] + [1])), "zone",
                      lambda z: (z.get("row"), z.get("col")), lambda z: (1, 1))
    M = L["margin"]

    zedges = []  # (top zone a, top zone b) of every edge between different top zones: sizes the gutters they pass through
    for d in edges:
        za, zb = top_of(d.get("from")), top_of(d.get("to"))
        if za and zb and za != zb:
            zedges.append((za, zb))

    def grid(zp, zl):
        ncz = max(c for _, c in zp.values()) + 1
        nrz = max(r for r, _ in zp.values()) + 1
        cw, ch = [0.0] * ncz, [0.0] * nrz
        for z in top_zones:
            r, c = zp[z["id"]]
            cw[c] = max(cw[c], zl[z["id"]]["w"])
            ch[r] = max(ch[r], zl[z["id"]]["h"])
        # a gutter grows with the number of edges that have to run through it (one lane per edge), never below the base gap
        cross_c, cross_r = [0] * max(ncz - 1, 0), [0] * max(nrz - 1, 0)
        for za, zb in zedges:
            (ra, ca), (rb, cb) = zp[za], zp[zb]
            if ra == rb and ca == cb:
                continue
            if ca == cb:  # same column, different rows: the edge usually detours through a side gutter (prefer the right one)
                if ncz > 1:
                    cross_c[ca if ca < ncz - 1 else ca - 1] += 1
                continue
            if ra != rb:  # diagonal: a vertical run in the column gutter and a horizontal run in the row gutter
                for r in range(min(ra, rb), max(ra, rb)):
                    cross_r[r] += 1
            for c in range(min(ca, cb), max(ca, cb)):
                cross_c[c] += 1  # same row: only crosses; diagonal: vertical run through the gutter
        lane = L.get("lane", 14)
        gx = [max(L["zone_gap_x"], lane * min(n, 8) + 36) for n in cross_c]
        gy = [max(L["zone_gap_y"], lane * min(n, 8) + 36) for n in cross_r]
        xs_ = [M + sum(cw[:c]) + sum(gx[:c]) for c in range(ncz)]
        ys_ = [L["top"] + sum(ch[:r]) + sum(gy[:r]) for r in range(nrz)]
        return dict(pos=zp, cellw=cw, cellh=ch, xs=xs_, ys=ys_, gw=xs_[-1] + cw[-1] + M, gh=ys_[-1] + ch[-1] + M)

    orientation = orientation or spec.get("orientation")
    if orientation not in (None, "auto", "landscape", "portrait"):
        raise SpecError("orientation must be landscape, portrait or auto")
    plan = grid(explicit, zlayout)
    if orientation in ("landscape", "portrait"):
        lo, hi = (1.3, 2.0) if orientation == "landscape" else (0.55, 0.9)
        cands = [("as-is", explicit)]
        if not all(z.get("row") is not None and z.get("col") is not None for z in top_zones):
            # re-flow only when the author left zone positions open; fully pinned grids are kept as written
            cands.append(("transposed", {k: (c, r) for k, (r, c) in explicit.items()}))
            flat = [{"id": z["id"]} for z in top_zones]
            for k in range(1, len(top_zones) + 1):
                cands.append((f"flow{k}", _cells(flat, k, "zone", lambda z: (None, None), lambda z: (1, 1))))
        best = None
        for cap in [None, 1, 2, 3, 4, 5, 6]:
            zl_c = make_zlayout(cap)
            for label, zp in cands:
                g = grid(zp, zl_c)
                asp = (g["gw"] + 2 * M) / (g["gh"] + M + 60)
                dev = 0.0 if lo <= asp <= hi else abs(math.log(asp / (lo if asp < lo else hi)))
                near = sum(abs(zp[x][0] - zp[y][0]) + abs(zp[x][1] - zp[y][1]) for x, y in zedges)  # short zone hops
                cost = 3 * dev + 0.02 * near + (0 if label == "as-is" else 0.04) + (0 if cap is None else 0.04)
                if best is None or cost < best[0] - 1e-9:
                    best = (cost, g, zl_c)
        plan, zlayout = best[1], best[2]
    zpos, cellw, cellh, xs, ys, gw, gh = (plan[k] for k in ("pos", "cellw", "cellh", "xs", "ys", "gw", "gh"))

    # ------------------------------------------------------------------ render zones (recursively) and nodes
    groups, node_els, label_els = [], [], []
    rects, soft, zrects, zone_rects = {}, [], [], {}

    def render_zone(z, zx, zy, zw, zh):
        zl = zlayout[z["id"]]
        fill, stroke = th.color(z.get("color", "gray"))
        frame, filled = zl["frame"], bool(z.get("fill"))
        zone_rects[z["id"]] = (zx, zy, zx + zw, zy + zh)
        if frame is True:
            dashed = z.get("dashed", not filled)
            groups.append(base("rectangle", "g-" + z["id"], zx, zy, zw, zh, strokeColor=stroke,
                               backgroundColor=fill if filled else "transparent", strokeWidth=2 if filled else 1,
                               strokeStyle="dashed" if dashed else "solid", roundness={"type": 3}))
            zrects.append((zx, zy, zx + zw, zy + zh))
        if frame:
            inset = 14 if frame is True else 0
            center = z.get("align") == "center"
            lab = zl["label"]
            lw = block_width(lab, 15) * (1.08 if filled else 1) + 6
            lx, lwid = (zx, zw) if center else (zx + inset, lw)
            label_els.append(text_el("gl-" + z["id"], lx, zy + 8, lab, 15, color=stroke, align="center" if center else "left",
                                     w=lwid, h=20 * _lines(lab), bold=filled))
            cx0 = zx + (zw - lw) / 2 if center else zx + inset
            soft.append((cx0 - 4, zy + 6, cx0 + lw + 4, zy + 8 + 20 * _lines(lab) + 4))
            if zl["desc"]:
                dy = zy + 8 + 20 * _lines(lab) + 2
                dw = zw - 2 * inset
                e = text_el("gd-" + z["id"], zx + inset, dy, zl["desc"], DFS, color=th.subtext,
                            align="center" if center else "left", w=dw, h=_lines(zl["desc"]) * DFS * 1.25)
                e["autoResize"] = False
                label_els.append(e)
            if zl["note"]:
                nw = block_width(zl["note"], 12) * 1.08 + 6
                label_els.append(text_el("gn-" + z["id"], zx + zw - inset - nw, zy + 10, zl["note"], 12, color=stroke,
                                         align="right", w=nw, h=16 * _lines(zl["note"]), bold=True))
        # stretch the non-fixed columns to the zone width
        pad = zl["pad"]
        ncol = len(zl["colw"])
        extra = zw - 2 * pad - (sum(zl["colw"]) + L["node_gap_x"] * (ncol - 1))
        flex = [c for c in range(ncol) if not zl["fixed"][c]] or list(range(ncol))
        colw = [w + (extra / len(flex) if c in flex else 0) for c, w in enumerate(zl["colw"])]
        colx = [zx + pad + sum(colw[:k]) + L["node_gap_x"] * k for k in range(ncol)]
        # a zone shorter than its cell: grow the rows first (up to +60%), spread what is left (single row: center it)
        rowh = list(zl["rowh"])
        nr = len(rowh)
        free = zh - zl["head"] - zl["pad"] - sum(rowh) - sum(zl["rowgap"])
        vgap = voff = 0.0
        if nr and free > 1 and L.get("fill_rows", True) and frame is True:
            avg = sum(rowh) / nr
            grow = min(free / nr, 0.6 * avg)
            rowh = [h + grow for h in rowh]
            free -= grow * nr
            if free > 1:
                vgap, voff = (free / (nr - 1), 0.0) if nr > 1 else (0.0, free / 2)
        rowy = [zy + zl["head"] + voff + sum(rowh[:k]) + sum(zl["rowgap"][:k]) + vgap * k for k in range(nr)]
        for it in zl["items"]:
            rr, cc = zl["pos"][it["id"]]
            cs, rs = zl["span"][it["id"]]
            wcell = sum(colw[cc:cc + cs]) + L["node_gap_x"] * (cs - 1)
            hcell = sum(rowh[rr:rr + rs]) + sum(zl["rowgap"][rr:rr + rs - 1]) + vgap * (rs - 1)
            if it["id"] in zid:
                render_zone(it, colx[cc], rowy[rr], wcell, hcell)
            else:
                render_node(it, z, colx[cc], rowy[rr], wcell, hcell)

    def render_node(n, z, cx, cy, wcell, hcell):
        w, h = sizes[n["id"]]
        if not n.get("h"):
            h = max(h, hcell)  # grown row (or spanned rows): the box fills it
        w = min(w, wcell) if (n.get("w") or n.get("vertical")) else wcell
        x = cx + (wcell - w) / 2
        y = cy + (hcell - h) / 2
        nfill, nstroke = th.color(n.get("color", z.get("color", "gray")))
        tcolor, dcolor = th.text, th.subtext
        if n.get("solid"):
            nfill, tcolor, dcolor = nstroke, "#ffffff", "#ffffff"
        icon_id = register_icon(files, n["icon"], base_dir, warnings, th.text) if n.get("icon") else None
        off = 52 if icon_id else 0
        align = n.get("align", "center")
        dashed = bool(n.get("dashed"))
        i = n["id"]
        if n.get("vertical") or n["_desc"]:
            cd = {"title": n["_label"], "font": FS, "color": tcolor, "spacingLeft": off}
            node_els.append(base("rectangle", "n-" + i, x, y, w, h, backgroundColor=nfill, strokeColor=nstroke, strokeWidth=2,
                                 strokeStyle="dashed" if dashed else "solid", roundness={"type": 3}, groupIds=["grp-" + i],
                                 customData=cd))
            if n.get("vertical"):
                cd["vertical"] = True
                tw, tht = block_width(n["_label"], FS) * 1.08 + 4, _lines(n["_label"]) * FS * 1.25
                t = text_el("t-" + i, x + w / 2 - tw / 2, y + h / 2 - tht / 2, n["_label"], FS, color=tcolor, w=tw, h=tht,
                            bold=True, angle=1.5 * math.pi, extra={"in_node": i})
                t["groupIds"] = ["grp-" + i]
                node_els.append(t)
            else:
                cd.update({"desc": " ".join(str(n["desc"]).split()), "desc_font": DFS, "desc_color": dcolor})
                tl, dl = _lines(n["_label"]), _lines(n["_desc"])
                bh = tl * FS * 1.25 + 4 + dl * DFS * 1.25
                ty = y + (h - bh) / 2
                pad = 20 if align == "left" else 12
                tx, tw = x + off + pad, w - off - 2 * pad
                for el in (text_el("t-" + i, tx, ty, n["_label"], FS, color=tcolor, align=align, w=tw, h=tl * FS * 1.25,
                                   bold=True, extra={"in_node": i}),
                           text_el("d-" + i, tx, ty + tl * FS * 1.25 + 4, n["_desc"], DFS, color=dcolor, align=align, w=tw,
                                   h=dl * DFS * 1.25, extra={"in_node": i})):
                    el["groupIds"] = ["grp-" + i]
                    el["autoResize"] = False
                    node_els.append(el)
        else:
            pad = 20 if align == "left" else 0  # left-aligned text needs breathing room from the border
            node_els.extend(box_with_text(i, x, y, w, h, n["_label"], nfill, nstroke, fs=FS, text_color=tcolor,
                                          dashed=dashed, text_x=x + off + pad, text_w=w - off - 2 * pad, align=align))
        if icon_id:
            node_els.append(base("image", "img-" + i, x + 10, y + h / 2 - 17, 34, 34, fileId=icon_id, status="saved",
                                 scale=[1, 1], groupIds=["grp-" + i], strokeColor="transparent"))
        rects[i] = (x, y, x + w, y + h)

    for z in top_zones:
        r, c = zpos[z["id"]]
        render_zone(z, xs[c], ys[r], cellw[c], cellh[r])

    # ------------------------------------------------------------------ column header bands
    for k, hd in enumerate(headers):
        over = [str(x) for x in (hd.get("zones") or [])]
        bad = [x for x in over if x not in zone_rects]
        if not over or bad:
            raise SpecError(f"headers[{k}]: 'zones' must list zone ids (unknown: {', '.join(bad) or 'none given'})")
        x0 = min(zone_rects[x][0] for x in over)
        x1 = max(zone_rects[x][2] for x in over)
        if hd.get("color"):
            hfill = th.color(hd["color"])[1]
        else:
            hfill = th.text
        hy = L["top"] - L["header_h"] - 14
        els = box_with_text(str(k), x0, hy, x1 - x0, L["header_h"], wrap_text(str(need(hd, "label", f"headers[{k}]"))),
                            hfill, hfill, fs=13, text_color=th.bg, prefix="hd-", tprefix="hdt-", gid="grp-hd-" + str(k))
        els[0]["roundness"] = {"type": 3}
        els[1]["customData"] = {"bold": True}
        node_els.extend(els)

    # ------------------------------------------------------------------ edges
    edges_in, raw_edges = [], []
    targets = dict(rects)
    containers = set()
    for k, d in enumerate(edges):
        a, b = need(d, "from", f"edges[{k}]"), need(d, "to", f"edges[{k}]")
        for end in (a, b):
            if end in rects:
                continue
            if end in zone_rects:
                targets[end] = zone_rects[end]
                containers.add(end)
                continue
            raise SpecError(f"edges[{k}]: unknown node or zone '{end}'")
        for key in ("from_side", "to_side"):
            if d.get(key) and d[key] not in SIDES:
                raise SpecError(f"edges[{k}]: {key} must be one of {SIDES}")
        via = [tuple(v) for v in d.get("via", [])]
        edges_in.append(EdgeIn(f"{k}", a, b, wrap_text(d.get("label", "")), via, d.get("from_side"), d.get("to_side")))
        raw_edges.append(d)
    router = Router(targets, (M / 2, L["top"] - 20, gw - M / 2, gh - M / 2 + 10), soft, zrects, containers)
    routes = router.route_all(edges_in)

    edge_els = []
    maxx, maxy = gw, gh
    jumps = spec.get("jumps", "arc")
    if jumps not in ("arc", "none"):
        raise SpecError("jumps must be 'arc' or 'none'")
    jsize = float(spec.get("jump_size", 7))
    hopped = add_jumps([rt.pts for rt in routes], jsize) if jumps == "arc" else [rt.pts for rt in routes]
    for k, (rt, d) in enumerate(zip(routes, raw_edges)):
        head = d.get("arrow", "end")
        el = arrow_el(f"e-{k}", hopped[k], th.edge, dashed=bool(d.get("dashed")), head=head)
        el["customData"] = {"route": [list(p) for p in rt.pts], "jumps": jumps, "jumpSize": jsize}  # orthogonal route, for draw.io
        edge_els.append(el)
        warnings += rt.problems
        for p in rt.pts:
            maxx, maxy = max(maxx, p[0] + M / 2), max(maxy, p[1] + M / 2)
        if rt.label_box:
            x0, y0, x1, y1 = rt.label_box
            label_els.append(base("rectangle", f"lb-{k}", x0, y0, x1 - x0, y1 - y0, backgroundColor=th.bg, strokeColor="transparent"))
            label_els.append(text_el(f"el-{k}", x0 + 1, y0 + 1, rt.edge.label, 11, color=th.msg_text, w=x1 - x0 - 2, h=y1 - y0 - 2))

    # ------------------------------------------------------------------ text panels under the diagram
    panels = spec.get("panels") or []
    py = max(gh, maxy) - M / 2 + 24
    if panels:
        total_w = gw - 2 * M
        gap = 24
        weights = [float(p.get("weight", 1)) for p in panels]
        avail = total_w - gap * (len(panels) - 1)
        built, ph = [], 0.0
        px = M
        for k, (p, wt) in enumerate(zip(panels, weights)):
            pw = avail * wt / sum(weights)
            body = p.get("text", "")
            if isinstance(body, list):
                body = "\n".join(str(x) for x in body)
            text, rich = wrap_rich(wrap_text(str(body)), DFS, pw - 32)
            title = wrap_text(str(p.get("title", "")))
            th_ = _lines(title) * 14 * 1.25 + 8 if title else 0
            h = 14 + th_ + _lines(text) * DFS * 1.25 + 16
            built.append((k, p, px, pw, title, th_, text, rich))
            ph = max(ph, h)
            px += pw + gap
        for k, p, px, pw, title, th_, text, rich in built:
            fill, stroke = th.color(p.get("color", "gray"))
            node_els.append(base("rectangle", f"pn-{k}", px, py, pw, ph, backgroundColor=fill, strokeColor=stroke, strokeWidth=1,
                                 strokeStyle="dashed" if p.get("dashed") else "solid", roundness={"type": 3}))
            if title:
                label_els.append(text_el(f"pnt-{k}", px + 16, py + 14, title, 14, color=stroke, align="left", w=pw - 32,
                                         h=_lines(title) * 14 * 1.25, bold=True))
            e = text_el(f"pnb-{k}", px + 16, py + 14 + th_, text, DFS, color=th.text, align="left", w=pw - 32,
                        h=_lines(text) * DFS * 1.25, rich=rich)
            e["autoResize"] = False
            label_els.append(e)
        maxy = max(maxy, py + ph + M / 2)
        py += ph + 16
    else:
        py = gh + 10

    # ------------------------------------------------------------------ legend
    legend = spec.get("legend")
    items = []
    if isinstance(legend, dict):
        items = [{"color": c, "label": t} for c, t in legend.items()]
    elif isinstance(legend, list):
        items = [{"color": i["color"], "label": i["label"], "dashed": i.get("dashed", False)} for i in legend]
    ly = py
    if items:
        lx = M
        for k, it in enumerate(items):
            fill, stroke = th.color(it["color"])
            node_els.append(base("rectangle", f"lg-{k}", lx, ly, 40, 24, backgroundColor=fill, strokeColor=stroke, strokeWidth=2,
                                 strokeStyle="dashed" if it.get("dashed") else "solid", roundness={"type": 3}))
            tw = text_width(str(it["label"]), 12) + 6
            label_els.append(text_el(f"lgt-{k}", lx + 50, ly + 3, str(it["label"]), 12, color=th.text, align="left", w=tw, h=18))
            lx += 50 + tw + 40
        maxx = max(maxx, lx)
        maxy = max(maxy, ly + 24 + M / 2)

    W = max(maxx, block_width(wrap_text(spec.get("title", "")), 22) + 80)
    H = maxy
    title = wrap_text(spec.get("title", ""))
    if title:
        label_els.append(text_el("title", 0, 8, title, 22, color=th.text, w=W, h=30))
    if spec.get("subtitle"):
        label_els.append(text_el("sub", 0, 42, wrap_text(spec["subtitle"]), 12, color=th.subtext, w=W, h=18))
    els = groups + edge_els + node_els + label_els
    return Diagram(name, els, W, H, th, files, warnings, src)
