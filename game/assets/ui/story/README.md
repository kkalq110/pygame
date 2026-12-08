# 저장 슬롯과 지역 선택 지도 — 2026-11-28

- 메뉴 `story mode` → 저장 슬롯 3개 → 빈 슬롯은 새 게임 오프닝, 기존 슬롯은 저장한 게임을 재개한다.
- ↑↓ 또는 1~3으로 슬롯 선택, Enter로 시작, N으로 새 게임. 기존 슬롯의 새 게임은 확인 후 시작하며 이전 파일은 `saves/backups/`에 남긴다.
- 선택한 슬롯에는 장비·도구·체력·돈·퀘스트·현재 지역/위치·방문 지역·보스 처치·플레이 시간이 JSON으로 저장된다. F5로 저장할 수 있고, 착지 후 진행 변경 및 30초 간격의 자동 저장을 사용한다.
- 새 저장 파일은 실행 폴더 `saves/slot_1.json`~`slot_3.json`이다. 저장 파일은 Git에서 제외한다. 원작 Flash의 세이브와 GameAI 세이브를 수정하지 않는다.
- 큰 지역 간 출구는 즉시 다음 맵을 불러오는 대신 목적지 선택 지도를 연다. 같은 큰 지역 안의 이동과 첫 섬 home/d1/d2/d3는 그대로 연결된다. M은 지도 열람, 실제 이동은 지역 출구에서 선택한다.
- 지도: ←→/A D 또는 마우스 선택, Enter/E 이동, Esc 돌아가기. 취소하면 출구 안쪽으로 돌아오며 게임은 열린 화면 뒤에서 멈춘다.
- 원본 SWF main 10(저장 슬롯 3개), main 25(world, d1~d10 위치/순서)는 흐름·배치 기준으로만 참고한다. 2026-11-29 저장 화면 그림(save_heading_alpha/slot_saved/slot_empty)은 이 프로젝트 고유 그림으로 교체했다(생성기 `pygame_제작자료/tools/ui_rebuild/build_save_ui.py`). 글꼴은 `assets/fonts`의 Noto Sans/Serif KR(OFL)이다. 원작에서 추출했던 save_background/save_heading/save_stage/save_font/world_map은 런타임에서 빼서 `pygame_제작자료/assets/ui_story_retired_20261129`에 보관했다. icons/는 2026-11-29 D-3에서 이 프로젝트의 3D 아이템 렌더(assets/game_ready/ui)와 고유 실루엣으로 교체했다 (생성기 `pygame_제작자료/tools/ui_rebuild/build_story_icons.py`, 원본은 before/p8_D3_icons_original_20261129). 파일 이름은 장비 id(robak_shoes, power_gloves 등)와 같다.
- 초기 스토리 지도는 원작의 `선택≤진행단계+1` 조건으로 마을·첫 평야가 열려 있다. 현재 구현된 꽃 보스의 처치/방문 이력을 연결했다. 후반의 원작 보스·퀘스트 잠금 전체는 맵·스토리 제작과 함께 연결할 부분이다. `--play` 제작 미리보기에서는 모든 제작 지역을 볼 수 있다.

코드: `save_slots.py`, `story_ui.py`, `region_map_ui.py`, `story_flow.py`; 메뉴와 키 연결은 `main_menu.py`, `main.py`, 출구 연결은 `world_navigation.py`다.

선택 프레임 원본·검토 렌더·검사 로그·수정 전 사본은 형제 폴더 `pygame_제작자료`의 `assets/reference_maps/story_flow`, `assets/world_maps/previews/story_*`, `docs/story_ui_20261128`에 보관한다. 원본 해시는 `source.json`에 기록했다.
