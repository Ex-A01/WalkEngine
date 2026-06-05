bl_info = {
    "name": "Walk Engine Scene Exporter",
    "author": "Killian & Gemini",
    "version": (2, 2),
    "blender": (4, 5, 0),
    "location": "View3D > Sidebar (Touche N) > Walk Engine",
    "description": "diteur de scne, Gestionnaire d'Assets, d'Ambiances et Moteur de Prvisualisation Temps Rel",
    "category": "Import-Export",
}

import bpy
import json
import os
import math
import gpu
import mathutils
from gpu_extras.batch import batch_for_shader

# =========================================================================
# CACHE GLOBAL DE PRVISUALISATION GRAPHIQUE
# =========================================================================
_mesh_cache = {}      # Cache des sommets/indices parss : {mesh_key: (vertices, indices)}
_gpu_batches = {}     # Cache des buffers de la carte graphique : {mesh_key: {"tris": batch, "lines": batch}}
_draw_handle = None   # Handle du thread de dessin OpenGL du viewport Blender

_cube_batch_tris = None
_cube_batch_lines = None
_quad_batch_tris = None
_quad_batch_lines = None
_circle_batch = None

# =========================================================================
# PARSEUR DE MODLES .OBJ POUR BLENDER
# =========================================================================

def load_obj_preview(filepath):
    """Parseur lger d'OBJ pour extraire les sommets et indices de faces"""
    if not os.path.exists(filepath):
        return None, None
    vertices = []
    indices = []
    try:
        with open(filepath, 'r', encoding='utf-8') as f:
            for line in f:
                line = line.strip()
                if not line or line.startswith('#'):
                    continue
                parts = line.split()
                if not parts:
                    continue
                if parts[0] == 'v':
                    vertices.append((float(parts[1]), float(parts[2]), float(parts[3])))
                elif parts[0] == 'f':
                    face_verts = []
                    for p in parts[1:]:
                        idx_str = p.split('/')[0]
                        if idx_str:
                            face_verts.append(int(idx_str) - 1)
                    # Triangulation simple du polygone
                    for idx in range(1, len(face_verts) - 1):
                        indices.append(face_verts[0])
                        indices.append(face_verts[idx])
                        indices.append(face_verts[idx+1])
        return vertices, indices
    except Exception as e:
        print(f"[Walk Engine] Erreur de lecture de l'OBJ {filepath}: {e}")
        return None, None

# =========================================================================
# GNRATEURS DE GOMTRIE DE PRVISUALISATION
# =========================================================================

def get_cube_batches(shader):
    global _cube_batch_tris, _cube_batch_lines
    if _cube_batch_tris is None:
        verts = [
            (-0.5, -0.5, -0.5), (0.5, -0.5, -0.5), (0.5, 0.5, -0.5), (-0.5, 0.5, -0.5),
            (-0.5, -0.5, 0.5), (0.5, -0.5, 0.5), (0.5, 0.5, 0.5), (-0.5, 0.5, 0.5)
        ]
        idxs = [
            0, 1, 2, 2, 3, 0, # Bas
            4, 5, 6, 6, 7, 4, # Haut
            0, 1, 5, 5, 4, 0, # Face
            1, 2, 6, 6, 5, 1, # Droite
            2, 3, 7, 7, 6, 2, # Arrire
            3, 0, 4, 4, 7, 3  # Gauche
        ]
        _cube_batch_tris = batch_for_shader(shader, 'TRIS', {"pos": verts}, indices=idxs)
        
        line_idxs = [
            0, 1, 1, 2, 2, 3, 3, 0,
            4, 5, 5, 6, 6, 7, 7, 4,
            0, 4, 1, 5, 2, 6, 3, 7
        ]
        _cube_batch_lines = batch_for_shader(shader, 'LINES', {"pos": verts}, indices=line_idxs)
    return _cube_batch_tris, _cube_batch_lines

def get_quad_batches(shader):
    global _quad_batch_tris, _quad_batch_lines
    if _quad_batch_tris is None:
        verts = [
            (-0.5, 0.0, 0.0), (0.5, 0.0, 0.0), (0.5, 1.0, 0.0), (-0.5, 1.0, 0.0)
        ]
        idxs = [0, 1, 2, 2, 3, 0]
        _quad_batch_tris = batch_for_shader(shader, 'TRIS', {"pos": verts}, indices=idxs)
        
        line_idxs = [0, 1, 1, 2, 2, 3, 3, 0]
        _quad_batch_lines = batch_for_shader(shader, 'LINES', {"pos": verts}, indices=line_idxs)
    return _quad_batch_tris, _quad_batch_lines

