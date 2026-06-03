# core/game_objects.py
import numpy as np
import pyrr
import moderngl
from core.sprite_animator import SpriteAnimator

class GameObject:
    def __init__(self, position, scale, rotation=[0.0, 0.0, 0.0]):
        self.position = pyrr.Vector3(position)
        self.scale = pyrr.Vector3(scale)
        self.rotation = pyrr.Vector3(rotation)

    def get_model_matrix(self) -> np.ndarray:
        scale_mat = pyrr.matrix44.create_from_scale(self.scale)
        rx = pyrr.matrix44.create_from_x_rotation(np.radians(self.rotation.x))
        ry = pyrr.matrix44.create_from_y_rotation(np.radians(self.rotation.y))
        rz = pyrr.matrix44.create_from_z_rotation(np.radians(self.rotation.z))
        rot_mat = pyrr.matrix44.multiply(rx, pyrr.matrix44.multiply(ry, rz))
        trans_mat = pyrr.matrix44.create_from_translation(self.position)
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
        
        if self.texture and hasattr(self.texture, 'original_size'):
            w, h = self.texture.original_size
            aspect_ratio = w / h
            self.scale.x = base_scale[1] * aspect_ratio
            self.scale.y = base_scale[1]

    def draw(self, shader_program, debug_mode=False):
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

class AnimatedBillboardObject(BillboardObject):
    def __init__(self, name, vao, position, base_scale):
        super().__init__(name, vao, None, position, base_scale)
        self.animator = SpriteAnimator()
        self.base_height = base_scale[1]

    def update(self, delta_time: float):
        self.animator.update(delta_time)
        current_tex = self.animator.get_current_texture()
        if current_tex:
            self.texture = current_tex
            if hasattr(current_tex, 'original_size'):
                w, h = current_tex.original_size
                aspect_ratio = w / h
                self.scale.x = self.base_height * aspect_ratio
                self.scale.y = self.base_height