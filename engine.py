import os
import json
import numpy as np
import pyrr
import glfw
import moderngl
import imgui
from imgui.integrations.glfw import GlfwRenderer

from core.mesh_loader import MeshLoader
from core.texture_loader import TextureLoader
from camera import CameraGameObject, FollowPlayerBehavior, FixedRoomBehavior
from core.trigger_box import TriggerBox
from core.inputs import InputManager
from core.sprite_animator import SpriteAnimation, SpriteAnimator
from core.font_renderer import FontRenderer
from core.dialog_popup import DialogPopup, PopupStyle
from core.collectible import Collectible
from core.inventory import inventory
from core.coin_hud import coin_hud
from core.grid_transition import GridTransition
from core.npc import NPC

from core.game_objects import StaticMeshObject, BillboardObject, AnimatedBillboardObject

# --- SHADERS EMBARQUES EN CAS DE FICHIERS ABSENTS ---
VERTEX_SHADER_SOURCE = """
#version 330 core
in vec3 in_vert;
in vec3 in_color;
in vec2 in_uv0;
in vec2 in_uv1;
in vec2 in_uv2;

out vec3 v_color;
out vec2 v_uv0;
out vec2 v_uv1;
out vec2 v_uv2;
out float v_depth;

uniform mat4 u_model;
uniform mat4 u_view;
uniform mat4 u_projection;
uniform float u_time;
uniform bool u_is_vegetation;
uniform bool u_is_billboard;

void main() {
    v_color = in_color;
    v_uv0 = in_uv0;
    v_uv1 = in_uv1;
    v_uv2 = in_uv2;

    vec4 world_position;

    if (u_is_billboard) {
        vec3 object_pos = vec3(u_model[3][0], u_model[3][1], u_model[3][2]);
        vec4 view_space_pos = u_view * vec4(object_pos, 1.0);
        view_space_pos.xy += in_vert.xy * vec2(u_model[0][0], u_model[1][1]);
        
        v_depth = -view_space_pos.z;
        gl_Position = u_projection * view_space_pos;
    } else {
        vec3 local_pos = in_vert;
        
        if (u_is_vegetation && local_pos.y > 0.1) {
            float wave = sin(u_time * 4.0 + local_pos.x * 2.0) * 0.05;
            local_pos.x += wave * local_pos.y;
        }
        
        world_position = u_model * vec4(local_pos, 1.0);
        vec4 view_pos = u_view * world_position;
        
        v_depth = -view_pos.z;
        gl_Position = u_projection * view_pos;
    }
}
"""

FRAGMENT_SHADER_SOURCE = """
#version 330 core
in vec3 v_color;
in vec2 v_uv0;
in vec2 v_uv1;
in vec2 v_uv2;
in float v_depth;

out vec4 f_color;

uniform sampler2D u_texture0;
uniform bool u_use_textures;

uniform vec3 u_fog_color;
uniform float u_fog_start;
uniform float u_fog_end;

void main() {
    vec4 tex0 = vec4(1.0);
    if (u_use_textures) {
        tex0 = texture(u_texture0, v_uv0);
        if (tex0.a < 0.5) {
            discard;
        }
    }
    vec4 mesh_color = tex0 * vec4(v_color, 1.0);

    float fog_factor = clamp((u_fog_end - v_depth) / (u_fog_end - u_fog_start), 0.0, 1.0);
    f_color = mix(vec4(u_fog_color, 1.0), mesh_color, fog_factor);
}
"""

TEXT_VERTEX_SHADER = """
#version 330 core
in vec2 in_vert;
in vec2 in_uv;
in vec3 in_color;

out vec2 v_uv;
out vec3 v_color;

uniform mat4 u_proj2d;

void main() {
    v_uv = in_uv;
    v_color = in_color;
    gl_Position = u_proj2d * vec4(in_vert, 0.0, 1.0);
}
"""

TEXT_FRAGMENT_SHADER = """
#version 330 core
in vec2 v_uv;
in vec3 v_color;

out vec4 f_color;

uniform sampler2D u_font_texture;

void main() {
    vec4 tex_color = texture(u_font_texture, v_uv);
    if (tex_color.a < 0.1) {
        discard;
    }
    f_color = vec4(tex_color.rgb * v_color, tex_color.a);
}
"""