def get_circle_batch(shader):
    global _circle_batch
    if _circle_batch is None:
        verts = []
        for i in range(32):
            angle = i * (2 * math.pi / 32)
            verts.append((math.sin(angle), 0.0, math.cos(angle)))
        idxs = []
        for i in range(32):
            idxs.append(i)
            idxs.append((i + 1) % 32)
        _circle_batch = batch_for_shader(shader, 'LINES', {"pos": verts}, indices=idxs)
    return _circle_batch

# =========================================================================
# THREAD DE RENDU DANS LE VIEWPORT 3D (POST_VIEW)
# =========================================================================

def draw_callback_3d(self, context):
    """Ressource OpenGL appele en temps rel par le Viewport de Blender"""
    scene = bpy.context.scene if bpy.context.scene else (bpy.data.scenes[0] if bpy.data.scenes else None)
    if not scene or not scene.walk_show_previews:
        return
        
    try:
        shader_uniform = gpu.shader.from_builtin('uniform_color')
    except:
        try:
            shader_uniform = gpu.shader.from_builtin('3D_UNIFORM_COLOR')
        except Exception as e:
            print(f"[Walk Engine] Impossible de charger le shader de preview : {e}")
            return
        
    gpu.state.depth_test_set('LESS_EQUAL')
    gpu.state.blend_set('ALPHA')
    
    for obj in scene.objects:
        try:
            props = obj.walk_props
            
            # --- 1. RENDU DES MESHES STATIQUES 3D (.OBJ) ---
            if props.obj_type == 'static':
                mesh_key = props.mesh_key
                if mesh_key in _mesh_cache:
                    if mesh_key not in _gpu_batches:
                        verts, idxs = _mesh_cache[mesh_key]
                        tri_batch = batch_for_shader(shader_uniform, 'TRIS', {"pos": verts}, indices=idxs)
                        
                        line_indices = []
                        for idx in range(0, len(idxs), 3):
                            if idx+2 < len(idxs):
                                v0, v1, v2 = idxs[idx], idxs[idx+1], idxs[idx+2]
                                line_indices.extend([v0, v1, v1, v2, v2, v0])
                        line_batch = batch_for_shader(shader_uniform, 'LINES', {"pos": verts}, indices=line_indices)
                        
                        _gpu_batches[mesh_key] = {"tris": tri_batch, "lines": line_batch}
                    
                    batches = _gpu_batches[mesh_key]
                    
                    gpu.matrix.push()
                    gpu.matrix.multiply_matrix(obj.matrix_world)
                    
                    shader_uniform.bind()
                    matrix_mvp = gpu.matrix.get_projection_matrix() @ gpu.matrix.get_model_view_matrix()
                    try:
                        shader_uniform.uniform_matrix("ModelViewProjectionMatrix", matrix_mvp)
                    except:
                        pass
                    
                    shader_uniform.uniform_float("color", (0.4, 0.5, 0.7, 0.2))
                    batches["tris"].draw(shader_uniform)
                    
                    shader_uniform.uniform_float("color", (0.0, 0.6, 1.0, 0.8))
                    gpu.state.line_width_set(1.5)
                    batches["lines"].draw(shader_uniform)
                    
                    gpu.matrix.pop()
                    
            # --- 2. RENDU DES BILLBOARDS (Quads verticaux aligns) ---
            elif props.obj_type == 'billboard':
                tris, lines = get_quad_batches(shader_uniform)
                gpu.matrix.push()
                gpu.matrix.multiply_matrix(obj.matrix_world)
                
                shader_uniform.bind()
                matrix_mvp = gpu.matrix.get_projection_matrix() @ gpu.matrix.get_model_view_matrix()
                try:
                    shader_uniform.uniform_matrix("ModelViewProjectionMatrix", matrix_mvp)
                except:
                    pass
                
                shader_uniform.uniform_float("color", (0.2, 0.8, 0.4, 0.15))
                tris.draw(shader_uniform)
                
                shader_uniform.uniform_float("color", (0.0, 1.0, 0.4, 0.8))
                gpu.state.line_width_set(1.5)
                lines.draw(shader_uniform)
                
                gpu.matrix.pop()

            # --- 3. RENDU DES PNJ / NPC (Magenta rtro pour les distinguer) ---
            elif props.obj_type == 'npc':
                tris, lines = get_quad_batches(shader_uniform)
                gpu.matrix.push()
                gpu.matrix.multiply_matrix(obj.matrix_world)
                
                shader_uniform.bind()
                matrix_mvp = gpu.matrix.get_projection_matrix() @ gpu.matrix.get_model_view_matrix()
                try:
                    shader_uniform.uniform_matrix("ModelViewProjectionMatrix", matrix_mvp)
                except:
                    pass
                
                shader_uniform.uniform_float("color", (0.8, 0.1, 0.8, 0.2)) # Violet translucide
                tris.draw(shader_uniform)
                
                shader_uniform.uniform_float("color", (1.0, 0.0, 1.0, 0.85)) # Magenta vif
                gpu.state.line_width_set(2.0)
                lines.draw(shader_uniform)
                
                gpu.matrix.pop()
                
            # --- 4. RENDU DES TRIGGERS (Botes orange translucides) ---
            elif props.obj_type == 'trigger':
                tris, lines = get_cube_batches(shader_uniform)
                gpu.matrix.push()
                gpu.matrix.multiply_matrix(obj.matrix_world)
                
                shader_uniform.bind()
                matrix_mvp = gpu.matrix.get_projection_matrix() @ gpu.matrix.get_model_view_matrix()
                try:
                    shader_uniform.uniform_matrix("ModelViewProjectionMatrix", matrix_mvp)
                except:
                    pass
                
                shader_uniform.uniform_float("color", (1.0, 0.4, 0.0, 0.15))
                tris.draw(shader_uniform)
                
                shader_uniform.uniform_float("color", (1.0, 0.5, 0.0, 0.75))
                gpu.state.line_width_set(1.5)
                lines.draw(shader_uniform)
                
                gpu.matrix.pop()
                
            # --- 5. RENDU DES COLLECTIBLES (Cercle de dtection d'or) ---
            elif props.obj_type == 'collectible':
                circle = get_circle_batch(shader_uniform)
                gpu.matrix.push()
                
                trigger_radius = 1.0
                pos_only_mat = obj.matrix_world.translation
                scale_mat = mathutils.Matrix.Scale(trigger_radius, 4, (1.0, 0.0, 1.0))
                trans_mat = mathutils.Matrix.Translation(pos_only_mat)
                final_mat = trans_mat @ scale_mat
                
                gpu.matrix.multiply_matrix(final_mat)
                
                shader_uniform.bind()
                matrix_mvp = gpu.matrix.get_projection_matrix() @ gpu.matrix.get_model_view_matrix()
                try:
                    shader_uniform.uniform_matrix("ModelViewProjectionMatrix", matrix_mvp)
                except:
                    pass
                
                shader_uniform.uniform_float("color", (1.0, 0.85, 0.0, 0.9))
                gpu.state.line_width_set(2.0)
                circle.draw(shader_uniform)
                
                gpu.matrix.pop()
        except Exception:
            pass

