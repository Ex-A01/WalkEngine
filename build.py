# build.py
import os
import subprocess
import sys

def build_exe():
    print("[BUILD] Debut du packaging du WalkEngine...")
    
    main_script = "main.py"
    exe_name = "WalkEngine_Demo"
    sep = ";" if sys.platform == "win32" else ":"
    
    # 1. Securite d'emplacement
    if not os.path.exists(main_script):
        print(f"[BUILD ERROR] '{main_script}' introuvable ici : {os.getcwd()}")
        print("Assurez-vous d'executer build.py dans le dossier contenant main.py !")
        return

    datas = []
    
    # 2. Inclusion du dossier assets (Sons, Textures, Modeles, Dialogues)
    if os.path.exists("assets"):
        datas.append(f"assets{sep}assets")
        print("[BUILD] Inclusion du dossier : assets/ -> assets/")
    else:
        print("[BUILD ERROR] Le dossier 'assets/' est introuvable !")
        return

    # 3. Inclusion automatique de vos scenes JSON a la racine
    for file in os.listdir("."):
        if file.endswith(".json") and file not in ["save.json", "imgui.ini"]:
            datas.append(f"{file}{sep}.")
            print(f"[BUILD] Inclusion de la scene : {file}")

    # 4. Dependances natives explicites (Audio + Fenetrage)
    hidden_imports = [
        "sounddevice",
        "numpy",
        "moderngl",
        "pyrr",
        "imgui",
        "glfw"
    ]
    
    # 5. Appel de PyInstaller en tant que module Python avec inclusion des DLL natives
    cmd = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--onedir", 
        f"--name={exe_name}",
        "--clean",
        "--collect-all", "glfw",
        "--collect-all", "sounddevice"
    ]
    
    for data in datas:
        cmd.extend(["--add-data", data])
        
    for imp in hidden_imports:
        cmd.extend(["--hidden-import", imp])
        
    cmd.append(main_script)
    
    try:
        print(f"\n[BUILD] Lancement de PyInstaller avec l'interpreteur : {sys.executable}")
        subprocess.check_call(cmd)
        print("\n[BUILD] Compilation terminee avec succes !")
        print(f"[BUILD] Vous pouvez tester en ouvrant 'dist/{exe_name}/{exe_name}.exe'.")
    except Exception as e:
        print(f"\n[BUILD ERROR] Une erreur est survenue : {e}")

if __name__ == "__main__":
    build_exe()