import glfw
import pyrr
import numpy as np
import math

class InputManager:
    def __init__(self, window):
        self.window = window
        # Modes disponibles : 'camera_relative' (moderne verrouill) ou 'tank' (retro PS1 classique)
        self.control_mode = 'camera_relative'
        
        # Orientation du joueur sur l'axe Y (Y-yaw en radians), essentielle pour le mode Tank
        self.player_yaw = 0.0
        
        # Variables de verrouillage de repre (Latch) pour le mode camra-relatif
        self.keys_held = False
        self.locked_front = None
        self.locked_right = None

    def get_movement_vector(self, camera, delta_time, speed) -> pyrr.Vector3:
        """
        Calcule le vecteur de dplacement en 3D en fonction du mode de contrle choisi.
        Rsout l'effet de dsorientation li aux changements brusques de camras fixes.
        """
        move_dir = pyrr.Vector3([0.0, 0.0, 0.0])
        
        # Dtection des touches physiques (Support AZERTY / QWERTY unifi)
        key_forward = glfw.get_key(self.window, glfw.KEY_W) == glfw.PRESS or glfw.get_key(self.window, glfw.KEY_Z) == glfw.PRESS
        key_backward = glfw.get_key(self.window, glfw.KEY_S) == glfw.PRESS
        key_left = glfw.get_key(self.window, glfw.KEY_A) == glfw.PRESS or glfw.get_key(self.window, glfw.KEY_Q) == glfw.PRESS
        key_right = glfw.get_key(self.window, glfw.KEY_D) == glfw.PRESS

        any_key = key_forward or key_backward or key_left or key_right

        if self.control_mode == 'camera_relative':
            # --- SYSTME DE LATCH (Verrouillage du repre de camra active) ---
            if any_key:
                # Si c'est le premier frame d'appui, on fige les vecteurs directionnels de la camra actuelle
                if not self.keys_held or self.locked_front is None:
                    self.keys_held = True
                    
                    cam_tech = camera.tech
                    # Vecteur de vise de la camra (Cible - Position)
                    front = cam_tech.target - cam_tech.position
                    # On projette sur le plan horizontal XZ pour viter que le joueur s'envole/s'enfonce
                    front_flat = pyrr.Vector3([front.x, 0.0, front.z])
                    
                    if pyrr.vector.length(front_flat) > 0.0:
                        front_flat = pyrr.vector.normalize(front_flat)
                    else:
                        front_flat = pyrr.Vector3([0.0, 0.0, -1.0]) # Valeur de secours si la camra regarde tout droit vers le bas
                    
                    # Le vecteur latral droit est le produit vectoriel entre la vise plate et l'axe vertical mondial Y
                    up = pyrr.Vector3([0.0, 1.0, 0.0])
                    right_flat = pyrr.vector.normalize(pyrr.vector3.cross(front_flat, up))
                    
                    self.locked_front = front_flat
                    self.locked_right = right_flat
            else:
                # Ds que l'utilisateur lche toutes les touches, on libre le verrouillage
                self.keys_held = False
                self.locked_front = None
                self.locked_right = None

            # --- CALCUL DU MOUVEMENT RELATIF VERROUILL ---
            if self.locked_front is not None:
                if key_forward:
                    move_dir += self.locked_front
                if key_backward:
                    move_dir -= self.locked_front
                if key_left:
                    move_dir -= self.locked_right
                if key_right:
                    move_dir += self.locked_right

                # Rotation visuelle du joueur : on oriente son sprite ou son mesh vers sa direction de marche
                if pyrr.vector.length(move_dir) > 0.0:
                    # Calcul de l'angle horizontal par rapport  l'axe Z
                    self.player_yaw = math.atan2(move_dir.x, move_dir.z)

        elif self.control_mode == 'tank':
            # --- MODE TANK (Contrles classiques Resident Evil 1/2/3) ---
            # Q/A et D pivotent le joueur sur lui-mme (modification du yaw)
            # Z/W avance dans sa propre direction, S recule
            rotation_speed = 3.0 # Radians par seconde
            if key_left:
                self.player_yaw += rotation_speed * delta_time
            if key_right:
                self.player_yaw -= rotation_speed * delta_time

            # Vecteur de vise local au joueur (bas sur son yaw actuel)
            facing_dir = pyrr.Vector3([
                math.sin(self.player_yaw),
                0.0,
                math.cos(self.player_yaw)
            ])

            if key_forward:
                move_dir += facing_dir
            if key_backward:
                move_dir -= facing_dir

        # Normalisation du vecteur pour viter d'acclrer anormalement en diagonale
        if pyrr.vector.length(move_dir) > 0.0:
            move_dir = pyrr.vector.normalize(move_dir)

        # On retourne le dcalage physique  appliquer  la position du joueur
        return move_dir * speed * delta_time