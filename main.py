import os
import json
from engine import Engine

def ensure_folders():
    """Cre l'architecture de dossiers si elle n'existe pas"""
    folders = [
        "core",
        "shaders",
        "assets",
        "assets/models",
        "assets/textures"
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