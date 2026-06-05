# core/audio_manager.py
import wave
import os
import random
import numpy as np
import threading

# sounddevice peut tre absent sur certaines machines de build ou serveurs
try:
    import sounddevice as sd
    AUDIO_AVAILABLE = True
except ImportError:
    AUDIO_AVAILABLE = False
    print("[AUDIO] Module 'sounddevice' manquant. Installez-le avec 'pip install sounddevice'. L'audio sera dsactiv.")

class SoundData:
    """Conteneur pour stocker les donnes audio stro flottantes en mmoire"""
    def __init__(self, samplerate=44100):
        self.samplerate = samplerate
        self.channels = 2
        self.data = np.zeros((0, 2), dtype=np.float32)

    @classmethod
    def load_wav(cls, filepath):
        """Charge un fichier WAV standard et le convertit en float32 stro [-1.0, 1.0]"""
        if not os.path.exists(filepath):
            raise FileNotFoundError(f"Fichier introuvable : {filepath}")
            
        with wave.open(filepath, 'rb') as w:
            channels = w.getnchannels()
            sample_width = w.getsampwidth()
            frame_rate = w.getframerate()
            n_frames = w.getnframes()
            raw_bytes = w.readframes(n_frames)
            
            if sample_width == 2:  # 16-bit PCM
                data = np.frombuffer(raw_bytes, dtype=np.int16).astype(np.float32) / 32768.0
            elif sample_width == 1:  # 8-bit PCM
                data = (np.frombuffer(raw_bytes, dtype=np.uint8).astype(np.float32) - 128.0) / 128.0
            else:
                raise ValueError("Seuls les formats WAV 8-bit et 16-bit PCM sont supports.")
            
            data = data.reshape(-1, channels)
            
            # Conversion mono vers stro si ncessaire
            if channels == 1:
                data = np.column_stack((data, data))
            
            sound = cls(samplerate=frame_rate)
            sound.data = data
            return sound

    @classmethod
    def generate_synth_beep(cls, freq1, freq2=None, duration=0.1, samplerate=44100):
        """Gnre un bip synthtique rtro de secours si l'asset WAV est introuvable"""
        t = np.linspace(0, duration, int(samplerate * duration), False)
        
        # Enveloppe de decay linaire simple
        envelope = np.maximum(0.0, 1.0 - t / duration)
        
        if freq2:
            # Bip  deux tons (effet rtro Nintendo / PS1)
            half_point = len(t) // 2
            wave_data = np.zeros_like(t)
            wave_data[:half_point] = np.sin(2 * np.pi * freq1 * t[:half_point])
            wave_data[half_point:] = np.sin(2 * np.pi * freq2 * t[half_point:])
        else:
            wave_data = np.sin(2 * np.pi * freq1 * t)
            
        data = (wave_data * envelope * 0.4).astype(np.float32)
        data = np.column_stack((data, data)) # Stro
        
        sound = cls(samplerate=samplerate)
        sound.data = data
        return sound

class ActiveSFX:
    """Reprsente un bruitage en cours de lecture physique sur le thread de mixage"""
    def __init__(self, sound_data, pitch=1.0, volume=1.0):
        self.sound_data = sound_data
        self.pitch = pitch
        self.volume = volume
        self.pointer = 0.0
        self.is_finished = False

    def process(self, num_frames):
        if self.is_finished:
            return np.zeros((num_frames, 2), dtype=np.float32)
            
        # chantillonnage retro "nearest-neighbor" (crunchy pitch parfait pour PS1)
        indices = self.pointer + np.arange(num_frames) * self.pitch
        
        out_of_bounds = indices >= len(self.sound_data.data)
        if np.any(out_of_bounds):
            first_out = np.where(out_of_bounds)[0][0]
            valid_indices = indices[:first_out].astype(np.int32)
            
            buffer = np.zeros((num_frames, 2), dtype=np.float32)
            buffer[:first_out] = self.sound_data.data[valid_indices] * self.volume
            self.is_finished = True
            return buffer
        else:
            valid_indices = indices.astype(np.int32)
            buffer = self.sound_data.data[valid_indices] * self.volume
            self.pointer += num_frames * self.pitch
            return buffer

