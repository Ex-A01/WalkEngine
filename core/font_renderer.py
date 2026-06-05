import numpy as np
import pyrr
import re
import math
import moderngl

class FontRenderer:
    def __init__(self, ctx, texture_loader, font_texture_path, glyph_width=8, glyph_height=16, cols=32, rows=8):
        """
        Gre le parsing et le rendu de texte rtro avec dcalage de ligne d'atlas.
        """
        self.ctx = ctx
        self.glyph_width = glyph_width
        self.glyph_height = glyph_height
        self.cols = cols
        self.rows = rows
        
        # Chargement via ton texture_loader du projet
        self.texture = texture_loader.load_texture(font_texture_path)
        
        # Notre map commence exactement au premier caractre de la DEUXIME ligne (l'espace)
        # Chaque ligne fait prcisment 32 caractres de large.
        self.ascii_map = (
            " !\"#$%&'()*+,-./0123456789:;<=>?"  # Ligne 1 de l'atlas (ASCII 32  63)
            "@ABCDEFGHIJKLMNOPQRSTUVWXYZ[\\]^_"  # Ligne 2 de l'atlas (ASCII 64  95)
            "`abcdefghijklmnopqrstuvwxyz{|}~"   # Ligne 3 de l'atlas (ASCII 96 et +)
        )
        
        # Ajout du reste des lignes de ton image pour supporter les caractres accentus (Lignes 4, 5, 6, 7)
        # Note : Si tu tapes un '', '', etc., ils seront ainsi parfaitement aligns !
        self.ascii_map += (
            "P"  # Ligne 4
            ""  # Ligne 5
            ""  # Ligne 6
            " "        # Ligne 7
        )
        
        self.palette = {
            "white": (1.0, 1.0, 1.0),
            "red": (1.0, 0.2, 0.2),
            "green": (0.2, 1.0, 0.2),
            "blue": (0.3, 0.5, 1.0),
            "yellow": (1.0, 1.0, 0.0),
        }

    def _get_glyph_uv(self, char):
        idx = self.ascii_map.find(char)
        if idx == -1:
            idx = self.ascii_map.find(' ') # Fallback
            
        # --- CORRECTION DU MAPPING ---
        # Vu que la ligne 0 de l'image contient les codes de contrle (040506...),
        # la ligne "Espace" de notre ascii_map correspond  la ligne 1 de l'image.
        col = idx % self.cols
        row = (idx // self.cols) + 1  # Le '+ 1' saute la premire ligne de debug !
        
        # Calcul des UVs (0.0  1.0)
        u0 = col / self.cols
        v0 = 1.0 - ((row + 1) / self.rows)  # Flip Y pour correspondre au texture_loader
        u1 = (col + 1) / self.cols
        v1 = 1.0 - (row / self.rows)
        
        return u0, v0, u1, v1

    def parse_text(self, text):
        pattern = re.compile(r'\{([^}]+)\}')
        parsed_chars = []
        current_color = self.palette["white"]
        current_anim = None
        
        i = 0
        char_index = 0
        while i < len(text):
            if text[i] == '{':
                match = pattern.match(text, i)
                if match:
                    tag = match.group(1)
                    if tag in self.palette:
                        current_color = self.palette[tag]
                    elif tag in ["wave", "shake", "typewriter"] or tag.startswith("anim"):
                        current_anim = tag
                    elif tag == "reset":
                        current_color = self.palette["white"]
                        current_anim = None
                    
                    i += len(match.group(0))
                    continue
            
            parsed_chars.append({
                'char': text[i],
                'color': current_color,
                'anim': current_anim,
                'index': char_index
            })
            char_index += 1
            i += 1
            
        return parsed_chars

    def render_string(self, program, text, x, y, screen_width, screen_height, scale=2.0, time=0.0, typewriter_progress=999):
        parsed = self.parse_text(text)
        
        vertices = []
        current_x = x
        current_y = y
        
        w_on_screen = self.glyph_width * scale
        h_on_screen = self.glyph_height * scale
        
        for char_info in parsed:
            if char_info['index'] > typewriter_progress:
                break
                
            char = char_info['char']
            color = char_info['color']
            anim = char_info['anim']
            
            if char == '\n':
                current_x = x
                current_y -= h_on_screen
                continue
                
            x0 = current_x
            y0 = current_y
            x1 = current_x + w_on_screen
            y1 = current_y + h_on_screen
            
            if anim == "wave":
                offset_y = math.sin(time * 6.0 + char_info['index'] * 0.5) * (2.0 * scale)
                y0 += offset_y
                y1 += offset_y
            elif anim == "shake":
                offset_x = math.sin(time * 40.0 + char_info['index']) * (0.5 * scale)
                offset_y = math.cos(time * 45.0 + char_info['index']) * (0.5 * scale)
                x0 += offset_x; x1 += offset_x
                y0 += offset_y; y1 += offset_y

            u0, v0, u1, v1 = self._get_glyph_uv(char)
            r, g, b = color
            
            letter_vertices = [
                x0, y0, u0, v0, r, g, b,
                x1, y0, u1, v0, r, g, b,
                x0, y1, u0, v1, r, g, b,
                
                x0, y1, u0, v1, r, g, b,
                x1, y0, u1, v0, r, g, b,
                x1, y1, u1, v1, r, g, b,
            ]
            vertices.extend(letter_vertices)
            
            # Espacement horizontal (0.75 ou 0.80 est parfait pour les polices fines 8px)
            current_x += w_on_screen * 0.75
            
        if not vertices:
            return
            
        vbo_data = np.array(vertices, dtype='f4')
        vbo = None
        vao = None
        try:
            vbo = self.ctx.buffer(vbo_data.tobytes())
            vao = self.ctx.vertex_array(program, [
                (vbo, '2f 2f 3f', 'in_vert', 'in_uv', 'in_color')
            ])
            
            proj2d = pyrr.matrix44.create_orthogonal_projection(0, screen_width, 0, screen_height, -1, 1, dtype='f4')
            program['u_proj2d'].write(proj2d)
            
            self.texture.use(location=0)
            program['u_font_texture'].value = 0
            
            self.ctx.disable(moderngl.DEPTH_TEST)
            vao.render()
            self.ctx.enable(moderngl.DEPTH_TEST)
            
        finally:
            if vbo is not None:
                vbo.release()
            if vao is not None:
                vao.release()