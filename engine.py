# engine.py
import os
import sys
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
from core.audio_manager import AudioManager 

from core.game_objects import StaticMeshObject, BillboardObject, AnimatedBillboardObject

# --- UTILS POUR RECONSTRUIRE LES CHEMINS DANS L'EXE PYINSTALLER ---
def resolve_path(relative_path):
    """Calcule le chemin absolu vers la ressource, compatible PyInstaller avec normalisation de slashs"""
    if getattr(sys, 'frozen', False) and hasattr(sys, '_MEIPASS'):
        return os.path.normpath(os.path.join(sys._MEIPASS, relative_path))
    return os.path.normpath(relative_path)

# --- CLASSE DE GESTION DU MENU DE PAUSE DYNAMIQUE ---
class MenuManager:
    def __init__(self, engine):
        self.engine = engine
        self.active = True  # Active par defaut au demarrage
        self.t = 1.0  # Transition de reduction de l'ecran de jeu (0.0 a 1.0)
        self.selected_index = 0
        self.mode = "start"  # "start" (Menu de Demarrage) ou "pause" (Menu de Pause en jeu)
        self.submenu = "main"  # main, save, load, options
        
        self.save_slots = ["SLOT 1", "SLOT 2", "SLOT 3"]
        self.selected_slot = 0
        
        self.opt_index = 0
        self.opt_fields = ["CRT WARP", "SCANLINES", "RESOLUTION"]
        
        self.last_keys = {}  # Pour la gestion unitaire des touches de clavier

    @property
    def current_options(self):
        """Retourne dynamiquement les options selon le type de menu actif"""
        if self.mode == "start":
            return ["NOUVELLE PARTIE", "CHARGER PARTIE", "OPTIONS", "QUITTER"]
        else:
            return ["REPRENDRE", "SAUVEGARDER", "CHARGER", "OPTIONS", "MENU PRINCIPAL", "QUITTER"]

    def update(self, dt):
        # Transition fluide d'aspiration de l'ecran de jeu vers le coin bas-droite
        if self.active:
            self.t = min(1.0, self.t + dt * 5.0)
        else:
            self.t = max(0.0, self.t - dt * 5.0)

    def handle_inputs(self):
        # Utilitaire interne pour capture unitaire sans repetition folle du clavier
        def just_pressed(k):
            curr = (glfw.get_key(self.engine.window, k) == glfw.PRESS)
            prev = self.last_keys.get(k, False)
            self.last_keys[k] = curr
            return curr and not prev

        # Touche Echap pour basculer ou revenir en arriere
        if just_pressed(glfw.KEY_ESCAPE):
            # Le Menu Principal de demarrage ne peut pas etre ferme avec Echap
            if self.mode == "start":
                return
                
            self.engine.audio_manager.play_sfx("text_tick", randomize_pitch=True, volume=0.5)
            if self.active:
                if self.submenu != "main":
                    self.submenu = "main"
                else:
                    self.active = False
            else:
                self.active = True
                self.submenu = "main"
            return

        # Si le menu n'est pas actif, on vide l'historique des touches pour eviter des inputs fantomes
        if not self.active:
            for k in [glfw.KEY_UP, glfw.KEY_W, glfw.KEY_DOWN, glfw.KEY_S, glfw.KEY_SPACE, glfw.KEY_ENTER, glfw.KEY_BACKSPACE, glfw.KEY_LEFT, glfw.KEY_A, glfw.KEY_RIGHT, glfw.KEY_D]:
                just_pressed(k)
            return

        # Menu Principal
        if self.submenu == "main":
            opts = self.current_options
            if just_pressed(glfw.KEY_UP) or just_pressed(glfw.KEY_W):
                self.selected_index = (self.selected_index - 1) % len(opts)
                self.engine.audio_manager.play_sfx("text_tick", randomize_pitch=True, volume=0.5)
            elif just_pressed(glfw.KEY_DOWN) or just_pressed(glfw.KEY_S):
                self.selected_index = (self.selected_index + 1) % len(opts)
                self.engine.audio_manager.play_sfx("text_tick", randomize_pitch=True, volume=0.5)
            elif just_pressed(glfw.KEY_SPACE) or just_pressed(glfw.KEY_ENTER):
                self.engine.audio_manager.play_sfx("collect_coin", randomize_pitch=False, volume=0.4)
                self.execute_option()

        # Sauvegarder ou Charger
        elif self.submenu in ["save", "load"]:
            if just_pressed(glfw.KEY_UP) or just_pressed(glfw.KEY_W):
                self.selected_slot = (self.selected_slot - 1) % len(self.save_slots)
                self.engine.audio_manager.play_sfx("text_tick", randomize_pitch=True, volume=0.5)
            elif just_pressed(glfw.KEY_DOWN) or just_pressed(glfw.KEY_S):
                self.selected_slot = (self.selected_slot + 1) % len(self.save_slots)
                self.engine.audio_manager.play_sfx("text_tick", randomize_pitch=True, volume=0.5)
            elif just_pressed(glfw.KEY_SPACE) or just_pressed(glfw.KEY_ENTER):
                self.engine.audio_manager.play_sfx("collect_coin", randomize_pitch=False, volume=0.4)
                slot_file = f"save_slot_{self.selected_slot + 1}.json"
                if self.submenu == "save":
                    self.engine.save_game(slot_file)
                    self.submenu = "main"
                else:
                    self.engine.load_game(slot_file)
                    # Le menu de pause DOIT se fermer au chargement d'une save
                    self.active = False
                    self.mode = "pause"
                    self.submenu = "main"
            elif just_pressed(glfw.KEY_BACKSPACE):
                self.submenu = "main"
                self.engine.audio_manager.play_sfx("text_tick", randomize_pitch=True, volume=0.5)

        # Options graphiques
        elif self.submenu == "options":
            if just_pressed(glfw.KEY_UP) or just_pressed(glfw.KEY_W):
                self.opt_index = (self.opt_index - 1) % len(self.opt_fields)
                self.engine.audio_manager.play_sfx("text_tick", randomize_pitch=True, volume=0.5)
            elif just_pressed(glfw.KEY_DOWN) or just_pressed(glfw.KEY_S):
                self.opt_index = (self.opt_index + 1) % len(self.opt_fields)
                self.engine.audio_manager.play_sfx("text_tick", randomize_pitch=True, volume=0.5)
            elif just_pressed(glfw.KEY_LEFT) or just_pressed(glfw.KEY_A):
                self.engine.audio_manager.play_sfx("collect_coin", randomize_pitch=False, volume=0.3)
                self.toggle_option(direction=-1)
            elif just_pressed(glfw.KEY_RIGHT) or just_pressed(glfw.KEY_D) or just_pressed(glfw.KEY_SPACE) or just_pressed(glfw.KEY_ENTER):
                self.engine.audio_manager.play_sfx("collect_coin", randomize_pitch=False, volume=0.3)
                self.toggle_option(direction=1)
            elif just_pressed(glfw.KEY_BACKSPACE):
                self.submenu = "main"
                self.engine.audio_manager.play_sfx("text_tick", randomize_pitch=True, volume=0.5)

    def execute_option(self):
        opts = self.current_options
        opt = opts[self.selected_index]
        if opt == "NOUVELLE PARTIE":
            self.active = False
            self.mode = "pause"
            self.submenu = "main"
            # Reinitialisation complete de la partie
            self.engine.player_pos = [0.0, 0.0, 2.0]
            inventory.pieces = 0
            inventory.lore_pages.clear()
            inventory.progression_items.clear()
            self.engine.load_world()
            
            # Message de bienvenue instancie lors du demarrage effectif du jeu
            self.engine.new_popup(
                "{white}Bienvenue dans le {yellow}{wave}WalkEngine{reset}.\n"
                "{green}Brouillard & Culling {white}retro-actifs.\n"
                "{blue}Controles : {white}Z,Q,S,D ou W,A,S,D\n"
                "{red}Ramassez les objets caches !", 
                style_index=0
            )
        elif opt == "REPRENDRE":
            self.active = False
        elif opt == "SAUVEGARDER":
            self.submenu = "save"
            self.selected_slot = 0
        elif opt == "CHARGER" or opt == "CHARGER PARTIE":
            self.submenu = "load"
            self.selected_slot = 0
        elif opt == "OPTIONS":
            self.submenu = "options"
            self.opt_index = 0
        elif opt == "MENU PRINCIPAL":
            self.mode = "start"
            self.selected_index = 0
            self.submenu = "main"
            self.active = True
            self.engine.unload_world() # Decharge proprement le monde 3D
        elif opt == "QUITTER":
            glfw.set_window_should_close(self.engine.window, True)

    def toggle_option(self, direction):
        field = self.opt_fields[self.opt_index]
        if field == "CRT WARP":
            self.engine.crt_warp = not self.engine.crt_warp
        elif field == "SCANLINES":
            self.engine.scanlines = not self.engine.scanlines
        elif field == "RESOLUTION":
            modes = ["320x240 (Authentique GTE)", "640x480 (Retro HD)", "Original (Sans pixel)"]
            current_idx = modes.index(self.engine.retro_resolution_mode)
            self.engine.retro_resolution_mode = modes[(current_idx + direction) % len(modes)]
            self.engine.update_fbo_resolution()

    def draw(self, text_program, font_renderer, screen_w, screen_h, global_time):
        if self.t <= 0.01:
            return

        # Calcul de glissement visuel (Slide-in)
        slide_offset = (1.0 - self.t) * -400.0
        start_x = 100 + slide_offset
        start_y = screen_h - 120

        # Rendu du titre du menu adapte a l'etat
        menu_title = "MENU PRINCIPAL" if self.mode == "start" else "PAUSE - JEU EN ATTENTE"
        font_renderer.render_string(
            program=text_program,
            text=f"{{yellow}}{{wave}}{menu_title}{{reset}}",
            x=start_x,
            y=start_y,
            screen_width=screen_w,
            screen_height=screen_h,
            scale=3.2,
            time=global_time
        )

        font_renderer.render_string(
            program=text_program,
            text="{white}============================{reset}",
            x=start_x,
            y=start_y - 45,
            screen_width=screen_w,
            screen_height=screen_h,
            scale=2.5,
            time=global_time
        )

        # Rendu selon le sous-menu actif
        if self.submenu == "main":
            opts = self.current_options
            for idx, opt in enumerate(opts):
                is_selected = (idx == self.selected_index)
                prefix = "{yellow}> " if is_selected else "{white}  "
                font_renderer.render_string(
                    program=text_program,
                    text=f"{prefix}{opt}{{reset}}",
                    x=start_x + 20,
                    y=start_y - 120 - (idx * 50),
                    screen_width=screen_w,
                    screen_height=screen_h,
                    scale=2.5,
                    time=global_time
                )
        elif self.submenu in ["save", "load"]:
            title = "SAUVEGARDER PARTIE" if self.submenu == "save" else "CHARGER PARTIE"
            font_renderer.render_string(
                program=text_program,
                text=f"{{green}}{title}{{reset}}",
                x=start_x + 20,
                y=start_y - 100,
                screen_width=screen_w,
                screen_height=screen_h,
                scale=2.5,
                time=global_time
            )
            for idx, slot in enumerate(self.save_slots):
                is_selected = (idx == self.selected_slot)
                prefix = "{yellow}> " if is_selected else "{white}  "
                
                # Verification de l'existence de la sauvegarde
                slot_file = f"save_slot_{idx + 1}.json"
                if getattr(sys, 'frozen', False):
                    vrai_dossier_exe = os.path.dirname(sys.executable)
                    path_to_check = os.path.join(vrai_dossier_exe, slot_file)
                else:
                    path_to_check = slot_file
                
                info = "[VIDE]"
                if os.path.exists(path_to_check):
                    try:
                        with open(path_to_check, "r", encoding="utf-8") as f:
                            sd = json.load(f)
                            info = sd.get("current_scene", "Inconnu").replace(".json", "")
                    except:
                        info = "[CORROMPU]"
                
                font_renderer.render_string(
                    program=text_program,
                    text=f"{prefix}{slot} - {info}{{reset}}",
                    x=start_x + 20,
                    y=start_y - 160 - (idx * 50),
                    screen_width=screen_w,
                    screen_height=screen_h,
                    scale=2.2,
                    time=global_time
                )
            
            font_renderer.render_string(
                program=text_program,
                text="{white}[Retour : BACKSPACE]{reset}",
                x=start_x + 20,
                y=start_y - 350,
                screen_width=screen_w,
                screen_height=screen_h,
                scale=1.8,
                time=global_time
            )
        elif self.submenu == "options":
            font_renderer.render_string(
                program=text_program,
                text="{green}OPTIONS DU MOTEUR{reset}",
                x=start_x + 20,
                y=start_y - 100,
                screen_width=screen_w,
                screen_height=screen_h,
                scale=2.5,
                time=global_time
            )
            for idx, field in enumerate(self.opt_fields):
                is_selected = (idx == self.opt_index)
                prefix = "{yellow}> " if is_selected else "{white}  "
                
                val_str = ""
                if field == "CRT WARP":
                    val_str = "ACTIF" if self.engine.crt_warp else "INACTIF"
                elif field == "SCANLINES":
                    val_str = "ACTIF" if self.engine.scanlines else "INACTIF"
                elif field == "RESOLUTION":
                    val_str = self.engine.retro_resolution_mode.split(" ")[0]
                
                font_renderer.render_string(
                    program=text_program,
                    text=f"{prefix}{field} : {val_str}{{reset}}",
                    x=start_x + 20,
                    y=start_y - 160 - (idx * 50),
                    screen_width=screen_w,
                    screen_height=screen_h,
                    scale=2.2,
                    time=global_time
                )
            
            font_renderer.render_string(
                program=text_program,
                text="{white}[Retour : BACKSPACE | Modifier : GAUCHE/DROITE]{reset}",
                x=start_x + 20,
                y=start_y - 350,
                screen_width=screen_w,
                screen_height=screen_h,
                scale=1.8,
                time=global_time
            )

        # Statistiques d'inventaire affichees en bas a gauche (seulement si en cours de jeu)
        if self.mode == "pause":
            font_renderer.render_string(
                program=text_program,
                text=f"{{white}}Scene active: {self.engine.current_scene_file.replace('.json', '')} | Pieces: {inventory.pieces} | Histoire: {len(inventory.lore_pages)}{{reset}}",
                x=start_x + 20,
                y=80,
                screen_width=screen_w,
                screen_height=screen_h,
                scale=1.8,
                time=global_time
            )

