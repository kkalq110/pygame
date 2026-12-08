"""The active exported assets; older production sources remain in their folders."""
import json
from pathlib import Path
PACK=Path(__file__).resolve().parent/'assets/game_ready'
MANIFEST=json.loads((PACK/'manifest.json').read_text(encoding='utf8'))
def asset(relative): return PACK/relative
