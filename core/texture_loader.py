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
            # --- CODE CHEMIN RETRO / COMPRESS (Futur ETC1/DXT) ---
            # Pour charger du binaire compress, on lit le fichier brut
            with open(file_path, "rb") as f:
                binary_data = f.read()
            
            # Exemple pour du DXT1/ETC (Il faudra passer la taille et le format interne GPU)
            # Pour l'instant, on lve une erreur ou on prpare la structure :
            texture = self._load_raw_compressed(binary_data)
        else:
            # --- CODE CHEMIN CLASSIQUE (PNG, TGA, BMP) ---
            texture = self._load_standard_image(file_path)

        # --- REGLAGES ESSENTIELS RENDU PS1 ---
        # NEAREST = Pas d'anti-aliasing sur la texture. On veut voir les pixels bruts (effet Petscop) !
        texture.filter = (moderngl.NEAREST, moderngl.NEAREST)
        
        # Gestion de la rptition (CLAMP_TO_EDGE vite les lignes bizarres sur les bords des sprites/billboards)
        texture.repeat_x = False
        texture.repeat_y = False

        self.textures[file_path] = texture
        return texture

    def _load_standard_image(self, file_path: str) -> moderngl.Texture:
        """Charge une image via Pillow et l'envoie dcode au GPU"""
        img = Image.open(file_path)
        
        img = img.transpose(Image.FLIP_TOP_BOTTOM)

        # Forcer la conversion en RGBA pour s'assurer que l'Alpha (Transparence) est gr
        # Notre Fragment Shader utilise l'alpha clipping (discard si alpha < 0.5)
        if img.mode != 'RGBA':
            img = img.convert('RGBA')

        # ModernGL a besoin des donnes sous forme de bytes bruts
        texture_data = img.tobytes()
        
        # Cration de la texture OpenGL
        texture = self.ctx.texture(size=img.size, components=4, data=texture_data)
        texture.original_size = img.size
        return texture

    def _load_raw_compressed(self, binary_data: bytes) -> moderngl.Texture:
        """
        Futur emplacement pour vos fichiers ETC1 / ETC1A / DDS (DXT)
        Ici, on passera par des extensions ou les formats internes de ModernGL
        """
        # Exemple de structure cible (dpendra du header de votre fichier de texture compress)
        # return self.ctx.texture(size=(256, 256), components=4, data=binary_data, internal_format=...)
        raise NotImplementedError("Le parsing des conteneurs de textures compresses matrielles sera cod ici.")