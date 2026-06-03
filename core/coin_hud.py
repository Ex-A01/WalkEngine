# core/coin_hud.py
import math
import numpy as np
import pyrr
import moderngl

class CoinHUD:
    def __init__(self):
        self.display_value = 0      # Valeur affiche qui monte de faon fluide
        self.target_value = 0       # Vraie valeur de l'inventaire
        self.timer = 0.0            # Temps de visibilit restant
        self.max_visible_time = 2.5 # Reste visible 2.5 secondes
        self.scale_bump = 1.0       # Effet de pop au ramassage
        self.coin_texture = None    # Stockage de la texture tex_piece

    def trigger_collect(self, new_total, amount=1):
        self.target_value = new_total
        self.timer = self.max_visible_time
        self.scale_bump = 1.4 # Rebond visuel

    def update(self, delta_time):
        if self.timer > 0:
            self.timer -= delta_time

        if self.display_value < self.target_value:
            self.display_value += 1
            if self.display_value > self.target_value:
                self.display_value = self.target_value

        if self.scale_bump > 1.0:
            self.scale_bump -= delta_time * 4.0
            if self.scale_bump < 1.0:
                self.scale_bump = 1.0

    def draw(self, ctx, ui_box_program, text_program, font_renderer, screen_w, screen_h, global_time, textures_dict):
        if self.timer <= 0:
            return

        if self.coin_texture is None and "tex_piece" in textures_dict:
            self.coin_texture = textures_dict["tex_piece"]

        # 1. --- RENDU DE L'ICNE DE LA PICE ---
        icon_size = 32.0 * self.scale_bump
        icon_x = screen_w - 180
        icon_y = screen_h - 55

        icon_y += math.sin(global_time * 5.0) * 3.0

        # Coordonnes UV 2D classiques (Y allant de 0 en bas  1 en haut)
        icon_vertices = np.array([
            icon_x, icon_y, 0.0, 0.0,
            icon_x + icon_size, icon_y, 1.0, 0.0,
            icon_x, icon_y + icon_size, 0.0, 1.0,
            icon_x, icon_y + icon_size, 0.0, 1.0,
            icon_x + icon_size, icon_y, 1.0, 0.0,
            icon_x + icon_size, icon_y + icon_size, 1.0, 1.0
        ], dtype='f4')

        vbo = ctx.buffer(icon_vertices.tobytes())
        try:
            vao = ctx.vertex_array(ui_box_program, [
                (vbo, '2f 2f', 'in_vert', 'in_uv')
            ])

            proj2d = pyrr.matrix44.create_orthogonal_projection(0, screen_w, 0, screen_h, -1, 1, dtype='f4')
            ui_box_program['u_proj2d'].write(proj2d)
            
            ui_box_program['u_box_pos'].value = (icon_x, icon_y)
            ui_box_program['u_box_size'].value = (icon_size, icon_size)
            
            # On active le mode icne brute pour contourner le 9-slice et l'inversion Y en trop !
            ui_box_program['u_is_icon'].value = True 

            if self.coin_texture:
                self.coin_texture.use(location=0)
                ui_box_program['u_texture'].value = 0

            ctx.disable(moderngl.DEPTH_TEST)
            vao.render()

            # 2. --- RENDU DU TEXTE NUMRIQUE ---
            text_x = icon_x + icon_size + 12
            text_y = icon_y + (icon_size * 0.1)
            
            text_string = f"{{yellow}}x{int(self.display_value)}"

            font_renderer.render_string(
                program=text_program,
                text=text_string,
                x=text_x,
                y=text_y,
                screen_width=screen_w,
                screen_height=screen_h,
                scale=2.5 * self.scale_bump,
                time=global_time,
                typewriter_progress=999
            )
            ctx.enable(moderngl.DEPTH_TEST)

        finally:
            vbo.release()
            vao.release()

# Instance unique
coin_hud = CoinHUD()