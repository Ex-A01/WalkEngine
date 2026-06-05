import os
import json
import sys

# --- CORRECTIF DE CHEMINS VIRTUELS POUR PYINSTALLER ---
if getattr(sys, 'frozen', False):
    # Si le jeu tourne depuis l'excutable packag, 
    # on force Python  considrer le dossier temporaire d'extraction comme racine
    os.chdir(sys._MEIPASS)
    print(f"[ENGINE INFO] Excution package. Racine virtuelle : {sys._MEIPASS}")
else:
    # En mode dveloppement classique, on reste  la racine normale du script
    os.chdir(os.path.dirname(os.path.abspath(__file__)))
    print(f"[ENGINE INFO] Excution Dev. Racine locale : {os.getcwd()}")

from engine import Engine

def ensure_folders():
    """Cre l'architecture de dossiers si elle n'existe pas"""
    folders = [
        "core",
        #"shaders",
        "assets",
        "assets/models",
        "assets/textures",
        "assets/audio",
        "assets/dialogues"
    ]
    for folder in folders:
        if not os.path.exists(folder):
            os.makedirs(folder)

def main():
    print("[MOTEUR] Vrification de l'environnement...")
    ensure_folders()
    
    # Dmarrage du moteur
    game = Engine()
    game.run()

if __name__ == "__main__":
    main()