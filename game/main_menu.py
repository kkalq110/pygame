"""The Blender main-menu scene, rendered as 3-D in the existing game window.

Performance: the menu glTF has 498 texture entries that all point at the same
nine embedded 2048x2048 PNG images. panda3d-gltf decodes (and the GPU later
uploads, with mipmaps) one copy per *entry*, so the textures are shared here
per (image, sampler) pair instead. Every image has exactly one role (base
colour = sRGB, ORM/normal = linear), so sharing never mixes colour spaces.

Appearance: simplepbr uses a fixed F0 of 0.04 and ignores
KHR_materials_specular. The Blender scene relies on it (specular 0 for the
black title/menu/frame, cloud and sky; 0.4-0.85 elsewhere), so the menu model
uses its own small shader with per-material specular and normal strength. The
game's simplepbr pipeline values, lights and render state are left untouched,
so opening or closing the menu triggers no game shader recompilation.
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path

import gltf
from direct.gui import DirectGuiGlobals as DGG
from direct.gui.DirectGui import DirectButton, DirectFrame
from direct.gui.OnscreenText import OnscreenText
from direct.showbase.DirectObject import DirectObject
from panda3d.core import (
    Filename, LVecBase3f, LVecBase4f, MaterialAttrib, NodePath, OrthographicLens,
    Shader, ShaderAttrib, ShaderInput, TextNode, TextureAttrib, TextureStage,
)
from simplepbr import EnvMap, Pipeline, shaderutils

try:  # panda3d-gltf 1.3.0 internals; fall back to the public loader if they move.
    from gltf._converter import Converter as _GltfConverter
    from gltf.parseutils import parse_gltf_file as _parse_gltf_file
except ImportError:  # pragma: no cover - depends on the installed version
    _GltfConverter = None

ASSETS = Path(__file__).resolve().parent / "assets/main_menu_3d"
# Optional review switch: point at a candidate delivery folder (same file names)
# without replacing the active assets. Unset/empty keeps ASSETS.
ASSETS_ENV = "PICKAXE_MENU_ASSETS"
REQUIRED_ASSET_FILES = ("camera.json", "main_menu_3d.glb")
ENTRIES = ("story mode", "challenge mode", "help", "info")

# glTF default for a dielectric without KHR_materials_specular.
DEFAULT_SPECULAR = 1.0
MENU_SHADER_PRIORITY = 50
# Default ripple normal strength for lake-water materials of a dimensional
# revision (metadata may override with dimensional.water_ripple_strength).
DEFAULT_WATER_RIPPLE = 0.35
WATER_MATERIAL_KEY = "lake_water"


def resolve_assets_dir(environ=None):
    """Return the menu asset folder: $PICKAXE_MENU_ASSETS if set, else ASSETS.

    A set but unusable path is an error rather than a silent fallback, so a
    candidate review can never accidentally show the active assets instead.
    """
    value = (os.environ if environ is None else environ).get(ASSETS_ENV, "").strip().strip('"')
    if not value:
        return ASSETS
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = Path(__file__).resolve().parent / path
    path = path.resolve()
    missing = [name for name in REQUIRED_ASSET_FILES if not (path / name).is_file()]
    if missing:
        raise RuntimeError(f"{ASSETS_ENV}={path} 에 필요한 파일이 없습니다: {', '.join(missing)}")
    return path


def dimensional_settings(metadata):
    """Read the optional 'dimensional' metadata block (absent in old revisions)."""
    block = metadata.get("dimensional")
    if not isinstance(block, dict):
        return {"vertex_visibility": False, "water_ripple": 0.0}
    ripple = block.get("water_ripple_strength", DEFAULT_WATER_RIPPLE)
    try:
        ripple = max(0.0, min(1.0, float(ripple)))
    except (TypeError, ValueError):
        ripple = DEFAULT_WATER_RIPPLE
    return {"vertex_visibility": block.get("vertex_visibility") is True, "water_ripple": ripple}


if _GltfConverter is not None:
    class _SharedTextureConverter(_GltfConverter):
        """Decode each embedded image once and reuse it for every texture entry."""

        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.shared_textures = {}
            self.texture_entries = 0

        def load_texture(self, texid, gltf_tex, gltf_data):
            self.texture_entries += 1
            key = (gltf_tex.get("source"), gltf_tex.get("sampler"))
            shared = self.shared_textures.get(key)
            if shared is not None:
                self.textures[texid] = shared
                return
            super().load_texture(texid, gltf_tex, gltf_data)
            if texid in self.textures:
                self.shared_textures[key] = self.textures[texid]


def load_menu_model(path):
    """Return (NodePath, glTF JSON or None, load statistics)."""
    if _GltfConverter is None:
        return NodePath(gltf.load_model(str(path))), None, {"shared_loader": False}
    converter = _SharedTextureConverter(str(path))
    data = _parse_gltf_file(str(path))
    converter.update(data)
    stats = {
        "shared_loader": True,
        "texture_entries": converter.texture_entries,
        "decoded_textures": len(converter.shared_textures),
    }
    return NodePath(converter.active_scene.node()), data, stats


def _blender_sun_direction(rotation):
    """Unit vector toward a Blender sun (XYZ Euler; the sun shines along local -Z)."""
    rx, ry, rz = rotation
    # R = Rz * Ry * Rx applied to (0, 0, -1); the light travels that way.
    x, y, z = 0.0, math.sin(rx), -math.cos(rx)
    x, z = x * math.cos(ry) + z * math.sin(ry), -x * math.sin(ry) + z * math.cos(ry)
    x, y = x * math.cos(rz) - y * math.sin(rz), x * math.sin(rz) + y * math.cos(rz)
    length = math.sqrt(x * x + y * y + z * z) or 1.0
    return LVecBase3f(-x / length, -y / length, -z / length)


MENU_VERTEX = """#version 120
uniform mat4 p3d_ModelViewProjectionMatrix;
uniform mat4 p3d_ModelMatrix;
uniform mat4 p3d_ModelMatrixInverseTranspose;
uniform mat4 p3d_TextureMatrix;
attribute vec4 p3d_Vertex;
attribute vec3 p3d_Normal;
attribute vec4 p3d_Tangent;
attribute vec2 p3d_MultiTexCoord0;
attribute vec4 p3d_Color;
// z: 1 = COLOR_0 carries the baked grey lighting-visibility multiplier
uniform vec4 menu_material;
varying vec3 v_normal;
varying vec4 v_tangent;
varying vec2 v_texcoord;
varying vec3 v_world;
varying float v_visibility;
void main() {
    // Only read COLOR_0 when this geom has it and the metadata opts in;
    // otherwise (title/frame/sky, old revisions) the multiplier is 1.
    v_visibility = menu_material.z > 0.5 ? clamp(p3d_Color.r, 0.0, 1.0) : 1.0;
    v_world = (p3d_ModelMatrix * p3d_Vertex).xyz;
    v_normal = mat3(p3d_ModelMatrixInverseTranspose) * p3d_Normal;
    v_tangent = vec4(mat3(p3d_ModelMatrix) * p3d_Tangent.xyz, p3d_Tangent.w);
    v_texcoord = (p3d_TextureMatrix * vec4(p3d_MultiTexCoord0, 0.0, 1.0)).xy;
    gl_Position = p3d_ModelViewProjectionMatrix * p3d_Vertex;
}
"""

# Linear output; the menu's post-process pass converts to sRGB (Blender Standard).
MENU_FRAGMENT = """#version 120
#extension GL_ARB_shader_texture_lod : require
// Panda 1.10 binds these stages by TextureStage mode names (as simplepbr does).
#define p3d_TextureBaseColor p3d_TextureModulate
#define p3d_TextureMetalRoughness p3d_TextureSelector
uniform struct p3d_MaterialParameters {
    vec4 baseColor;
    vec4 emission;
    float roughness;
    float metallic;
} p3d_Material;
uniform vec4 p3d_ColorScale;
uniform sampler2D p3d_TextureBaseColor;
uniform sampler2D p3d_TextureMetalRoughness;
uniform sampler2D p3d_TextureNormal;
uniform sampler2D p3d_TextureEmission;
uniform sampler2D menu_brdf_lut;
uniform samplerCube menu_env;
uniform float menu_env_lod;
uniform vec3 menu_sun_dir;
uniform vec3 menu_sun_color;
uniform vec3 menu_ambient;
uniform vec3 menu_view_dir;
// x: KHR specular factor, y: normal-map strength (0 = no normal map / tangents)
// z: vertex visibility enabled, w: water ripple strength (0 = off)
uniform vec4 menu_material;
uniform float menu_time;
varying vec3 v_normal;
varying vec4 v_tangent;
varying vec2 v_texcoord;
varying vec3 v_world;
varying float v_visibility;
const float PI = 3.141592653589793;

