# core/npc.py
import os
import json
import math
import pyrr
from core.game_objects import BillboardObject
from core.inventory import inventory

class NPC(BillboardObject):
    def __init__(self, name, vao, texture, position, base_scale, dialogue_file):
        super().__init__(name, vao, texture, position, base_scale)
        self.dialogue_file = dialogue_file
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
        dist = math.sqrt((self.position.x - player_pos[0])**2 + (self.position.z - player_pos[2])**2)
        return dist < self.interaction_radius

    def interact(self, engine):
        """Dclenche la logique de discussion et vrifie les qutes/inventaires"""
        if not self.dialogue_data:
            engine.new_popup(f"*{self.name} ne semble pas vouloir parler.*", style_index=0)
            return

        npc_name = self.dialogue_data.get("npc_name", self.name)
        chosen_lines = None
        applied_condition = None

        # 1. Parcourir les qutes / conditions d'inventaire
        for cond in self.dialogue_data.get("conditions", []):
            req_item = cond.get("requires_item")
            if req_item and inventory.has_item(req_item):
                chosen_lines = cond.get("text")
                applied_condition = cond
                break  # On prend la premire condition valide (prioritaire)

        # 2. Si aucune condition n'est remplie, on prend le texte par dfaut
        if not chosen_lines:
            chosen_lines = self.dialogue_data.get("default_text", ["..."])

        # 3. Envoyer les lignes de dialogue une par une dans la file d'attente des popups
        # On ajoute le nom du PNJ devant la premire rplique pour faire propre
        if chosen_lines:
            first_line = f"[{npc_name}] : {chosen_lines[0]}"
            engine.new_popup(first_line, style_index=0)
            
            for line in chosen_lines[1:]:
                engine.new_popup(line, style_index=0)

        # 4. Grer la distribution de rcompense de qute si la condition l'exige
        if applied_condition and "give_item" in applied_condition:
            item_to_give = applied_condition["give_item"]
            item_name = applied_condition.get("give_item_name", item_to_give)
            
            # On donne l'objet  la fin du dialogue
            if not inventory.has_item(item_to_give):
                inventory.add_progression_item(item_to_give, item_name)