import numpy as np
import pyrr
import glfw

class CameraComponent:
    """
    CONCEPT TECHNIQUE : 
    Calcule et stocke uniquement les matrices mathmatiques pour le GPU.
    """
    def __init__(self, width: int, height: int, fov=45.0, near=0.1, far=100.0):
        self.width = width
        self.height = height
        
        # Position et orientation brutes dans l'espace
        self.position = pyrr.Vector3([0.0, 2.0, 5.0])
        self.target = pyrr.Vector3([0.0, 0.0, 0.0])
        self.up = pyrr.Vector3([0.0, 1.0, 0.0])
        
        # Matrice de Projection (La "lentille" de l'appareil photo)
        # Note : Pour l'effet PS1, on utilise une projection Perspective standard
        self.projection = pyrr.matrix44.create_perspective_projection_matrix(
            fov, width / height, near, far, dtype='f4'
        )

    def get_view_matrix(self) -> np.ndarray:
        """Calcule la matrice de vue base sur la position actuelle"""
        return pyrr.matrix44.create_look_at(
            self.position,
            self.target,
            self.up,
            dtype='f4'
        )

    def update_resolution(self, width: int, height: int):
        """ appeler si l'utilisateur redimensionne la fentre"""
        self.width = width
        self.height = height
        # On recalcule la projection pour viter d'tirer l'image
        self.projection = pyrr.matrix44.create_perspective_projection_matrix(
            45.0, width / height, 0.1, 100.0, dtype='f4'
        )


# =========================================================================
# CONCEPT GAMEOBJECT / BEHAVIOR (Les rgles logiques)
# =========================================================================

class BaseCameraBehavior:
    """Classe parente dont hriteront toutes vos rgles de camra"""
    def update(self, camera_tech: CameraComponent, player_pos: list, delta_time: float):
        raise NotImplementedError("Chaque comportement doit implmenter sa mthode update.")


class FollowPlayerBehavior(BaseCameraBehavior):
    """Rgle 1 : Camra classique qui suit le joueur  une certaine distance"""
    def __init__(self, offset=[0.0, 3.0, 6.0]):
        self.offset = pyrr.Vector3(offset)

    def update(self, camera_tech: CameraComponent, player_pos: list, delta_time: float):
        p_pos = pyrr.Vector3(player_pos)
        
        # La camra se place derrire/au-dessus du joueur selon l'offset
        target_cam_pos = p_pos + self.offset
        
        # Interpolation linaire (Lerp) pour un suivi fluide (effet lissage retro)
        # 5.0 est la vitesse de lissage. Plus c'est bas, plus la camra est "lourde"
        camera_tech.position = pyrr.vector.interpolate(camera_tech.position, target_cam_pos, 5.0 * delta_time)
        
        # La camra regarde toujours le joueur
        camera_tech.target = p_pos


class FixedRoomBehavior(BaseCameraBehavior):
    """Rgle 2 : Camra de scurit fixe dans une pice (Style Resident Evil / Petscop)"""
    def __init__(self, room_camera_pos=[5.0, 4.0, 5.0]):
        self.fixed_pos = pyrr.Vector3(room_camera_pos)

    def update(self, camera_tech: CameraComponent, player_pos: list, delta_time: float):
        # La camra ne bouge pas de sa position ancre dans la pice
        camera_tech.position = self.fixed_pos
        
        # Mais elle pivote sur elle-mme pour suivre le joueur des yeux
        camera_tech.target = pyrr.Vector3(player_pos)


class CameraGameObject:
    """
    Le GameObject global. C'est lui qu'on manipule dans le moteur.
    Il possde la technique ET la rgle actuelle.
    """
    def __init__(self, width: int, height: int):
        self.tech = CameraComponent(width, height)
        # Par dfaut, on commence en mode suivi
        self.current_behavior = FollowPlayerBehavior()

    def change_behavior(self, new_behavior: BaseCameraBehavior):
        """Permet de switcher instantanment de rgle (ex: entre dans une maison)"""
        self.current_behavior = new_behavior

    def update(self, player_pos: list, delta_time: float):
        """Met  jour les calculs en fonction de la rgle active"""
        self.current_behavior.update(self.tech, player_pos, delta_time)

    def update_resolution(self, width: int, height: int):
        """Met à jour les dimensions et recalcule la projection"""
        self.tech.update_resolution(width, height)