void main() {
    vec4 base = p3d_Material.baseColor * p3d_ColorScale * texture2D(p3d_TextureBaseColor, v_texcoord);
    vec4 orm = texture2D(p3d_TextureMetalRoughness, v_texcoord);
    float perceptual = clamp(p3d_Material.roughness * orm.g, 0.045, 1.0);
    float alpha = perceptual * perceptual;
    float metallic = clamp(p3d_Material.metallic * orm.b, 0.0, 1.0);
    float specular = clamp(menu_material.x, 0.0, 1.0);

    vec3 v = normalize(menu_view_dir);
    vec3 n = normalize(v_normal);
    // Every material is double-sided; face the camera regardless of winding.
    if (dot(n, v) < 0.0) {
        n = -n;
    }
    if (menu_material.y > 0.0) {
        vec3 t = v_tangent.xyz - n * dot(n, v_tangent.xyz);
        if (dot(t, t) > 1e-8) {
            t = normalize(t);
            vec3 b = cross(n, t) * (v_tangent.w < 0.0 ? -1.0 : 1.0);
            vec2 xy = 2.0 * texture2D(p3d_TextureNormal, v_texcoord).rg - 1.0;
            float z = sqrt(clamp(1.0 - dot(xy, xy), 0.0, 1.0));
            n = normalize(t * xy.x * menu_material.y + b * xy.y * menu_material.y + n * z);
        }
    }
    if (menu_material.w > 0.0) {
        // Cheap analytic ripples on the (Blender Z-up) lake plane: a few slow
        // sine gradients tilt the normal so the environment reflection breaks
        // up gently. Geometry and the rest of the screen do not move.
        vec2 p = v_world.xy;
        float t = menu_time;
        vec2 g = vec2(0.0);
        g += vec2(0.83, 0.56) * cos(dot(p, vec2(0.83, 0.56)) * 3.1 + t * 0.9) * 0.50;
        g += vec2(-0.47, 0.88) * cos(dot(p, vec2(-0.47, 0.88)) * 5.3 - t * 1.3) * 0.30;
        g += vec2(0.99, -0.12) * cos(dot(p, vec2(0.99, -0.12)) * 9.7 + t * 1.9) * 0.20;
        n = normalize(n + vec3(g * (0.12 * menu_material.w), 0.0));
    }

    vec3 f0 = mix(vec3(0.04 * specular), base.rgb, metallic);
    float f90 = mix(specular, 1.0, metallic);
    vec3 diffuse = base.rgb * (1.0 - metallic) * (1.0 - 0.04 * specular);
    float n_dot_v = max(dot(n, v), 1e-4);

    // Key light (Blender sun): Lambert diffuse plus GGX specular.
    vec3 l = normalize(menu_sun_dir);
    vec3 h = normalize(l + v);
    float n_dot_l = max(dot(n, l), 0.0);
    float n_dot_h = max(dot(n, h), 0.0);
    float v_dot_h = max(dot(v, h), 0.0);
    vec3 fresnel = f0 + (vec3(f90) - f0) * pow(1.0 - v_dot_h, 5.0);
    float a2 = alpha * alpha;
    float d = n_dot_h * n_dot_h * (a2 - 1.0) + 1.0;
    float distribution = a2 / (PI * d * d);
    float gv = n_dot_l * sqrt(n_dot_v * n_dot_v * (1.0 - a2) + a2);
    float gl = n_dot_v * sqrt(n_dot_l * n_dot_l * (1.0 - a2) + a2);
    float visibility = (gv + gl) > 0.0 ? 0.5 / (gv + gl) : 0.0;
    // v_visibility = baked (ambient*AO + key*NL*shadow) / (ambient + key*NL)
    // from Blender BVH ray casts; it scales the direct + ambient lighting.
    float occlusion = v_visibility;
    vec3 color = n_dot_l * menu_sun_color * occlusion
        * (diffuse / PI + fresnel * visibility * distribution);

    // Blender World: uniform diffuse ambient, reflection environment for glossy only.
    color += diffuse * menu_ambient * occlusion;
    vec3 ibl_f = f0 + (max(vec3(1.0 - perceptual) * f90, f0) - f0) * pow(1.0 - n_dot_v, 5.0);
    vec2 brdf = texture2D(menu_brdf_lut, vec2(n_dot_v, perceptual)).rg;
    vec3 reflected = reflect(-v, n);
    vec3 env = textureCubeLod(menu_env, reflected, perceptual * menu_env_lod).rgb;
    // Partial specular occlusion so creases do not glow with sky reflection.
    color += env * (ibl_f * brdf.x + vec3(f90 * brdf.y)) * mix(1.0, occlusion, 0.6);

    color += p3d_Material.emission.rgb * texture2D(p3d_TextureEmission, v_texcoord).rgb;
    gl_FragColor = vec4(color, base.a);
}
"""


class MainMenu(DirectObject):
    def __init__(self, game):
        super().__init__()
        self.game = game
        self.visible = False
        self.selected = None
        self.panel = None
        self._deactivated_casters = []
        self._time_task = None
        self.assets = resolve_assets_dir()
        self.metadata = json.loads((self.assets / "camera.json").read_text(encoding="utf8"))
        self.dimensional = dimensional_settings(self.metadata)
        # Explicit glTF importer with shared textures; the generic native
        # loader and the stock converter both expand this scene excessively.
        self.model, gltf_data, self.load_stats = load_menu_model(self.assets / "main_menu_3d.glb")
        self.load_stats["assets"] = str(self.assets)
        if self.model.isEmpty():
            raise RuntimeError("메인 화면 3D 모델을 불러오지 못했습니다.")
        # Only the game's main camera renders. Imported camera/light nodes are
        # replaced by the explicit camera and lighting settings in camera.json.
        for pattern in ("**/+Camera", "**/+Light"):
            for node in self.model.findAllMatches(pattern):
                node.removeNode()
        self.model.detachNode()
        self.lens = OrthographicLens()
        self.lens.setNearFar(.1, 200)
        self.ui = game.pixel2d.attachNewNode("main-menu-controls")
        self.ui.hide()
        self.buttons = []
        for index, name in enumerate(ENTRIES):
            x0, y0, x1, y1 = self.metadata["menu_hit_regions_pixels"][name]
            button = DirectButton(
                parent=self.ui, relief=None, frameColor=(0, 0, 0, 0),
                frameSize=(x0 - 12, x1 + 12, -y1 - 8, -y0 + 8),
                command=self.activate, extraArgs=[index],
                rolloverSound=None, clickSound=None,
            )
            button.bind(DGG.ENTER, lambda event, i=index: self.select(i))
            button.bind(DGG.EXIT, lambda event, i=index: self._leave(i))
            self.buttons.append(button)
        self.underline = DirectFrame(parent=self.ui, frameColor=(.08, .08, .08, .5), relief=None)
        self.underline.hide()
        self.font = game.loader.loadFont(Filename.fromOsSpecific("C:/Windows/Fonts/malgun.ttf").getFullpath())
        self.environment = None
        environment_path = self.assets / "reflection_environment.env"
        if environment_path.is_file():
            self.environment = EnvMap.from_file_path(str(environment_path))

        self.shader = Shader.make(Shader.SL_GLSL, MENU_VERTEX, MENU_FRAGMENT)
        self._apply_menu_materials(gltf_data)

        # Blender's Standard view uses sRGB, whereas gameplay uses filmic HDR
        # plus skill bloom. Replace only this final pass while the menu is open.
        self.standard_shader = Shader.make(
            Shader.SL_GLSL, shaderutils._load_shader_str("post.vert"),
            """#version 120