# --- SHADERS EMBARQUES CONFIGURES POUR LE RENDU RETRO PS1 ---
VERTEX_SHADER_SOURCE = """
#version 330 core
in vec3 in_vert;
in vec3 in_color;
in vec2 in_uv0;
in vec2 in_uv1;
in vec2 in_uv2;

out vec3 v_color;

// L'utilisation de "noperspective" desactive l'interpolation perspective-correcte.
// Cela recree le fameux effet "Affine Texture Mapping" (deformation/warping retro des textures).
noperspective out vec2 v_uv0;
noperspective out vec2 v_uv1;
noperspective out vec2 v_uv2;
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
        
        // Projection et snapping des sommets (Vertex Jittering)
        // Simule le manque de precision subpixel de la PS1 GTE en verrouillant
        // la position des sommets sur une grille de basse resolution (320x240).
        vec4 proj_pos = u_projection * view_space_pos;
        if (proj_pos.w != 0.0) {
            vec3 ndc = proj_pos.xyz / proj_pos.w;
            vec2 grid = vec2(320.0, 240.0); // Grille de resolution cible retro
            ndc.xy = floor(ndc.xy * grid + 0.5) / grid;
            proj_pos.xyz = ndc * proj_pos.w;
        }
        gl_Position = proj_pos;
    } else {
        vec3 local_pos = in_vert;
        
        if (u_is_vegetation && local_pos.y > 0.1) {
            float wave = sin(u_time * 4.0 + local_pos.x * 2.0) * 0.05;
            local_pos.x += wave * local_pos.y;
        }
        
        world_position = u_model * vec4(local_pos, 1.0);
        vec4 view_pos = u_view * world_position;
        
        v_depth = -view_pos.z;
        
        // Projection et snapping des sommets pour les structures 3D standard
        vec4 proj_pos = u_projection * view_pos;
        if (proj_pos.w != 0.0) {
            vec3 ndc = proj_pos.xyz / proj_pos.w;
            vec2 grid = vec2(320.0, 240.0);
            ndc.xy = floor(ndc.xy * grid + 0.5) / grid;
            proj_pos.xyz = ndc * proj_pos.w;
        }
        gl_Position = proj_pos;
    }
}
"""

