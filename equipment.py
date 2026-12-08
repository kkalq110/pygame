"""Small equipment layer: shared animation clips, two body displays, rigid weapons."""
from direct.actor.Actor import Actor
from itertools import product
import json
import struct
from panda3d.core import Filename,MaterialAttrib,Material,Vec4,Vec3,Point3,GeomVertexReader,Shader,ShaderAttrib
from game_assets import PACK,MANIFEST
from item_stats import WEAPONS, ARMORS, TOOLS

# The source Blender Layer Weight -> Color Ramp is not representable in glTF.
# These are its original linear colors, read from weapon_lineup.blend; the
# white core at Facing=0 blends to the original edge at Facing=.28.
PHOSPHOR_COLORS={'Red cylindrical phosphor':(.8,.025,.065),
                 'Blue cylindrical phosphor':(.015,.07,1.)}


def _material_metadata(filename):
    data=filename.read_bytes()
    length=struct.unpack_from('<I',data,12)[0]
    return {m.get('name'):m for m in json.loads(data[20:20+length]).get('materials',[])}


def _phosphor_shader(pipeline):
    """The normal PBR shader with the original two-color facing ramp restored."""
    from simplepbr import shaderutils
    defines={'MAX_LIGHTS':pipeline.max_lights,'USE_NORMAL_MAP':pipeline.use_normal_maps,
             'USE_EMISSION_MAP':pipeline.use_emission_maps,'ENABLE_SHADOWS':pipeline.enable_shadows,
             'ENABLE_FOG':pipeline.enable_fog,'USE_OCCLUSION_MAP':pipeline.use_occlusion_maps,
             'USE_330':pipeline.use_330,'IS_WEBGL':pipeline._is_webgl,
             'ENABLE_SKINNING':False,'CALC_NORMAL_Z':pipeline.calculate_normalmap_blue}
    vertex=shaderutils._load_shader_str('simplepbr.vert',dict(defines))
    fragment=shaderutils._load_shader_str('simplepbr.frag',dict(defines))
    marker='    vec3 v = normalize(-v_view_position);'
    ramp='''
    // Original Blender Layer Weight (blend=.5), linear ramp 0..0.28.
    float phosphorFacing = 1.0 - abs(dot(n, v));
    vec3 phosphorColor = mix(vec3(.92, .95, 1.0), p3d_Material.baseColor.rgb,
                            clamp(phosphorFacing / .28, 0.0, 1.0));
    base_color.rgb = phosphorColor * v_color.rgb * p3d_ColorScale.rgb;
    diffuse_color = (base_color.rgb * (vec3(1.0) - F0)) * (1.0 - metallic);
    spec_color = mix(F0, base_color.rgb, metallic);
'''
    if marker not in fragment:raise RuntimeError('The PBR phosphor shader hook changed')
    fragment=fragment.replace(marker,marker+ramp)
    marker='    color.rgb += emission;'
    if marker not in fragment:raise RuntimeError('The PBR emission shader hook changed')
    fragment=fragment.replace(marker,'''    float phosphorStrength = max(p3d_Material.emission.r,
        max(p3d_Material.emission.g, p3d_Material.emission.b)) /
        max(max(p3d_Material.baseColor.r, max(p3d_Material.baseColor.g, p3d_Material.baseColor.b)), .0001);
    color.rgb += phosphorColor * phosphorStrength;''')
    return Shader.make(Shader.SL_GLSL,vertex,fragment)

