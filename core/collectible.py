# core/collectible.py
import math
import pyrr
import numpy as np
import moderngl
from core.inventory import inventory
from core.coin_hud import coin_hud 

class Collectible:
    def __init__(self, name: str, item_type: str, item_id: str, texture, position: list, scale: list, vao, value: int = 1):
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

        if self.texture and hasattr(self.texture, 'original_size'):
            w, h = self.texture.original_size
            aspect_ratio = w / h
            self.scale.x = scale[1] * aspect_ratio
            self.scale.y = scale[1]

    def get_model_matrix(self) -> np.ndarray:
        scale_mat = pyrr.matrix44.create_from_scale(self.scale)
        trans_mat = pyrr.matrix44.create_from_translation(self.position)
        return pyrr.matrix44.multiply(scale_mat, trans_mat)

    def check_collision(self, player_pos: list) -> bool:
        dist = math.sqrt((self.position.x - player_pos[0])**2 + (self.position.z - player_pos[2])**2)
        return dist < self.trigger_radius

    def update(self, player_pos: list, engine):
        if self.is_collected:
            return
        if self.check_collision(player_pos):
            self.collect(engine)

    def collect(self, engine):
        self.is_collected = True

        if self.item_type == "piece":
            # 1. On ajoute silencieusement au compteur sans gnrer de message textuel pour le popup
            inventory.add_pieces(self.value)
            # 2. On envoie l'animation au HUD des pices
            coin_hud.trigger_collect(inventory.pieces, self.value)
            # Lors du ramassage russi d'une pice :
            engine.audio_manager.play_sfx("collect_coin", randomize_pitch=True, volume=1.0)
            
        else:
            # Comportement d'origine prserv pour les objets majeurs (Pages, Cls...)
            message = ""
            if self.item_type == "lore":
                message = inventory.add_lore_page(self.item_id, self.name)
            elif self.item_type == "progression":
                message = inventory.add_progression_item(self.item_id, self.name)

            if message and engine:
                engine.new_popup(message, style_index=1)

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

        if debug_mode:
            shader_program['u_use_textures'].value = False
            self.vao.ctx.wireframe = True
            self.vao.render(moderngl.TRIANGLES)
            self.vao.ctx.wireframe = False