FRAGMENT_SHADER_SOURCE = """
#version 330 core
in vec3 v_color;
noperspective in vec2 v_uv0;
noperspective in vec2 v_uv1;
noperspective in vec2 v_uv2;
in float v_depth;

out vec4 f_color;

uniform sampler2D u_texture0;
uniform bool u_use_textures;

uniform vec3 u_fog_color;
uniform float u_fog_start;
uniform float u_fog_end;

// Genere une matrice d'ombrage ordonnee 4x4 (Bayer Dithering Matrix)
// pour simuler le rendu par tramage de la puce d'affichage PS1 en mode 15/16-bit.
float get_dither_value(vec2 pixel_pos) {
    int x = int(mod(pixel_pos.x, 4.0));
    int y = int(mod(pixel_pos.y, 4.0));
    int index = x + y * 4;
    
    float table[16] = float[16](
        0.0,  8.0,  2.0,  10.0,
        12.0, 4.0,  14.0, 6.0,
        3.0,  11.0, 1.0,  9.0,
        15.0, 7.0,  13.0, 5.0
    );
    return (table[index] / 16.0) - 0.5;
}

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
    vec4 final_mix = mix(vec4(u_fog_color, 1.0), mesh_color, fog_factor);
    
    // Application du tramage ordonne + Quantification 15-bit (32 niveaux de couleur par canal RGB)
    // Cela donne cet aspect "grain/bruit" vintage fantastique dans les zones sombres et le brouillard.
    float dither_scale = 1.0 / 31.0;
    float dither = get_dither_value(gl_FragCoord.xy) * dither_scale;
    
    vec3 dithered = final_mix.rgb + vec3(dither);
    vec3 quantized = floor(dithered * 31.0 + 0.5) / 31.0;
    
    // Protection anti-optimisation agressive (avec variable dummy pour in_uv1/in_uv2)
    float dummy = (v_uv1.x + v_uv1.y + v_uv2.x + v_uv2.y) * 0.000001;
    f_color = vec4(quantized + vec3(dummy), final_mix.a);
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
        
        self.transition = GridTransition(cols=14, rows=9)
        
        # --- PARAMETRES DE RENDU RETRO & POST-PROCESS ---
        self.retro_resolution_mode = "320x240 (Authentique GTE)"
        self.crt_warp = True
        self.scanlines = True
        self.retro_width = 320
        self.retro_height = 240
        
        # --- ETAT DE PLEIN ECRAN DYNAMIQUE ---
        self.fullscreen = False
        self.windowed_pos = (100, 100)
        self.windowed_size = (1280, 720)
        
        # --- INITIALISATION ET CHARGEMENT DU SYSTEME AUDIO AVEC SECU DE CHEMIN ---
        self.audio_manager = AudioManager()
        self.audio_manager.load_sfx("collect_coin", resolve_path("assets/audio/coin.wav"))
        self.audio_manager.load_sfx("text_tick", resolve_path("assets/audio/typewriter_tick.wav"))

        # --- INSTANCIATION DU GESTIONNAIRE DE MENU ---
        self.menu_manager = MenuManager(self)

    def init_engine(self):
        if not glfw.init():
            raise RuntimeError("Echec de l'initialisation de GLFW")

        glfw.window_hint(glfw.CONTEXT_VERSION_MAJOR, 3)
        glfw.window_hint(glfw.CONTEXT_VERSION_MINOR, 3)
        glfw.window_hint(glfw.OPENGL_PROFILE, glfw.OPENGL_CORE_PROFILE)
        glfw.window_hint(glfw.OPENGL_FORWARD_COMPAT, glfw.TRUE)

        self.window = glfw.create_window(self.width, self.height, "Petscop Technical Demo", None, None)
        if not self.window:
            glfw.terminate()
            raise RuntimeError("Echec de la creation de la fenetre")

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
        
        self.ui_box_program['u_use_solid_color'].value = False

        self.font_renderer = FontRenderer(
            ctx=self.ctx,
            texture_loader=self.texture_loader,
            font_texture_path=resolve_path("assets/textures/font.png"), 
            glyph_width=8,
            glyph_height=16,
            cols=32,
            rows=8
        )

        self.ui_styles = {
            0: PopupStyle(
                texture_path=resolve_path("assets/textures/box.png"),
                corner_size=8,   
                padding=20,      
                scale=3.0,       
                x=40, y=40,      
                max_width=1200   
            ),
            1: PopupStyle(
                texture_path=resolve_path("assets/textures/box.png"),
                corner_size=8, padding=12, scale=2.0,
                x=40, y=520, max_width=500
            )
        }
        
        # --- CHARGEMENT SECURISE DE LA TEXTURE DE FOND DU MENU ---
        self.menu_bg_tex = None
        menu_bg_path = resolve_path("assets/textures/menu_bg.png")
        if os.path.exists(menu_bg_path):
            self.menu_bg_tex = self.texture_loader.load_texture(menu_bg_path)
        else:
            # Fallback automatique sur box.png si absente du disque pour eviter de cracher
            box_path = resolve_path("assets/textures/box.png")
            if os.path.exists(box_path):
                self.menu_bg_tex = self.texture_loader.load_texture(box_path)
                
        # VAO de fond du menu (taille initiale de 1280x720) pour le ui_box_program
        self.menu_bg_vertices = np.array([
            0.0, 0.0, 0.0, 0.0,
            1280.0, 0.0, 1.0, 0.0,
            0.0, 720.0, 0.0, 1.0,
            0.0, 720.0, 0.0, 1.0,
            1280.0, 0.0, 1.0, 0.0,
            1280.0, 720.0, 1.0, 1.0,
        ], dtype='f4')
        self.menu_bg_vbo = self.ctx.buffer(self.menu_bg_vertices.tobytes())
        self.menu_bg_vao = self.ctx.vertex_array(self.ui_box_program, [
            (self.menu_bg_vbo, '2f 2f', 'in_vert', 'in_uv')
        ])
        self.update_menu_bg_vbo()  # Calcule la taille initiale pour le dmarrage
        
        # --- CONFIGURATION DU FRAMEBUFFER DE RENDU RETRO (POST-PROCESS) ---
        self.fbo_tex = self.ctx.texture((self.retro_width, self.retro_height), 4)
        self.fbo_tex.filter = (moderngl.NEAREST, moderngl.NEAREST) # Rendu pixelise net
        self.fbo_depth = self.ctx.depth_renderbuffer((self.retro_width, self.retro_height))
        self.fbo = self.ctx.framebuffer(color_attachments=[self.fbo_tex], depth_attachment=self.fbo_depth)
        
        # Shader de post-process pour le quad d'affichage (supporte le scale, l'offset de reduction et le bruit procedural)
        self.post_program = self.ctx.program(
            vertex_shader="""
            #version 330 core
            in vec2 in_vert;
            in vec2 in_uv;
            out vec2 v_uv;
            uniform vec2 u_scale;
            uniform vec2 u_offset;
            void main() {
                v_uv = in_uv;
                gl_Position = vec4(in_vert * u_scale + u_offset, 0.0, 1.0);
            }
            """,
            fragment_shader="""
            #version 330 core
            in vec2 v_uv;
            out vec4 f_color;
            
            uniform sampler2D u_screen_texture;
            uniform float u_time;
            uniform bool u_crt_warp;
            uniform bool u_scanlines;
            uniform float u_menu_t;
            
            // Genere un bruit pseudo-aleatoire anime (Static Snow) tres rapide
            float hash(vec2 p) {
                p = fract(p * vec2(123.34, 456.21));
                p += dot(p, p + 45.32);
                return fract(p.x * p.y);
            }
            
            // Simulation de la courbure des anciens ecrans cathodiques
            vec2 curve(vec2 uv) {
                if (!u_crt_warp) return uv;
                uv = (uv - 0.5) * 2.0;
                uv.x *= 1.0 + pow((abs(uv.y) / 5.0), 2.0);
                uv.y *= 1.0 + pow((abs(uv.x) / 4.0), 2.0);
                uv = (uv / 2.0) + 0.5;
                return uv;
            }
            
            void main() {
                vec2 uv = curve(v_uv);
                
                // Bandes noires aux limites de l'ecran CRT courbe
                if (uv.x < 0.0 || uv.x > 1.0 || uv.y < 0.0 || uv.y > 1.0) {
                    f_color = vec4(0.0, 0.0, 0.0, 1.0);
                    return;
                }
                
                vec2 sample_uv = uv;
                
                // Effet de glitch horizontal / desynchronisation synchrone en mode pause
                if (u_menu_t > 0.01) {
                    float glitch_block = sin(uv.y * 12.0 + u_time * 24.0) * cos(uv.y * 85.0 - u_time * 15.0);
                    // Deplacement de ligne video glitch aleatoire selon le temps
                    float trigger = hash(vec2(floor(u_time * 8.0), 0.0));
                    if (trigger > 0.85) {
                        sample_uv.x += glitch_block * 0.04 * u_menu_t;
                    }
                }
                
                vec4 tex_color = texture(u_screen_texture, clamp(sample_uv, 0.0, 1.0));
                
                // Calcul du bruit analogique procedural anime
                vec2 noise_coord = uv + vec2(sin(u_time * 95.3), cos(u_time * 115.7));
                float noise = hash(noise_coord);
                
                // Si le menu est ouvert, on desature et on mixe avec la neige analogique
                if (u_menu_t > 0.01) {
                    // Calcul de la luminance noir et blanc retro
                    float luma = dot(tex_color.rgb, vec3(0.299, 0.587, 0.114));
                    vec3 gray_game = vec3(luma);
                    
                    // Melange progressif : 85% de neige, 15% de jeu fantome desature a fond
                    vec3 noise_snow = vec3(noise);
                    vec3 target_retro = mix(gray_game, noise_snow, 0.85);
                    
                    tex_color.rgb = mix(tex_color.rgb, target_retro, u_menu_t);
                }
                
                // Scanlines legeres horizontales
                if (u_scanlines) {
                    float scanline = sin(uv.y * 240.0 * 3.14159) * 0.08;
                    tex_color.rgb -= vec3(scanline);
                }
                
                // Vignette assombrissant les angles
                float vignette = uv.x * uv.y * (1.0 - uv.x) * (1.0 - uv.y);
                vignette = clamp(pow(16.0 * vignette, 0.25), 0.0, 1.0);
                
                f_color = vec4(tex_color.rgb * vignette, 1.0);
            }
            """
        )
        
        # Simple quad couvrant tout l'ecran pour dessiner le FBO
        self.screen_quad_vertices = np.array([
            -1.0, -1.0, 0.0, 0.0,
             1.0, -1.0, 1.0, 0.0,
            -1.0,  1.0, 0.0, 1.0,
            -1.0,  1.0, 0.0, 1.0,
             1.0, -1.0, 1.0, 0.0,
             1.0,  1.0, 1.0, 1.0,
        ], dtype='f4')
        self.screen_quad_vbo = self.ctx.buffer(self.screen_quad_vertices.tobytes())
        self.screen_quad_vao = self.ctx.vertex_array(self.post_program, [
            (self.screen_quad_vbo, '2f 2f', 'in_vert', 'in_uv')
        ])
        
        self.active_popups = []
        # Optimisation : On ne charge pas le monde initialement ici pour economiser de la RAM / VRAM au dmarrage !

    def toggle_fullscreen(self):
        """Bascule de facon transparente entre le mode fenetre et le mode plein ecran natif"""
        self.fullscreen = not self.fullscreen
        monitor = glfw.get_primary_monitor()
        if self.fullscreen:
            # Sauvegarde des dimensions et de l'emplacement de la fenetre d'origine
            self.windowed_pos = glfw.get_window_pos(self.window)
            self.windowed_size = glfw.get_window_size(self.window)
            
            # Bascule en plein ecran
            mode = glfw.get_video_mode(monitor)
            
            # Extraction de resolution super-securisee (s'adapte a toutes les versions existantes de python-glfw)
            if hasattr(mode, "size"):
                width = mode.size.width if hasattr(mode.size, "width") else mode.size[0]
                height = mode.size.height if hasattr(mode.size, "height") else mode.size[1]
            else:
                width = getattr(mode, "width", 1280)
                height = getattr(mode, "height", 720)
                
            width = max(1, width)
            height = max(1, height)
            refresh_rate = getattr(mode, "refresh_rate", getattr(mode, "refreshRate", 60))
            
            glfw.set_window_monitor(self.window, monitor, 0, 0, width, height, refresh_rate)
        else:
            # Retour au mode fenetr d'origine
            glfw.set_window_monitor(
                self.window, 
                None, 
                self.windowed_pos[0], self.windowed_pos[1], 
                self.windowed_size[0], self.windowed_size[1], 
                0
            )

    def update_menu_bg_vbo(self):
        """Met a jour dynamiquement les vertex du fond de menu pour s'etirer a la taille de l'ecran"""
        safe_w = max(1, self.width)
        safe_h = max(1, self.height)
        vertices = np.array([
            0.0, 0.0, 0.0, 0.0,
            float(safe_w), 0.0, 1.0, 0.0,
            0.0, float(safe_h), 0.0, 1.0,
            0.0, float(safe_h), 0.0, 1.0,
            float(safe_w), 0.0, 1.0, 0.0,
            float(safe_w), float(safe_h), 1.0, 1.0,
        ], dtype='f4')
        self.menu_bg_vbo.write(vertices.tobytes())

    def update_fbo_resolution(self):
        """Met a jour la resolution du Framebuffer de rendu retro a la volee"""
        if self.retro_resolution_mode == "320x240 (Authentique GTE)":
            w, h = 320, 240
        elif self.retro_resolution_mode == "640x480 (Retro HD)":
            w, h = 640, 480
        elif self.retro_resolution_mode == "Original (Pas de pixelisation)":
            w, h = self.width, self.height
        else:
            w, h = 320, 240
            
        if w == self.retro_width and h == self.retro_height:
            return
            
        self.retro_width = w
        self.retro_height = h
        
        # On libere les anciennes ressources du GPU
        self.fbo_tex.release()
        self.fbo_depth.release()
        self.fbo.release()
        
        # On regenere les attachements texture et depth correspondants
        self.fbo_tex = self.ctx.texture((self.retro_width, self.retro_height), 4)
        self.fbo_tex.filter = (moderngl.NEAREST, moderngl.NEAREST)
        self.fbo_depth = self.ctx.depth_renderbuffer((self.retro_width, self.retro_height))
        self.fbo = self.ctx.framebuffer(color_attachments=[self.fbo_tex], depth_attachment=self.fbo_depth)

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
        save_data = {
            "current_scene": self.current_scene_file,
            "player_position": self.player_pos,
            "inventory": inventory.to_dict() 
        }
        
        # --- REDIRECTION DE SECURITE POUR PYINSTALLER (SANS ACCENTS) ---
        if getattr(sys, 'frozen', False):
            vrai_dossier_exe = os.path.dirname(sys.executable)
            chemin_sauvegarde = os.path.join(vrai_dossier_exe, slot_name)
        else:
            chemin_sauvegarde = slot_name

        try:
            with open(chemin_sauvegarde, "w", encoding="utf-8") as f:
                json.dump(save_data, f, indent=2)
            print(f"[SAVE SYSTEM] Jeu sauvegarde avec succes dans '{chemin_sauvegarde}' !")
            self.new_popup("{green}Partie sauvegardee !{reset}")
        except Exception as e:
            print(f"[SAVE SYSTEM] Erreur lors de l'ecriture de la sauvegarde: {e}")

    def load_game(self, slot_name="save.json"):
        # --- REDIRECTION DE SECURITE POUR LE CHARGEMENT PYINSTALLER ---
        if getattr(sys, 'frozen', False):
            vrai_dossier_exe = os.path.dirname(sys.executable)
            chemin_sauvegarde = os.path.join(vrai_dossier_exe, slot_name)
        else:
            chemin_sauvegarde = slot_name

        if not os.path.exists(chemin_sauvegarde):
            print(f"[SAVE SYSTEM] Aucun fichier de sauvegarde trouve pour '{chemin_sauvegarde}'.")
            self.new_popup("{red}Aucune sauvegarde trouvee !{reset}")
            return
            
        # Fermeture immediate de securite du menu lors du chargement
        if self.menu_manager:
            self.menu_manager.active = False
            self.menu_manager.mode = "pause"
            self.menu_manager.submenu = "main"

        self.transition.start(target_scene=None, target_spawn_pos=None, is_save_load=True, slot_name=chemin_sauvegarde)

    def _execute_silent_load_game(self, slot_name):
        try:
            with open(slot_name, "r", encoding="utf-8") as f:
                save_data = json.load(f)
            
            inventory.from_dict(save_data.get("inventory", {}))
            
            target_scene = save_data.get("current_scene", "scene2.json")
            self.load_world(target_scene)
            
            self.player_pos = save_data.get("player_position", [0.0, 0.0, 2.0])
            
            print(f"[SAVE SYSTEM] Reprise de sauvegarde reussie depuis '{slot_name}' au milieu de la transition.")
            self.new_popup("{green}Partie chargee !{reset}")
        except Exception as e:
            print(f"[SAVE SYSTEM] Erreur interne de reconstruction lors du chargement: {e}")

    def load_world(self, scene_file=None):
        if scene_file is not None:
            self.current_scene_file = scene_file
        else:
            if not os.path.exists(resolve_path(self.current_scene_file)):
                for fallback in ["scene.json", "BlendScene.json", "scene2.json"]:
                    if os.path.exists(resolve_path(fallback)):
                        self.current_scene_file = fallback
                        break
            
        chemin_scene_resolu = resolve_path(self.current_scene_file)
        if not os.path.exists(chemin_scene_resolu):
            print(f"[ERREUR] Le fichier de scene '{self.current_scene_file}' n'existe pas (resolu: {chemin_scene_resolu}).")
            return
            
        try:
            with open(chemin_scene_resolu, 'r', encoding='utf-8') as f:
                data = json.load(f)
            
            # --- SYNCHRONISATION DE L'AMBIANCE ADAPTATIVE ---
            ambience_data = data.get("ambience", {})
            if hasattr(self, "audio_manager") and self.audio_manager:
                self.audio_manager.sync_scene_ambience(ambience_data, fade_speed=1.0)

            # Unload GPU textures - Wrappe avec resolve_path pour PyInstaller
            global_textures_to_keep = {
                resolve_path("assets/textures/font.png"),
                resolve_path("assets/textures/box.png"),
                resolve_path("assets/textures/menu_bg.png"), # Evite d'unloader la texture de fond du menu
                resolve_path("assets/textures/piece_billboard.png"),
                resolve_path("assets/textures/page_billboard.png"),
                resolve_path("assets/textures/key_billboard.png"),
                resolve_path("assets/textures/player_front.png"),
                resolve_path("assets/textures/player_back.png"),
                resolve_path("assets/textures/player_left.png"),
                resolve_path("assets/textures/player_right.png"),
                resolve_path("assets/textures/player_front_0.png"), 
                resolve_path("assets/textures/player_front_1.png"), 
                resolve_path("assets/textures/player_front_2.png"), 
                resolve_path("assets/textures/player_front_3.png"),
                resolve_path("assets/textures/player_back_0.png"), 
                resolve_path("assets/textures/player_back_1.png"), 
                resolve_path("assets/textures/player_back_2.png"), 
                resolve_path("assets/textures/player_back_3.png"),
                resolve_path("assets/textures/player_left_0.png"), 
                resolve_path("assets/textures/player_left_1.png"), 
                resolve_path("assets/textures/player_left_2.png"), 
                resolve_path("assets/textures/player_left_3.png"),
                resolve_path("assets/textures/player_right_0.png"), 
                resolve_path("assets/textures/player_right_1.png"), 
                resolve_path("assets/textures/player_right_2.png"), 
                resolve_path("assets/textures/player_right_3.png"),
            }
            self.texture_loader.unload_unused_textures(global_textures_to_keep)

            self.loaded_textures = {}
            for key, path in data.get("textures", {}).items():
                self.loaded_textures[key] = self.texture_loader.load_texture(resolve_path(path))
                
            meshes_dict = {}
            for key, path in data.get("meshes", {}).items():
                meshes_dict[key] = self.mesh_loader.load_ps1_mesh(resolve_path(path))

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
                    duck_factor = obj.get("duck_ambience_factor", 0.3)
                    # Resolution dynamique securisee du fichier dialogue pour le PNJ
                    new_npc = NPC(name, self.quad_vao, tex, pos, scale, resolve_path(dialogue_path), duck_factor)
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

            print(f"[SUCCESS] {len(self.entities)} entites, {len(self.collectibles)} collectibles charges depuis {self.current_scene_file}.")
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

    def unload_world(self):
        """Decharge completement le monde de la memoire (VRAM et RAM) pour optimiser le menu de demarrage"""
        self.entities.clear()
        self.collectibles.clear()
        self.triggers.clear()
        self.loaded_textures.clear()
        # Demande au loader de decharger toutes les textures de niveau (on conserve les assets UI & Joueur persistants)
        if self.texture_loader:
            persistent_textures = {
                resolve_path("assets/textures/font.png"),
                resolve_path("assets/textures/box.png"),
                resolve_path("assets/textures/menu_bg.png"),
                resolve_path("assets/textures/piece_billboard.png"),
                resolve_path("assets/textures/page_billboard.png"),
                resolve_path("assets/textures/key_billboard.png"),
                resolve_path("assets/textures/player_front.png"),
                resolve_path("assets/textures/player_back.png"),
                resolve_path("assets/textures/player_left.png"),
                resolve_path("assets/textures/player_right.png"),
                resolve_path("assets/textures/player_front_0.png"), 
                resolve_path("assets/textures/player_front_1.png"), 
                resolve_path("assets/textures/player_front_2.png"), 
                resolve_path("assets/textures/player_front_3.png"),
                resolve_path("assets/textures/player_back_0.png"), 
                resolve_path("assets/textures/player_back_1.png"), 
                resolve_path("assets/textures/player_back_2.png"), 
                resolve_path("assets/textures/player_back_3.png"),
                resolve_path("assets/textures/player_left_0.png"), 
                resolve_path("assets/textures/player_left_1.png"), 
                resolve_path("assets/textures/player_left_2.png"), 
                resolve_path("assets/textures/player_left_3.png"),
                resolve_path("assets/textures/player_right_0.png"), 
                resolve_path("assets/textures/player_right_1.png"), 
                resolve_path("assets/textures/player_right_2.png"), 
                resolve_path("assets/textures/player_right_3.png"),
            }
            self.texture_loader.unload_unused_textures(persistent_textures)
        # Arrete proprement la musique d'ambiance de la scene precedente en fade out
        if hasattr(self, "audio_manager") and self.audio_manager:
            self.audio_manager.sync_scene_ambience({}, fade_speed=2.0)
        print("[SYSTEM] Monde 3D decharge avec succes pour le menu principal.")

    def run(self):
        self.init_engine()

        last_time = glfw.get_time()
        fps_display = 0
        frame_count = 0
        fps_timer = 0.0

        player_tex_front = self.texture_loader.load_texture(resolve_path("assets/textures/player_front.png"))
        player_tex_back  = self.texture_loader.load_texture(resolve_path("assets/textures/player_back.png"))
        player_tex_left  = self.texture_loader.load_texture(resolve_path("assets/textures/player_left.png"))
        player_tex_right = self.texture_loader.load_texture(resolve_path("assets/textures/player_right.png"))

        player_billboard = AnimatedBillboardObject("PlayerSprite", self.quad_vao, self.player_pos, [1.0, 1.5, 1.0])

        anim_front_walk = SpriteAnimation([self.texture_loader.load_texture(resolve_path(f"assets/textures/player_front_{i}.png")) for i in range(4)], fps=8)
        anim_back_walk  = SpriteAnimation([self.texture_loader.load_texture(resolve_path(f"assets/textures/player_back_{i}.png")) for i in range(4)], fps=8)
        anim_left_walk  = SpriteAnimation([self.texture_loader.load_texture(resolve_path(f"assets/textures/player_left_{i}.png")) for i in range(4)], fps=8)
        anim_right_walk = SpriteAnimation([self.texture_loader.load_texture(resolve_path(f"assets/textures/player_right_{i}.png")) for i in range(4)], fps=8)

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

            # --- GESTION DU TOGGLE COMPLET DU PLEIN ECRAN PAR LA TOUCHE F11 ---
            if glfw.get_key(self.window, glfw.KEY_F11) == glfw.PRESS and not hasattr(self, "f11_was_pressed"):
                self.f11_was_pressed = True
                self.toggle_fullscreen()
            elif glfw.get_key(self.window, glfw.KEY_F11) == glfw.RELEASE:
                if hasattr(self, "f11_was_pressed"):
                    delattr(self, "f11_was_pressed")

            # --- DETECTER LE REDIMENSIONNEMENT REEL DE LA FENETRE ---
            curr_w, curr_h = glfw.get_window_size(self.window)
            # Safe guards against minimization or zero-size window reporting (such as when taking screenshots or losing focus)
            curr_w = max(1, curr_w)
            curr_h = max(1, curr_h)
            if curr_w != self.width or curr_h != self.height:
                self.width = curr_w
                self.height = curr_h
                self.ctx.viewport = (0, 0, self.width, self.height)
                self.update_fbo_resolution()  # Recalcule le FBO si "Original" est selectionne
                self.update_menu_bg_vbo()      # Met a l'echelle dynamiquement la texture de fond du menu

            # --- TRAITEMENT ET CAPTURE DES INPUTS DU MENU (transition unitaire) ---
            if self.menu_manager:
                self.menu_manager.handle_inputs()
                self.menu_manager.update(delta_time)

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
            is_menu_active = self.menu_manager and self.menu_manager.active

            # On bloque les mouvements du joueur si le menu est actif (Pause ou Menu Principal)
            if not io.want_capture_keyboard and not has_blocking_popup and not is_transitioning and not is_menu_active:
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

            # On ne met  jour la physique et les sprites du joueur que si une partie est active
            if self.menu_manager.mode != "start":
                player_billboard.position = pyrr.Vector3(self.player_pos)
                player_billboard.update(delta_time)

            interact_pressed = glfw.get_key(self.window, glfw.KEY_E) == glfw.PRESS

            if interact_pressed and not hasattr(self, "interact_key_was_pressed"):
                self.interact_key_was_pressed = True
                if not has_blocking_popup and not is_menu_active:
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
            
            if not is_transitioning and not is_menu_active:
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

            # --- DESSIN DU MONDE 3D DANS LE FBO DE BASSE RESOLUTION ---
            self.fbo.use()
            self.fbo.clear(0.08, 0.05, 0.12, 1.0, depth=1.0)
            
            self.shader_program['u_time'].value = current_time

            view_matrix = np.array(self.camera_go.tech.get_view_matrix(), dtype='f4')
            proj_matrix = np.array(self.camera_go.tech.projection, dtype='f4')

            self.shader_program['u_view'].write(view_matrix.tobytes())
            self.shader_program['u_projection'].write(proj_matrix.tobytes())
            
            for_color = (0.08, 0.05, 0.12) 
            fog_start = 2.0
            fog_end = 10.0

            self.shader_program['u_fog_color'].value = for_color
            self.shader_program['u_fog_start'].value = fog_start
            self.shader_program['u_fog_end'].value = fog_end

            self.shader_program['u_texture0'].value = 0
            self.shader_program['u_use_textures'].value = True

            # On ne dessine le monde et le joueur que si on est sorti du menu de demarrage
            if self.menu_manager.mode != "start":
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

            # --- AFFICHAGE SUR L'ECRAN PRINCIPAL APRES TRAITEMENT CRT/SCANLINES ---
            self.ctx.screen.use()
            self.ctx.screen.clear(0.0, 0.0, 0.0, 1.0, depth=1.0)

            # --- RENDU DE LA TEXTURE DE FOND DE MENU (Si t > 0.0) ---
            t = self.menu_manager.t
            if t > 0.01:
                # Protection de securite contre les dimensions nulles lors des modes minimises ou switches
                safe_w = max(1, self.width)
                safe_h = max(1, self.height)
                proj2d = pyrr.matrix44.create_orthogonal_projection(0, safe_w, 0, safe_h, -1, 1, dtype='f4')
                self.ui_box_program['u_proj2d'].write(proj2d)
                self.ui_box_program['u_box_pos'].value = (0.0, 0.0)
                self.ui_box_program['u_box_size'].value = (float(safe_w), float(safe_h))
                self.ui_box_program['u_corner_size'].value = 0.0
                self.ui_box_program['u_scale'].value = 1.0
                self.ui_box_program['u_is_icon'].value = True
                self.ui_box_program['u_use_solid_color'].value = False
                
                if self.menu_bg_tex:
                    self.menu_bg_tex.use(location=0)
                
                self.ui_box_program['u_texture'].value = 0
                self.ctx.disable(moderngl.DEPTH_TEST)
                self.menu_bg_vao.render(moderngl.TRIANGLES)
                self.ctx.enable(moderngl.DEPTH_TEST)
            
            self.fbo_tex.use(location=0)
            self.post_program['u_screen_texture'].value = 0
            
            # Correction robuste de protection d'uniform pour eviter le KeyError: 'u_time'
            if 'u_time' in self.post_program:
                self.post_program['u_time'].value = current_time
            if 'u_menu_t' in self.post_program:
                self.post_program['u_menu_t'].value = t

            # Interpolation dynamique des dimensions de l'ecran de jeu lors du menu actif
            scale_x = 1.0 - t * 0.55  # Reduit a 45% de taille
            scale_y = 1.0 - t * 0.55
            offset_x = t * 0.50      # Decale vers le coin droit
            offset_y = -t * 0.40     # Decale vers le coin bas

            self.post_program['u_scale'].value = (scale_x, scale_y)
            self.post_program['u_offset'].value = (offset_x, offset_y)
                
            self.post_program['u_crt_warp'].value = self.crt_warp
            self.post_program['u_scanlines'].value = self.scanlines
            
            self.ctx.disable(moderngl.DEPTH_TEST)
            self.screen_quad_vao.render(moderngl.TRIANGLES)
            self.ctx.enable(moderngl.DEPTH_TEST)

            # --- AFFICHAGE DU MENU EN 2D PAR-DESSUS ---
            if self.menu_manager:
                self.menu_manager.draw(
                    text_program=self.text_program,
                    font_renderer=self.font_renderer,
                    screen_w=self.width,
                    screen_h=self.height,
                    global_time=current_time
                )

            # --- SYSTEME D'INTERFACE ET GRAPHISMES HD PAR-DESSUS ---
            imgui.new_frame()
            imgui.set_next_window_size(420, 420, condition=imgui.FIRST_USE_EVER)
            imgui.begin("Petscop Engine - Panel de Controles")

            imgui.text(f"FPS : {fps_display} | CPU Rendu : {delta_time * 1000:.2f} ms")
            imgui.separator()

            imgui.text("Affichage :")
            if imgui.button("Plein Ecran (F11)" if not self.fullscreen else "Fenetre (F11)"):
                self.toggle_fullscreen()
            
            imgui.separator()
            imgui.text("Visualisation & Rendu :")
            _, self.debug_wireframe = imgui.checkbox("Afficher les volumes de collision (Wireframe)", self.debug_wireframe)

            imgui.separator()
            imgui.text("Post-Processing & Rendu PS1 :")
            
            imgui.text("Resolution active :")
            if imgui.radio_button("320x240 (PS1 GTE)", self.retro_resolution_mode == "320x240 (Authentique GTE)"):
                self.retro_resolution_mode = "320x240 (Authentique GTE)"
                self.update_fbo_resolution()
            if imgui.radio_button("640x480 (PS1 HD)", self.retro_resolution_mode == "640x480 (Retro HD)"):
                self.retro_resolution_mode = "640x480 (Retro HD)"
                self.update_fbo_resolution()
            if imgui.radio_button("Original (Pas de pixelisation)", self.retro_resolution_mode == "Original (Pas de pixelisation)"):
                self.retro_resolution_mode = "Original (Pas de pixelisation)"
                self.update_fbo_resolution()
                
            imgui.separator()
            _, self.crt_warp = imgui.checkbox("Simulation d'ecran CRT courbe", self.crt_warp)
            _, self.scanlines = imgui.checkbox("Ajouter les scanlines horizontales", self.scanlines)

            imgui.separator()

            imgui.text("Mode de Controles du Joueur :")
            if imgui.radio_button("Camera-Relative (Moderne + Latch)", self.input_manager.control_mode == 'camera_relative'):
                self.input_manager.control_mode = 'camera_relative'
            if imgui.radio_button("Tank Controls (Retro style RE)", self.input_manager.control_mode == 'tank'):
                self.input_manager.control_mode = 'tank'

            imgui.separator()

            imgui.text("Inventaires de Collection :")
            imgui.text(f"  Pieces ramassees : {inventory.pieces}")
            imgui.text(f"  Pages de Lore : {len(inventory.lore_pages)}")
            imgui.text(f"  Objets Cles : {len(inventory.progression_items)}")
            imgui.separator()

            imgui.text(f"Camera Active : {self.active_camera_mode}")
            imgui.text(f"Coordonnees Joueur : X:{self.player_pos[0]:.2f} Y:{self.player_pos[1]:.2f} Z:{self.player_pos[2]:.2f}")
            imgui.text(f"Fichier de Niveau Actif : {self.current_scene_file}")
            imgui.separator()

            if imgui.button("Recharger scene.json"):
                self.load_world()

            imgui.same_line()
            if imgui.button("Reinitialiser Position"):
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

            # --- MISE A JOUR AUDIO DU MANAGER ET POPUPS ---
            if self.audio_manager:
                self.audio_manager.update(delta_time)
                
                # S'il n'y a plus de dialogues actifs a l'ecran ou de menu, on restaure le volume musical
                if not self.active_popups and not is_menu_active:
                    self.audio_manager.target_duck_factor = 1.0
                elif is_menu_active:
                    # Attenuation d'ambiance de pause stylee (ducking a 40%)
                    self.audio_manager.target_duck_factor = 0.4

            if self.active_popups:
                # On transmet l'instance d'engine au popup pour lui permettre de jouer les sons typewriter ticks
                self.active_popups[0].update(delta_time, self)
               
            # On ne met a jour le HUD et les transitions que si on n'est pas sur le menu de dmarrage principal
            if self.menu_manager.mode == "pause":
                coin_hud.update(delta_time)
            
            self.transition.update(delta_time, self)

            # Rendu de l'interface de dialogues (masquee si le menu est actif pour rester propre)
            if self.active_popups and not is_menu_active:
                self.active_popups[0].draw(
                    ui_box_program=self.ui_box_program,
                    text_program=self.text_program,
                    font_renderer=self.font_renderer,
                    screen_w=self.width,
                    screen_h=self.height,
                    global_time=current_time
                )

            # Rendu du HUD de monnaie (uniquement en cours de partie !)
            if self.menu_manager.mode == "pause":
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
        
        # Liberation de nos ressources de post-process
        if hasattr(self, "fbo_tex") and self.fbo_tex:
            self.fbo_tex.release()
        if hasattr(self, "fbo_depth") and self.fbo_depth:
            self.fbo_depth.release()
        if hasattr(self, "fbo") and self.fbo:
            self.fbo.release()
        if hasattr(self, "screen_quad_vbo") and self.screen_quad_vbo:
            self.screen_quad_vbo.release()
        if hasattr(self, "screen_quad_vao") and self.screen_quad_vao:
            self.screen_quad_vao.release()
        if hasattr(self, "post_program") and self.post_program:
            self.post_program.release()
        if hasattr(self, "menu_bg_vbo") and self.menu_bg_vbo:
            self.menu_bg_vbo.release()
        if hasattr(self, "menu_bg_vao") and self.menu_bg_vao:
            self.menu_bg_vao.release()
            
        if self.audio_manager:
            self.audio_manager.shutdown()
        glfw.terminate()