class Equipment:
    def __init__(self,game):
        self.game=game
        self.weapon_id=MANIFEST['default_weapon'];self.armor_id=MANIFEST['default_armor'];self.tool_id='mini_pickaxe'
        self.passive_tools=set()
        self.weapons={e['weapon_id']:e for e in MANIFEST['weapons']}
        self.armors={e['id']:e for e in MANIFEST['armor']}
        self.templates={key:game.loader.loadModel(Filename.fromOsSpecific(str(PACK/entry['file']))) for key,entry in self.weapons.items()}
        self.phosphor_shader=None
        for key,template in self.templates.items():
            metadata=_material_metadata(PACK/self.weapons[key]['file'])
            # Restore W07/W02's actual exported strength and unsupported source
            # ramps. Keep the other weapons' established emission tuning.
            for path in template.findAllMatches('**/+GeomNode'):
                node=path.node()
                for i in range(node.getNumGeoms()):
                    state=node.getGeomState(i);attr=state.getAttrib(MaterialAttrib)
                    if attr:
                        mat=Material(attr.getMaterial());source=metadata.get(mat.getName(),{})
                        power=3.
                        color=list(mat.getEmission())[:3]
                        if key in {'W07','W02'}:
                            power=source.get('extensions',{}).get('KHR_materials_emissive_strength',{}).get('emissiveStrength',1.)
                            color=source.get('emissiveFactor',[0.,0.,0.])
                            for name,original in PHOSPHOR_COLORS.items():
                                if name in mat.getName():
                                    color=original;mat.setBaseColor(Vec4(*original,1));break
                        if max(color)>0:
                            mat.setEmission(Vec4(*(value*power for value in color),0))
                            node.setGeomState(i,state.addAttrib(MaterialAttrib.make(mat)))
        # All V8 assets share the grip origin and +Z shaft, but W00's striking
        # edge points toward -Y and the other exported blades face +Y.
        # A half-turn around the shaft fixes the grip without editing assets.
        self.weapon_bounds={key:template.getTightBounds() for key,template in self.templates.items()}
        self.weapon_bounds['W06']=self._hammer_head_bounds(self.templates['W06'])
        self.actors={'emperor':game.actor};self.mounts={}
        self.install_weapon(game.actor)

    @staticmethod
    def _hammer_head_bounds(template):
        points=[]
        for path in template.findAllMatches('**/+GeomNode'):
            node=path.node()
            for index in range(node.getNumGeoms()):
                attribute=node.getGeomState(index).getAttrib(MaterialAttrib)
                if attribute and 'Black_Grip' in attribute.getMaterial().getName():continue
                reader=GeomVertexReader(node.getGeom(index).getVertexData(),'vertex')
                while not reader.isAtEnd():points.append(template.getRelativePoint(path,reader.getData3()))
        if not points:raise RuntimeError('The long hammer head geometry is missing')
        return (Point3(*(min(p[axis] for p in points) for axis in range(3))),
                Point3(*(max(p[axis] for p in points) for axis in range(3))))

    @property
    def uses_fists(self):return self.weapon_id is None

    @property
    def attack_damage(self):
        stats=WEAPONS[self.weapon_id]
        damage=stats.damage
        if stats.max_damage is not None:
            maximum=max(1.,float(getattr(self.game,'max_health',100.)))
            health=float(getattr(self.game,'health',maximum))
            missing=1.-max(0.,min(1.,health/maximum))
            damage=round(damage+(stats.max_damage-damage)*missing)
        return damage+self.strength_bonus

    @property
    def attack_rate(self):return WEAPONS[self.weapon_id].attack_rate

    @property
    def ground_attack_seconds(self):
        training=getattr(self.game,'attack_speed_upgrades',0)
        bonus=sum(TOOLS[key].attack_speed_bonus for key in self.passive_tools)
        return WEAPONS[self.weapon_id].ground_cycle_seconds(training,bonus)

    @property
    def attack_type(self):return WEAPONS[self.weapon_id].attack_type

    @property
    def god_damage_multiplier(self):return 1.2 if self.attack_type=='slash' else 1.

    @property
    def defense(self):return ARMORS[self.armor_id].defense

    @property
    def max_health_bonus(self):return ARMORS[self.armor_id].health_bonus

    @property
    def stationary_regen(self):return ARMORS[self.armor_id].stationary_regen

    @property
    def strength_bonus(self):return sum(TOOLS[key].strength for key in self.passive_tools)

    @property
    def instant_acceleration(self):return any(TOOLS[key].instant_acceleration for key in self.passive_tools)

    @property
    def knockback_multiplier(self):
        result=1.
        for key in self.passive_tools:result*=TOOLS[key].knockback
        return result

    def hitbox_bounds(self,relative_to,actor=None):
        """Bounds in a stable space: fists or hammer head, never its handle.

        Multiplying local corners forward does not invert an animated joint's
        zero-scale matrix. Invisible frames intentionally have no weapon box.
        """
        actor=actor or self.game.actor
        record=self.mounts.get(id(actor))
        if not record:return None
        node=record['node']
        if node.isEmpty():return None
        if not self.uses_fists and min(abs(v) for v in record['control'].getScale(relative_to))<.001:return None
        if self.uses_fists:
            low,high=Point3(-.12,-.12,-.12),Point3(.12,.12,.16)
        else:low,high=self.weapon_bounds[self.weapon_id]
        points=[relative_to.getRelativePoint(node,Point3(*corner))
                for corner in product(*[(low[i],high[i]) for i in range(3)])]
        return (Point3(*(min(p[axis] for p in points) for axis in range(3))),
                Point3(*(max(p[axis] for p in points) for axis in range(3))))

    def install_weapon(self,actor):
        self._ensure_phosphor_shader()
        original=actor.find('**/Pickaxe_Equipped')
        if not original.isEmpty():original.hide()
        previous=self.mounts.pop(id(actor),None)
        if previous:previous['node'].removeNode()
        control=actor.exposeJoint(None,'modelRoot','hand.R' if self.uses_fists else 'pickaxe_control')
        if control.isEmpty():raise RuntimeError('The exported weapon control is missing')
        if self.uses_fists:node=control.attachNewNode('equipped-unarmed')
        else:
            node=self.templates[self.weapon_id].copyTo(control);node.setName('equipped-'+self.weapon_id)
            if self.weapon_id!='W00':node.setH(180)
        record={'actor':actor,'control':control,'node':node};self.mounts[id(actor)]=record
        if actor is self.game.actor:self._set_game_weapon(record)
        return node

    def _ensure_phosphor_shader(self):
        pipeline=getattr(self.game,'pbr_pipeline',None)
        if self.phosphor_shader is not None or pipeline is None:return
        self.phosphor_shader=_phosphor_shader(pipeline)
        roots=[*self.templates.values(),*[record['node'] for record in self.mounts.values()]]
        for root in roots:
            for path in root.findAllMatches('**/+GeomNode'):
                node=path.node()
                for index in range(node.getNumGeoms()):
                    state=node.getGeomState(index);attribute=state.getAttrib(MaterialAttrib)
                    if attribute and any(name in attribute.getMaterial().getName() for name in PHOSPHOR_COLORS):
                        # Equal-priority leaf state overrides the scene PBR
                        # shader, while the shadow camera's priority 1 wins.
                        node.setGeomState(index,state.addAttrib(ShaderAttrib.make(self.phosphor_shader)))

    def _set_game_weapon(self,record):
        g=self.game;g.weapon_node=record['node'];g.weapon_control=record['control'];g.weapon_reach=.18 if self.uses_fists else self.weapons[self.weapon_id]['length_m']
        bounds=self.hitbox_bounds(g.player_root)
        if bounds:
            low,high=bounds;size=high-low
            g.attack_hitbox.setPos((low+high)*.5);g._resize_weapon_hitbox(Vec3(*(max(.03,v) for v in size)))

    def equip_weapon(self,weapon_id):
        if weapon_id is not None and weapon_id not in self.weapons:raise ValueError(weapon_id)
        if self.game.god_skill.active:return False
        self.weapon_id=weapon_id
        for record in list(self.mounts.values()):self.install_weapon(record['actor'])
        if self.game.god_skill.loaded:self.game.god_skill.weapon=self.mounts[id(self.game.god_skill.actor)]['node']
        self.update_visibility();self.refresh();return True

    def equip_armor(self,armor_id):
        if armor_id not in self.armors and armor_id is not None:raise ValueError(armor_id)
        g=self.game
        if g.god_skill.active:return False
        mode='emperor' if armor_id=='A06' else 'none';self.armor_id=armor_id
        if mode!=g.equipped_armor:
            old=g.actor;name=g.current_animation;old_control=old.getAnimControl(name) if name else None
            frame=old_control.getFrame() if old_control else 0
            if mode not in self.actors:
                actor=Actor(Filename.fromOsSpecific(str(PACK/'characters/body.glb')))
                from skill_uppercut import load_animation
                from skill_charge import load_animations
                load_animation(actor);load_animations(actor);actor.loadAnims({'WallHang':Filename.fromOsSpecific(str(PACK/'animations/WallHang.bam'))});actor.bindAllAnims()
                actor.reparentTo(g.player_root);actor.setColorScale(1.35,1.35,1.35,1);actor.setH(0)
                self.actors[mode]=actor
            old.stop();old.hide();g.actor=self.actors[mode];g.equipped_armor=mode;g.actor.show()
            if id(g.actor) not in self.mounts:self.install_weapon(g.actor)
            else:self._set_game_weapon(self.mounts[id(g.actor)])
            control=g.actor.getAnimControl(name) if name else None
            if control:
                frame=min(frame,control.getNumFrames()-1);g.actor.setPlayRate(old_control.getPlayRate(),name)
                g.actor.pose(name,frame)
                if name in {'Idle','Walk','Run','Fall'}:control.loop(False)
                elif not g.charge.owns_animation and name!='WallHang':g.actor.play(name,fromFrame=frame)
            g.actor.update(force=True)
            g.charge.actor_changed()
            if hasattr(g,'tools'):g.tools.actor_changed()
        self.update_visibility();self.refresh();return True

    def equip_tool(self,tool_id):
        if tool_id is not None and tool_id not in TOOLS:raise ValueError(tool_id)
        if tool_id is not None and TOOLS[tool_id].passive:
            if tool_id in self.passive_tools:self.passive_tools.remove(tool_id)
            else:self.passive_tools.add(tool_id)
            self.refresh();return True
        self.tool_id=None if self.tool_id==tool_id else tool_id
        if hasattr(self.game,'tools'):self.game.tools.selection_changed()
        self.refresh()
        return True

    def refresh(self):
        if hasattr(self.game,'inventory'):self.game.inventory.refresh()
        if hasattr(self.game,'armor_overlay'):
            name=ARMORS[self.armor_id].name if self.armor_id else '없음'
            self.game.armor_overlay.setText('갑옷: '+name)

    def update_visibility(self):
        self._ensure_phosphor_shader()
        hanging=hasattr(self.game,'tools') and self.game.tools.hanging
        if id(self.game.actor) in self.mounts:
            self.game.actor.update(force=True)
            record=self.mounts[id(self.game.actor)];node=record['node'];scale=record['control'].getScale()
            hidden=self.uses_fists or hanging or min(abs(v) for v in scale)<.001
            node.hide() if hidden else node.show()
