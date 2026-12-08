"""Continuous longitudinal alpha, matching the Blender UV erosion shader."""
from panda3d.core import GeomVertexFormat,GeomVertexArrayFormat,InternalName,Geom,GeomVertexReader,GeomVertexWriter,TransparencyAttrib

class Erosion:
 def __init__(self,root):
  self.data={}
  for path in root.findAllMatches('**/+GeomNode'):
   if 'Splinter_' not in path.getName():continue
   path.setTransparency(TransparencyAttrib.MAlpha,100);path.setDepthWrite(False,100);path.setTwoSided(False,100);path.clearColor();items=[]
   for i in range(path.node().getNumGeoms()):
    geom=path.node().modifyGeom(i);data=geom.getVertexData();fmt=GeomVertexFormat(data.getFormat())
    if not fmt.hasColumn(InternalName.getColor()):
     array=GeomVertexArrayFormat();array.addColumn(InternalName.getColor(),4,Geom.NTFloat32,Geom.CColor);fmt.addArray(array);data=data.convertTo(GeomVertexFormat.registerFormat(fmt));geom.setVertexData(data)
    data=geom.modifyVertexData();uvname='texcoord' if data.getFormat().hasColumn(InternalName.getTexcoord()) else 'texcoord.0';reader=GeomVertexReader(data,uvname);coords=[]
    while not reader.isAtEnd():coords.append(reader.getData2().x)
    items.append((data,coords))
   # Re-exported Blender meshes may receive a .001 suffix; timeline keys
   # describe their owning object, not that mesh datablock suffix.
   self.data[path.getName().split('_Mesh',1)[0]]=items
 def update(self,name,front):
  for data,coords in self.data.get(name,[]):
   writer=GeomVertexWriter(data,'color')
   for u in coords:writer.setData4(1,1,1,max(0,min(1,(u-front)/.12)))