UI_BOX_VERTEX_SHADER = """
#version 330 core
in vec2 in_vert;
in vec2 in_uv;

out vec2 v_screen_pos;
out vec2 v_uv;

uniform mat4 u_proj2d;

void main() {
    v_uv = in_uv;
    v_screen_pos = in_vert;
    gl_Position = u_proj2d * vec4(in_vert, 0.0, 1.0);
}
"""

UI_BOX_FRAGMENT_SHADER = """
#version 330 core
in vec2 v_screen_pos;
in vec2 v_uv;

out vec4 f_color;

uniform sampler2D u_texture;
uniform vec2 u_box_pos;       
uniform vec2 u_box_size;      
uniform float u_corner_size;  
uniform float u_scale;        
uniform bool u_is_icon;       
uniform bool u_use_solid_color;  
uniform vec4 u_solid_color;

void main() {
    if (u_use_solid_color) {
        f_color = u_solid_color;
        return;
    }

    if (u_is_icon) {
        vec4 tex_color = texture(u_texture, v_uv);
        if (tex_color.a < 0.1) discard;
        f_color = tex_color;
        return;
    }

    vec2 tex_size = vec2(textureSize(u_texture, 0));
    float c_screen = u_corner_size * u_scale; 
    vec2 local_pos = v_screen_pos - u_box_pos;
    vec2 uv_mapped;
    
    if (local_pos.x < c_screen) {
        uv_mapped.x = local_pos.x / u_scale;
    } else if (local_pos.x > u_box_size.x - c_screen) {
        uv_mapped.x = tex_size.x - (u_box_size.x - local_pos.x) / u_scale;
    } else {
        float center_pixels_tex = tex_size.x - (u_corner_size * 2.0);
        float local_center_x = local_pos.x - c_screen;
        uv_mapped.x = u_corner_size + mod(local_center_x / u_scale, center_pixels_tex);
    }
    
    if (local_pos.y < c_screen) {
        uv_mapped.y = local_pos.y / u_scale;
    } else if (local_pos.y > u_box_size.y - c_screen) {
        uv_mapped.y = tex_size.y - (u_box_size.y - local_pos.y) / u_scale;
    } else {
        float center_pixels_tex = tex_size.y - (u_corner_size * 2.0);
        float local_center_y = local_pos.y - c_screen;
        uv_mapped.y = u_corner_size + mod(local_center_y / u_scale, center_pixels_tex);
    }
    
    vec2 final_uv = uv_mapped / tex_size;
    final_uv.y = 1.0 - final_uv.y;
    
    vec4 tex_color = texture(u_texture, final_uv);
    if (tex_color.a < 0.1) discard;
    
    f_color = tex_color;
}
"""

# --- ENGINE ---

