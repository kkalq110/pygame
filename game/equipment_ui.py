"""Equipment menu matching the reference arrangement, with the complete asset list."""
from direct.gui.DirectGui import DirectFrame,DirectButton
from direct.gui.OnscreenText import OnscreenText
from panda3d.core import TextNode,TransparencyAttrib,Filename,GeomVertexData,GeomVertexFormat,GeomVertexWriter,GeomTriangles,Geom,GeomNode
from game_assets import PACK,MANIFEST
from item_stats import WEAPONS, ARMORS, TOOLS
from shops.catalog import CATALOGS
from story_unlocks import is_unlocked

class EquipmentUI:
    def __init__(self,game):
        self.game=game;self.visible=False;self.buttons=[];self.equipped=[];self.skill_labels={};self.storage_lid=None
        self.font=game.loader.loadFont(Filename.fromOsSpecific('C:/Windows/Fonts/malgun.ttf').getFullpath())
        heading_path = PACK.parent / 'fonts/NotoSansKR-Regular.otf'
        self.heading_font = game.loader.loadFont(Filename.fromOsSpecific(str(heading_path)).getFullpath())
        self.root=DirectFrame(parent=game.aspect2d,frameSize=(-1.78,1.78,-1,1),frameColor=(0,0,0,.42))
        self.root.setTransparency(TransparencyAttrib.MAlpha)
        self.panel=DirectFrame(parent=self.root,frameSize=(-1.64,1.64,-.85,.86),frameColor=(0,0,0,0))
        self.draw_panel()
        self.text('Equipment',(0,.65),.105,heading=True)
        rows=[('Weapon',.31),('Armor',-.02),('Tool',-.35)]
        for label,y in rows:
            slot=self.slot(-1.39,y,None,None,None);self.equipped.append(slot)
            self.text(label,(-1.39,y-.16),.055,heading=True)
        self.text('장착',(-1.39,.52),.029,color=(.70,.70,.73,1))
        for index,entry in enumerate(MANIFEST['weapons']):
            key = entry['weapon_id']
            self.slot(-1.05+index*.275,.31,key,WEAPONS[key].name,lambda key=key:self.select('weapon',key))
        armor_ids = [entry['id'] for entry in MANIFEST['armor']]
        for index in range(10):
            key = armor_ids[index] if index < len(armor_ids) else None
            self.slot(-1.05+index*.275,-.02,key,ARMORS[key].name if key else None,
                      (lambda key=key:self.select('armor',key)) if key else None)
        tool_ids = [entry['id'] for entry in MANIFEST['tools']]
        tool_ids.extend(key for key, stats in TOOLS.items() if stats.passive)
        for index in range(10):
            key = tool_ids[index] if index < len(tool_ids) else None
            self.slot(-1.05+index*.275,-.35,key,TOOLS[key].name if key else None,
                      (lambda key=key:self.select('tool',key)) if key else None)
        skill_names = {
            product.id: product.name
            for catalog in CATALOGS.values()
            for product in catalog.products
            if product.effect == 'skill'
        }
        for index,entry in enumerate(MANIFEST['skills']):
            x=-.48+index*.32
            name = skill_names[entry['id']]
            self.slot(x,-.64,entry['id'],name,lambda name=name:self.describe(name))
            self.skill_labels[entry['id']]=self.text(entry['key'].upper(),(x,-.795),.026,color=(.9,.82,.82,1))
        self.text('Skill',(-1.39,-.72),.055,heading=True)
        self.description=self.text('장비를 선택하세요.  Esc 닫기',(.20,.51),.032)
        self.text('도구 뒤 세 칸은 각각 켜고 끄는 보조 장비',(.20,.43),.024,color=(.64,.65,.68,1))
        self.remove_weapon = DirectButton(parent=self.root,text='무기 해제 / 맨손',text_font=self.font,text_scale=.019,text_fg=(.85,.85,.88,1),relief=1,frameSize=(-.109,.109,-.015,.015),
                     frameColor=(.14,.14,.16,1),pos=(-1.39,0,.115),command=lambda:self.select('weapon',None))
        self.remove_armor = DirectButton(parent=self.root,text='갑옷 해제',text_font=self.font,text_scale=.02,text_fg=(.85,.85,.88,1),relief=1,frameSize=(-.109,.109,-.015,.015),
                     frameColor=(.14,.14,.16,1),pos=(-1.39,0,-.215),command=lambda:self.select('armor',None))
        self.text('Esc 닫기',(.15,-.94),.03,color=(.8,.8,.82,1))
        self.refresh();self.root.hide()

    def draw_panel(self):
        points=[(-1.49,-.85),(1.49,-.85),(1.64,-.70),(1.64,.71),(1.49,.86),(-1.49,.86),(-1.64,.71),(-1.64,-.70)]
        data=GeomVertexData('equipment-panel',GeomVertexFormat.getV3c4(),Geom.UHStatic)
        vertices=GeomVertexWriter(data,'vertex');colors=GeomVertexWriter(data,'color')
        for x,z in [(0,0),*points]:vertices.addData3(x,0,z);colors.addData4(.055,.058,.064,.94)
        triangles=GeomTriangles(Geom.UHStatic)
        for i in range(8):triangles.addVertices(0,i+1,(i+1)%8+1)
        geometry=Geom(data);geometry.addPrimitive(triangles);node=GeomNode('equipment-panel');node.addGeom(geometry)
        panel=self.panel.attachNewNode(node);panel.setTwoSided(True);panel.setTransparency(TransparencyAttrib.MAlpha)

    def text(self,value,position,scale,*,heading=False,color=(.95,.94,.92,1)):
        return OnscreenText(parent=self.root,text=value,pos=position,scale=scale,font=self.heading_font if heading else self.font,
                            align=TextNode.ACenter,fg=color,mayChange=True)

    def icon_path(self,key):
        path=PACK/'ui'/f'{key}.png'
        return Filename.fromOsSpecific(str(path)).getFullpath() if key and path.exists() else None

    def slot(self,x,y,key,label,command):
        icon=self.icon_path(key)
        button=DirectButton(parent=self.root,frameSize=(-.109,.109,-.109,.109),frameColor=(.10,.105,.115,1),relief=1,
                            pos=(x,0,y),command=command,text='' if icon or not label else label[:6],text_font=self.font,
                            text_scale=.025,text_fg=(.9,.9,.91,1))
        if icon:button.setImage(icon);button['image_scale']=.094
        button.setTransparency(TransparencyAttrib.MAlpha)
        if label:
            button.bind('enter',lambda event,value=label,item=key:self.describe_item(item,value))
            button.bind('exit',lambda event:self.describe('장비를 선택하세요.  Esc 닫기'))
        if not command:button['state']='disabled'
        self.buttons.append((key,button));return button

    def describe(self,text):
        if hasattr(self,'description'):self.description.setText(text)

    def describe_item(self,key,fallback):
        if key in WEAPONS:
            stats=WEAPONS[key];kind='절단' if stats.attack_type=='slash' else '타격'
            damage=f'{stats.damage}~{stats.max_damage}' if stats.max_damage is not None else str(stats.damage)
            self.describe(f'{stats.name}  ·  공격력 {damage}  ·  속도 {stats.speed}  ·  {kind}')
        elif key in ARMORS:
            stats=ARMORS[key]
            self.describe(f'{stats.name}  ·  방어력 {stats.defense}  ·  체력 {stats.health_bonus:+d}')
        elif key in TOOLS:
            stats=TOOLS[key]
            suffix=' [장착]' if key in self.game.equipment.passive_tools else ''
            self.describe(stats.name+suffix+'  ·  '+stats.description)
        else:self.describe(fallback)

    def select(self,kind,key):
        if not is_unlocked(self.game, key):
            return
        equipment=self.game.equipment
        if kind=='weapon':equipment.equip_weapon(key)
        elif kind=='armor':equipment.equip_armor(key)
        else:equipment.equip_tool(key)
        self.refresh()

    def refresh(self):
        equipment=self.game.equipment
        selected=[equipment.weapon_id,equipment.armor_id,equipment.tool_id]
        story = self.game.story_started
        for key,button in self.buttons:
            if key is not None:
                available=is_unlocked(self.game,key)
                button['state']='normal' if available else 'disabled'
                if available:button.show()
                else:button.hide()
            elif button not in self.equipped:
                if story:button.hide()
                else:button.show()
        for button, item_id in zip((self.remove_weapon,self.remove_armor),selected):
            if story and item_id is None:button.hide()
            else:button.show()
        for key,label in self.skill_labels.items():
            if is_unlocked(self.game,key):label.show()
            else:label.hide()
        for key,button in self.buttons:
            button['frameColor']=(.55,.10,.13,1) if key and (key in selected or key in equipment.passive_tools) else (.10,.105,.115,1)
        for button,key in zip(self.equipped,selected):
            icon=self.icon_path(key)
            if icon:button.setImage(icon);button['image_scale']=.094;button['text']=''
            else:button.clearImage();button['text']='—' if key is None else key
        if equipment.uses_fists:self.equipped[0]['text']='맨손'

    def toggle(self):
        self.visible=not self.visible
        g=self.game
        if self.visible:
            for key in g.keys:g.keys[key]=False
            g.attack_held=False;g.camera_dragging=False;g.last_mouse=None;g.tools.set_e(False)
            self.refresh();self.root.show();g.hud.hide()
        else:
            self.root.hide();g.hud.show()
            if self.storage_lid is not None and not self.storage_lid.isEmpty():self.storage_lid.setP(0)
            self.storage_lid=None

    def open_storage(self, lid):
        if self.visible:return
        self.storage_lid = lid
        lid.setP(-76.)
        self.toggle()
