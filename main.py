"""Start the 3D game from the repository root."""

import runpy
import sys
from pathlib import Path


if __name__ == "__main__":
    game_dir = Path(__file__).resolve().parent / "game"
    sys.path.insert(0, str(game_dir))
    runpy.run_path(str(game_dir / "main.py"), run_name="__main__")