# =========================================================================
# UTILITIES POUR LES CHEMINS RELATIFS
# =========================================================================

def clean_relative_path(path_to_convert, base_dir):
    if not path_to_convert:
        return ""
    if path_to_convert.startswith("//"):
        path_to_convert = bpy.path.abspath(path_to_convert)
    abs_path = os.path.abspath(path_to_convert)
    try:
        rel_path = os.path.relpath(abs_path, base_dir)
        return rel_path.replace("\\", "/")
    except ValueError:
        return abs_path.replace("\\", "/")

# =========================================================================
# 1. DFINITION DES PROPRITS ET LISTES DYNAMIQUES
# =========================================================================

class WalkEngineTextureItem(bpy.types.PropertyGroup):
    key: bpy.props.StringProperty(
        name="Cl", 
        description="Identifiant utilis par le moteur (ex: tex_arbre)",
        default="tex_custom"
    )
    path: bpy.props.StringProperty(
        name="Chemin", 
        description="Chemin relatif vers l'image PNG/TGA",
        default="assets/textures/custom.png",
        subtype='FILE_PATH'
    )

class WalkEngineMeshItem(bpy.types.PropertyGroup):
    key: bpy.props.StringProperty(
        name="Cl", 
        description="Identifiant utilis par le moteur (ex: mesh_sol)",
        default="mesh_custom"
    )
    path: bpy.props.StringProperty(
        name="Chemin", 
        description="Chemin relatif vers le fichier 3D .obj",
        default="assets/models/custom.obj",
        subtype='FILE_PATH'
    )

