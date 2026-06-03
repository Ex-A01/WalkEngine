import os
import moderngl
from PIL import Image

class TextureLoader:
    def __init__(self, ctx: moderngl.Context):
        """
        Gre le chargement, la configuration et la mise en cache des textures.
        ctx : Le contexte ModernGL du moteur
        """
        self.ctx = ctx
        self.textures = {} # Cache pour viter de recharger plusieurs fois la mme image

    def load_texture(self, file_path: str, is_compressed=False) -> moderngl.Texture:
        """
        Charge une texture depuis le disque. Dtecte automatiquement s'il s'agit 
        d'un format classique ou d'un format compress natif.
        """
        if file_path in self.textures:
            return self.textures[file_path]

        if not os.path.exists(file_path):
            raise FileNotFoundError(f"L'asset texture est introuvable : {file_path}")

        if is_compressed:
            with open(file_path, "rb") as f:
                binary_data = f.read()
            texture = self._load_raw_compressed(binary_data)
        else:
            texture = self._load_standard_image(file_path)

        # --- REGLAGES ESSENTIELS RENDU PS1 ---
        # NEAREST = Pas d'anti-aliasing sur la texture (effet rtro)
        texture.filter = (moderngl.NEAREST, moderngl.NEAREST)
        
        # Gestion de la rptition
        texture.repeat_x = False
        texture.repeat_y = False

        self.textures[file_path] = texture
        return texture

    def unload_unused_textures(self, keep_paths: set):
        """
        Libre de la mmoire de la carte graphique toutes les textures OpenGL
        qui ne font pas partie du jeu de textures globales  conserver.
        """
        # Normalisation des chemins pour viter les bugs de slashs entre OS
        keep_normalized = {os.path.normpath(p) for p in keep_paths}
        
        to_delete = []
        for path, texture in list(self.textures.items()):
            norm_p = os.path.normpath(path)
            if norm_p not in keep_normalized:
                to_delete.append(path)
                
        # Libration des buffers OpenGL et suppression du dictionnaire de cache
        for path in to_delete:
            tex = self.textures.pop(path)
            try:
                tex.release()
            except Exception as e:
                print(f"[DEBUG] Erreur lors de la libration de la texture '{path}': {e}")
        
        if to_delete:
            print(f"[MEMORY] {len(to_delete)} texture(s) obsolte(s) libre(s) de la VRAM.")

    def _load_standard_image(self, file_path: str) -> moderngl.Texture:
        """Charge une image via Pillow et l'envoie dcode au GPU"""
        img = Image.open(file_path)
        img = img.transpose(Image.FLIP_TOP_BOTTOM)

        if img.mode != 'RGBA':
            img = img.convert('RGBA')

        texture_data = img.tobytes()
        texture = self.ctx.texture(size=img.size, components=4, data=texture_data)
        texture.original_size = img.size
        return texture

    def _load_raw_compressed(self, binary_data: bytes) -> moderngl.Texture:
        raise NotImplementedError("Le parsing des conteneurs de textures compresses matrielles sera cod ici.")