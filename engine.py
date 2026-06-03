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
out float v_depth; // TRANSMISSION DE LA PROFONDEUR AU FRAGMENT SHADER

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
        
        v_depth = -view_space_pos.z; // En OpenGL, la camra regarde vers -Z, on inverse pour avoir une distance positive
        gl_Position = u_projection * view_space_pos;
    } else {
        vec3 local_pos = in_vert;
        
        if (u_is_vegetation && local_pos.y > 0.1) {
            float wave = sin(u_time * 4.0 + local_pos.x * 2.0) * 0.05;
            local_pos.x += wave * local_pos.y;
        }
        
        world_position = u_model * vec4(local_pos, 1.0);
        vec4 view_pos = u_view * world_position;
        
        v_depth = -view_pos.z; // Distance linaire par rapport au plan de la camra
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
in float v_depth; // RCUPRATION DE LA PROFONDEUR

out vec4 f_color;

uniform sampler2D u_texture0;
uniform bool u_use_textures;

// UNIFORMS POUR LE BROUILLARD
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

    // CALCUL DU FACTEUR DE BROUILLARD LINAIRE
    float fog_factor = clamp((u_fog_end - v_depth) / (u_fog_end - u_fog_start), 0.0, 1.0);

    // MLANGE DE LA COULEUR DE L'OBJET AVEC LA COULEUR DU BROUILLARD
    // Si fog_factor = 1.0 -> couleur d'origine. Si fog_factor = 0.0 -> brouillard complet.
    f_color = mix(vec4(u_fog_color, 1.0), mesh_color, fog_factor);
}
"""

TEXT_VERTEX_SHADER = """
#version 330 core
in vec2 in_vert;      // Position 2D  l'cran (coordonnes en pixels ou normalises)
in vec2 in_uv;        // Coordonnes UV dans l'atlas de police
in vec3 in_color;     // Couleur de la lettre (applique par les balises)

out vec2 v_uv;
out vec3 v_color;

uniform mat4 u_proj2d; // Matrice orthogonale pour projeter les pixels  l'cran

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
    // On chantillonne l'atlas de police
    vec4 tex_color = texture(u_font_texture, v_uv);
    
    // Si la texture est transparente (ou noire selon votre encodage d'atlas), on discard
    if (tex_color.a < 0.1) {
        discard;
    }
    
    // Teinter la police avec la couleur de la balise
    f_color = vec4(tex_color.rgb * v_color, tex_color.a);
}
"""

# Shader inchange pour le texte, mais on ajoute un shader spcifique pour le fond 9-slice
UI_BOX_VERTEX_SHADER = """
#version 330 core
in vec2 in_vert;
in vec2 in_uv;

out vec2 v_screen_pos;
out vec2 v_uv;

uniform mat4 u_proj2d;

void main() {
    v_uv = in_uv;
    v_screen_pos = in_vert; // On passe la position en pixels au fragment shader
    gl_Position = u_proj2d * vec4(in_vert, 0.0, 1.0);
}
"""

UI_BOX_FRAGMENT_SHADER = """
#version 330 core
in vec2 v_screen_pos;
in vec2 v_uv;

out vec4 f_color;

uniform sampler2D u_texture;
uniform vec2 u_box_pos;       // Position X, Y bas-gauche de la boite  l'cran
uniform vec2 u_box_size;      // Largeur, Hauteur de la boite  l'cran
uniform float u_corner_size;  // Taille d'un coin en pixels de texture (ex: 8.0)
uniform float u_scale;        // chelle pixel-art (ex: 3.0)