# --- NOUVEAU : ENREGISTREMENT DES COUCHES D'AMBIANCE DE LA SCNE ---
class WalkEngineAmbienceItem(bpy.types.PropertyGroup):
    key: bpy.props.StringProperty(
        name="Nom de la Piste",
        description="Nom d'identification du Stem (ex: bass, bell, synth)",
        default="bass"
    )
    path: bpy.props.StringProperty(
        name="Fichier Audio (.wav)",
        description="Chemin relatif vers le fichier son",
        default="assets/audio/BassLoop.wav",
        subtype='FILE_PATH'
    )
    volume: bpy.props.FloatProperty(
        name="Volume initial",
        description="Volume cible au chargement de la scne",
        default=0.8,
        min=0.0,
        max=1.0
    )

class WalkEngineProperties(bpy.types.PropertyGroup):
    obj_type: bpy.props.EnumProperty(
        name="Type d'Entit",
        description="Dfinit si l'objet est un mesh 3D, un sprite, un volume de dtection, un PNJ ou un objet  ramasser",
        items=[
            ('static', "Static Mesh (Dcors 3D)", "Un modle 3D classique charg depuis un .obj"),
            ('billboard', "Billboard (Sprite 2D)", "Un lment 2D dynamique face camra"),
            ('npc', "NPC (Personnage interactif)", "Un personnage interactif avec bote de dialogue et options sonores"),
            ('trigger', "Trigger Box (Zone)", "Une zone de dtection invisible pour la camra ou les scripts"),
            ('collectible', "Collectible (Objet)", "Un objet interactif (pice, page de lore, cl...)")
        ],
        default='static'
    )
    
    texture_key: bpy.props.StringProperty(
        name="Cl Texture",
        description="L'identifiant de la texture dfini dans le gestionnaire d'assets (ex: tex_sol)",
        default="tex_sol"
    )
    
    mesh_key: bpy.props.StringProperty(
        name="Cl Mesh (.obj)",
        description="L'identifiant du fichier 3D dfini dans le gestionnaire d'assets",
        default="mesh_sol"
    )
    
    is_vegetation: bpy.props.BoolProperty(
        name="Vgtation (Vent)",
        description="Active l'effet de distorsion sinusodale du vent dans le shader",
        default=False
    )

    # --- PROPRITS SPCIFIQUES AUX PNJ (NPC) ---
    dialogue_file: bpy.props.StringProperty(
        name="Fichier Dialogue",
        description="Chemin relatif vers le script JSON de dialogue",
        default="assets/dialogues/npc_tool.json",
        subtype='FILE_PATH'
    )
    
    duck_ambience_factor: bpy.props.FloatProperty(
        name="Attnuation Musique",
        description="Facteur d'attnuation du volume musical pendant le dialogue (0.3 = 30% du volume d'origine)",
        default=0.3,
        min=0.0,
        max=1.0
    )
    
    # --- PROPRITS SPCIFIQUES AUX COLLECTIBLES ---
    collectible_type: bpy.props.EnumProperty(
        name="Type d'Objet",
        description="Dfinit dans quel inventaire va l'objet",
        items=[
            ('piece', "Pice (Monnaie)", "Incrmente le compteur global de pices"),
            ('lore', "Lore (Histoire)", "Dbloque une page narrative de l'histoire"),
            ('progression', "Progression (Cl)", "Objet requis pour rsoudre un puzzle ou ouvrir un passage")
        ],
        default='piece'
    )
    
    collectible_id: bpy.props.StringProperty(
        name="ID Unique Item",
        description="L'identifiant unique utilis par le code (ex: key_basement)",
        default="collectible_id"
    )
    
    collectible_value: bpy.props.IntProperty(
        name="Valeur numrique",
        description="Quantit reue au ramassage (uniquement pour les pices)",
        default=1,
        min=1
    )
    
    # --- PROPRITS POUR LES TRIGGERS ET CAMRAS ---
    cam_type: bpy.props.EnumProperty(
        name="Comportement Camra",
        description="Le type de camra  appliquer lorsque le joueur entre dans cette zone",
        items=[
            ('follow', "Suivi Standard (3me personne)", "La camra suit normalement le joueur"),
            ('fixed', "Plan Fixe (Style Petscop / RE)", "La camra se fige  des coordonnes prcises")
        ],
        default='fixed'
    )
    
    cam_object: bpy.props.PointerProperty(
        name="Ancre Camra",
        description="Slectionnez l'objet camra ou Empty qui servira de point de vue physique",
        type=bpy.types.Object
    )
    
    cam_pos: bpy.props.FloatVectorProperty(
        name="Position Manuelle",
        description="Saisie manuelle si aucun objet ancre n'est li",
        default=(0.0, -5.0, 3.0),
        size=3
    )

    # --- CONFIGURATION DU CHANGEMENT DE NIVEAU ---
    target_scene: bpy.props.StringProperty(
        name="Scne Cible",
        description="Nom du fichier .json du niveau  charger (ex: cave_level.json)",
        default=""
    )
    
    target_spawn_pos: bpy.props.FloatVectorProperty(
        name="Point d'Arrive",
        description="Coordonnes de spawn du joueur dans le nouveau niveau [X, Y, Z]",
        default=(0.0, 0.0, 2.0),
        size=3
    )

