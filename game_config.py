"""Shared gameplay tuning; public aliases remain available from main."""
from pathlib import Path

from game_assets import PACK


ROOT = Path(__file__).resolve().parent
MODEL_PATH = PACK / "characters/body.glb"
EMPEROR_MODEL_PATH = PACK / "characters/emperor.glb"
MOVE_SPEED = 5.2
GROUND_ACCELERATION = MOVE_SPEED / 0.5
ANIMATION_RATES = {"Run": 1.15, "Hit_Ground": 1.7, "Hit_Air": 1.4}
AIR_ACCELERATION = 13.0
TURN_SPEED = 13.0
JUMP_SPEED = 12.0
GRAVITY = 24.0
PLAYER_RADIUS = 0.30
PLAYER_HEIGHT = 1.72
ATTACK_IMPACT_START = 0.82
ATTACK_IMPACT_END = 0.98