void main() {
    vec2 tex_size = vec2(textureSize(u_texture, 0));
    float c_screen = u_corner_size * u_scale; // Taille du coin  l'cran
    
    // Calcul de la position relative en pixels  l'intrieur de la bote (0.0  size)
    vec2 local_pos = v_screen_pos - u_box_pos;
    
    vec2 uv_mapped;
    
    // --- AXE HORIZONTAL (X) ---
    if (local_pos.x < c_screen) {
        // Coin Gauche
        uv_mapped.x = local_pos.x / u_scale;
    } else if (local_pos.x > u_box_size.x - c_screen) {
        // Coin Droit
        uv_mapped.x = tex_size.x - (u_box_size.x - local_pos.x) / u_scale;
    } else {
        // Bordure / Centre : On rpte ou on clone proprement le pixel central
        float center_pixels_tex = tex_size.x - (u_corner_size * 2.0);
        float local_center_x = local_pos.x - c_screen;
        uv_mapped.x = u_corner_size + mod(local_center_x / u_scale, center_pixels_tex);
    }
    
    // --- AXE VERTICAL (Y) ---
    if (local_pos.y < c_screen) {
        // Coin Bas
        uv_mapped.y = local_pos.y / u_scale;
    } else if (local_pos.y > u_box_size.y - c_screen) {
        // Coin Haut
        uv_mapped.y = tex_size.y - (u_box_size.y - local_pos.y) / u_scale;
    } else {
        // Bordure / Centre
        float center_pixels_tex = tex_size.y - (u_corner_size * 2.0);
        float local_center_y = local_pos.y - c_screen;
        uv_mapped.y = u_corner_size + mod(local_center_y / u_scale, center_pixels_tex);
    }
    
    // Normalisation des coordonnes de pixels vers l'espace UV [0, 1]
    vec2 final_uv = uv_mapped / tex_size;
    
    // Inversion Y car la texture est flipped verticalement par le loader
    final_uv.y = 1.0 - final_uv.y;
    
    vec4 tex_color = texture(u_texture, final_uv);
    if (tex_color.a < 0.1) discard;
    
    f_color = tex_color;
}
"""

# --- CLASSES D'ENTITES / GAME OBJECTS ---

class GameObject:
    def __init__(self, position, scale, rotation=[0.0, 0.0, 0.0]):
        self.position = pyrr.Vector3(position)
        self.scale = pyrr.Vector3(scale)
        self.rotation = pyrr.Vector3(rotation)

    def get_model_matrix(self) -> np.ndarray:
        # Construction de la matrice d'chelle
        scale_mat = pyrr.matrix44.create_from_scale(self.scale)
        # Rotation
        rx = pyrr.matrix44.create_from_x_rotation(np.radians(self.rotation.x))
        ry = pyrr.matrix44.create_from_y_rotation(np.radians(self.rotation.y))
        rz = pyrr.matrix44.create_from_z_rotation(np.radians(self.rotation.z))
        rot_mat = pyrr.matrix44.multiply(rx, pyrr.matrix44.multiply(ry, rz))
        # Translation
        trans_mat = pyrr.matrix44.create_from_translation(self.position)
        
        # M = S * R * T
        model = pyrr.matrix44.multiply(scale_mat, rot_mat)
        return pyrr.matrix44.multiply(model, trans_mat)

class StaticMeshObject(GameObject):
    def __init__(self, name, vao, texture, position, scale, is_vegetation=False):
        super().__init__(position, scale)
        self.name = name
        self.vao = vao
        self.texture = texture
        self.is_vegetation = is_vegetation

    def draw(self, shader_program):
        model_matrix = np.array(self.get_model_matrix(), dtype='f4')
        shader_program['u_model'].write(model_matrix.tobytes())
        
        shader_program['u_is_vegetation'].value = self.is_vegetation
        shader_program['u_is_billboard'].value = False
        if self.texture:
            self.texture.use(location=0)
        self.vao.render(moderngl.TRIANGLES)

class BillboardObject(GameObject):
    def __init__(self, name, vao, texture, position, base_scale):
        super().__init__(position, base_scale)
        self.name = name
        self.vao = vao
        self.texture = texture
        
        # Ajustement du ratio bas sur les pixels de la texture
        if self.texture and hasattr(self.texture, 'original_size'):
            w, h = self.texture.original_size
            aspect_ratio = w / h
            self.scale.x = base_scale[1] * aspect_ratio
            self.scale.y = base_scale[1]

    def draw(self, shader_program, debug_mode=False):
        shader_program['u_model'].write(np.array(self.get_model_matrix(), dtype='f4').tobytes())
        shader_program['u_is_vegetation'].value = False
        shader_program['u_is_billboard'].value = True
        
        # 1. Dessin normal du sprite textur
        if self.texture:
            self.texture.use(location=0)
        shader_program['u_use_textures'].value = True
        self.vao.render(moderngl.TRIANGLES)
        
        # 2. Dessin de la Bounding Box de dbug (Contour rectangulaire pur sans diagonale)
        if debug_mode:
            shader_program['u_use_textures'].value = False
            self.vao.ctx.wireframe = True
            self.vao.render(moderngl.TRIANGLES)
            self.vao.ctx.wireframe = False


# --- BILBOARD ANIME DECOUPE POUR PLUSIEURS ENTITES (REUTILISABLE) ---

class AnimatedBillboardObject(BillboardObject):
    def __init__(self, name, vao, position, base_scale):
        """
        Spcialisation de BillboardObject capable de mettre  jour son aspect ratio
        et sa texture  la vole via une machine  tats d'animations.
        """
        # On passe None comme texture initiale, elle sera gre par l'animator
        super().__init__(name, vao, None, position, base_scale)
        self.animator = SpriteAnimator()
        self.base_height = base_scale[1]

    def update(self, delta_time: float):
        """Met  jour l'animation et recalcule le ratio d'chelle"""
        self.animator.update(delta_time)
        
        current_tex = self.animator.get_current_texture()
        if current_tex:
            self.texture = current_tex
            # On r-ajuste dynamiquement le ratio d'aspect selon l'image active du cycle
            if hasattr(current_tex, 'original_size'):
                w, h = current_tex.original_size
                aspect_ratio = w / h
                self.scale.x = self.base_height * aspect_ratio
                self.scale.y = self.base_height


# --- ORCHESTRE TECHNIQUE (ENGINE) ---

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
        
        # tat du monde
        self.player_pos = [0.0, 0.0, 2.0]
        self.player_speed = 4.0
        self.entities = []
        self.triggers = []
        self.quad_vao = None # Partag par tous les billboards
        self.cube_debug_vao = None
        
        # Camra modulable
        self.camera_go = None
        self.camera_follow_behavior = FollowPlayerBehavior(offset=[0.0, 3.5, 5.0])
        self.camera_fixed_behavior = FixedRoomBehavior(room_camera_pos=[5.0, 6.0, -12.0])
        self.active_camera_mode = "Suivi (Exterieur)"

        # Gestionnaire d'entres clavier
        self.input_manager = None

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
        glfw.swap_interval(1) # V-Sync active

        self.ctx = moderngl.create_context()
        self.ctx.enable(moderngl.DEPTH_TEST)
        self.ctx.enable(moderngl.CULL_FACE)

        # Initialisation du renderer ImGui
        imgui.create_context()
        self.impl = GlfwRenderer(self.window)

        # Compilation des Shaders
        self.shader_program = self.ctx.program(
            vertex_shader=VERTEX_SHADER_SOURCE,
            fragment_shader=FRAGMENT_SHADER_SOURCE
        )

        self.debug_wireframe = False

        # Initialisation des chargeurs d'assets
        self.mesh_loader = MeshLoader(self.ctx, self.shader_program)
        self.texture_loader = TextureLoader(self.ctx)
        
        # Gnration du plan unifi pour les billboards
        self.quad_vao = self.mesh_loader.create_quad_vao()

        self.cube_debug_vao = self.mesh_loader.create_wireframe_cube_vao()

        # Initialisation de notre objet Camra GameObject
        self.camera_go = CameraGameObject(self.width, self.height)
        self.camera_go.change_behavior(self.camera_follow_behavior)

        # Initialisation de notre nouveau module d'inputs
        self.input_manager = InputManager(self.window)

        # Compilation du Shader de texte
        self.text_program = self.ctx.program(
            vertex_shader=TEXT_VERTEX_SHADER,
            fragment_shader=TEXT_FRAGMENT_SHADER
        )

        # COMPILATION DU NOUVEAU SHADER DE BOTE UI DDI
        self.ui_box_program = self.ctx.program(
            vertex_shader=UI_BOX_VERTEX_SHADER,
            fragment_shader=UI_BOX_FRAGMENT_SHADER
        )

        # Instanciation de l'atlas de police (Utilise ton texture_loader existant !)
        # Remplacement de l'ancien FontRenderer par la version adapte au 8x16
        self.font_renderer = FontRenderer(
            ctx=self.ctx,
            texture_loader=self.texture_loader,
            font_texture_path="assets/textures/font.png", 
            glyph_width=8,     # Largeur d'une tuile
            glyph_height=16,   # Hauteur d'une tuile
            cols=32,           # 256 / 8 = 32
            rows=8             # 128 / 16 = 8
        )

        # --- CONFIGURATION DU SYSTEME DE POPUP D'UI ---
        self.ui_styles = {
            0: PopupStyle(
                texture_path="assets/textures/box.png", #  remplacer par ton image d'UI !
                corner_size=8,   
                padding=20,      
                scale=3.0,       
                x=40, y=40,      
                max_width=1200   # La boite prendra la largeur exacte du texte, bride  1200px max
            ),
            1: PopupStyle(   # Style pour une petite bulle volante discrte
                texture_path="assets/textures/box.png",
                corner_size=8, padding=12, scale=2.0,
                x=500, y=500, max_width=400
            )
        }
        
        # Liste des popups actuellement affichs
        self.active_popups = []

        # Chargement de la scne
        self.load_world()

    def new_popup(self, text, style_index=0) -> DialogPopup:
        """ Instancie et enregistre une interface popup dynamique adapte  la taille du texte """
        if style_index not in self.ui_styles:
            style_index = 0
            
        style_config = self.ui_styles[style_index]
        
        # Ajout de self.font_renderer pour que la popup lise la gomtrie des glyphes
        popup = DialogPopup(self.ctx, self.texture_loader, text, style_config, self.font_renderer)
        
        self.active_popups.append(popup)
        return popup

    def load_world(self):
        """
        Analyse et charge la structure du niveau depuis scene.json.
        """
        scene_file = "BlendScene.json"
        
        # Scurit : Si scene.json est absent, on le cre
        if not os.path.exists(scene_file):
            print("[INFO] Fichier scene.json absent. Cration du fichier de dmo...")
            return
            
        try:
            with open(scene_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            # 1. Mise en cache des textures demandes par la scne
            textures_dict = {}
            for key, path in data.get("textures", {}).items():
                textures_dict[key] = self.texture_loader.load_texture(path)
                
            # 2. Mise en cache des meshes .obj demands
            meshes_dict = {}
            for key, path in data.get("meshes", {}).items():
                meshes_dict[key] = self.mesh_loader.load_ps1_mesh(path)

            # 3. Cration des GameObjects  partir de la config
            self.entities.clear()
            for obj in data.get("entities", []):
                obj_type = obj.get("type")
                name = obj.get("name", "Objet Sans Nom")
                pos = obj.get("position", [0.0, 0.0, 0.0])
                scale = obj.get("scale", [1.0, 1.0, 1.0])
                rot = obj.get("rotation", [0.0, 0.0, 0.0])
                
                tex_key = obj.get("texture")
                tex = textures_dict.get(tex_key) if tex_key in textures_dict else None

                if obj_type == "static":
                    mesh_key = obj.get("mesh")
                    # On charge le mesh .obj ou on utilise le sol par dfaut
                    vao = meshes_dict.get(mesh_key) if mesh_key in meshes_dict else self.mesh_loader.create_fallback_plane_vao()
                    is_veg = obj.get("is_vegetation", False)
                    
                    new_obj = StaticMeshObject(name, vao, tex, pos, scale, is_vegetation=is_veg)
                    new_obj.rotation = pyrr.Vector3(rot)
                    self.entities.append(new_obj)

                elif obj_type == "billboard":
                    # Un billboard utilise le quad unifi
                    self.entities.append(
                        BillboardObject(name, self.quad_vao, tex, pos, scale)
                    )
            print(f"[SUCCESS] {len(self.entities)} entits charges  partir de la configuration.")
        except Exception as e:
            print(f"[ERREUR] Impossible de charger le monde : {e}")

        self.triggers.clear()
        for trig in data.get("triggers", []):
            name = trig.get("name", "Trigger")
            pos = trig.get("position", [0.0, 0.0, 0.0])
            scale = trig.get("scale", [1.0, 1.0, 1.0])
            cam_settings = trig.get("camera_settings", {})
            
            self.triggers.append(TriggerBox(name, pos, scale, cam_settings))

    def run(self):
        self.init_engine()
        
        self.new_popup(
            "{white}Bienvenue dans le {yellow}{wave}WalkEngine{reset}.\n"
            "{green}Brouillard & Culling {white}retro-actifs.\n"
            "{blue}Controles : {white}Z,Q,S,D ou W,A,S,D\n"
            "{red}{shake}Le pingas", 
            style_index=0
        )

        last_time = glfw.get_time()
        fps_display = 0
        frame_count = 0
        fps_timer = 0.0

        # --- GESTION DES TEXTURES DIRECTIONNELLES DU JOUEUR ---
        player_tex_front = self.texture_loader.load_texture("assets/textures/player_front.png")
        player_tex_back  = self.texture_loader.load_texture("assets/textures/player_back.png")
        player_tex_left  = self.texture_loader.load_texture("assets/textures/player_left.png")
        player_tex_right = self.texture_loader.load_texture("assets/textures/player_right.png")

        # --- INSTANCIATION DU JOUEUR ANIME ---
        player_billboard = AnimatedBillboardObject("PlayerSprite", self.quad_vao, self.player_pos, [1.0, 1.5, 1.0])

        # Chargement des cycles de marche complets (4 frames par direction - fallback gr si absent)
        anim_front_walk = SpriteAnimation([self.texture_loader.load_texture(f"assets/textures/player_front_{i}.png") for i in range(4)], fps=8)
        anim_back_walk  = SpriteAnimation([self.texture_loader.load_texture(f"assets/textures/player_back_{i}.png") for i in range(4)], fps=8)
        anim_left_walk  = SpriteAnimation([self.texture_loader.load_texture(f"assets/textures/player_left_{i}.png") for i in range(4)], fps=8)
        anim_right_walk = SpriteAnimation([self.texture_loader.load_texture(f"assets/textures/player_right_{i}.png") for i in range(4)], fps=8)

        # Chargement des tats de repos (Idle)
        anim_front_idle = SpriteAnimation([player_tex_front], fps=1)
        anim_back_idle  = SpriteAnimation([player_tex_back], fps=1)
        anim_left_idle  = SpriteAnimation([player_tex_left], fps=1)
        anim_right_idle = SpriteAnimation([player_tex_right], fps=1)

        # Enregistrement des tats dans la machine d'animation du joueur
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

            # Calcul des FPS
            frame_count += 1
            fps_timer += delta_time
            if fps_timer >= 1.0:
                fps_display = frame_count
                frame_count = 0
                fps_timer = 0.0

            # --- DPLACEMENT DU JOUEUR (LOGIQUE INTERNE MODULE D'INPUTS) ---
            io = imgui.get_io()
            is_moving = False
            if not io.want_capture_keyboard:
                # Rcupre l'offset vectoriel calcul par le module d'inputs autonome
                move_offset = self.input_manager.get_movement_vector(
                    self.camera_go, 
                    delta_time, 
                    self.player_speed
                )
                self.player_pos[0] += move_offset[0]
                self.player_pos[1] += move_offset[1]
                self.player_pos[2] += move_offset[2]

                # Dtection d'un mouvement effectif pour changer d'tat (Idle vs Walk)
                is_moving = (abs(move_offset[0]) > 0.001 or abs(move_offset[2]) > 0.001)

                # --- SLECTION DYNAMIQUE DE LA DIRECTION (YAW ET ANGLE DE CAMRA) ---
                player_yaw = self.input_manager.player_yaw
                
                # Direction absolue du regard/dplacement du joueur en 3D
                player_dir = pyrr.Vector3([np.sin(player_yaw), 0.0, np.cos(player_yaw)])

                # Direction horizontale de vise de la camra active (target -> pos)
                cam_front = self.camera_go.tech.target - self.camera_go.tech.position
                cam_front_flat = pyrr.Vector3([cam_front.x, 0.0, cam_front.z])
                if pyrr.vector.length(cam_front_flat) > 0.0:
                    cam_front_flat = pyrr.vector.normalize(cam_front_flat)
                else:
                    cam_front_flat = pyrr.Vector3([0.0, 0.0, -1.0])

                # Direction latrale droite de la camra active
                up = pyrr.Vector3([0.0, 1.0, 0.0])
                cam_right_flat = pyrr.vector.normalize(pyrr.vector3.cross(cam_front_flat, up))

                # Projection du vecteur direction du joueur sur le repre local de la camra
                dot_fwd = pyrr.vector3.dot(player_dir, cam_front_flat)
                dot_right = pyrr.vector3.dot(player_dir, cam_right_flat)

                # Calcul de l'angle relatif en radians (entre -pi et pi)
                rel_angle = np.arctan2(dot_right, dot_fwd)

                # 1. Slection du suffixe directionnel (quadrant de 90 degrs)
                if -np.pi / 4.0 <= rel_angle < np.pi / 4.0:
                    direction_suffix = "back"
                elif np.pi / 4.0 <= rel_angle < 3.0 * np.pi / 4.0:
                    direction_suffix = "right"
                elif -3.0 * np.pi / 4.0 <= rel_angle < -np.pi / 4.0:
                    direction_suffix = "left"
                else:
                    direction_suffix = "front"

                # 2. Choix du prfixe selon le dplacement
                state_prefix = "walk_" if is_moving else "idle_"
                
                # 3. Application de l'tat d'animation rsultant
                player_billboard.animator.set_state(state_prefix + direction_suffix)

            # Synchronisation de la position et de la logique d'animation du sprite joueur
            player_billboard.position = pyrr.Vector3(self.player_pos)
            player_billboard.update(delta_time)

            # --- DTECTION LOGIQUE DES TRIGGERS (DYNAMIQUE) ---
            inside_any_trigger = False
            
            for trigger in self.triggers:
                if trigger.check_collision(self.player_pos):
                    inside_any_trigger = True
                    if not trigger.is_player_inside:
                        # Le joueur vient d'entrer dans la zone !
                        trigger.is_player_inside = True
                        
                        # On applique la logique de camra dicte par le trigger
                        cam_type = trigger.camera_settings.get("type", "follow")
                        if cam_type == "fixed":
                            cam_pos = trigger.camera_settings.get("position", [5.0, 6.0, -12.0])
                            self.camera_fixed_behavior.fixed_pos = pyrr.Vector3(cam_pos)
                            self.camera_go.change_behavior(self.camera_fixed_behavior)
                            self.active_camera_mode = f"Fixe ({trigger.name})"
                        else:
                            self.camera_go.change_behavior(self.camera_follow_behavior)
                            self.active_camera_mode = "Suivi (Extrieur)"
                else:
                    if trigger.is_player_inside:
                        # Le joueur vient de sortir de la zone
                        trigger.is_player_inside = False

            # Si le joueur n'est dans aucun trigger, on remet la camra par dfaut
            if not inside_any_trigger and self.camera_go.current_behavior == self.camera_fixed_behavior:
                self.camera_go.change_behavior(self.camera_follow_behavior)
                self.active_camera_mode = "Suivi (Extrieur)"

            # Mise  jour de la camra
            self.camera_go.update(self.player_pos, delta_time)

            # --- RENDU DE LA SCNE ---
            # Couleur violette mystrieuse style Petscop
            self.ctx.clear(0.08, 0.05, 0.12, 1.0, depth=1.0)

            # 1. Envoi des matrices globales de rendu au shader
            self.shader_program['u_time'].value = current_time

            # --- ENCAPSULATION EN 'f4' POUR LE SHADER ---
            view_matrix = np.array(self.camera_go.tech.get_view_matrix(), dtype='f4')
            proj_matrix = np.array(self.camera_go.tech.projection, dtype='f4')

            self.shader_program['u_view'].write(view_matrix.tobytes())
            self.shader_program['u_projection'].write(proj_matrix.tobytes())
            
            # --- PARAMTRES DU BROUILLARD ---
            # On utilise la mme couleur violette que celle du fond (ctx.clear) pour une transition parfaite
            fog_color = (0.08, 0.05, 0.12) 
            fog_start = 2.0   # Distance  laquelle le brouillard commence  apparatre
            fog_end = 10.0    # Distance  laquelle les objets deviennent totalement invisibles

            self.shader_program['u_fog_color'].value = fog_color
            self.shader_program['u_fog_start'].value = fog_start
            self.shader_program['u_fog_end'].value = fog_end

            # Utilisation des textures active
            self.shader_program['u_texture0'].value = 0
            self.shader_program['u_use_textures'].value = True

            for ent in self.entities:
                # Si l'entit est un billboard, on lui passe l'tat du dbug
                if isinstance(ent, BillboardObject):
                    ent.draw(self.shader_program, debug_mode=self.debug_wireframe)
                else:
                    ent.draw(self.shader_program)

            # 3. Rendu du personnage joueur (c'est un BillboardObject)
            player_board = player_billboard  # Pour matcher votre variable
            player_board.draw(self.shader_program, debug_mode=self.debug_wireframe)

            # --- AFFICHAGE DES TRIGGER BOXES EN VRAI 3D FIL DE FER (DBUG) ---
            if self.debug_wireframe:
                # Dsactiver les textures pour avoir des lignes de couleur unie (Vert fluo dfini dans le VAO)
                self.shader_program['u_use_textures'].value = False
                self.shader_program['u_is_billboard'].value = False
                self.shader_program['u_is_vegetation'].value = False
                
                for trigger in self.triggers:
                    # Calcul de la matrice du modle spcifique  la taille du trigger
                    scale_mat = pyrr.matrix44.create_from_scale(trigger.scale)
                    trans_mat = pyrr.matrix44.create_from_translation(trigger.position)
                    model_mat = pyrr.matrix44.multiply(scale_mat, trans_mat)
                    
                    self.shader_program['u_model'].write(np.array(model_mat, dtype='f4').tobytes())
                    
                    # On force le rendu en mode LINES pour dessiner les artes du cube
                    self.cube_debug_vao.render(moderngl.LINES)

            # --- RENDU INTERFACE DEBUG (ImGui Nettoye et Optimise) ---
            imgui.new_frame()
            imgui.set_next_window_size(420, 310, condition=imgui.FIRST_USE_EVER)
            imgui.begin("Petscop Engine - Panel de Contrles")

            imgui.text(f"FPS : {fps_display} | CPU Rendu : {delta_time * 1000:.2f} ms")
            imgui.separator()

            imgui.text("Visualisation & Rendu :")
            _, self.debug_wireframe = imgui.checkbox("Afficher les volumes de collision (Wireframe)", self.debug_wireframe)

            imgui.separator()

            # Slection du mode de contrles
            imgui.text("Mode de Contrles du Joueur :")
            
            # Correction des radio_button : suppression des dballages fautifs de tuples (unpacking errors)
            if imgui.radio_button("Camra-Relative (Moderne + Latch)", self.input_manager.control_mode == 'camera_relative'):
                self.input_manager.control_mode = 'camera_relative'
                
            if imgui.radio_button("Tank Controls (Rtro style RE)", self.input_manager.control_mode == 'tank'):
                self.input_manager.control_mode = 'tank'

            imgui.separator()

            imgui.text(f"Camra Active : {self.active_camera_mode}")
            imgui.text(f"Coordonnes Joueur : X:{self.player_pos[0]:.2f} Y:{self.player_pos[1]:.2f} Z:{self.player_pos[2]:.2f}")
            imgui.separator()

            if imgui.button("Recharger scene.json"):
                self.load_world()

            imgui.same_line()
            if imgui.button("Rinitialiser Position"):
                self.player_pos = [0.0, 0.0, 2.0]

            imgui.end()
            imgui.render()
            self.impl.render(imgui.get_draw_data())

            # --- OUR UIs ---
            # --- RENDU DE L'INTERFACE UTILISATEUR DYNAMIQUE (UI / POPUPS) ---
            # 1. Mise  jour logique des animations (Typewriter)
            for popup in self.active_popups:
                popup.update(delta_time)
                
            # 2. Rendu  l'cran (Box 9-Slice + Texte par dessus)
            for popup in self.active_popups:
                popup.draw(
                    ui_box_program=self.ui_box_program,
                    text_program=self.text_program,
                    font_renderer=self.font_renderer,
                    screen_w=self.width,
                    screen_h=self.height,
                    global_time=current_time
                )
                
            # (Optionnel) Nettoyage : Si tu veux dtruire automatiquement un popup fini, 
            # tu pourrais filtrer ici, mais gnralement on attend une touche de validation (Entre/Espace)

            glfw.swap_buffers(self.window)

        self.impl.shutdown()
        glfw.terminate()