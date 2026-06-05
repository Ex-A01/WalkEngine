# core/collectible.py
import math
import pyrr
import numpy as np
import moderngl
from core.inventory import inventory
from core.coin_hud import coin_hud 

class Collectible:
    def __init__(self, name: str, item_type: str, item_id: str, texture, position: list, scale: list, vao, value: int = 1,
                 dmg_hp: int = None, dmg_element: int = None, element_type: str = None, description: str = None):
        self.name = name
        self.item_type = item_type
        self.item_id = item_id
        self.texture = texture
        self.position = pyrr.Vector3(position)
        self.scale = pyrr.Vector3(scale)
        self.vao = vao
        self.value = value
        self.is_collected = False
        self.trigger_radius = 1.0  
        
        # Statistiques de combat facultatives dfinies dans la scne
        self.dmg_hp = dmg_hp
        self.dmg_element = dmg_element
        self.element_type = element_type
        self.description = description

        if self.texture and hasattr(self.texture, 'original_size'):
            w, h = self.texture.original_size
            aspect_ratio = w / h
            self.scale.x = scale[1] * aspect_ratio
            self.scale.y = scale[1]

    def get_model_matrix(self) -> np.ndarray:
        scale_mat = pyrr.matrix44.create_from_scale(self.scale)
        trans_mat = pyrr.matrix44.create_from_translation(self.position)
        return pyrr.matrix44.multiply(scale_mat, trans_mat)

    def check_collision(self, player_pos: list, radius: float = 0.6) -> bool:
        if self.is_collected:
            return False
        dist = np.linalg.norm(np.array(self.position) - np.array(player_pos))
        return dist < (self.trigger_radius + radius)

    def collect(self, engine=None):
        if self.is_collected:
            return
        self.is_collected = True
        inventory.collected_ids.add(self.item_id)
        
        if self.item_type == "piece":
            inventory.add_pieces(self.value)
            coin_hud.trigger_collect(inventory.pieces, self.value)
            if engine and hasattr(engine, 'audio_manager') and engine.audio_manager:
                engine.audio_manager.play_sfx("collect_coin", randomize_pitch=True, volume=1.0)
            
        else:
            message = ""
            if self.item_type == "lore":
                message = inventory.add_lore_page(self.item_id, self.name)
            elif self.item_type == "progression":
                # On collecte l'objet en lui passant ses flags de combat
                message = inventory.add_progression_item(
                    item_id=self.item_id, 
                    item_name=self.name,
                    dmg_hp=self.dmg_hp,
                    dmg_element=self.dmg_element,
                    element_type=self.element_type,
                    description=self.description
                )

            if message and engine:
                engine.new_popup(message, style_index=1)

    def update(self, player_pos: list, engine) -> bool:
        """Met  jour l'tat de l'objet, gre la collision et le ramassage automatique"""
        if self.is_collected:
            return False
        if self.check_collision(player_pos):
            self.collect(engine)
            return True
        return False

    def draw(self, shader_program, debug_mode: bool = False):
        if self.is_collected:
            return

        shader_program['u_model'].write(np.array(self.get_model_matrix(), dtype='f4').tobytes())
        shader_program['u_is_vegetation'].value = False
        shader_program['u_is_billboard'].value = True
        
        if self.texture:
            self.texture.use(location=0)
        shader_program['u_use_textures'].value = True
        self.vao.render(moderngl.TRIANGLES)