class AmbienceStem:
    """Une couche d'ambiance musicale d'arrire-plan avec rampe de volume linaire (Fade)"""
    def __init__(self, sound_data):
        self.sound_data = sound_data
        self.current_volume = 0.0
        self.target_volume = 0.0
        self.fade_speed = 1.0
        self.pointer = 0.0

    def update_fade(self, dt):
        if self.current_volume < self.target_volume:
            self.current_volume = min(self.target_volume, self.current_volume + self.fade_speed * dt)
        elif self.current_volume > self.target_volume:
            self.current_volume = max(self.target_volume, self.current_volume - self.fade_speed * dt)

class AudioManager:
    def __init__(self, sample_rate=44100):
        self.samplerate = sample_rate
        self.active_sfx = []
        self.ambience_stems = {}
        self.ambience_pointer = 0
        self.sfx_cache = {}
        
        # Verrou de reentrance pour la synchronisation thread-safe
        self.lock = threading.RLock()
        
        # Ducking global pour attnuer l'ambiance lors des dialogues
        self.current_duck_factor = 1.0
        self.target_duck_factor = 1.0
        self.duck_speed = 4.0 # Trs ractif

        self.stream = None
        if AUDIO_AVAILABLE:
            try:
                self.stream = sd.OutputStream(
                    samplerate=self.samplerate,
                    channels=2,
                    blocksize=512,
                    callback=self._audio_callback
                )
                self.stream.start()
                print("[AUDIO] Systme de mixage temps rel dmarr avec succs !")
            except Exception as e:
                print(f"[AUDIO ERROR] Impossible d'ouvrir le flux de sortie audio : {e}")
                self.stream = None

    def load_sfx(self, name, filepath):
        """Met un effet sonore en cache (avec synthse de secours si manquant)"""
        sound_data = None
        if os.path.exists(filepath):
            try:
                sound_data = SoundData.load_wav(filepath)
            except Exception as e:
                print(f"[AUDIO] Erreur de lecture pour '{filepath}' : {e}. Synthse de secours utilise.")
        
        if sound_data is None:
            # Bruitages de secours gnrs programmatiquement
            if "coin" in name:
                sound_data = SoundData.generate_synth_beep(987.77, 1318.51, duration=0.15) # Son d'or d'poque
            elif "tick" in name or "typewriter" in name:
                sound_data = SoundData.generate_synth_beep(1200.0, duration=0.015) # Tic d'criture retro aigu
            else:
                sound_data = SoundData.generate_synth_beep(440.0, duration=0.08)
                
        with self.lock:
            self.sfx_cache[name] = sound_data

    def play_sfx(self, name, randomize_pitch=False, volume=1.0):
        """Joue un bruitage avec une lgre variation rtro sur la vitesse de lecture"""
        if not self.stream:
            return
            
        with self.lock:
            if name not in self.sfx_cache:
                return
            sound_to_play = self.sfx_cache[name]
            
        pitch = 1.0
        if randomize_pitch:
            pitch = random.uniform(0.88, 1.12) # Variation rtro organique
            
        with self.lock:
            self.active_sfx.append(ActiveSFX(sound_to_play, pitch, volume))

    def register_ambience_stem(self, name, filepath):
        """Enregistre un calque de bande-son continue en arrire-plan"""
        sound_data = None
        if os.path.exists(filepath):
            try:
                sound_data = SoundData.load_wav(filepath)
            except Exception as e:
                print(f"[AUDIO] Impossible de charger l'ambiance '{filepath}' : {e}")
        
        if sound_data is None:
            # Synthse d'ambiance de secours (Bourdonnement/Drone analogique synthtique)
            t = np.linspace(0, 4.0, int(self.samplerate * 4.0), False)
            freq = 110.0 if "bass" in name else 440.0
            envelope = 0.05 if "bass" in name else 0.02
            synth_loop = (np.sin(2 * np.pi * freq * t) * envelope).astype(np.float32)
            synth_loop = np.column_stack((synth_loop, synth_loop))
            
            sound_data = SoundData(self.samplerate)
            sound_data.data = synth_loop
            
        with self.lock:
            self.ambience_stems[name] = AmbienceStem(sound_data)

    def fade_ambience_stem(self, name, target_volume, fade_speed=1.0):
        """Met  jour la cible de volume pour lancer un fondu enchan synchrone"""
        with self.lock:
            if name in self.ambience_stems:
                self.ambience_stems[name].fade_speed = fade_speed
                self.ambience_stems[name].target_volume = target_volume

    def sync_scene_ambience(self, ambience_config: dict, fade_speed: float = 1.0):
        """Ajuste les volumes cibles des calques d'aprs la description JSON de la scne"""
        # Charger les pistes manquantes hors verrou (évite de bloquer la boucle audio temps réel par de l'I/O disque)
        missing_stems = {}
        for name, track_info in ambience_config.items():
            with self.lock:
                has_stem = name in self.ambience_stems
            
            if not has_stem:
                path = track_info.get("path", "")
                sound_data = None
                if os.path.exists(path):
                    try:
                        sound_data = SoundData.load_wav(path)
                    except Exception as e:
                        print(f"[AUDIO] Impossible de charger l'ambiance '{path}' : {e}")
                
                if sound_data is None:
                    # Synthèse de secours
                    t = np.linspace(0, 4.0, int(self.samplerate * 4.0), False)
                    freq = 110.0 if "bass" in name else 440.0
                    envelope = 0.05 if "bass" in name else 0.02
                    synth_loop = (np.sin(2 * np.pi * freq * t) * envelope).astype(np.float32)
                    synth_loop = np.column_stack((synth_loop, synth_loop))
                    
                    sound_data = SoundData(self.samplerate)
                    sound_data.data = synth_loop
                
                missing_stems[name] = AmbienceStem(sound_data)

        with self.lock:
            # Enregistrer les pistes pré-chargées
            for name, stem in missing_stems.items():
                if name not in self.ambience_stems:
                    self.ambience_stems[name] = stem
            
            for name, track_info in ambience_config.items():
                volume = track_info.get("volume", 1.0)
                self.fade_ambience_stem(name, target_volume=volume, fade_speed=fade_speed)
                
            # Éteint doucement (fade out) les musiques qui ne sont plus listées dans le JSON
            for name in list(self.ambience_stems.keys()):
                if name not in ambience_config:
                    self.fade_ambience_stem(name, target_volume=0.0, fade_speed=fade_speed)

    def update(self, dt):
        """Fait progresser l'volution temporelle des fondus (Fades & Ducking)"""
        with self.lock:
            for stem in self.ambience_stems.values():
                stem.update_fade(dt)
            
        # Interpolation douce du coefficient d'attnuation (Ducking)
        if self.current_duck_factor < self.target_duck_factor:
            self.current_duck_factor = min(self.target_duck_factor, self.current_duck_factor + self.duck_speed * dt)
        elif self.current_duck_factor > self.target_duck_factor:
            self.current_duck_factor = max(self.target_duck_factor, self.current_duck_factor - self.duck_speed * dt)

    def _audio_callback(self, outdata, frames, time, status):
        """Thread de mixage en temps rel - chantillon-Prcis et anti-clipping"""
        outdata.fill(0.0)
        
        with self.lock:
            # 1. Mixage de la musique d'ambiance (Chaque piste a son propre pointeur pour autoriser des longueurs variables)
            for stem in self.ambience_stems.values():
                if stem.current_volume > 0.0:
                    stem_len = len(stem.sound_data.data)
                    if stem_len > 0:
                        indices = (int(stem.pointer) + np.arange(frames)) % stem_len
                        outdata += stem.sound_data.data[indices] * stem.current_volume * self.current_duck_factor
                        stem.pointer = (stem.pointer + frames) % stem_len

            # 2. Mixage des effets sonores (SFX)
            sfx_to_keep = []
            for sfx in self.active_sfx:
                outdata += sfx.process(frames)
                if not sfx.is_finished:
                    sfx_to_keep.append(sfx)
            self.active_sfx = sfx_to_keep

        # 3. Scurit Anti-clipping
        np.clip(outdata, -1.0, 1.0, out=outdata)

    def shutdown(self):
        if self.stream:
            self.stream.stop()
            self.stream.close()