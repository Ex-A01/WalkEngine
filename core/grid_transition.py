import math
import numpy as np
import pyrr
import moderngl

class GridTransition:
    """
    Systme de transition rtro PS1 original : 
    L'cran se spare en une grille de tuiles qui se retournent horizontalement (card flip) 
    pour rvler du noir, reste noir un moment, puis se retournent dans l'autre sens.
    """
    def __init__(self, cols=12, rows=8):
        self.cols = cols
        self.rows = rows
        self.state = "INACTIVE" # INACTIVE, FLIPPING_IN, BLACK, FLIPPING_OUT
        self.timer = 0.0
        self.tile_flip_duration = 0.25 # Dure de retournement d'une seule tuile
        self.wave_speed = 0.05 # Dlai entre le dclenchement de chaque tuile adjacente
        
        # --- PAUSE POUR LE CAMERA LATCH ---
        self.black_screen_duration = 0.8 # L'cran reste fig dans le noir pendant 0.8 seconde
        self.black_screen_timer = 0.0
        
        self.target_scene = None
        self.target_spawn_pos = None
        
        # Gestion optionnelle du chargement de fichier save.json
        self.is_save_load = False
        self.save_slot_name = None
        
        self.vbo = None
        self.vao = None
        self.has_loaded = False # Flag pour excuter le chargement une seule fois

    def start(self, target_scene, target_spawn_pos, is_save_load=False, slot_name=None):
        """Dclenche la transition vers un nouveau niveau ou une sauvegarde"""
        if self.state != "INACTIVE":
            return
        self.state = "FLIPPING_IN"
        self.timer = 0.0
        self.black_screen_timer = 0.0
        self.target_scene = target_scene
        self.target_spawn_pos = target_spawn_pos
        self.is_save_load = is_save_load
        self.save_slot_name = slot_name
        self.has_loaded = False

    def update(self, delta_time, engine):
        if self.state == "INACTIVE":
            return

        # Phase 1 & Phase 3 : Incrmentation du temps des retournements de tuiles
        if self.state != "BLACK":
            self.timer += delta_time

        # Vrification si toutes les tuiles ont fini de se retourner vers le noir
        if self.state == "FLIPPING_IN":
            all_black = True
            for r in range(self.rows):
                for c in range(self.cols):
                    delay = (c + r) * self.wave_speed
                    local_time = self.timer - delay
                    if local_time < self.tile_flip_duration:
                        all_black = False
                        break
                
            if all_black:
                self.state = "BLACK"
                self.black_screen_timer = 0.0
                self.has_loaded = False

        # Phase 2 : Pendant l'tat noir complet : On attend et on effectue le chargement lourd
        elif self.state == "BLACK":
            self.black_screen_timer += delta_time
            
            # Ds qu'on entre dans le noir, on effectue l'opration de chargement une seule fois
            if not self.has_loaded:
                self.has_loaded = True
                
                if self.is_save_load:
                    # Traitement de la sauvegarde interne via la mthode brute d'engine
                    if hasattr(engine, "_execute_silent_load_game"):
                        engine._execute_silent_load_game(self.save_slot_name)
                    self.is_save_load = False
                else:
                    # Transition de porte classique entre niveaux
                    if self.target_scene:
                        engine.load_world(self.target_scene)
                    if self.target_spawn_pos:
                        engine.player_pos = list(self.target_spawn_pos)
                
                # On dtermine immdiatement si la nouvelle zone de spawn force un comportement de camra
                # pour l'appliquer et le synchroniser de faon invisible pendant l'cran noir
                for trigger in engine.triggers:
                    if trigger.check_collision(engine.player_pos):
                        trigger.is_player_inside = True
                        cam_type = trigger.camera_settings.get("type", "follow")
                        if cam_type == "fixed":
                            cam_pos = trigger.camera_settings.get("position", [5.0, 6.0, -12.0])
                            engine.camera_fixed_behavior.fixed_pos = pyrr.Vector3(cam_pos)
                            engine.camera_go.change_behavior(engine.camera_fixed_behavior)
                            engine.active_camera_mode = f"Fixe ({trigger.name})"
                        else:
                            engine.camera_go.change_behavior(engine.camera_follow_behavior)
                            engine.active_camera_mode = "Suivi (Exterieur)"
                        break
                
                # On force la camra  se synchroniser INSTANTANMENT (delta_time = 999.0)
                # sur sa position cible finale (fixe ou follow) pendant que l'cran commence sa pause noire !
                engine.camera_go.update(engine.player_pos, 999.0)
                
                # On nettoie les variables pour ne pas r-excuter le chargement
                self.target_scene = None
                self.target_spawn_pos = None

            # Si le temps minimum d'immersion dans le noir est coul, on ouvre la grille
            if self.black_screen_timer >= self.black_screen_duration:
                self.state = "FLIPPING_OUT"
                self.timer = 0.0

        # Vrification si toutes les tuiles ont fini de s'ouvrir sur la nouvelle scne
        elif self.state == "FLIPPING_OUT":
            all_open = True
            for r in range(self.rows):
                for c in range(self.cols):
                    delay = (c + r) * self.wave_speed
                    local_time = self.timer - delay
                    if local_time < self.tile_flip_duration:
                        all_open = False
                        break
            
            if all_open:
                self.state = "INACTIVE"
                self.save_slot_name = None

    def draw(self, ctx, ui_box_program, screen_w, screen_h):
        if self.state == "INACTIVE":
            return

        cell_w = screen_w / self.cols
        cell_h = screen_h / self.rows

        vertices = []

        # Gnration dynamique des coordonnes des quads de la grille
        for r in range(self.rows):
            for c in range(self.cols):
                delay = (c + r) * self.wave_speed
                local_time = self.timer - delay

                # Calcul de l'chelle horizontale (card flip)
                scale = 0.0
                if self.state == "FLIPPING_IN":
                    if local_time < 0:
                        scale = 0.0
                    elif local_time > self.tile_flip_duration:
                        scale = 1.0
                    else:
                        t = local_time / self.tile_flip_duration
                        scale = math.sin(t * math.pi / 2.0)
                elif self.state == "BLACK":
                    scale = 1.0
                elif self.state == "FLIPPING_OUT":
                    if local_time < 0:
                        scale = 1.0
                    elif local_time > self.tile_flip_duration:
                        scale = 0.0
                    else:
                        t = local_time / self.tile_flip_duration
                        scale = 1.0 - math.sin(t * math.pi / 2.0)

                if scale <= 0.0:
                    continue

                # Calcul des coordonnes de la tuile avec effet de pivot central horizontal
                cx = c * cell_w + cell_w / 2.0
                cy = r * cell_h + cell_h / 2.0
                hw = (cell_w / 2.0) * scale
                hh = cell_h / 2.0

                x1, y1 = cx - hw, cy - hh
                x2, y2 = cx + hw, cy + hh

                # Coordonnes UV fictives pour le shader
                vertices.extend([
                    x1, y1, 0.0, 0.0,
                    x2, y1, 1.0, 0.0,
                    x1, y2, 0.0, 1.0,
                    x1, y2, 0.0, 1.0,
                    x2, y1, 1.0, 0.0,
                    x2, y2, 1.0, 1.0
                ])

        if not vertices:
            return

        # Rendu efficace via un buffer dynamique phmre
        vertices_arr = np.array(vertices, dtype='f4')
        self.vbo = ctx.buffer(vertices_arr.tobytes())
        self.vao = ctx.vertex_array(ui_box_program, [
            (self.vbo, '2f 2f', 'in_vert', 'in_uv')
        ])

        # Configuration du shader pour dessiner de la couleur unie noire
        proj2d = pyrr.matrix44.create_orthogonal_projection(0, screen_w, 0, screen_h, -1, 1, dtype='f4')
        ui_box_program['u_proj2d'].write(proj2d)
        ui_box_program['u_use_solid_color'].value = True
        ui_box_program['u_solid_color'].value = (0.05, 0.03, 0.08, 1.0) # Violet ultra-sombre rtro

        ctx.disable(moderngl.DEPTH_TEST)
        self.vao.render()
        ctx.enable(moderngl.DEPTH_TEST)

        # Dsactivation du mode couleur unie pour ne pas casser le reste de l'UI
        ui_box_program['u_use_solid_color'].value = False

        # Libration propre de la mmoire OpenGL
        self.vao.release()
        self.vbo.release()