# =========================================================================
# 2. LES OPRATEURS (Actions UI)
# =========================================================================

class WALK_OT_reload_previews(bpy.types.Operator):
    bl_idname = "walk.reload_previews"
    bl_label = "Recharger les Prvisualisations"
    
    def execute(self, context):
        global _mesh_cache, _gpu_batches
        _mesh_cache.clear()
        _gpu_batches.clear()
        
        scene = context.scene
        target_path = scene.walk_export_path
        if not target_path:
            self.report({'WARNING'}, "Dfinissez un chemin d'exportation pour rsoudre les dossiers.")
            return {'FINISHED'}
            
        if target_path.startswith("//"):
            target_path = bpy.path.abspath(target_path)
        base_dir = os.path.dirname(target_path)
        
        loaded = 0
        for item in scene.walk_meshes:
            key = item.key.strip()
            path = item.path.strip()
            if key and path:
                if path.startswith("//"):
                    abs_path = bpy.path.abspath(path)
                elif not os.path.isabs(path):
                    abs_path = os.path.abspath(os.path.join(base_dir, path))
                else:
                    abs_path = path
                    
                if os.path.exists(abs_path):
                    verts, idxs = load_obj_preview(abs_path)
                    if verts:
                        _mesh_cache[key] = (verts, idxs)
                        loaded += 1
                        
        self.report({'INFO'}, f"Chargement russi : {loaded} modles 3D en cache de prvisualisation.")
        return {'FINISHED'}

class WALK_OT_add_texture(bpy.types.Operator):
    bl_idname = "walk.add_texture"
    bl_label = "Ajouter Texture"
    def execute(self, context):
        context.scene.walk_textures.add()
        return {'FINISHED'}

class WALK_OT_remove_texture(bpy.types.Operator):
    bl_idname = "walk.remove_texture"
    bl_label = "Supprimer Texture"
    index: bpy.props.IntProperty()
    def execute(self, context):
        context.scene.walk_textures.remove(self.index)
        return {'FINISHED'}

class WALK_OT_add_mesh(bpy.types.Operator):
    bl_idname = "walk.add_mesh"
    bl_label = "Ajouter Maillage"
    def execute(self, context):
        context.scene.walk_meshes.add()
        return {'FINISHED'}

class WALK_OT_remove_mesh(bpy.types.Operator):
    bl_idname = "walk.remove_mesh"
    bl_label = "Supprimer Maillage"
    index: bpy.props.IntProperty()
    def execute(self, context):
        context.scene.walk_meshes.remove(self.index)
        return {'FINISHED'}

# --- NOUVEAUX OPRATEURS POUR LES PISTES D'AMBIANCE ---
class WALK_OT_add_ambience(bpy.types.Operator):
    bl_idname = "walk.add_ambience"
    bl_label = "Ajouter une Piste d'ambiance"
    def execute(self, context):
        context.scene.walk_ambience.add()
        return {'FINISHED'}

class WALK_OT_remove_ambience(bpy.types.Operator):
    bl_idname = "walk.remove_ambience"
    bl_label = "Supprimer la Piste d'ambiance"
    index: bpy.props.IntProperty()
    def execute(self, context):
        context.scene.walk_ambience.remove(self.index)
        return {'FINISHED'}

