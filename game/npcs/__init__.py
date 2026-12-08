"""Town NPCs, dialogue window, quest log and original side quests (Claude owner).

Public API (root wires these into core):
  initialize_npcs, populate_npcs, update_npcs, try_interact_npc, clear_npcs,
  on_enemy_defeated, on_region_enter, on_item_acquired, on_story_event, on_npc_hit, on_npc_greeted, ui_visible, dialogue_open, npc_blockers, shutdown_npcs,
  key_consumed, escape_consumed, handle_escape, show_ui_state
Data: npcs/roster.json (NPC ids, bodies, dialogue + sources), npcs/quests.json (SQ1 / SQ2).
"""
_API = ('initialize_npcs', 'populate_npcs', 'update_npcs', 'try_interact_npc', 'clear_npcs',
        'on_enemy_damaged', 'on_enemy_defeated', 'on_region_enter', 'on_item_acquired', 'on_story_event', 'on_npc_hit', 'on_npc_greeted', 'ui_visible', 'npc_blockers', 'shutdown_npcs',
        'nearest_npc', 'dialogue_open', 'key_consumed', 'escape_consumed', 'handle_escape', 'show_ui_state', 'UI_STATES')


def __getattr__(name):
    if name in _API:
        from . import controller
        return getattr(controller, name)
    raise AttributeError(name)
