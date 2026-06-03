bl_info = {
    "name": "Walk Engine Scene Exporter",
    "author": "Killian & Gemini",
    "version": (1, 4),
    "blender": (4, 5, 0),
    "location": "View3D > Sidebar (Touche N) > Walk Engine",
    "description": "diteur de scne, Triggers et exportateur JSON pour notre moteur",
    "category": "Import-Export",
}

import bpy
import json
import os
import math

# =========================================================================
# 1. DFINITION DES PROPRITS CUSTOMS (Lies aux objets Blender)
# =========================================================================

class WalkEngineProperties(bpy.types.PropertyGroup):
    obj_type: bpy.props.EnumProperty(
        name="Type d'Entit",
        description="Dfinit si l'objet est un mesh 3D, un sprite ou un volume de dtection",
        items=[
            ('static', "Static Mesh (Dcors 3D)", "Un modle 3D classique charg depuis un .obj"),
            ('billboard', "Billboard (Sprite 2D)", "Un lment 2D dynamique face camra"),
            ('trigger', "Trigger Box (Zone)", "Une zone de dtection invisible pour la camra ou les scripts")
        ],
        default='static'
    )
    
    texture_key: bpy.props.StringProperty(
        name="Cl Texture",
        description="L'identifiant de la texture dfini dans le moteur (ex: tex_arbre)",
        default="tex_sol"
    )
    
    mesh_key: bpy.props.StringProperty(
        name="Cl Mesh (.obj)",
        description="L'identifiant du fichier 3D (uniquement pour les static mesh)",
        default="mesh_sol"
    )
    
    is_vegetation: bpy.props.BoolProperty(
        name="Vgtation (Vent)",
        description="Active l'effet de distorsion sinusodale du vent dans le shader",
        default=False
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
    
    # Slection directe d'un objet camra (ou autre) dans l'diteur 3D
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

# =========================================================================
# 2. LES OPRATEURS (Actions)
# =========================================================================

class WALK_OT_create_marker(bpy.types.Operator):
    """Cre un marqueur d'entit vide"""
    bl_idname = "walk.create_marker"
    bl_label = "Crer une Entit Jeu"
    bl_options = {'REGISTER', 'UNDO'}

    def execute(self, context):
        bpy.ops.object.empty_add(type='CUBE', radius=0.5, location=context.scene.cursor.location)
        obj = context.active_object
        obj.name = "Game_Entity"
        
        # Initialisation par dfaut
        obj.walk_props.obj_type = 'static'
        obj.walk_props.texture_key = "tex_sol"
        
        self.report({'INFO'}, f"Marqueur '{obj.name}' cr avec succs !")
        return {'FINISHED'}


class WALK_OT_export_scene(bpy.types.Operator):
    """Exporte la scne active au format JSON structur"""
    bl_idname = "walk.export_scene"
    bl_label = "Exporter la Scne"
    
    def execute(self, context):
        scene = context.scene
        target_path = scene.walk_export_path
        
        if not target_path:
            self.report({'ERROR'}, "Veuillez dfinir un chemin d'exportation dans le panneau !")
            return {'CANCELLED'}
            
        scene_data = {
            "textures": {
                "tex_sol": "assets/textures/ground.png",
                "tex_arbre": "assets/textures/tree_billboard.png",
                "tex_monstre": "assets/textures/monster_billboard.png",
                "tex_player": "assets/textures/player.png"
            },
            "meshes": {
                "mesh_sol": "assets/models/ground.obj"
            },
            "entities": [],
            "triggers": []
        }
        
        count_entities = 0
        count_triggers = 0
        
        for obj in scene.objects:
            if obj.type in ['CAMERA', 'LIGHT'] and obj.walk_props.obj_type != 'trigger':
                # On ignore les camras ou lampes de Blender SAUF si elles servent de triggers
                continue
                
            # --- CONVERSION DE REPRE SPATIAL (Blender Z-up vers OpenGL Y-up) ---
            pos = [obj.location.x, obj.location.z, -obj.location.y]
            scale = [obj.scale.x, obj.scale.z, obj.scale.y]
            
            rot_deg = [
                round(math.degrees(obj.rotation_euler.x), 2),
                round(math.degrees(obj.rotation_euler.z), 2),
                round(math.degrees(-obj.rotation_euler.y), 2)
            ]

            props = obj.walk_props
            
            # --- STRUCTURE SELECTIVE DE L'EXPORT ---
            if props.obj_type == "trigger":
                # Rcupration intelligente de la position de la camra
                if props.cam_object:
                    # On va directement lire l'emplacement de l'objet slectionn !
                    c_pos = props.cam_object.location
                else:
                    c_pos = props.cam_pos
                
                # Conversion du vecteur camra en Y-up pour notre moteur
                gl_cam_pos = [c_pos[0], c_pos[2], -c_pos[1]]
                
                trigger_data = {
                    "name": obj.name,
                    "position": [round(n, 3) for n in pos],
                    "scale": [round(n, 3) for n in scale],
                    "camera_settings": {
                        "type": props.cam_type,
                        "position": [round(n, 3) for n in gl_cam_pos]
                    }
                }
                scene_data["triggers"].append(trigger_data)
                count_triggers += 1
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
                    
                scene_data["entities"].append(entity_data)
                count_entities += 1
            
        try:
            with open(target_path, 'w', encoding='utf-8') as f:
                json.dump(scene_data, f, indent=2, ensure_ascii=False)
            self.report({'INFO'}, f"Export russi ! {count_entities} entits et {count_triggers} triggers sauvs.")
        except Exception as e:
            self.report({'ERROR'}, f"Impossible d'crire le fichier : {str(e)}")
            return {'CANCELLED'}
            
        return {'FINISHED'}

# =========================================================================
# 3. L'INTERFACE GRAPHIQUE (Panneau latral)
# =========================================================================

class WALK_PT_sidebar_panel(bpy.types.Panel):
    """Panneau dans l'onglet latral N"""
    bl_label = "Walk Engine Editor"
    bl_idname = "WALK_PT_sidebar_panel"
    bl_space_type = 'VIEW_3D'
    bl_region_type = 'UI'
    bl_category = 'Walk Engine'

    def draw(self, context):
        layout = self.layout
        scene = context.scene
        obj = context.active_object
        
        # --- CONFIGURATION EXPORT ---
        box = layout.box()
        box.label(text="Configuration Globale", icon='TOOL_SETTINGS')
        box.prop(scene, "walk_export_path", text="")
        box.operator("walk.export_scene", icon='FILE_TICK')
        
        layout.separator()
        
        # --- BOTE D'DITION / AJOUT ---
        box = layout.box()
        box.label(text="Cration", icon='ADD')
        box.operator("walk.create_marker", icon='ADD')
        
        layout.separator()
        
        # --- PROPRITS CONTEXTUELLES DE L'OBJET ACTIF ---
        if obj and hasattr(obj, "walk_props"):
            box = layout.box()
            box.label(text=f"Proprits : {obj.name}", icon='OPTIONS')
            
            props = obj.walk_props
            box.prop(props, "obj_type")
            
            # Affichage dynamique des champs selon le type d'objet slectionn
            if props.obj_type == 'static':
                box.prop(props, "texture_key", icon='TEXTURE')
                box.prop(props, "mesh_key", icon='MATERIAL')
                box.prop(props, "is_vegetation")
                
            elif props.obj_type == 'billboard':
                box.prop(props, "texture_key", icon='TEXTURE')
                box.label(text="Sprite Face-Camra activ", icon='SCENE')
                
            elif props.obj_type == 'trigger':
                box.label(text="Comportement de Zone :", icon='SCENE')
                box.prop(props, "cam_type")
                if props.cam_type == 'fixed':
                    # Slections d'objets pour viter la saisie de coordonnes
                    box.prop(props, "cam_object")
                    
                    # On affiche la saisie manuelle de coordonnes UNIQUEMENT si aucune ancre n'est lie
                    if not props.cam_object:
                        box.prop(props, "cam_pos")
        else:
            layout.label(text="Slectionnez un objet", icon='ERROR')

# =========================================================================
# 4. ENREGISTREMENT SCURIS
# =========================================================================

classes = (
    WalkEngineProperties,
    WALK_OT_create_marker,
    WALK_OT_export_scene,
    WALK_PT_sidebar_panel,
)

def register():
    for cls in classes:
        bpy.utils.register_class(cls)
        
    bpy.types.Object.walk_props = bpy.props.PointerProperty(type=WalkEngineProperties)
    bpy.types.Scene.walk_export_path = bpy.props.StringProperty(
        name="Fichier",
        description="Chemin complet vers le fichier scene.json de votre jeu",
        default="",
        subtype='FILE_PATH'
    )

def unregister():
    for cls in reversed(classes):
        try:
            bpy.utils.unregister_class(cls)
        except RuntimeError:
            pass
            
    if hasattr(bpy.types.Object, "walk_props"):
        del bpy.types.Object.walk_props
    if hasattr(bpy.types.Scene, "walk_export_path"):
        del bpy.types.Scene.walk_export_path

if __name__ == "__main__":
    try:
        unregister()
    except Exception:
        pass
    register()