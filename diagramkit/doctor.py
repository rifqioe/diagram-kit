"""`diagramkit doctor`: say what works, what is missing and the one command that fixes it."""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

from . import __version__

FONT_NAMES = ("arial", "helvetica", "liberationsans", "dejavusans")


def _font_dirs() -> list[Path]:
    home = Path.home()
    dirs = [Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts",
            home / "AppData/Local/Microsoft/Windows/Fonts",
            Path("/System/Library/Fonts"), Path("/Library/Fonts"), home / "Library/Fonts",
            Path("/usr/share/fonts"), Path("/usr/local/share/fonts"), home / ".fonts", home / ".local/share/fonts"]
    return [d for d in dirs if d.is_dir()]


def find_font() -> str | None:
    """Name of the first font file that the PNG renderer can use, or None."""
    for d in _font_dirs():
        try:
            for f in d.rglob("*"):
                n = f.name.lower().replace("-", "").replace(" ", "").replace("_", "")
                if f.suffix.lower() in (".ttf", ".otf", ".ttc") and n.startswith(FONT_NAMES):
                    return f.name
        except OSError:
            continue
    return None


def png_backend() -> tuple[str | None, str]:
    """Render a tiny SVG to PNG; return (backend, error)."""
    from .core import svg_to_png

    svg = '<svg xmlns="http://www.w3.org/2000/svg" width="4" height="4"><rect width="4" height="4" fill="#09f"/></svg>'
    with tempfile.TemporaryDirectory() as td:
        try:
            return svg_to_png(svg, Path(td) / "t.png", 1.0), ""
        except RuntimeError as ex:
            return None, str(ex)


def checks() -> list[tuple[str, bool, str, str]]:
    """(name, ok, detail, fix). Only Python itself is required; the rest limits what can be rendered."""
    py = sys.version_info >= (3, 9)
    out = [("python", py, sys.version.split()[0], "install Python 3.9 or newer")]
    try:
        import yaml  # noqa: F401

        out.append(("pyyaml", True, "YAML specs work", ""))
    except ImportError:
        out.append(("pyyaml", False, "only .json specs work", "pip install --user pyyaml"))
    backend, err = png_backend()
    out.append(("png", bool(backend), backend or "no renderer: .excalidraw, .svg and .drawio are still written",
                "" if backend else "pip install --user resvg-py"))
    font = find_font()
    out.append(("font", bool(font), font or "no Arial/Helvetica/Liberation Sans/DejaVu Sans found: PNG text may be missing",
                "" if font else "install a font such as DejaVu Sans (Linux: apt install fonts-dejavu-core)"))
    return out


def run() -> int:
    print(f"diagramkit {__version__} (python {sys.executable})")
    res = checks()
    for name, ok, detail, _ in res:
        print(f"  {'ok' if ok else 'missing':7}  {name:7} {detail}")
    fixes = [fix for _, ok, _, fix in res if not ok and fix.startswith("pip ")]
    other = [fix for _, ok, _, fix in res if not ok and fix and not fix.startswith("pip ")]
    if fixes:
        pkgs = " ".join(f.split()[-1] for f in fixes)
        print(f"\nfix: {sys.executable} -m pip install --user {pkgs}")
    for f in other:
        print(f"fix: {f}")
    if not fixes and not other:
        print("\nall good")
    return 0 if res[0][1] else 1
