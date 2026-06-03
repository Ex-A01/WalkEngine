import pyrr

class TriggerBox:
    def __init__(self, name, position, scale, camera_settings, level_settings=None):
        """
        name : Nom de la zone
        position : Centre de la bote [X, Y, Z]
        scale : Taille de la bote [X, Y, Z]
        camera_settings : Rglages de la camra pour cette zone
        level_settings : Rglages d'inter-connectivit des niveaux (target_scene, target_spawn_pos)
        """
        self.name = name
        self.position = pyrr.Vector3(position)
        self.scale = pyrr.Vector3(scale)
        self.camera_settings = camera_settings
        self.level_settings = level_settings if level_settings else {}
        self.is_player_inside = False

    def check_collision(self, player_pos) -> bool:
        """Vrifie si le point du joueur est  l'intrieur de la bote AABB 3D"""
        p = player_pos
        c = self.position
        s = self.scale / 2.0

        inside = (
            (c.x - s.x) <= p[0] <= (c.x + s.x) and
            (c.y - s.y) <= p[1] <= (c.y + s.y) and
            (c.z - s.z) <= p[2] <= (c.z + s.z)
        )
        
        return inside