"""Launch the terrain editor from a repository checkout."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from warno_ag.terrain_editor import main


if __name__ == '__main__':
    raise SystemExit(main())
