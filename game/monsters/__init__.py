"""Monsters (Claude owner): data-driven species, pure behaviours, Panda3D runtime.

    from monsters import create_monster, update_monsters, set_world
    rec = create_monster(game, 'flower_hopper', (x, y, z))   # appended to game.dummies and game.monsters
    update_monsters(game, dt)                                 # call after game._update_dummies(dt)

Species ids: monsters.species.SPECIES. Balance / evidence status: monsters/balance.json.
Model contract: assets/monsters/CONTRACT.md. Runtime names are imported lazily so data/measurement
tools (monsters.species, monsters.tools.*) work without Panda3D.
"""
_RUNTIME = ('create_monster', 'remove_all_monsters', 'restore_cult_boss_corpse',
            'set_world', 'start_cult_ambush', 'update_monsters')


def __getattr__(name):
    if name in _RUNTIME:
        from . import controller
        return getattr(controller, name)
    if name == 'SPECIES':
        from .species import SPECIES
        return SPECIES
    raise AttributeError(name)
