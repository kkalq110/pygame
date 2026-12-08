"""Three independent, atomic JSON saves for the remake (never Flash .sol data)."""
from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import tempfile

DEFAULT_DIRECTORY = Path(__file__).resolve().parent / 'saves'
LEGACY_DIRECTORY = DEFAULT_DIRECTORY.parent.parent / 'saves'
SLOT_COUNT = 3


class SaveError(ValueError):
    pass


def validate_state(value):
    """Reject malformed data before replacing a save or touching the live game."""
    if not isinstance(value, dict):
        raise SaveError('저장된 게임 상태를 읽을 수 없습니다.')
    state = deepcopy(value)
    if not isinstance(state.get('region'), str) or not state['region']:
        raise SaveError('저장된 지역 정보가 없습니다.')
    position = state.get('position')
    if not isinstance(position, list) or len(position) != 3:
        raise SaveError('저장된 위치 정보가 올바르지 않습니다.')
    for number in (*position, state.get('heading', 0), state.get('health', 100),
                   state.get('base_max_health', 100), state.get('play_seconds', 0)):
        if isinstance(number, bool) or not isinstance(number, (int, float)) or not math.isfinite(number):
            raise SaveError('저장된 수치가 올바르지 않습니다.')
    for name in ('gold', 'attack_speed_upgrades', 'world_stage'):
        number = state.get(name, 1 if name == 'world_stage' else 0)
        if isinstance(number, bool) or not isinstance(number, int) or number < 0:
            raise SaveError('저장된 진행 수치가 올바르지 않습니다.')
    if state.get('base_max_health', 100) <= 0 or state.get('play_seconds', 0) < 0:
        raise SaveError('저장된 체력·플레이 시간이 올바르지 않습니다.')
    equipment = state.setdefault('equipment', {})
    if not isinstance(equipment, dict) or not isinstance(state.get('quests', {}), dict):
        raise SaveError('저장된 장비·퀘스트 정보가 올바르지 않습니다.')
    for name in ('weapon', 'armor', 'tool'):
        if equipment.get(name) is not None and not isinstance(equipment[name], str):
            raise SaveError('저장된 장비 정보가 올바르지 않습니다.')
    for name in ('passive_tools',):
        if not isinstance(equipment.get(name, []), list) or any(not isinstance(x, str) for x in equipment.get(name, [])):
            raise SaveError('저장된 도구 정보가 올바르지 않습니다.')
    for name in ('visited', 'defeated_bosses'):
        if not isinstance(state.get(name, []), list) or any(not isinstance(x, str) for x in state.get(name, [])):
            raise SaveError('저장된 지도 정보가 올바르지 않습니다.')
    home = state.get('respawn_home')
    if home is not None and (not isinstance(home, dict)
                             or any(not isinstance(home.get(key), str) or not home[key] for key in ('region', 'room'))):
        raise SaveError('저장된 부활 지점을 읽을 수 없습니다.')
    return state


class SaveStore:
    def __init__(self, directory=None):
        default_directory = DEFAULT_DIRECTORY
        if not default_directory.exists() and LEGACY_DIRECTORY.is_dir():
            default_directory = LEGACY_DIRECTORY
        self.directory = Path(directory) if directory is not None else Path(os.environ.get('PICKAXE_SAVE_DIR', default_directory))

    def path(self, slot):
        if type(slot) is not int or not 1 <= slot <= SLOT_COUNT:
            raise SaveError('저장 슬롯은 1~3입니다.')
        return self.directory / f'slot_{slot}.json'

    def read(self, slot):
        path = self.path(slot)
        if not path.exists():
            return None
        try:
            data = json.loads(path.read_text(encoding='utf-8'))
            if data.get('schema') != 1 or data.get('slot') != slot:
                raise SaveError('지원하지 않는 저장 파일입니다.')
            if not all(isinstance(data.get(key), str) for key in ('created', 'updated')):
                raise SaveError('저장 날짜 정보가 올바르지 않습니다.')
            data['state'] = validate_state(data.get('state'))
            return data
        except (OSError, UnicodeError, ValueError, TypeError, AttributeError) as error:
            raise SaveError(f'슬롯 {slot}을 읽지 못했습니다. 원본 파일은 유지됩니다.') from error

    def list_slots(self):
        records = []
        for slot in range(1, SLOT_COUNT + 1):
            try:
                records.append(dict(slot=slot, save=self.read(slot), error=None))
            except SaveError as error:
                records.append(dict(slot=slot, save=None, error=str(error)))
        return records

    def write(self, slot, state, *, new_game=False):
        path = self.path(slot)
        state = validate_state(state)
        previous = self.read(slot)  # corrupt/unknown files are never silently overwritten
        now = datetime.now(timezone.utc).isoformat(timespec='seconds')
        data = dict(schema=1, slot=slot, created=now if new_game or previous is None else previous['created'],
                    updated=now, state=state)
        raw = json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False).encode('utf-8')
        self.directory.mkdir(parents=True, exist_ok=True)
        if previous is not None:
            if new_game:
                stamp = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_%f')
                archive = self.directory / 'backups' / f'slot_{slot}_{stamp}.json'
                archive.parent.mkdir(exist_ok=True)
                self._replace(archive, path.read_bytes())
            self._replace(path.with_suffix('.json.bak'), path.read_bytes())
        self._replace(path, raw)
        return data

    @staticmethod
    def _replace(path, raw):
        name = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, prefix=path.name + '.', suffix='.tmp', delete=False) as stream:
                name = stream.name
                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())
            os.replace(name, path)
        finally:
            if name is not None and Path(name).exists():
                Path(name).unlink()