class Engine:
    def __init__(self):
        self.width = 1280
        self.height = 720
        self.window = None
        self.ctx = None
        self.impl = None
        
        self.mesh_loader = None
        self.texture_loader = None
        self.shader_program = None
        
        self.player_pos = [0.0, 0.0, 2.0]
        self.player_speed = 4.0
        self.entities = []
        self.triggers = []
        self.collectibles = []  
        
        self.current_scene_file = "scene2.json"

        self.loaded_textures = {}
        self.quad_vao = None
        self.cube_debug_vao = None
        
        self.camera_go = None
        self.camera_follow_behavior = FollowPlayerBehavior(offset=[0.0, 3.5, 5.0])
        self.camera_fixed_behavior = FixedRoomBehavior(room_camera_pos=[5.0, 6.0, -12.0])
        self.active_camera_mode = "Suivi (Exterieur)"

        self.input_manager = None
        self.action_key_was_pressed = False
        
        # Initialisation du module de transition retro
        self.transition = GridTransition(cols=14, rows=9)

    def init_engine(self):
        if not glfw.init():
            raise RuntimeError("chec de l'initialisation de GLFW")

        glfw.window_hint(glfw.CONTEXT_VERSION_MAJOR, 3)
        glfw.window_hint(glfw.CONTEXT_VERSION_MINOR, 3)
        glfw.window_hint(glfw.OPENGL_PROFILE, glfw.OPENGL_CORE_PROFILE)
        glfw.window_hint(glfw.OPENGL_FORWARD_COMPAT, glfw.TRUE)

        self.window = glfw.create_window(self.width, self.height, "Petscop Technical Demo", None, None)
        if not self.window:
            glfw.terminate()
            raise RuntimeError("chec de la cration de la fentre")

        glfw.make_context_current(self.window)
        glfw.swap_interval(1)

        self.ctx = moderngl.create_context()
        self.ctx.enable(moderngl.DEPTH_TEST)
        self.ctx.enable(moderngl.CULL_FACE)

        imgui.create_context()
        self.impl = GlfwRenderer(self.window)

        self.shader_program = self.ctx.program(
            vertex_shader=VERTEX_SHADER_SOURCE,
            fragment_shader=FRAGMENT_SHADER_SOURCE
        )

        self.debug_wireframe = False
        self.mesh_loader = MeshLoader(self.ctx, self.shader_program)
        self.texture_loader = TextureLoader(self.ctx)
        
        # --- DEBUG VAO CREATION ---
        self.quad_vao = self.mesh_loader.create_quad_vao()
        self.cube_debug_vao = self.mesh_loader.create_wireframe_cube_vao()
        self.axis_debug_vao = self.mesh_loader.create_axis_debug_vao()

        self.camera_go = CameraGameObject(self.width, self.height)
        self.camera_go.change_behavior(self.camera_follow_behavior)
        self.input_manager = InputManager(self.window)

        self.text_program = self.ctx.program(
            vertex_shader=TEXT_VERTEX_SHADER,
            fragment_shader=TEXT_FRAGMENT_SHADER
        )

        self.ui_box_program = self.ctx.program(
            vertex_shader=UI_BOX_VERTEX_SHADER,
            fragment_shader=UI_BOX_FRAGMENT_SHADER
        )
        
        # Initialisation par dfaut de la couleur unie
        self.ui_box_program['u_use_solid_color'].value = False

        self.font_renderer = FontRenderer(
            ctx=self.ctx,
            texture_loader=self.texture_loader,
            font_texture_path="assets/textures/font.png", 
            glyph_width=8,
            glyph_height=16,
            cols=32,
            rows=8
        )

        self.ui_styles = {
            0: PopupStyle(
                texture_path="assets/textures/box.png",
                corner_size=8,   
                padding=20,      
                scale=3.0,       
                x=40, y=40,      
                max_width=1200   
            ),
            1: PopupStyle(
                texture_path="assets/textures/box.png",
                corner_size=8, padding=12, scale=2.0,
                x=40, y=520, max_width=500
            )
        }
        
        self.active_popups = []
        self.load_world()

    def new_popup(self, text, style_index=0) -> DialogPopup:
        if style_index not in self.ui_styles:
            style_index = 0
        style_config = self.ui_styles[style_index]
        
        copied_style = PopupStyle(
            texture_path=style_config.texture_path,
            corner_size=style_config.corner_size,
            padding=style_config.padding,
            scale=style_config.scale,
            x=style_config.x,
            y=style_config.y,
            max_width=style_config.max_width
        )
        
        popup = DialogPopup(self.ctx, self.texture_loader, text, copied_style, self.font_renderer)
        self.active_popups.append(popup)
        return popup

    def save_game(self, slot_name="save.json"):
        """crit l'tat complet du jeu dans un fichier JSON ultra-lger"""
        save_data = {
            "current_scene": self.current_scene_file,
            "player_position": self.player_pos,
            "inventory": inventory.to_dict() 
        }
        try:
            with open(slot_name, "w", encoding="utf-8") as f:
                json.dump(save_data, f, indent=2)
            print(f"[SAVE SYSTEM] Jeu sauvegard avec succs dans '{slot_name}' !")
            self.new_popup("{green}Partie sauvegardee !{reset}")
        except Exception as e:
            print(f"[SAVE SYSTEM] Erreur lors de l'criture de la sauvegarde: {e}")

    def load_game(self, slot_name="save.json"):
        """Vrifie le fichier et lance la grille de transition pour masquer le TP"""
        if not os.path.exists(slot_name):
            print(f"[SAVE SYSTEM] Aucun fichier de sauvegarde trouv pour '{slot_name}'.")
            self.new_popup("{red}Aucune sauvegarde trouvee !{reset}")
            return
            
        # Lancement propre de la transition de cartes
        self.transition.start(target_scene=None, target_spawn_pos=None, is_save_load=True, slot_name=slot_name)

    def _execute_silent_load_game(self, slot_name):
        """Mthode de chargement brute excute uniquement au milieu du freeze noir"""
        try:
            with open(slot_name, "r", encoding="utf-8") as f:
                save_data = json.load(f)
            
            # 1. Restauration de l'inventaire complet
            inventory.from_dict(save_data.get("inventory", {}))
            
            # 2. Restauration du monde physique
            target_scene = save_data.get("current_scene", "scene2.json")
            self.load_world(target_scene)
            
            # 3. Restauration gomtrique des coordonnes du joueur
            self.player_pos = save_data.get("player_position", [0.0, 0.0, 2.0])
            
            print(f"[SAVE SYSTEM] Reprise de sauvegarde russie au milieu de l'cran noir.")
            self.new_popup("{green}Partie chargee !{reset}")
        except Exception as e:
            print(f"[SAVE SYSTEM] Erreur interne de reconstruction: {e}")

    def load_world(self, scene_file=None):
        if scene_file is not None:
            self.current_scene_file = scene_file
        else:
            if not os.path.exists(self.current_scene_file):
                for fallback in ["scene.json", "BlendScene.json", "scene2.json"]:
                    if os.path.exists(fallback):
                        self.current_scene_file = fallback
                        break
            
        if not os.path.exists(self.current_scene_file):
            print(f"[ERREUR] Le fichier de scne '{self.current_scene_file}' n'existe pas.")
            return
            
        try:
            with open(self.current_scene_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            # Unload GPU textures
            global_textures_to_keep = {
                "assets/textures/font.png",
                "assets/textures/box.png",
                "assets/textures/piece_billboard.png",
                "assets/textures/page_billboard.png",
                "assets/textures/key_billboard.png",
                "assets/textures/player_front.png",
                "assets/textures/player_back.png",
                "assets/textures/player_left.png",
                "assets/textures/player_right.png",
                "assets/textures/player_front_0.png", "assets/textures/player_front_1.png", "assets/textures/player_front_2.png", "assets/textures/player_front_3.png",
                "assets/textures/player_back_0.png", "assets/textures/player_back_1.png", "assets/textures/player_back_2.png", "assets/textures/player_back_3.png",
                "assets/textures/player_left_0.png", "assets/textures/player_left_1.png", "assets/textures/player_left_2.png", "assets/textures/player_left_3.png",
                "assets/textures/player_right_0.png", "assets/textures/player_right_1.png", "assets/textures/player_right_2.png", "assets/textures/player_right_3.png",
            }
            self.texture_loader.unload_unused_textures(global_textures_to_keep)

            self.loaded_textures = {}
            for key, path in data.get("textures", {}).items():
                self.loaded_textures[key] = self.texture_loader.load_texture(path)
                
            meshes_dict = {}
            for key, path in data.get("meshes", {}).items():
                meshes_dict[key] = self.mesh_loader.load_ps1_mesh(path)

            self.entities.clear()
            for obj in data.get("entities", []):
                obj_type = obj.get("type")
                name = obj.get("name", "Objet Sans Nom")
                pos = obj.get("position", [0.0, 0.0, 0.0])
                scale = obj.get("scale", [1.0, 1.0, 1.0])
                rot = obj.get("rotation", [0.0, 0.0, 0.0])
                
                tex_key = obj.get("texture")
                tex = self.loaded_textures.get(tex_key) if tex_key in self.loaded_textures else None

                if obj_type == "static":
                    mesh_key = obj.get("mesh")
                    vao = meshes_dict.get(mesh_key) if mesh_key in meshes_dict else self.mesh_loader.create_fallback_plane_vao()
                    is_veg = obj.get("is_vegetation", False)
                    
                    new_obj = StaticMeshObject(name, vao, tex, pos, scale, is_vegetation=is_veg)
                    new_obj.rotation = pyrr.Vector3(rot)
                    self.entities.append(new_obj)

                elif obj_type == "billboard":
                    self.entities.append(BillboardObject(name, self.quad_vao, tex, pos, scale))

                elif obj_type == "npc":
                    dialogue_path = obj.get("dialogue_file", "")
                    new_npc = NPC(name, self.quad_vao, tex, pos, scale, dialogue_path)
                    self.entities.append(new_npc)

            self.collectibles.clear()
            for coll in data.get("collectibles", []):
                item_id = coll.get("item_id", "collectible_id")
                
                if item_id in inventory.collected_ids:
                    continue

                name = coll.get("name", "Collectible")
                item_type = coll.get("item_type", "piece")
                pos = coll.get("position", [0.0, 0.5, 0.0])
                scale = coll.get("scale", [0.6, 0.6, 1.0])
                value = coll.get("value", 1)

                tex_key = coll.get("texture")
                tex = self.loaded_textures.get(tex_key) if tex_key in self.loaded_textures else None

                new_coll = Collectible(
                    name=name,
                    item_type=item_type,
                    item_id=item_id,
                    texture=tex,
                    position=pos,
                    scale=scale,
                    vao=self.quad_vao,
                    value=value
                )
                self.collectibles.append(new_coll)

            self.camera_go.change_behavior(self.camera_follow_behavior)
            self.active_camera_mode = "Suivi (Exterieur)"

            print(f"[SUCCESS] {len(self.entities)} entits, {len(self.collectibles)} collectibles chargs depuis {self.current_scene_file}.")
        except Exception as e:
            print(f"[ERREUR] Impossible de charger le monde : {e}")

        self.triggers.clear()
        for trig in data.get("triggers", []):
            name = trig.get("name", "Trigger")
            pos = trig.get("position", [0.0, 0.0, 0.0])
            scale = trig.get("scale", [1.0, 1.0, 1.0])
            cam_settings = trig.get("camera_settings", {})
            level_settings = trig.get("level_settings", {})
            
            self.triggers.append(TriggerBox(name, pos, scale, cam_settings, level_settings))

    def run(self):
        self.init_engine()
        
        self.new_popup(
            "{white}Bienvenue dans le {yellow}{wave}WalkEngine{reset}.\n"
            "{green}Brouillard & Culling {white}retro-actifs.\n"
            "{blue}Controles : {white}Z,Q,S,D ou W,A,S,D\n"
            "{red}Ramassez les objets caches !", 
            style_index=0
        )

        last_time = glfw.get_time()
        fps_display = 0
        frame_count = 0
        fps_timer = 0.0

        player_tex_front = self.texture_loader.load_texture("assets/textures/player_front.png")
        player_tex_back  = self.texture_loader.load_texture("assets/textures/player_back.png")
        player_tex_left  = self.texture_loader.load_texture("assets/textures/player_left.png")
        player_tex_right = self.texture_loader.load_texture("assets/textures/player_right.png")

        player_billboard = AnimatedBillboardObject("PlayerSprite", self.quad_vao, self.player_pos, [1.0, 1.5, 1.0])

        anim_front_walk = SpriteAnimation([self.texture_loader.load_texture(f"assets/textures/player_front_{i}.png") for i in range(4)], fps=8)
        anim_back_walk  = SpriteAnimation([self.texture_loader.load_texture(f"assets/textures/player_back_{i}.png") for i in range(4)], fps=8)
        anim_left_walk  = SpriteAnimation([self.texture_loader.load_texture(f"assets/textures/player_left_{i}.png") for i in range(4)], fps=8)
        anim_right_walk = SpriteAnimation([self.texture_loader.load_texture(f"assets/textures/player_right_{i}.png") for i in range(4)], fps=8)

        anim_front_idle = SpriteAnimation([player_tex_front], fps=1)
        anim_back_idle  = SpriteAnimation([player_tex_back], fps=1)
        anim_left_idle = SpriteAnimation([player_tex_left], fps=1)
        anim_right_idle = SpriteAnimation([player_tex_right], fps=1)

        player_billboard.animator.add_animation("walk_front", anim_front_walk)
        player_billboard.animator.add_animation("walk_back", anim_back_walk)
        player_billboard.animator.add_animation("walk_left", anim_left_walk)
        player_billboard.animator.add_animation("walk_right", anim_right_walk)
        player_billboard.animator.add_animation("idle_front", anim_front_idle)
        player_billboard.animator.add_animation("idle_back", anim_back_idle)
        player_billboard.animator.add_animation("idle_left", anim_left_idle)
        player_billboard.animator.add_animation("idle_right", anim_right_idle)

        while not glfw.window_should_close(self.window):
            glfw.poll_events()
            self.impl.process_inputs()

            current_time = glfw.get_time()
            delta_time = current_time - last_time
            last_time = current_time

            frame_count += 1
            fps_timer += delta_time
            if fps_timer >= 1.0:
                fps_display = frame_count
                frame_count = 0
                fps_timer = 0.0

            action_pressed = (glfw.get_key(self.window, glfw.KEY_SPACE) == glfw.PRESS or glfw.get_key(self.window, glfw.KEY_ENTER) == glfw.PRESS)
            if action_pressed and not self.action_key_was_pressed:
                if self.active_popups:
                    current_popup = self.active_popups[0]
                    if current_popup.is_finished:
                        self.active_popups.pop(0)
                    else:
                        current_popup.timer = 999.0
                        current_popup.is_finished = True
            self.action_key_was_pressed = action_pressed

            io = imgui.get_io()
            is_moving = False
            
            has_blocking_popup = any(p for p in self.active_popups if p.style.max_width > 600)
            is_transitioning = self.transition.state != "INACTIVE"

            if not io.want_capture_keyboard and not has_blocking_popup and not is_transitioning:
                move_offset = self.input_manager.get_movement_vector(self.camera_go, delta_time, self.player_speed)
                self.player_pos[0] += move_offset[0]
                self.player_pos[1] += move_offset[1]
                self.player_pos[2] += move_offset[2]

                is_moving = (abs(move_offset[0]) > 0.001 or abs(move_offset[2]) > 0.001)
                player_yaw = self.input_manager.player_yaw
                player_dir = pyrr.Vector3([np.sin(player_yaw), 0.0, np.cos(player_yaw)])

                cam_front = self.camera_go.tech.target - self.camera_go.tech.position
                cam_front_flat = pyrr.Vector3([cam_front.x, 0.0, cam_front.z])
                if pyrr.vector.length(cam_front_flat) > 0.0:
                    cam_front_flat = pyrr.vector.normalize(cam_front_flat)
                else:
                    cam_front_flat = pyrr.Vector3([0.0, 0.0, -1.0])

                up = pyrr.Vector3([0.0, 1.0, 0.0])
                cam_right_flat = pyrr.vector.normalize(pyrr.vector3.cross(cam_front_flat, up))

                dot_fwd = pyrr.vector3.dot(player_dir, cam_front_flat)
                dot_right = pyrr.vector3.dot(player_dir, cam_right_flat)
                rel_angle = np.arctan2(dot_right, dot_fwd)

                if -np.pi / 4.0 <= rel_angle < np.pi / 4.0:
                    direction_suffix = "back"
                elif np.pi / 4.0 <= rel_angle < 3.0 * np.pi / 4.0:
                    direction_suffix = "right"
                elif -3.0 * np.pi / 4.0 <= rel_angle < -np.pi / 4.0:
                    direction_suffix = "left"
                else:
                    direction_suffix = "front"

                state_prefix = "walk_" if is_moving else "idle_"
                player_billboard.animator.set_state(state_prefix + direction_suffix)

            player_billboard.position = pyrr.Vector3(self.player_pos)
            player_billboard.update(delta_time)

            interact_pressed = glfw.get_key(self.window, glfw.KEY_E) == glfw.PRESS

            if interact_pressed and not hasattr(self, "interact_key_was_pressed"):
                self.interact_key_was_pressed = True
                if not has_blocking_popup:
                    for ent in self.entities:
                        if isinstance(ent, NPC):
                            if ent.check_interaction(self.player_pos):
                                ent.interact(self)  
                                break  
                                
            if glfw.get_key(self.window, glfw.KEY_E) == glfw.RELEASE:
                if hasattr(self, "interact_key_was_pressed"):
                    delattr(self, "interact_key_was_pressed")

            for collectible in self.collectibles:
                collectible.update(self.player_pos, self)

            inside_any_trigger = False
            
            # --- PROTECTION TRANSITION ---
            # On ne calcule les collisions et n'active les triggers de portes ou camras 
            # QUE si on n'est pas dj au milieu d'une transition graphique active !
            if not is_transitioning:
                for trigger in self.triggers:
                    if trigger.check_collision(self.player_pos):
                        inside_any_trigger = True
                        if not trigger.is_player_inside:
                            trigger.is_player_inside = True
                            
                            if trigger.level_settings:
                                target_scene = trigger.level_settings.get("target_scene")
                                target_spawn_pos = trigger.level_settings.get("target_spawn_pos")
                                
                                if target_scene:
                                    self.transition.start(target_scene, target_spawn_pos)
                                    break
                            
                            cam_type = trigger.camera_settings.get("type", "follow")
                            if cam_type == "fixed":
                                cam_pos = trigger.camera_settings.get("position", [5.0, 6.0, -12.0])
                                self.camera_fixed_behavior.fixed_pos = pyrr.Vector3(cam_pos)
                                self.camera_go.change_behavior(self.camera_fixed_behavior)
                                self.active_camera_mode = f"Fixe ({trigger.name})"
                            else:
                                self.camera_go.change_behavior(self.camera_follow_behavior)
                                self.active_camera_mode = "Suivi (Exterieur)"
                    else:
                        if trigger.is_player_inside:
                            trigger.is_player_inside = False

                if not inside_any_trigger and self.camera_go.current_behavior == self.camera_fixed_behavior:
                    self.camera_go.change_behavior(self.camera_follow_behavior)
                    self.active_camera_mode = "Suivi (Exterieur)"

            self.camera_go.update(self.player_pos, delta_time)

            self.ctx.clear(0.08, 0.05, 0.12, 1.0, depth=1.0)
            self.shader_program['u_time'].value = current_time

            view_matrix = np.array(self.camera_go.tech.get_view_matrix(), dtype='f4')
            proj_matrix = np.array(self.camera_go.tech.projection, dtype='f4')

            self.shader_program['u_view'].write(view_matrix.tobytes())
            self.shader_program['u_projection'].write(proj_matrix.tobytes())
            
            fog_color = (0.08, 0.05, 0.12) 
            fog_start = 2.0
            fog_end = 10.0

            self.shader_program['u_fog_color'].value = fog_color
            self.shader_program['u_fog_start'].value = fog_start
            self.shader_program['u_fog_end'].value = fog_end

            self.shader_program['u_texture0'].value = 0
            self.shader_program['u_use_textures'].value = True

            for ent in self.entities:
                if isinstance(ent, BillboardObject):
                    ent.draw(self.shader_program, debug_mode=self.debug_wireframe)
                else:
                    ent.draw(self.shader_program)

            for collectible in self.collectibles:
                collectible.draw(self.shader_program, debug_mode=self.debug_wireframe)

            player_board = player_billboard
            player_board.draw(self.shader_program, debug_mode=self.debug_wireframe)

            if self.debug_wireframe:
                self.shader_program['u_use_textures'].value = False
                self.shader_program['u_is_billboard'].value = False
                self.shader_program['u_is_vegetation'].value = False
                
                identity_matrix = np.array(pyrr.matrix44.create_identity(), dtype='f4')
                self.shader_program['u_model'].write(identity_matrix.tobytes())
                
                self.ctx.line_width = 3.0
                self.axis_debug_vao.render(moderngl.LINES)
                self.ctx.line_width = 1.0 

                for trigger in self.triggers:
                    scale_mat = pyrr.matrix44.create_from_scale(trigger.scale)
                    trans_mat = pyrr.matrix44.create_from_translation(trigger.position)
                    model_mat = pyrr.matrix44.multiply(scale_mat, trans_mat)
                    self.shader_program['u_model'].write(np.array(model_mat, dtype='f4').tobytes())
                    self.cube_debug_vao.render(moderngl.LINES)

                for coll in self.collectibles:
                    if not coll.is_collected:
                        scale_mat = pyrr.matrix44.create_from_scale([coll.trigger_radius * 2.0, 1.0, coll.trigger_radius * 2.0])
                        trans_mat = pyrr.matrix44.create_from_translation(coll.position)
                        model_mat = pyrr.matrix44.multiply(scale_mat, trans_mat)
                        self.shader_program['u_model'].write(np.array(model_mat, dtype='f4').tobytes())
                        self.cube_debug_vao.render(moderngl.LINES)

            imgui.new_frame()
            imgui.set_next_window_size(420, 380, condition=imgui.FIRST_USE_EVER)
            imgui.begin("Petscop Engine - Panel de Contrles")

            imgui.text(f"FPS : {fps_display} | CPU Rendu : {delta_time * 1000:.2f} ms")
            imgui.separator()

            imgui.text("Visualisation & Rendu :")
            _, self.debug_wireframe = imgui.checkbox("Afficher les volumes de collision (Wireframe)", self.debug_wireframe)

            imgui.separator()

            imgui.text("Mode de Contrles du Joueur :")
            if imgui.radio_button("Camra-Relative (Moderne + Latch)", self.input_manager.control_mode == 'camera_relative'):
                self.input_manager.control_mode = 'camera_relative'
            if imgui.radio_button("Tank Controls (Rtro style RE)", self.input_manager.control_mode == 'tank'):
                self.input_manager.control_mode = 'tank'

            imgui.separator()

            imgui.text("Inventaires de Collection :")
            imgui.text(f"  Pieces ramassees : {inventory.pieces}")
            imgui.text(f"  Pages de Lore : {len(inventory.lore_pages)}")
            imgui.text(f"  Objets Cles : {len(inventory.progression_items)}")
            imgui.separator()

            imgui.text(f"Camra Active : {self.active_camera_mode}")
            imgui.text(f"Coordonnes Joueur : X:{self.player_pos[0]:.2f} Y:{self.player_pos[1]:.2f} Z:{self.player_pos[2]:.2f}")
            imgui.text(f"Fichier de Niveau Actif : {self.current_scene_file}")
            imgui.separator()

            if imgui.button("Recharger scene.json"):
                self.load_world()

            imgui.same_line()
            if imgui.button("Rinitialiser Position"):
                self.player_pos = [0.0, 0.0, 2.0]
                inventory.pieces = 0
                inventory.lore_pages.clear()
                inventory.progression_items.clear()
                self.load_world()

            imgui.separator()

            if imgui.button("Sauvegarder la Partie"):
                self.save_game()

            imgui.same_line()
            if imgui.button("Charger la Partie"):
                self.load_game()

            imgui.end()
            imgui.render()
            self.impl.render(imgui.get_draw_data())

            if self.active_popups:
                self.active_popups[0].update(delta_time)
               
            coin_hud.update(delta_time)
            self.transition.update(delta_time, self)

            if self.active_popups:
                self.active_popups[0].draw(
                    ui_box_program=self.ui_box_program,
                    text_program=self.text_program,
                    font_renderer=self.font_renderer,
                    screen_w=self.width,
                    screen_h=self.height,
                    global_time=current_time
                )

            coin_hud.draw(
                ctx=self.ctx,
                ui_box_program=self.ui_box_program,
                text_program=self.text_program,
                font_renderer=self.font_renderer,
                screen_w=self.width,
                screen_h=self.height,
                global_time=current_time,
                textures_dict=self.loaded_textures 
            )
            
            self.transition.draw(self.ctx, self.ui_box_program, self.width, self.height)

            glfw.swap_buffers(self.window)

        self.impl.shutdown()
        glfw.terminate()