class WALK_OT_create_marker(bpy.types.Operator):
    bl_idname = "walk.create_marker"
    bl_label = "Crer une Entit Jeu"
    bl_options = {'REGISTER', 'UNDO'}
    def execute(self, context):
        bpy.ops.object.empty_add(type='CUBE', radius=0.5, location=context.scene.cursor.location)
        obj = context.active_object
        obj.name = "Game_Entity"
        obj.walk_props.obj_type = 'static'
        obj.walk_props.texture_key = "tex_sol"
        return {'FINISHED'}

class WALK_OT_export_scene(bpy.types.Operator):
    bl_idname = "walk.export_scene"
    bl_label = "Exporter la Scne"
    
    def execute(self, context):
        scene = context.scene
        target_path = scene.walk_export_path
        
        if not target_path:
            self.report({'ERROR'}, "Veuillez dfinir un chemin d'exportation dans le panneau !")
            return {'CANCELLED'}
            
        if target_path.startswith("//"):
            target_path = bpy.path.abspath(target_path)
        target_path = os.path.abspath(target_path)
        
        base_dir = os.path.dirname(target_path)
            
        scene_data = {
            "textures": {},
            "meshes": {},
            "ambience": {}, # --- NOUVEAU : REOIT LES PARAMTRES AUDIO ---
            "entities": [],
            "triggers": [],
            "collectibles": []
        }
        
        # Sauvegarde des dictionnaires de textures et modles
        for item in scene.walk_textures:
            if item.key.strip():
                scene_data["textures"][item.key.strip()] = clean_relative_path(item.path, base_dir)
                
        for item in scene.walk_meshes:
            if item.key.strip():
                scene_data["meshes"][item.key.strip()] = clean_relative_path(item.path, base_dir)
        
        # --- EXPORTATION DES COUCHES D'AMBIANCE DE LA SCNE ---
        for item in scene.walk_ambience:
            if item.key.strip():
                scene_data["ambience"][item.key.strip()] = {
                    "path": clean_relative_path(item.path, base_dir),
                    "volume": round(item.volume, 2)
                }
        
        count_entities = 0
        count_triggers = 0
        count_collectibles = 0
        
        for obj in scene.objects:
            if obj.type in ['CAMERA', 'LIGHT'] and obj.walk_props.obj_type != 'trigger':
                continue
                
            pos = [obj.location.x, obj.location.z, -obj.location.y]
            scale = [obj.scale.x, obj.scale.z, obj.scale.y]
            
            rot_deg = [
                round(math.degrees(obj.rotation_euler.x), 2),
                round(math.degrees(obj.rotation_euler.z), 2),
                round(math.degrees(-obj.rotation_euler.y), 2)
            ]

            props = obj.walk_props
            
            if props.obj_type == "trigger":
                if props.cam_object:
                    c_pos = props.cam_object.location
                else:
                    c_pos = props.cam_pos
                
                gl_cam_pos = [c_pos[0], c_pos[2], -c_pos[1]]
                
                trigger_data = {
                    "name": obj.name,
                    "position": [round(n, 3) for n in pos],
                    "scale": [round(n, 3) for n in scale],
                    "camera_settings": {
                        "type": props.cam_type,
                        "position": [round(n, 3) for n in gl_cam_pos]
                    },
                    "level_settings": {}
                }
                
                if props.target_scene:
                    gl_spawn = [props.target_spawn_pos[0], props.target_spawn_pos[2], -props.target_spawn_pos[1]]
                    trigger_data["level_settings"] = {
                        "target_scene": props.target_scene,
                        "target_spawn_pos": [round(n, 3) for n in gl_spawn]
                    }
                    
                scene_data["triggers"].append(trigger_data)
                count_triggers += 1
                
            elif props.obj_type == "collectible":
                collectible_data = {
                    "name": obj.name,
                    "item_type": props.collectible_type,
                    "item_id": props.collectible_id,
                    "texture": props.texture_key,
                    "position": [round(n, 3) for n in pos],
                    "scale": [round(n, 3) for n in scale],
                    "value": props.collectible_value
                }
                scene_data["collectibles"].append(collectible_data)
                count_collectibles += 1
                
            else:
                entity_data = {
                    "name": obj.name,
                    "type": props.obj_type,
                    "position": [round(n, 3) for n in pos],
                    "scale": [round(n, 3) for n in scale],
                    "rotation": rot_deg
                }
                if props.obj_type == "static":
                    entity_data["mesh"] = props.mesh_key
                    entity_data["texture"] = props.texture_key
                    entity_data["is_vegetation"] = props.is_vegetation
                elif props.obj_type == "billboard":
                    entity_data["texture"] = props.texture_key
                elif props.obj_type == "npc":
                    entity_data["texture"] = props.texture_key
                    entity_data["dialogue_file"] = clean_relative_path(props.dialogue_file, base_dir)
                    entity_data["duck_ambience_factor"] = round(props.duck_ambience_factor, 2)
                    
                scene_data["entities"].append(entity_data)
                count_entities += 1
            
        try:
            with open(target_path, 'w', encoding='utf-8') as f:
                json.dump(scene_data, f, indent=2, ensure_ascii=False)
            self.report({'INFO'}, f"Export russi ! {count_entities} entits, {count_triggers} triggers, {count_collectibles} objets et {len(scene_data['ambience'])} boucles sonores sauves.")
        except Exception as e:
            self.report({'ERROR'}, f"Impossible d'crire le fichier : {str(e)}")
            return {'CANCELLED'}
            
        return {'FINISHED'}

