import numpy as np
import pyrr
import math

class PopupStyle:
    def __init__(self, texture_path, corner_size=8, padding=16, scale=3.0, x=50, y=50, max_width=1200):
        self.texture_path = texture_path
        self.corner_size = corner_size  
        self.padding = padding          
        self.scale = scale              
        self.x = x                      
        self.y = y                      
        self.max_width = max_width      
        self.width = 0
        self.height = 0

class DialogPopup:
    def __init__(self, ctx, texture_loader, text, style: PopupStyle, font_renderer):
        self.ctx = ctx
        self.text = text
        self.style = style
        self.texture = texture_loader.load_texture(style.texture_path)
        
        self.timer = 0.0
        self.chars_per_second = 60.0
        self.is_finished = False
        
        self._calculate_dynamic_size(font_renderer)

    def _calculate_dynamic_size(self, font_renderer):
        lines = self.text.split('\n')
        max_chars_line = 0
        for line in lines:
            clean_line = ""
            inside_tag = False
            for char in line:
                if char == '{': inside_tag = True; continue
                if char == '}': inside_tag = False; continue
                if not inside_tag: clean_line += char
            if len(clean_line) > max_chars_line:
                max_chars_line = len(clean_line)

        char_w = font_renderer.glyph_width * self.style.scale * 0.75  
        char_h = font_renderer.glyph_height * self.style.scale
        
        text_width = max_chars_line * char_w
        self.style.width = max(text_width + (self.style.padding * 2), self.style.corner_size * self.style.scale * 2.5)
        
        if self.style.width > self.style.max_width:
            self.style.width = self.style.max_width
            
        text_height = len(lines) * char_h
        if len(lines) > 1:
            text_height = len(lines) * (char_h * 1.1)
            
        self.style.height = text_height + (self.style.padding * 2)
        min_box_height = self.style.corner_size * self.style.scale * 2.0
        if self.style.height < min_box_height:
            self.style.height = min_box_height

    def update(self, delta_time):
        self.timer += delta_time
        clean_text_len = len(self.text.replace('{', '').replace('}', ''))
        if int(self.timer * self.chars_per_second) >= clean_text_len:
            self.is_finished = True

    def draw(self, ui_box_program, text_program, font_renderer, screen_w, screen_h, global_time):
        # --- 1. RENDU DU RECTANGLE DE FOND (QUAD UNIQUE DE TOUTE LA BOTE) ---
        x0, x1 = self.style.x, self.style.x + self.style.width
        y0, y1 = self.style.y, self.style.y + self.style.height
        
        # Un simple rectangle de 2 triangles couvrant toute la surface
        box_vertices = np.array([
            x0, y0, 0.0, 0.0,
            x1, y0, 1.0, 0.0,
            x0, y1, 0.0, 1.0,
            x0, y1, 0.0, 1.0,
            x1, y0, 1.0, 0.0,
            x1, y1, 1.0, 1.0
        ], dtype='f4')
        
        vbo = self.ctx.buffer(box_vertices.tobytes())
        
        try:
            vao = self.ctx.vertex_array(ui_box_program, [
                (vbo, '2f 2f', 'in_vert', 'in_uv')
            ])
            
            # Calcul de la matrice cran pour le fond
            proj2d = pyrr.matrix44.create_orthogonal_projection(0, screen_w, 0, screen_h, -1, 1, dtype='f4')
            ui_box_program['u_proj2d'].write(proj2d)
            
            # Envoi des paramtres uniformes pour le calcul mathmatique des fragments
            ui_box_program['u_box_pos'].value = (self.style.x, self.style.y)
            ui_box_program['u_box_size'].value = (self.style.width, self.style.height)
            ui_box_program['u_corner_size'].value = float(self.style.corner_size)
            ui_box_program['u_scale'].value = float(self.style.scale)
            ui_box_program['u_is_icon'].value = False
            
            self.texture.use(location=0)
            ui_box_program['u_texture'].value = 0
            
            self.ctx.disable(self.ctx.DEPTH_TEST)
            vao.render()
            
            # --- 2. RENDU DU TEXTE PAR-DESSUS ---
            text_x = self.style.x + self.style.padding
            text_y = self.style.y + self.style.height - self.style.padding - (font_renderer.glyph_height * self.style.scale)
            visible_chars = int(self.timer * self.chars_per_second)
            
            font_renderer.render_string(
                program=text_program,
                text=self.text,
                x=text_x,
                y=text_y,
                screen_width=screen_w,
                screen_height=screen_h,
                scale=self.style.scale,
                time=global_time,
                typewriter_progress=visible_chars
            )
            
            self.ctx.enable(self.ctx.DEPTH_TEST)
            
        finally:
            vbo.release()
            vao.release()