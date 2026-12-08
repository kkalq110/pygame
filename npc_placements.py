"""Designed 3-D placements; original identities/text remain in npcs/roster.json."""
from building_geometry import to_world


def placements_for(region):
    key=region.get('settlement_id',region['id']);houses={b['id']:b for b in region.get('buildings',[])}
    out=[]
    def inside(npc,house,local=(0,2.4,.14)):
        if house not in houses:return
        b=houses[house]
        if local=='counter':   # behind the shop counter on the right (original shopkeeper spot), facing the room
            local=(b['width']/2-.6,b['depth']*.08,.14)
            out.append(dict(id=npc,pos=list(to_world(b,local)),heading=b['heading']-90,key=npc+'_'+house));return
        out.append(dict(id=npc,pos=list(to_world(b,local)),heading=b['heading'],key=npc+'_'+house))
    def outside(npc,x,y,heading=0,suffix='',z=.03):
        out.append(dict(id=npc,pos=[x,y,z],heading=heading,key=npc+suffix))
    if key=='home_village':
        inside('landlord','rescuer_home',(.6,-.9,.14))    # original npc_mar next to the waking spot (home 110)
    if key=='city':
        inside('pub_waitress','tavern',(0,3.0,.14));inside('pub_drunk','tavern',(2.,1.5,.14))
        inside('foreign_worker','city_gym',(-1.4,1.4,.14))
        if 'tavern' in houses:   # B-7: behind the tavern bar (bar at local y d*.30, depth .9), facing the room
            b=houses['tavern'];out.append(dict(id='bartender',pos=list(to_world(b,(0.,b['depth']*.30+.85,.14))),
                                               heading=b['heading'],key='bartender_tavern'))
        inside('weapon_dealer','city_weapon_shop','counter');inside('skill_dealer','city_skill_shop','counter')
        inside('tool_dealer','secret_tool_shop','counter')
        if 'inn' in houses:   # behind the inn counter (counter at local x w/2-1.6, y -d*.15)
            b=houses['inn'];out.append(dict(id='inn_keeper',pos=list(to_world(b,(b['width']/2-.6,-b['depth']*.15,.14))),
                                            heading=b['heading']-90,key='inn_keeper_inn'))
        outside('walking_man',-31,-3.5,30)
        for i,x in enumerate((-13,5,25)):
            outside('running_kid',x,-3.6,90 if i%2 else -90,str(i))
            outside('toddler',x+3,3.5,180,str(i))
    elif key=='new_continent':
        # The rescued zombie waits beside the boat's landing point, not in front
        # of the later village. Ground height follows this shore's authored spawn.
        outside('hunched_zombie',11.8,1.35,180,z=.315)
    elif key=='village':
        inside('tool_dealer','tool_shop','counter');inside('weapon_dealer','equipment_shop','counter')
        inside('skill_dealer','skill_shop','counter');inside('trainer','gym',(0,2.8,.14))
        outside('poncho_man',-17,-3.7,180);outside('muscle_man',-5,3.8,0)
        outside('rude_villager',18.8,-10,-90)
    return out
