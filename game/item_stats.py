"""Equipment balance and shop metadata supplied by the player.

Player-supplied numerical balance is preserved; item text follows the D-2 naming sheet. Ground attack
timing now follows the read-only original SWF's sprite 1711/2218, including
training and bracelet speed bonuses. Evidence: monsters/observations/swf_weapons.json.
The video-derived timings are retained as corroboration, not exact ground truth.
"""
from dataclasses import dataclass
import math


ATTACK_RATES = {'상': 1.25, '중': 1.0, '중하': .875, '하': .75}


def ground_attack_frames(base_speed, training=0, tool_bonus=0):
    """Source AS2 waiting frames + five fixed frames, at 60 game FPS.

    Each wait takes at least one frame even at zero/negative s. A training
    purchase subtracts one from s; the bracelet subtracts two. Never below 8.
    """
    speed=base_speed-max(0,int(training))-max(0,int(tool_bonus))
    return 2*max(1,math.ceil(speed/2))+max(1,math.ceil(speed))+5


@dataclass(frozen=True)
class WeaponStats:
    name: str
    damage: int
    speed: str
    price: int | None
    description: str
    attack_type: str
    max_damage: int | None = None
    observed_cycle_seconds: float | None = None
    source_attack_speed: float | None = None

    @property
    def attack_rate(self):
        return ATTACK_RATES[self.speed]

    def ground_cycle_seconds(self, training=0, tool_bonus=0):
        if self.source_attack_speed is None:return self.observed_cycle_seconds
        return ground_attack_frames(self.source_attack_speed,training,tool_bonus)/60


@dataclass(frozen=True)
class ArmorStats:
    name: str
    defense: int
    health_bonus: int
    price: int | None
    description: str
    stationary_regen: float = 0.0


@dataclass(frozen=True)
class ToolStats:
    name: str
    price: int
    description: str
    passive: bool = False
    strength: int = 0
    knockback: float = 1.0
    instant_acceleration: bool = False
    attack_speed_bonus: int = 0


WEAPONS = {
    None: WeaponStats('맨손', 2, '상', None, '', 'blunt', source_attack_speed=2),
    'W00': WeaponStats('은인의 곡괭이', 4, '중', 150, '손때 묻은 낡은 곡괭이', 'slash', observed_cycle_seconds=13/60, source_attack_speed=4),
    'W09': WeaponStats('주먹돌', 19, '하', 500, '손에 꼭 맞는 묵직한 돌', 'blunt', source_attack_speed=9),
    'W08': WeaponStats('양날 곡괭이', 11, '중', 1200, '땅 파는 데 쓰던 연장', 'slash', source_attack_speed=4),
    'W07': WeaponStats('빛막대', 12, '상', 2000, '빛나지만 결국 때리는 물건', 'blunt', observed_cycle_seconds=8/60, source_attack_speed=1),
    'W06': WeaponStats('긴자루 망치', 55, '하', 3800, '필요 이상으로 자루가 길다', 'blunt', source_attack_speed=9),
    'W05': WeaponStats('가는 칼', 43, '중하', 8282, '허리가 가늘어 불안한 칼', 'slash', source_attack_speed=6),
    'W04': WeaponStats('검은 곡괭이', 66, '중', 14444, '쓰임새를 알 수 없는 곡괭이', 'slash', source_attack_speed=4),
    'W03': WeaponStats('소용돌이 망치', 200, '하', 36900, '머리가 소용돌이처럼 감긴 망치', 'blunt', source_attack_speed=10),
    'W02': WeaponStats('빛칼', 100, '상', None, '', 'slash', source_attack_speed=0),
    'W01': WeaponStats('진홍 곡괭이', 130, '상', None, '', 'slash', max_damage=260, source_attack_speed=2),
}

ARMORS = {
    None: ArmorStats('없음', 0, 0, None, ''),
    'A00': ArmorStats('민소매 작업복', 1, -20, 350, '일꾼들이 입는 얇은 옷'),
    'A01': ArmorStats('낡은 행사 티셔츠', 2, 10, 2009, '오래 입어 몸에 붙는 티셔츠'),
    'A02': ArmorStats('나무 갑옷', 4, 25, 5000, '판자를 엮어 만든 갑옷'),
    'A03': ArmorStats('철판 갑옷', 7, 40, 11000, '두꺼운 철판 갑옷'),
    'A04': ArmorStats('마귀 갑주', 35, -35, 24000, '뿔 달린 검은 갑주'),
    'A05': ArmorStats('진홍 철갑', 10, 50, None, ''),
    'A06': ArmorStats('왕의 갑옷', 20, 100, None, '', stationary_regen=60.0),
}

TOOLS = {
    'mini_pickaxe': ToolStats('작은 곡괭이', 850, '벽에 매달릴 수 있다. E를 누른 채 벽으로 뛰어오른다.'),
    'illuminator': ToolStats('등불', 500, '어둠을 밝히고 숨겨진 것을 비춘다.'),
    'robak_shoes': ToolStats('단숨 신발', 1500, '멈춘 상태에서 곧바로 최고 속도로 달린다.', passive=True, instant_acceleration=True),
    'power_gloves': ToolStats('밀치기 장갑', 1500, '적을 더 멀리 날려 보낸다.', passive=True, knockback=1.5),
    'strength_bracelet': ToolStats('완력 팔찌', 27500, '완력 +2.', passive=True, strength=2, attack_speed_bonus=2),
}