# =========================================================================
# 3. L'INTERFACE GRAPHIQUE (Panneau latral N)
# =========================================================================

class WALK_PT_sidebar_panel(bpy.types.Panel):
    bl_label = "Walk Engine Editor"
    bl_idname = "WALK_PT_sidebar_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'Walk Engine'

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        obj = context.active_object
        
        # --- BLOC EXPORTATION ---
        box = layout.box()
        box.label(text="Configuration Globale", icon='TOOL_SETTINGS')
        box.prop(scene, "walk_export_path", text="")
        
        row = box.row()
        row.prop(scene, "walk_show_previews")
        row.operator("walk.reload_previews", icon='FILE_REFRESH')
        box.operator("walk.export_scene", icon='FILE_TICK')

        # --- NOUVEAU : GESTION DES COUCHES D'AMBIANCE DE LA SCNE ---
        box = layout.box()
        box.label(text="Mixeur d'Ambiance de Scne", icon='SOUND')
        for i, item in enumerate(scene.walk_ambience):
            row = box.row(align=True)
            row.prop(item, "key", text="")
            row.prop(item, "path", text="")
            row.prop(item, "volume", text="Vol")
            op = row.operator("walk.remove_ambience", text="", icon='TRASH')
            op.index = i
        box.operator("walk.add_ambience", text="Ajouter une Couche Audio (Loop)", icon='ADD')
        
        # --- TEXTURES ---
        box = layout.box()
        box.label(text="Dictionnaire des Textures", icon='TEXTURE')
        for i, item in enumerate(scene.walk_textures):
            row = box.row(align=True)
            row.prop(item, "key", text="Cl")
            row.prop(item, "path", text="")
            op = row.operator("walk.remove_texture", text="", icon='TRASH')
            op.index = i
        box.operator("walk.add_texture", text="Enregistrer une Texture", icon='ADD')
        
        # --- MAILLAGES ---
        box = layout.box()
        box.label(text="Dictionnaire des Maillages (.obj)", icon='MATERIAL')
        for i, item in enumerate(scene.walk_meshes):
            row = box.row(align=True)
            row.prop(item, "key", text="Cl")
            row.prop(item, "path", text="")
            op = row.operator("walk.remove_mesh", text="", icon='TRASH')
            op.index = i
        box.operator("walk.add_mesh", text="Enregistrer un Maillage 3D", icon='ADD')
        
        layout.separator()
        
        # --- BLOC CRATION ---
        box = layout.box()
        box.label(text="Cration", icon='ADD')
        box.operator("walk.create_marker", icon='ADD')
        
        layout.separator()
        
        # --- PROPRITS DE L'OBJET SLECTIONN ---
        if obj and hasattr(obj, "walk_props"):
            box = layout.box()
            box.label(text=f"Proprits : {obj.name}", icon='OPTIONS')
            
            props = obj.walk_props
            box.prop(props, "obj_type")
            
            if props.obj_type == 'static':
                box.prop(props, "texture_key", icon='TEXTURE')
                box.prop(props, "mesh_key", icon='MATERIAL')
                box.prop(props, "is_vegetation")
                
            elif props.obj_type == 'billboard':
                box.prop(props, "texture_key", icon='TEXTURE')
                box.label(text="Sprite Face-Camra activ", icon='SCENE')

            elif props.obj_type == 'npc':
                box.label(text="Configuration du PNJ", icon='USER')
                box.prop(props, "texture_key", icon='TEXTURE')
                box.prop(props, "dialogue_file")
                
                box.separator()
                # Correction de l'erreur d'icne non-existante 'VOLUME_DOWN' en la remplaant par 'SOUND'
                box.label(text="Attnuation de la Musique d'ambiance :", icon='SOUND')
                box.prop(props, "duck_ambience_factor", slider=True)
                
            elif props.obj_type == 'collectible':
                box.label(text="Paramtres du Collectible :", icon='PACKAGE')
                box.prop(props, "collectible_type")
                box.prop(props, "collectible_id")
                box.prop(props, "texture_key", icon='TEXTURE')
                if props.collectible_type == 'piece':
                    box.prop(props, "collectible_value")
                
            elif props.obj_type == 'trigger':
                box.label(text="Comportement de Zone :", icon='SCENE')
                box.prop(props, "cam_type")
                if props.cam_type == 'fixed':
                    box.prop(props, "cam_object")
                    if not props.cam_object:
                        box.prop(props, "cam_pos")
                
                box.separator()
                box.label(text="Transition de Niveau (Optionnel) :", icon='FORWARD')
                box.prop(props, "target_scene")
                box.prop(props, "target_spawn_pos")
        else:
            layout.label(text="Slectionnez un objet", icon='ERROR')

