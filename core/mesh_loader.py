import os
import numpy as np
import moderngl
import pywavefront

class MeshLoader:
    def __init__(self, ctx: moderngl.Context, program: moderngl.Program):
        """
        Gre le chargement et la gnration de gomtries pour le GPU.
        """
        self.ctx = ctx
        self.program = program
        self.meshes = {}  # Cache pour éviter de recharger plusieurs fois le même maillage

    def load_ps1_mesh(self, file_path: str, default_color=(1.0, 1.0, 1.0)):
        """
        Charge un modle .obj ou gnre un sol plat de secours si le fichier est absent.
        Format de sommets cible : Position (3f), Couleur (3f), UV0 (2f), UV1 (2f), UV2 (2f).
        """
        if file_path in self.meshes:
            return self.meshes[file_path][0]

        if not file_path or not os.path.exists(file_path):
            # Fallback : Gnre un grand sol plat subdivis si l'asset .obj n'existe pas encore
            return self.create_fallback_plane_vao()

        try:
            scene = pywavefront.Wavefront(
                file_path, 
                collect_faces=True, 
                create_materials=True,
                strict=False 
            )
            if not scene.materials:
                return self.create_fallback_plane_vao()

            material = list(scene.materials.values())[0]
            raw_vertices = material.vertices
            vertex_format = material.vertex_format
            
            format_size = sum(int(c) for c in vertex_format if c.isdigit())
            num_vertices = len(raw_vertices) // format_size

            interleaved_data = np.zeros(num_vertices * 12, dtype='f4')

            idx = 0
            for i in range(num_vertices):
                read_offset = i * format_size
                
                # Valeurs par dfaut scurises
                pos = [0.0, 0.0, 0.0]
                v_color = list(default_color)
                uv0 = [0.0, 0.0]

                # --- PARSING DYNAMIQUE ET INTELLIGENT ---
                # On dcoupe le format (ex: "N3F_T2F_V3F" devient ["N3F", "T2F", "V3F"])
                elements = vertex_format.split('_')
                current_offset = read_offset

                for elem in elements:
                    if elem == "V3F": # Positions (3 floats)
                        pos = raw_vertices[current_offset : current_offset + 3]
                        current_offset += 3
                    elif elem == "C3F": # Couleurs par vertex exportes de Blender (3 floats)
                        v_color = raw_vertices[current_offset : current_offset + 3]
                        current_offset += 3
                    elif elem == "T2F": # Coordonnes de texture UV0 (2 floats)
                        uv0 = raw_vertices[current_offset : current_offset + 2]
                        current_offset += 2
                    elif elem == "N3F": # Normales (3 floats) - On a la connaissance mais on les ignore poliment pour notre style PS1
                        current_offset += 3

                # --- CRITURE STRICTE ET ALIGNE POUR NOTRE SHADER ---
                # Layout cible : in_vert(3f) in_color(3f) in_uv0(2f) in_uv1(2f) in_uv2(2f)
                
                # 1. Position
                interleaved_data[idx : idx + 3] = pos
                # 2. Couleur (Utilise celle de Blender si C3F existe, sinon la couleur par dfaut)
                interleaved_data[idx + 3 : idx + 6] = v_color
                # 3. UV0 (Texture de base)
                interleaved_data[idx + 6 : idx + 8] = uv0
                # 4. UV1 (Lightmap par dfaut  0)
                interleaved_data[idx + 8 : idx + 10] = [0.0, 0.0]
                # 5. UV2 (Texture secondaire par dfaut  0)
                interleaved_data[idx + 10 : idx + 12] = [0.0, 0.0]
                
                idx += 12

            vbo = self.ctx.buffer(interleaved_data.tobytes())
            vao = self.ctx.vertex_array(
                self.program,
                [(vbo, '3f 3f 2f 2f 2f', 'in_vert', 'in_color', 'in_uv0', 'in_uv1', 'in_uv2')]
            )
            self.meshes[file_path] = (vao, vbo)
            return vao
        except Exception:
            return self.create_fallback_plane_vao()

    def create_quad_vao(self) -> moderngl.VertexArray:
        """
        Gnre un plan vertical 2D parfait pour les Billboards (Sprites faisant face  la camra).
        """
        vertices = np.array([
            # Position (3f)     Couleur (3f)      UV0 (2f)   UV1 (2f)   UV2 (2f)
            -0.5, 0.0, 0.0,     1.0, 1.0, 1.0,    0.0, 0.0,  0.0, 0.0,  0.0, 0.0,
             0.5, 0.0, 0.0,     1.0, 1.0, 1.0,    1.0, 0.0,  0.0, 0.0,  0.0, 0.0,
            -0.5, 1.0, 0.0,     1.0, 1.0, 1.0,    0.0, 1.0,  0.0, 0.0,  0.0, 0.0,
            
            -0.5, 1.0, 0.0,     1.0, 1.0, 1.0,    0.0, 1.0,  0.0, 0.0,  0.0, 0.0,
             0.5, 0.0, 0.0,     1.0, 1.0, 1.0,    1.0, 0.0,  0.0, 0.0,  0.0, 0.0,
             0.5, 1.0, 0.0,     1.0, 1.0, 1.0,    1.0, 1.0,  0.0, 0.0,  0.0, 0.0,
        ], dtype='f4')
        
        vbo = self.ctx.buffer(vertices.tobytes())
        return self.ctx.vertex_array(
            self.program,
            [(vbo, '3f 3f 2f 2f 2f', 'in_vert', 'in_color', 'in_uv0', 'in_uv1', 'in_uv2')]
        )

    def create_fallback_plane_vao(self) -> moderngl.VertexArray:
        """
        Gnre une grille au sol par dfaut si aucun maillage n'est fourni.
        """
        size = 20.0
        vertices = np.array([
            # Position          Couleur           UV0 (Rpt pour l'effet carrelage)
            -size, 0.0, -size,  0.8, 0.8, 0.8,    0.0,  size,   0.0, 0.0, 0.0, 0.0,
             size, 0.0, -size,  0.8, 0.8, 0.8,    size, size,   0.0, 0.0, 0.0, 0.0,
            -size, 0.0,  size,  0.8, 0.8, 0.8,    0.0,  0.0,    0.0, 0.0, 0.0, 0.0,
            
            -size, 0.0,  size,  0.8, 0.8, 0.8,    0.0,  0.0,    0.0, 0.0, 0.0, 0.0,
             size, 0.0, -size,  0.8, 0.8, 0.8,    size, size,   0.0, 0.0, 0.0, 0.0,
             size, 0.0,  size,  0.8, 0.8, 0.8,    size, 0.0,    0.0, 0.0, 0.0, 0.0,
        ], dtype='f4')
        
        vbo = self.ctx.buffer(vertices.tobytes())
        return self.ctx.vertex_array(
            self.program,
            [(vbo, '3f 3f 2f 2f 2f', 'in_vert', 'in_color', 'in_uv0', 'in_uv1', 'in_uv2')]
        )

    def create_wireframe_cube_vao(self) -> moderngl.VertexArray:
        """
        Gnre les lignes d'un cube 3D parfait de 1x1x1 unit centr en (0,0,0).
        Idal pour dessiner les Bounding Boxes et les Trigger Boxes.
        """
        # Les 8 coins du cube
        # Layout attendu par le shader: 3f (pos), 3f (color), 2f, 2f, 2f (UVs inutiliss ici)
        # On utilise des lignes (GL_LINES), chaque paire de sommets forme une arte.
        vertices = np.array([
            # Artes du bas
            -0.5, -0.5, -0.5,  0.0, 1.0, 0.0,  0,0, 0,0, 0,0,   0.5, -0.5, -0.5,  0.0, 1.0, 0.0,  0,0, 0,0, 0,0,
             0.5, -0.5, -0.5,  0.0, 1.0, 0.0,  0,0, 0,0, 0,0,   0.5, -0.5,  0.5,  0.0, 1.0, 0.0,  0,0, 0,0, 0,0,
             0.5, -0.5,  0.5,  0.0, 1.0, 0.0,  0,0, 0,0, 0,0,  -0.5, -0.5,  0.5,  0.0, 1.0, 0.0,  0,0, 0,0, 0,0,
            -0.5, -0.5,  0.5,  0.0, 1.0, 0.0,  0,0, 0,0, 0,0,  -0.5, -0.5, -0.5,  0.0, 1.0, 0.0,  0,0, 0,0, 0,0,
            
            # Artes du haut
            -0.5,  0.5, -0.5,  0.0, 1.0, 0.0,  0,0, 0,0, 0,0,   0.5,  0.5, -0.5,  0.0, 1.0, 0.0,  0,0, 0,0, 0,0,
             0.5,  0.5, -0.5,  0.0, 1.0, 0.0,  0,0, 0,0, 0,0,   0.5,  0.5,  0.5,  0.0, 1.0, 0.0,  0,0, 0,0, 0,0,
             0.5,  0.5,  0.5,  0.0, 1.0, 0.0,  0,0, 0,0, 0,0,  -0.5,  0.5,  0.5,  0.0, 1.0, 0.0,  0,0, 0,0, 0,0,
            -0.5,  0.5,  0.5,  0.0, 1.0, 0.0,  0,0, 0,0, 0,0,  -0.5,  0.5, -0.5,  0.0, 1.0, 0.0,  0,0, 0,0, 0,0,
            
            # Artes verticales
            -0.5, -0.5, -0.5,  0.0, 1.0, 0.0,  0,0, 0,0, 0,0,  -0.5,  0.5, -0.5,  0.0, 1.0, 0.0,  0,0, 0,0, 0,0,
             0.5, -0.5, -0.5,  0.0, 1.0, 0.0,  0,0, 0,0, 0,0,   0.5,  0.5, -0.5,  0.0, 1.0, 0.0,  0,0, 0,0, 0,0,
             0.5, -0.5,  0.5,  0.0, 1.0, 0.0,  0,0, 0,0, 0,0,   0.5,  0.5,  0.5,  0.0, 1.0, 0.0,  0,0, 0,0, 0,0,
            -0.5, -0.5,  0.5,  0.0, 1.0, 0.0,  0,0, 0,0, 0,0,  -0.5,  0.5,  0.5,  0.0, 1.0, 0.0,  0,0, 0,0, 0,0,
        ], dtype='f4')
        
        vbo = self.ctx.buffer(vertices.tobytes())
        return self.ctx.vertex_array(
            self.program,
            [(vbo, '3f 3f 2f 2f 2f', 'in_vert', 'in_color', 'in_uv0', 'in_uv1', 'in_uv2')]
        )

    def create_axis_debug_vao(self) -> moderngl.VertexArray:
        """
        Gnre un repre d'axes XYZ colors de 3 units de long centr en (0,0,0).
        Rouge = X, Vert = Y (Up), Bleu = Z.
        Layout attendu : Position (3f), Couleur (3f), UVs (3x2f inutiliss ici)
        """
        # Format d'un sommet : X, Y, Z,  R, G, B,  u0,v0, u1,v1, u2,v2
        vertices = np.array([
            # --- AXE X : ROUGE --- (De 0  3 sur l'axe X)
            0.0, 0.0, 0.0,  1.0, 0.0, 0.0,  0.0,0.0, 0.0,0.0, 0.0,0.0,
            3.0, 0.0, 0.0,  1.0, 0.0, 0.0,  0.0,0.0, 0.0,0.0, 0.0,0.0,

            # --- AXE Y : VERT (UP) --- (De 0  3 sur l'axe Y)
            0.0, 0.0, 0.0,  0.0, 1.0, 0.0,  0.0,0.0, 0.0,0.0, 0.0,0.0,
            0.0, 3.0, 0.0,  0.0, 1.0, 0.0,  0.0,0.0, 0.0,0.0, 0.0,0.0,

            # --- AXE Z : BLEU --- (De 0  3 sur l'axe Z)
            0.0, 0.0, 0.0,  0.0, 0.0, 1.0,  0.0,0.0, 0.0,0.0, 0.0,0.0,
            0.0, 0.0, 3.0,  0.0, 0.0, 1.0,  0.0,0.0, 0.0,0.0, 0.0,0.0,
        ], dtype='f4')

        vbo = self.ctx.buffer(vertices.tobytes())
        return self.ctx.vertex_array(
            self.program,
            [(vbo, '3f 3f 2f 2f 2f', 'in_vert', 'in_color', 'in_uv0', 'in_uv1', 'in_uv2')]
        )

    def unload_unused_meshes(self, keep_paths: set):
        """Libère de la mémoire GPU les maillages obsolètes (VAO & VBO)"""
        keep_normalized = {os.path.normpath(p) for p in keep_paths}
        
        to_delete = []
        for path in list(self.meshes.keys()):
            norm_p = os.path.normpath(path)
            if norm_p not in keep_normalized:
                to_delete.append(path)
                
        for path in to_delete:
            vao, vbo = self.meshes.pop(path)
            try:
                vao.release()
                vbo.release()
            except Exception as e:
                print(f"[DEBUG] Erreur lors de la libération du maillage '{path}': {e}")
        
        if to_delete:
            print(f"[MEMORY] {len(to_delete)} maillage(s) obsolète(s) libéré(s) de la VRAM.")