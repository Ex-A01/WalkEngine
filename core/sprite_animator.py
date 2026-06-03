class SpriteAnimation:
    def __init__(self, textures, fps=8, loop=True):
        """
        Reprsente une squence d'animation de sprite.
        textures : liste de moderngl.Texture
        fps : vitesse de dfilement en images par seconde
        loop : dfinit si l'animation doit boucler  l'infini
        """
        self.textures = textures
        self.fps = fps
        self.loop = loop
        self.frame_duration = 1.0 / fps if fps > 0 else 1.0


class SpriteAnimator:
    def __init__(self):
        """
        Machine  tats pour grer les animations d'un GameObject.
        """
        self.animations = {}  # Dictionnaire d'animations {nom_etat: SpriteAnimation}
        self.current_state = None
        self.current_frame_index = 0
        self.accumulator = 0.0
        self.is_playing = True

    def add_animation(self, name: str, animation: SpriteAnimation):
        """Enregistre un tat d'animation"""
        self.animations[name] = animation
        if self.current_state is None:
            self.current_state = name

    def set_state(self, name: str):
        """Bascule sur un tat d'animation s'il est diffrent de l'tat actif"""
        if name in self.animations and name != self.current_state:
            self.current_state = name
            self.current_frame_index = 0
            self.accumulator = 0.0

    def update(self, delta_time: float):
        """Met  jour le chronomtre interne et fait progresser l'image active"""
        if not self.is_playing or self.current_state not in self.animations:
            return

        anim = self.animations[self.current_state]
        if len(anim.textures) <= 1:
            self.current_frame_index = 0
            return

        self.accumulator += delta_time
        if self.accumulator >= anim.frame_duration:
            # Calcul du nombre de frames  faire sauter
            frames_to_advance = int(self.accumulator // anim.frame_duration)
            self.accumulator = self.accumulator % anim.frame_duration
            
            if anim.loop:
                self.current_frame_index = (self.current_frame_index + frames_to_advance) % len(anim.textures)
            else:
                self.current_frame_index = min(self.current_frame_index + frames_to_advance, len(anim.textures) - 1)

    def get_current_texture(self):
        """Retourne la texture active  dessiner sur le GPU"""
        if self.current_state in self.animations:
            anim = self.animations[self.current_state]
            if anim.textures:
                return anim.textures[self.current_frame_index]
        return None