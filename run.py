"""Run diagramkit straight from this folder, without pip installing it: python <this folder>/run.py hld spec.yaml -o out/"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from diagramkit.cli import main  # noqa: E402

sys.exit(main())