uniform sampler2D tex;
varying vec2 v_texcoord;
void main() {
    vec4 c = texture2D(tex, v_texcoord);
    vec3 linear = clamp(c.rgb, vec3(0.0), vec3(1.0));
    vec3 srgb = mix(linear * 12.92,
        1.055 * pow(linear, vec3(1.0 / 2.4)) - .055,
        step(vec3(.0031308), linear));
    gl_FragColor = vec4(srgb, c.a);
}
""",
        )

    def _apply_menu_materials(self, gltf_data):
        """Attach the menu shader plus per-material specular/normal strength."""
        specular_by_name = {}
        normal_scale_by_name = {}
        for material in (gltf_data or {}).get("materials", []):
            name = material.get("name")
            extension = material.get("extensions", {}).get("KHR_materials_specular", {})
            specular_by_name[name] = float(extension.get("specularFactor", DEFAULT_SPECULAR))
            if "normalTexture" in material:
                normal_scale_by_name[name] = float(material["normalTexture"].get("scale", 1.0))

        environment = self.environment or EnvMap.create_empty()
        filtered = environment.filtered_env_map
        sun = next((light for light in self.metadata["lights"] if light["type"] == "SUN"), None)
        ambient = self.metadata["ambient_strength"]
        ambient_color = self.metadata.get("ambient_color", (1, 1, 1))
        model = self.model
        model.setShader(self.shader, MENU_SHADER_PRIORITY)
        model.setShaderInput("menu_env", filtered)
        model.setShaderInput("menu_env_lod", float(filtered.getNumLoadableRamMipmapImages()))
        model.setShaderInput("menu_brdf_lut", Pipeline._BRDF_LUT)
        model.setShaderInput("menu_ambient", LVecBase3f(*(ambient * c for c in ambient_color)))
        if sun is None:
            model.setShaderInput("menu_sun_dir", LVecBase3f(0, 0, 1))
            model.setShaderInput("menu_sun_color", LVecBase3f(0, 0, 0))
        else:
            energy = sun["energy"]
            model.setShaderInput("menu_sun_dir", _blender_sun_direction(sun["rotation"]))
            model.setShaderInput("menu_sun_color", LVecBase3f(energy, energy, energy))
        model.setShaderInput("menu_view_dir", LVecBase3f(0, -1, 0))
        model.setShaderInput("menu_time", 0.0)

        use_visibility = self.dimensional["vertex_visibility"]
        ripple = self.dimensional["water_ripple"]
        self.visibility_geoms = 0
        self.ripple_geoms = 0
        self.material_inputs = {}
        for path in model.findAllMatches("**/+GeomNode"):
            geom_node = path.node()
            for index in range(geom_node.getNumGeoms()):
                state = geom_node.getGeomState(index)
                material_attrib = state.getAttrib(MaterialAttrib)
                material = material_attrib.getMaterial() if material_attrib else None
                name = material.getName() if material else None
                specular = specular_by_name.get(name, DEFAULT_SPECULAR)
                textures = state.getAttrib(TextureAttrib)
                has_normal_map = textures is not None and any(
                    textures.getOnStage(i).getMode() == TextureStage.M_normal
                    for i in range(textures.getNumOnStages()))
                has_tangent = geom_node.getGeom(index).getVertexData().hasColumn("tangent")
                strength = normal_scale_by_name.get(name, 1.0) if has_normal_map and has_tangent else 0.0
                has_color = geom_node.getGeom(index).getVertexData().hasColumn("color")
                visibility = 1.0 if use_visibility and has_color else 0.0
                water = ripple if name and WATER_MATERIAL_KEY in name.lower() else 0.0
                self.visibility_geoms += visibility > 0
                self.ripple_geoms += water > 0
                inputs = LVecBase4f(specular, strength, visibility, water)
                self.material_inputs[name] = (specular, strength, visibility, water)
                attrib = ShaderAttrib.make().setShaderInput(ShaderInput("menu_material", inputs))
                geom_node.setGeomState(index, state.addAttrib(attrib))

    def show(self):
        if self.visible:
            return
        g = self.game
        if g.inventory.visible:
            g.inventory.toggle()
        self.visible = True
        # Leave ShowBase's own window/resize handling subscribed.
        for event in g.gameplay_events:
            g.ignore(event)
        for key in g.keys:
            g.keys[key] = False
        g.attack_held = g.camera_dragging = False
        g.last_mouse = None
        g.tools.set_e(False)
        self._hidden_children = [(child, child.isHidden()) for child in g.render.getChildren()
                                 if child != g.camera]
        for child, was_hidden in self._hidden_children:
            child.hide()
        self._hud_hidden = g.hud.isHidden()
        g.hud.hide()
        self._camera_transform = g.camera.getTransform()
        self._camera_lens = g.camLens
        # Kept for comparison by integration checks; the menu never changes it.
        self._render_state = g.render.getState()
        self._background = g.win.getClearColor()
        pipeline = g.pbr_pipeline
        self._post_state = pipeline._post_process_quad.getState()
        pipeline._post_process_quad.setShader(self.standard_shader, 100)
        # The game's shadow cameras would otherwise keep re-rendering the
        # (hidden) scene and the 420k-triangle menu model every frame.
        self._deactivated_casters = []
        for caster in pipeline.get_all_casters():
            if caster.isActive():
                caster.setActive(False)
                self._deactivated_casters.append(caster)
        self.model.reparentTo(g.render)
        self.model.show()
        g.camLens = self.lens
        g.cam.node().setLens(self.lens)
        g.camera.setPos(*self.metadata["camera_position_blender"])
        g.camera.lookAt(0, 0, 0)
        forward = g.camera.getQuat(g.render).getForward()
        self.model.setShaderInput("menu_view_dir", LVecBase3f(-forward[0], -forward[1], -forward[2]))
        g.setBackgroundColor(0, 0, 0, 1)
        self.ui.show()
        self.select(None)
        self.accept("arrow_down", self.move_selection, [1])
        self.accept("arrow_up", self.move_selection, [-1])
        self.accept("enter", self.activate)
        self.accept("escape", self.escape)
        if hasattr(g,'capture_review_frame'):self.accept('f12',g.capture_review_frame)
        self.accept("window-event", self.resize)
        self.resize(g.win)
        if self.ripple_geoms:
            self._time_task = g.taskMgr.add(self._update_time, "main-menu-water-time")

    def _update_time(self, task):
        # One uniform per frame, wrapped so float precision stays fine.
        self.model.setShaderInput("menu_time", task.time % 3600.0)
        return task.cont

    def set_background_only(self,value):
        """Keep the 3-D landscape while a save screen owns the foreground."""
        if value:
            if getattr(self,'_background_only_nodes',None):return
            names=('Title_Black','Title_Gray','story mode','challenge mode','help.','info.','made by')
            nodes=[node for node in self.model.findAllMatches('**') if node.getName().startswith(names)]
            self._background_only_nodes=[(node,node.isHidden()) for node in nodes]
            for node in nodes:node.hide()
            self.ui.hide()
        else:
            for node,was_hidden in getattr(self,'_background_only_nodes',[]):
                if not was_hidden:node.show()
            self._background_only_nodes=[]
            if self.visible:self.ui.show()

    def resize(self, window):
        if not self.visible or window != self.game.win:
            return
        w, h = max(1, window.getXSize()), max(1, window.getYSize())
        ref_w, ref_h = self.metadata["reference_resolution"]
        scale = min(w / ref_w, h / ref_h)
        self.ui.setScale(scale)
        self.ui.setPos((w - ref_w * scale) / 2, 0, -(h - ref_h * scale) / 2)
        self.lens.setFilmSize(self.metadata["orthographic_width"] * w / (ref_w * scale),
                              self.metadata["orthographic_height"] * h / (ref_h * scale))

    def select(self, index):
        self.selected = index
        if index is None or self.panel is not None:
            self.underline.hide()
            return
        x0, y0, x1, y1 = self.metadata["menu_hit_regions_pixels"][ENTRIES[index]]
        self.underline["frameSize"] = (x0, x1, -y1 - 5, -y1 - 3)
        self.underline.show()

    def _leave(self, index):
        if self.selected == index:
            self.select(None)

    def move_selection(self, amount):
        if getattr(self.game,'story_flow',None) is not None and self.game.story_flow.blocks_input:return
        if self.panel is None:
            previous = (-1 if amount > 0 else 0) if self.selected is None else self.selected
            self.select((previous + amount) % len(ENTRIES))

    def activate(self, index=None):
        if getattr(self.game,'story_flow',None) is not None and self.game.story_flow.blocks_input:return
        if not self.visible or self.panel is not None:
            return
        index = self.selected if index is None else index
        if index is None:
            index = 0
        if index == 0:
            flow=getattr(self.game,'story_flow',None)
            if flow is not None:flow.show_slots()
            else:self.game.start_story()
        elif index == 1:
            self.show_panel("challenge mode", "챌린지 모드는 아직 준비 중입니다.\n\nstory mode에서 현재 제작된 맵을 플레이할 수 있습니다.")
        elif index == 2:
            self.show_panel("help", "WASD  이동    Space  점프\n좌클릭  공격    우클릭 드래그  시점 회전\n휠  시점 거리    O  옵션    E  상호작용 / 도구 / 부활\n보관함  마을 집 안에서 E\n\nQ  올려치기 / 차지 중 돌진베기    F  차지\nC  갓 오브 곡괭이    Shift+C  비차징 비교\nX  도플갱어    F10  메인 화면\n\n↑ ↓  메뉴 선택    Enter  선택    Esc  닫기")
        else:
            self.show_panel("info", "The God of Gockgang-E\nmade by jiuter & noin\n\n현재 제작된 캐릭터·장비·스킬을 확인하는 Python 3D 게임입니다.")

    def show_panel(self, title, text):
        self.panel = DirectFrame(parent=self.ui, frameSize=(420, 1499, -870, -260),
                                 frameColor=(.96, .96, .95, .98), relief=DGG.FLAT,
                                 borderWidth=(2, 2))
        OnscreenText(parent=self.panel, text=title, font=self.font, pos=(959, -335),
                     scale=42, fg=(.08, .08, .08, 1))
        OnscreenText(parent=self.panel, text=text, font=self.font, pos=(959, -403),
                     scale=26, fg=(.14, .14, .14, 1), align=TextNode.ACenter)
        DirectButton(parent=self.panel, text="닫기", text_font=self.font, text_scale=26,
                     frameSize=(-85, 85, -24, 28), pos=(959, 0, -822),
                     frameColor=(.82, .82, .81, 1), relief=DGG.FLAT, command=self.close_panel)
        self.underline.hide()

    def close_panel(self):
        if self.panel is not None:
            self.panel.destroy()
            self.panel = None
        self.select(self.selected)

    def escape(self):
        if getattr(self.game,'story_flow',None) is not None and self.game.story_flow.blocks_input:return
        if self.panel is not None:
            self.close_panel()
        else:
            self.game.userExit()

    def hide(self):
        if not self.visible:
            return
        self.close_panel()
        self.visible = False
        self.ignoreAll()
        if self._time_task is not None:
            self.game.taskMgr.remove(self._time_task)
            self._time_task = None
        self.ui.hide()
        self.model.detachNode()
        g = self.game
        g.pbr_pipeline._post_process_quad.setState(self._post_state)
        for caster in self._deactivated_casters:
            caster.setActive(True)
        self._deactivated_casters = []
        g.camLens = self._camera_lens
        # ShowBase only re-aspects the *current* camLens on window-event, so a
        # resize while the menu was open left the saved game lens stale.
        g.camLens.setAspectRatio(g.getAspectRatio())
        g.cam.node().setLens(g.camLens)
        g.camera.setTransform(self._camera_transform)
        g.setBackgroundColor(self._background)
        for child, was_hidden in self._hidden_children:
            if not child.isEmpty() and not was_hidden:
                child.show()
        if not self._hud_hidden:
            g.hud.show()
        g._bind_controls()

    def destroy(self):
        self.hide()
        self.ignoreAll()
        self.ui.removeNode()
        self.model.removeNode()
