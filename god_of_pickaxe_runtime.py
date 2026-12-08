"""Independent skill effects: one prepare clip; branch only the slam effect."""
import json,math
from pathlib import Path
import gltf
from panda3d.core import NodePath,Quat,TransparencyAttrib,MaterialAttrib,Material,Vec4
from god_of_pickaxe_erosion import Erosion

def _quat(a,b,c):
 x,y,z=[math.sin(v/2) for v in (a,b,c)];cx,cy,cz=[math.cos(v/2) for v in (a,b,c)]
 return Quat(cx*cy*cz+x*y*z,x*cy*cz-cx*y*z,cx*y*cz+x*cy*z,cx*cy*z-x*y*cz)

class EffectClip:
 def __init__(self,parent,folder,name):
  folder=Path(folder);self.rows=json.loads((folder/(name+'_timeline.json')).read_text());self.parent=parent.attachNewNode(name);self.model=NodePath(gltf.load_model(str(folder/(name+'.glb'))));self.model.reparentTo(self.parent);self.nodes={n:self.model.find('**/'+n) for n in self.rows[0]['objects']};self.erosion=Erosion(self.model);self.duration=self.rows[-1]['time'];self.parent.hide()
  from god_of_pickaxe_surface import Full3DMaterials
  self.full3d=Full3DMaterials(self.model)
  missing=[n for n,p in self.nodes.items() if p.isEmpty()]
  if missing:raise ValueError('Missing effect nodes: '+str(missing))
  for path in self.model.findAllMatches('**/+GeomNode'):
   for i in range(path.node().getNumGeoms()):
    state=path.node().getGeomState(i);attr=state.getAttrib(MaterialAttrib)
    if not attr:continue
    mat=Material(attr.getMaterial());base=mat.getBaseColor();
    if 'Charged_' in mat.getName() or mat.getName() in ['GOP_Ground_Fade','GOP_Disc_Neon_Red','GOP_Disc_Black_Rim','GOP_Thorn_Continuous_Erosion']:mat.setBaseColor(Vec4(base.x,base.y,base.z,1))
    emit=mat.getEmission();power=1 if 'Framewise' in mat.getName() else 4 if 'Neon' in mat.getName() else 1;mat.setEmission(Vec4(emit.x*power,emit.y*power,emit.z*power,0));path.node().setGeomState(i,state.addAttrib(MaterialAttrib.make(mat)))
 def update(self,elapsed,anchor=None):
  if elapsed<0 or elapsed>self.duration+1/120:self.parent.hide();return False
  self.parent.show()
  if anchor is not None:self.parent.setPos(*anchor)
  row=self.rows[min(len(self.rows)-1,max(0,int(elapsed*120+1e-6)))]
  for name,tr in row['objects'].items():
   n=self.nodes[name];n.setPos(*tr['position']);n.setQuat(_quat(*tr['rotation']));n.setScale(*[max(.001,v) for v in tr['scale']]);n.show() if tr.get('visible',max(tr['scale'])>=.00002) else n.hide()
   if not name.startswith('GOP_Charged3D_') and 'alpha' in tr and ('Disc_' in name or 'Splinter_' in name or 'Ground_' in name or 'GOP_Charged_' in name):n.setTransparency(TransparencyAttrib.MAlpha,100);n.setColorScale(1,1,1,tr['alpha'])
   if 'erosion' in tr:self.erosion.update(name,tr['erosion'])
   self.full3d.update(name,tr)
  return True
 def stop(self):self.parent.hide()

class SkillEffects:
 def __init__(self,parent,folder):
  self.prepare=EffectClip(parent,folder,'prepare_effect');self.uncharged=EffectClip(parent,folder,'uncharged_impact');self.charged=EffectClip(parent,folder,'charged_impact');self.active_impact=None
 def release(self,fully_charged):
  self.prepare.stop();self.uncharged.stop();self.charged.stop();self.active_impact=self.charged if fully_charged else self.uncharged;return self.active_impact
