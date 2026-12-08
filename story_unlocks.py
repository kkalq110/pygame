"""Ownership rules shared by story controls, inventory and shops."""


def ownership_flag(item_id):
    return f'shop_owned_{item_id}'


def is_unlocked(game, item_id):
    if item_id is None or not getattr(game, 'story_started', False):
        return True
    if item_id == 'W00' and game.first_pickaxe_collected:
        return True
    return bool(game.npc_system['quests'].flags.get(ownership_flag(item_id)))
