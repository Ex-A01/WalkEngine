# core/npc.py
import os
import json
import math
import numpy as np
import pyrr
from core.game_objects import BillboardObject
from core.inventory import inventory

class NPC(BillboardObject):
    def __init__(self, name, vao, texture, position, base_scale, dialogue_file, duck_ambience_factor=0.3):
        super().__init__(name, vao, texture, position, base_scale)
        self.dialogue_file = dialogue_file
        self.duck_ambience_factor = duck_ambience_factor
        self.interaction_radius = 1.5  # Distance pour pouvoir lui parler
        self.dialogue_data = self.load_dialogue()

    def load_dialogue(self):
        """Charge le fichier de dialogue s'il existe"""
        if not self.dialogue_file or not os.path.exists(self.dialogue_file):
            print(f"[WARNING] Fichier dialogue introuvable pour le PNJ : {self.name}")
            return None
        try:
            with open(self.dialogue_file, 'r', encoding='utf-8') as f:
                return json.load(f)
        except Exception as e:
            print(f"[ERROR] Impossible de lire le dialogue JSON {self.dialogue_file} : {e}")
            return None

    def check_interaction(self, player_pos: list) -> bool:
        """Calcule si le joueur est assez proche du PNJ sur le plan XZ"""
        player_plane = np.array([player_pos[0], player_pos[2]])
        npc_plane = np.array([self.position.x, self.position.z])
        dist = np.linalg.norm(player_plane - npc_plane)
        return dist < self.interaction_radius

    def interact(self, engine):
        """Dclenche la squence de dialogues, distribue l'item et prpare d'ventuels combats"""
        if not self.dialogue_data:
            engine.new_popup(f"[{self.name}] : ...", style_index=0)
            return

        if hasattr(engine, 'audio_manager') and engine.audio_manager:
            engine.audio_manager.target_duck_factor = self.duck_ambience_factor

        npc_name = self.dialogue_data.get("npc_name", self.name)
        chosen_lines = None
        applied_condition = None

        # 1. Parcourir les qutes / conditions d'inventaire
        for cond in self.dialogue_data.get("conditions", []):
            req_item = cond.get("requires_item")
            if req_item and inventory.has_item(req_item):
                chosen_lines = cond.get("text")
                applied_condition = cond
                break

        # 2. Si aucune condition n'est remplie, on prend le texte par dfaut
        if not chosen_lines:
            chosen_lines = self.dialogue_data.get("default_text", ["..."])

        # 3. Envoyer les lignes de dialogue dans la file d'attente des popups
        if chosen_lines:
            first_line = f"[{npc_name}] : {chosen_lines[0]}"
            engine.new_popup(first_line, style_index=0)
            
            for line in chosen_lines[1:]:
                engine.new_popup(line, style_index=0)

        # 4. Grer la distribution de rcompense de qute
        if applied_condition and "give_item" in applied_condition:
            item_to_give = applied_condition["give_item"]
            item_name_display = applied_condition.get("give_item_name", "Objet Inconnu")
            
            # Rcupration des statistiques de combat facultatives fournies dans le JSON
            dmg_hp = applied_condition.get("dmg_hp")
            dmg_element = applied_condition.get("dmg_element")
            elem_type = applied_condition.get("element_type", "lumiere")
            desc = applied_condition.get("description", "Un nouvel objet de combat.")
            
            inventory.add_progression_item(
                item_id=item_to_give, 
                item_name=item_name_display,
                dmg_hp=dmg_hp,
                dmg_element=dmg_element,
                element_type=elem_type,
                description=desc
            )

        # 5. --- NOUVEAU : Grer la dtection de dclenchement de combat au terme du dialogue ---
        combat_data = None
        if applied_condition and "trigger_combat" in applied_condition:
            combat_data = applied_condition["trigger_combat"]
        elif "trigger_combat" in self.dialogue_data:
            combat_data = self.dialogue_data["trigger_combat"]

        if combat_data:
            # On stocke les informations du combat dans l'engine.
            # Elles seront consommes et lances automatiquement au moment o la bote de dialogue se ferme.
            engine.pending_combat = combat_data

    def update(self, dt):
        """Animation lgre du PNJ"""
        pass