# 곡괭이 Python 3D 게임

프로젝트 폴더에서 Python 3.12와 `requirements.txt`의 기존 패키지로 실행합니다.

```powershell
python main.py
```

실제 3D 메인 화면에서 클릭 또는 ↑↓/Enter로 선택합니다. story mode는 현재 맵을 시작하고 F10으로 메뉴에 돌아옵니다. help/info를 열 수 있으며 challenge 콘텐츠는 준비 중입니다. `python main.py --play`는 맵으로 바로 들어갑니다.

2026-11-27부터 기본 시작은 원작의 첫 조작 장소인 집 안 `intro_house`입니다. 메뉴에서 story mode를 처음 선택하면 맨손으로 시작해 E로 첫 곡괭이를 줍습니다. 원작 시작 컷신과 이후 좀비전·귀환·배 장면은 아직 미구현입니다. 현재 출구 연결은 제작된 지역을 탐색하기 위한 3D 동선이며 완성된 원작 퀘스트 흐름이 아닙니다. `--play`로 직접 여는 제작 미리보기는 기존 기본 장비를 유지합니다.

가까운 일반 경계에는 희미한 파동이 나타나고, 지역 이동 출구는 목적지 이름과 일렁임으로 표시됩니다. 경계 출구는 다가가면 이동하고 건물 문은 E로 들어갑니다. 화면의 목표·거리·화살표와 바닥 표식을 따라가고 Tab으로 목적지를 바꿉니다. 보스 방 출구는 처치 전 양쪽 모두 잠깁니다. F7 / Shift+F7은 별도의 제작 맵 비교 순서입니다. 기존 테스트 맵은 `python main.py --play --region training`, 마을은 `--region village`, 첫 꽃·개 전투는 `--region night_forest`, 거대 꽃은 `--region flower_arena`로 엽니다. `python main.py --list-regions`는 창 없이 목록만 표시합니다.

원작 영상 사진 합성은 `assets/reference_maps/world_map_atlas.png`와 각 `stitched/*/map.png`, 새 Blender 원본은 `assets/source_blend/reference_world_maps_20261125.blend`와 `reference_monsters_20261125.blend`입니다. 제작 상태와 근거·미확인은 `assets/world_maps/README.md` 및 `docs/map_rebuild_20261125/`에 기록합니다. 전체 게임 완성본은 아니며, 원작 지형을 확인한 부분과 배치 초안을 구분했습니다.

## 조작

- WASD 이동, Space 점프, 좌클릭 공격, 우클릭 드래그 시점, 휠로 거리 조절.
- O 옵션: 화면 품질, 음량, 플레이 시간, 캐릭터 상태, 최근 기록, 저장과 귀환.
- 장비창은 마을의 보관 상자 앞에서 E로 엽니다. Esc를 눌러 닫습니다.
- Q 올려치기, F 차지, 지상 차지 중 Q 돌진베기. R은 사용하지 않습니다.
- C 갓 오브 곡괭이 차징판, Shift+C 비차징 비교판. A06 제왕의 갑옷과 W01 화사장력 곡괭이 조합은 강화판입니다.
- X 도플갱어: 최대 HP20%를 소모하고 소모 HP×.2초 동안 .35초 지연으로 동작합니다. 일반 공격·올려치기에 피해를 추가합니다.
- 사망 후 E로 마을의 보관 상자 앞에서 부활합니다. 신대륙에 도착하기 전에는 구조자의 집으로 돌아갑니다. 살아 있는 동안 E는 상자 등과 상호작용합니다. 미니 곡괭이는 공중에서 벽 가까이 E 유지·Space 벽 점프, 일루미네이터는 E로 켜고 끕니다.
- T 플레이어 체력과 허수아비를 복구합니다.

기존 `training` 맵에는 앞쪽 양옆의 높은 벽, 오른쪽 앞의 어두운 동굴과 숨은 상자가 남아 있습니다. Space는 착지 후 다시 쓸 수 있습니다. 낙사해도 E를 눌러 부활합니다. 제왕 갑옷은 갓 스킬 사용 중에도 유지합니다. 직접 정한 휠 줌 거리를 유지합니다.

## 개발과 검사

`main.py`는 실행·입력·프레임 갱신, `game_world.py`는 맵/캐릭터/HUD 구성, `game_combat.py`는 공격/피해/타깃 물리, `game_config.py`는 공통 수치입니다. 장비·도구·스킬은 기존 개별 모듈을 사용합니다. 필요한 파일은 `GPT_HANDOFF.md`에서 찾을 수 있습니다.

```powershell
python -m unittest discover -p "test_*.py" -v
python main.py --test
python docs/main_menu_integration_20261029/check_integration.py
```

갓 스킬만 확인하려면 `python god_of_pickaxe_test.py`, 강화판은 `--empowered`를 사용합니다. `--screenshot PATH`와 `--menu-screenshot PATH`는 창 없는 게임/메뉴 캡처입니다.

활성 게임 에셋은 `assets/game_ready/`, 메인 화면은 `assets/main_menu_3d/`, 제작 원본은 `assets/source_blend/`입니다. 최신 메뉴 Blender는 `main_menu_3d_depth.blend`입니다. 파일 정리/백업과 검사 기록은 `docs/optimization_20261106/`에 남깁니다. 이전 누적 안내 전문은 `docs/optimization_20261106/before/`에 보관했습니다.
<!-- story-ui-current-20261128 -->
최신 조작: Space는 지상에서 한 번만 점프한다(일반 2단 점프 없음). E로 벽에 매달린 상태의 벽 점프는 기존대로다. HP바, 3D 풍경 위 저장 슬롯, 점진적 지역 전환 페이드가 적용됐다. 첫섬 d1은 단일점프 경로로 수정됐다. 전체 원작 방과 서사는 계속 제작 중이며 최신 상태는 GPT_HANDOFF.md를 우선한다.

2026-11-28: `py -3.12 main.py`로 메인 화면을 연다. story mode에서 저장 슬롯3개를 고른 뒤 빈 슬롯은 오프닝, 기존 슬롯은 이어하기로 들어간다. F5 저장, M 지역 지도 열람. 큰 지역 간 출구에서 지도 목적지를 고르면 이동한다. 저장은 `saves/`에 있고 기존 Flash/GameAI 저장과 별개다. `--play`는 이 시작 흐름을 건너뛰는 제작 미리보기다. 자세한 기록은 assets/ui/story/README.md. 하늘은 흰색에 가깝게 수정했고 실제 게임에서 확인했다. 지역·컷신은 원작 자료와 계속 대조 제작 중이다.
