"""Original ranged monster attacks: fixed-aim, finite-lived visible projectiles."""
from __future__ import annotations

import math
from panda3d.core import Vec3

SIZES = {'harpy_bolt': (1.1, .16, .14), 'spore': (.9, .9, .9),
         'cult_shard': (1.65, .3, .34), 'lake_current': (.7, .23, .24), 'moray_orb': (1., 1., 1.)}


def _owner_alive(owner):
    return owner.get('health', 1) > 0 and not owner['root'].isEmpty()


def fire(game,record,target,ranged,*,angle=0.):
    if not _owner_alive(record):
        return None
    origin=record['monster']['visual'].attack_origin()
    start=origin.getPos(game.render);end=Vec3(*target)
    direction=end-start
    if direction.lengthSquared()<1e-8:return None
    direction.normalize()
    if angle:
        turn = math.radians(angle)
        x, y = direction.x, direction.y
        direction.x = math.cos(turn)*x - math.sin(turn)*y
        direction.y = math.sin(turn)*x + math.cos(turn)*y
    model_id=ranged['projectile'];root=game.render.attachNewNode('monster-projectile-'+model_id)
    root.setPos(start)
    visual_factory=getattr(game,'monster_projectile_visual',None)
    if visual_factory is None:
        from .visuals import make_projectile_visual
        visual_factory=lambda kind,parent:make_projectile_visual(game,kind,parent)
    visual=visual_factory(model_id,root)
    visual.setH(180-math.degrees(math.atan2(direction.x,direction.y)))
    record_projectile=dict(root=root,visual=visual,owner=record,direction=direction*float(ranged['speed']),
        damage=float(ranged['damage']),hp=float(ranged['projectile_hp']),age=0.,ttl=8.,size=SIZES[model_id],kind=model_id,
        ignores_defense=bool(ranged.get('ignores_defense')))
    if not hasattr(game,'monster_projectiles'):game.monster_projectiles=[]
    game.monster_projectiles.append(record_projectile)
    return record_projectile


def update_projectiles(game,dt,world,player):
    kept=[]
    for p in getattr(game,'monster_projectiles',[]):
        p['age']+=dt;root=p['root']
        if not _owner_alive(p['owner']) or p['age']>=p['ttl'] or root.isEmpty():
            if not root.isEmpty():root.removeNode()
            continue
        old=root.getPos(game.render);new=old+p['direction']*dt
        delta=new-old;distance=delta.length();steps=max(1,math.ceil(distance/.18));hit=False
        for i in range(1,steps+1):
            point=old+delta*(i/steps)
            if math.hypot(point.x-player[0],point.y-player[1])<.42 and abs(point.z-player[2])<1.25:
                amount = receive_monster_damage(game, p['damage'], ignores_defense=p.get('ignores_defense', False))
                if amount:
                    apply_monster_hit_reaction(game, -p['direction'])
                hit=True;break
            if _blocked_by_world(game, world, point):
                hit=True;break
        if hit:
            root.removeNode();continue
        root.setPos(new);kept.append(p)
    game.monster_projectiles=kept


def receive_monster_damage(game, damage, *, ignores_defense=False):
    # Neutralise the normal defense subtraction for original flat-HP attacks.
    # Use the same core gate for invulnerability and hit reactions.
    if ignores_defense:
        damage += game.equipment.defense
    return game.receive_damage(damage)


def clear_owner_projectiles(game, owner):
    """Remove a defeated monster's shots immediately, including after the world update."""
    shots = getattr(game, 'monster_projectiles', ())
    if not shots:
        return
    kept = []
    for shot in shots:
        if shot['owner'] is owner:
            shot['root'].removeNode()
        else:
            kept.append(shot)
    game.monster_projectiles = kept


def damage_projectiles(game, damage, event_id, overlaps):
    """Apply one uppercut pulse to overlapping live projectiles using unscaled weapon damage."""
    if damage <= 0 or not getattr(game, 'monster_projectiles', ()):
        return
    kept = []
    for shot in game.monster_projectiles:
        root = shot['root']
        if root.isEmpty():
            continue
        if not _owner_alive(shot['owner']):
            root.removeNode()
            continue
        hit_events = shot.setdefault('uppercut_hit_events', set())
        if event_id not in hit_events:
            position = root.getPos(game.render)
            length, width, height = shot['size']
            direction = Vec3(shot['direction'])
            direction.normalize()
            half = Vec3(abs(direction.x) * length + width,
                        abs(direction.y) * length + width,
                        abs(direction.z) * length + height) * .5
            if overlaps(position - half, position + half):
                hit_events.add(event_id)
                shot['hp'] = max(0., shot['hp'] - damage)
        if shot['hp'] <= 0:
            root.removeNode()
        else:
            kept.append(shot)
    game.monster_projectiles = kept


def apply_monster_hit_reaction(game, away):
    """Mirror the core contact-hit response while keeping defense/invulnerability authoritative."""
    game.invulnerable_remaining=.45
    if hasattr(game,'hurt_remaining') and hasattr(game,'actor'):
        name='Hit_Ground' if getattr(game,'grounded',True) else 'Hit_Air'
        control=game.actor.getAnimControl(name)
        if control is not None:
            from game_config import ANIMATION_RATES
            game.hurt_remaining=(control.getNumFrames()-1)/(control.getFrameRate()*ANIMATION_RATES[name])
        game.attacking=False
        effect=getattr(game,'uppercut_effect',None)
        if effect is not None:effect.stop()
        hitbox=getattr(game,'_set_attack_hitbox',None)
        if hitbox is not None:hitbox(False)
        game.velocity_x=game.velocity_y=0.
        if not getattr(game,'grounded',True):
            away=Vec3(away)
            away.z=0
            if away.lengthSquared()>1e-8:
                away.normalize();game.velocity_x=away.x*3.;game.velocity_y=away.y*3.
            game.velocity_z=2.5
        game._play_animation(name,restart=True)


def _blocked_by_world(game, world, point):
    # Floor contact stops shots without letting them pass through raised ledges.
    floor = world.floor_below(game, point.x, point.y, point.z+.08)
    if point.z <= floor+.06:
        return True
    for platform in getattr(game, 'platforms', ()) or ():
        if abs(point.x-platform.x) > platform.width/2 or abs(point.y-platform.y) > platform.depth/2:
            continue
        top = platform.height_at(point.x, point.y) if hasattr(platform, 'height_at') else platform.top
        bottom = getattr(platform, 'bottom', top-platform.thickness)
        if bottom+.04 < point.z < top-.04:
            return True
    return False
