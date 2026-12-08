from panda3d.core import Shader,TransparencyAttrib,GeomVertexFormat,GeomVertexArrayFormat,InternalName,Geom,GeomVertexReader,GeomVertexWriter
VERT='''#version 130
uniform mat4 p3d_ModelViewProjectionMatrix;
uniform mat4 p3d_ModelViewMatrix;
uniform mat3 p3d_NormalMatrix;
uniform float material_kind;
uniform float flow_time;
uniform float surface_lift;
uniform float surface_peel;
in vec4 p3d_Vertex;
in vec3 p3d_Normal;
in vec2 p3d_MultiTexCoord0;
out vec3 local_pos;
out vec3 eye_pos;
out vec3 eye_normal;
out float progress;
vec3 surface_flow(vec3 p,float u){
 float r=length(p),phi=acos(clamp(p.z/r,-1.,1.)),theta=atan(p.y,p.x);
 float a=sin(theta*7.-flow_time*22.),b=sin(theta*19.+flow_time*33.),s=sin(phi);
 float q=clamp(phi+s*s*(.095*a+.045*b),.025,3.141592654-.025);
 float crest=clamp(((phi-3.1*(1.-u))/max(u,.001)-1.5)*.21,-.20,.18);
 float target=.18+1.50*(1.-surface_lift)+.65*(1.-u)+crest*u*u+(.035*a+.018*b)*u*u+(.12*a+.06*b)*(1.-u)*(1.-u);
 q=clamp(mix(q,target,surface_peel),.025,3.141592654-.025);
 r+=.035+.008*a*s;
 return vec3(r*sin(q)*cos(theta),r*sin(q)*sin(theta),r*cos(q));
}
void main(){vec4 p=p3d_Vertex;if(material_kind>2.5&&material_kind<3.5)p.xyz=surface_flow(p.xyz,p3d_MultiTexCoord0.x);gl_Position=p3d_ModelViewProjectionMatrix*p;local_pos=p.xyz;eye_pos=(p3d_ModelViewMatrix*p).xyz;eye_normal=p3d_NormalMatrix*p3d_Normal;progress=p3d_MultiTexCoord0.x;}
'''
FRAG='''#version 130
uniform vec4 p3d_ColorScale;
uniform float material_kind;
uniform float erosion_front;
in vec3 local_pos;
in vec3 eye_pos;
in vec3 eye_normal;
in float progress;
out vec4 result;
vec3 orb_color(float x){
 vec3 a=vec3(.00005,.00002,.00003),b=vec3(.006,.00005,.0002),c=vec3(.23,.0025,.008),d=vec3(.47,.008,.023);
 if(x<.32)return mix(a,b,x/.32);
 if(x<.63)return mix(b,c,(x-.32)/.31);
 return mix(c,d,clamp((x-.63)/.37,0.,1.));
}
float hash3(vec3 p){return fract(sin(dot(p,vec3(127.1,311.7,74.7)))*43758.5453);}
float value_noise3(vec3 p){
 vec3 i=floor(p),f=fract(p);f=f*f*f*(f*(f*6.-15.)+10.);
 return mix(mix(mix(hash3(i),hash3(i+vec3(1,0,0)),f.x),mix(hash3(i+vec3(0,1,0)),hash3(i+vec3(1,1,0)),f.x),f.y),mix(mix(hash3(i+vec3(0,0,1)),hash3(i+vec3(1,0,1)),f.x),mix(hash3(i+vec3(0,1,1)),hash3(i+vec3(1,1,1)),f.x),f.y),f.z);
}
float breakup(vec3 p){return .58*value_noise3(p)+.28*value_noise3(p*2.03+vec3(4.1,7.3,2.2))+.14*value_noise3(p*4.11+vec3(1.7,5.4,9.2));}
void main(){
 vec3 color=vec3(.00005,.00002,.00003);float alpha=p3d_ColorScale.a;
 if(material_kind>.5 && material_kind<1.5)color=orb_color(abs(dot(normalize(eye_normal),normalize(-eye_pos))));
 if(material_kind>1.5){bool shell=material_kind>2.5;float field=(shell?.50:.84)*progress+(shell?.48:.12)*breakup(local_pos*(shell?2.3:.78))+.04;alpha*=clamp((field-erosion_front)/.075,0.,1.);}
 if(alpha<.008)discard;result=vec4(color,alpha);
}
'''
class Full3DMaterials:
 def __init__(self,root):
  self.nodes={};shader=Shader.make(Shader.SL_GLSL,VERT,FRAG)
  for path in root.findAllMatches('**/+GeomNode'):
   name=path.getName().removesuffix('_Mesh')
   if not name.startswith('GOP_Charged3D_'):
    owner=path.getParent()
    while not owner.isEmpty():
     if owner.getName().startswith('GOP_Charged3D_'):
      name=owner.getName().removesuffix('_Mesh');break
     owner=owner.getParent()
   if not name.startswith('GOP_Charged3D_'):continue
   kind=1 if name.endswith('_Orb') else 3 if 'Mantle' in name else 2 if any(t in name for t in ['Lance_','Tongue_','Plume','Column_','Ground_Tooth_','Thorn_Collar']) else 0
   for i in range(path.node().getNumGeoms()):
    geom=path.node().modifyGeom(i);data=geom.getVertexData()
    if not data.getFormat().hasColumn(InternalName.getTexcoord()):
     fmt=GeomVertexFormat(data.getFormat());arr=GeomVertexArrayFormat();arr.addColumn(InternalName.getTexcoord(),2,Geom.NTFloat32,Geom.CTexcoord);fmt.addArray(arr);data=data.convertTo(GeomVertexFormat.registerFormat(fmt));geom.setVertexData(data);data=geom.modifyVertexData();writer=GeomVertexWriter(data,'texcoord')
     if data.getFormat().hasColumn(InternalName.getTexcoordName('0')):
      reader=GeomVertexReader(data,'texcoord.0')
      while not reader.isAtEnd():writer.setData2(reader.getData2())
     else:
      for _ in range(data.getNumRows()):writer.setData2(0,0)
   path.setShader(shader,110);path.setShaderInput('material_kind',float(kind));path.setShaderInput('erosion_front',-.25);path.setShaderInput('flow_time',0.);path.setShaderInput('surface_lift',0.);path.setShaderInput('surface_peel',0.);path.setTwoSided(True,110);self.nodes[name]=(path,kind)
 def update(self,name,tr):
  if name not in self.nodes:return
  node,kind=self.nodes[name];a=tr.get('alpha',1);front=tr.get('erosion',-.25)
  node.setColorScale(1,1,1,a);node.setShaderInput('erosion_front',float(front))
  node.setShaderInput('flow_time',float(tr.get('flow_time',0)));node.setShaderInput('surface_lift',float(tr.get('lift',0)))
  node.setShaderInput('surface_peel',float(tr.get('peel',0)))
  translucent=a<.999 or kind>=2 and front>-.24
  node.setTransparency(TransparencyAttrib.MAlpha if translucent else TransparencyAttrib.MNone,110);node.setDepthWrite(not translucent,110)