# =========================================================================
# 4. ENREGISTREMENT ET LIFECYCLE
# =========================================================================

classes = (
    WalkEngineTextureItem,
    WalkEngineMeshItem,
    WalkEngineAmbienceItem, # --- REQUIS ---
    WalkEngineProperties,
    WALK_OT_add_texture,
    WALK_OT_remove_texture,
    WALK_OT_add_mesh,
    WALK_OT_remove_mesh,
    WALK_OT_add_ambience, # --- REQUIS ---
    WALK_OT_remove_ambience, # --- REQUIS ---
    WALK_OT_create_marker,
    WALK_OT_reload_previews,
    WALK_OT_export_scene,
    WALK_PT_sidebar_panel,
)

def register():
    global _draw_handle
    for cls in classes:
        bpy.utils.register_class(cls)
    bpy.types.Object.walk_props = bpy.props.PointerProperty(type=WalkEngineProperties)
    bpy.types.Scene.walk_export_path = bpy.props.StringProperty(
        name="Fichier JSON Cible",
        description="Chemin vers le fichier de niveau",
        default="//scene.json",
        subtype='FILE_PATH'
    )
    bpy.types.Scene.walk_show_previews = bpy.props.BoolProperty(
        name="Afficher previews",
        description="Affiche les modles dans le viewport",
        default=True
    )
    bpy.types.Scene.walk_textures = bpy.props.CollectionProperty(type=WalkEngineTextureItem)
    bpy.types.Scene.walk_meshes = bpy.props.CollectionProperty(type=WalkEngineMeshItem)
    bpy.types.Scene.walk_ambience = bpy.props.CollectionProperty(type=WalkEngineAmbienceItem) # --- ENREGISTR ---
    
    _draw_handle = bpy.types.SpaceView3D.draw_handler_add(draw_callback_3d, (None, None), 'WINDOW', 'POST_VIEW')

def unregister():
    global _draw_handle
    for cls in reversed(classes):
        try:
            bpy.utils.unregister_class(cls)
        except RuntimeError:
            pass
            
    if _draw_handle is not None:
        bpy.types.SpaceView3D.draw_handler_remove(_draw_handle, 'WINDOW')
        _draw_handle = None
        
    if hasattr(bpy.types.Object, "walk_props"):
        del bpy.types.Object.walk_props
    if hasattr(bpy.types.Scene, "walk_export_path"):
        del bpy.types.Scene.walk_export_path
    if hasattr(bpy.types.Scene, "walk_show_previews"):
        del bpy.types.Scene.walk_show_previews
    if hasattr(bpy.types.Scene, "walk_textures"):
        del bpy.types.Scene.walk_textures
    if hasattr(bpy.types.Scene, "walk_meshes"):
        del bpy.types.Scene.walk_meshes
    if hasattr(bpy.types.Scene, "walk_ambience"):
        del bpy.types.Scene.walk_ambience

if __name__ == "__main__":
    register()