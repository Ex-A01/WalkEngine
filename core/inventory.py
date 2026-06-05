# core/inventory.py

# Base de donnes par dfaut pour les statistiques de combat des objets trouvs
DEFAULT_COMBAT_ITEMS = {
    "couteau": {
        "name": "Couteau de Cuisine",
        "dmg_hp": 25,
        "dmg_element": 0,
        "element_type": "physique",
        "description": "Un vieux couteau rouille. Frappe violemment l'ego adverse (25 HP)."
    },
    "balle": {
        "name": "Balle de Tennis",
        "dmg_hp": 0,
        "dmg_element": 20,
        "element_type": "lumiere",
        "description": "Une balle de tennis use. Apporte un sentiment de jeu et de lumiere (20 Lum)."
    },
    "fleur_bleue": {
        "name": "Fleur Bleue",
        "dmg_hp": 0,
        "dmg_element": 35,
        "element_type": "lumiere",
        "description": "Une fleur rare et odorante. Calme instantanement l'hostilite (35 Lum)."
    },
    "cle_luna": {
        "name": "Cle de Luna",
        "dmg_hp": 5,
        "dmg_element": 15,
        "element_type": "lumiere",
        "description": "Un pendentif dore lie a Luna. Offre de la stabilite (15 Lum / 5 HP)."
    }
}

class InventoryManager:
    def __init__(self):
        self.pieces = 0
        self.lore_pages = []
        self.progression_items = set()
        
        # Registre global des objets ramasss dans tout le jeu
        self.collected_ids = set() 

        # Alignement moral et Chapitres pour le systme de combat
        self.current_chapter = 1  # 1: Paradis, 2: Chute, 3: Fracture, 4: Trauma, 5: Fin
        self.moral_alignment = "neutral"  # "neutral", "haine" (Genocide), "douleur" (Pacifiste)
        self.has_sacrificed_luna = False
        
        # Nouveau : Registre dynamique des statistiques de combat des objets collects
        self.combat_items_data = {}

    def add_pieces(self, amount: int = 1) -> str:
        self.pieces += amount
        return f"Vous avez ramasse {{yellow}}{amount} piece(s){{reset}}.\n(Total: {self.pieces})"

    def add_lore_page(self, page_id: str, title: str = "Page Mysterieuse") -> str:
        if page_id not in self.lore_pages:
            self.lore_pages.append(page_id)
            self.collected_ids.add(page_id)
            return f"Nouvelle page d'histoire : \n{{green}}{title}{{reset}}"
        return "Vous possedez deja cette page."

    def register_combat_item_stats(self, item_id: str, name: str, dmg_hp: int, dmg_element: int, element_type: str, description: str):
        """Enregistre les caractristiques de combat d'un objet spcifique"""
        self.combat_items_data[item_id] = {
            "name": name,
            "dmg_hp": dmg_hp if dmg_hp is not None else 0,
            "dmg_element": dmg_element if dmg_element is not None else 0,
            "element_type": element_type if element_type is not None else "lumiere",
            "description": description if description is not None else "..."
        }

    def add_progression_item(self, item_id: str, item_name: str, dmg_hp: int = None, dmg_element: int = None, element_type: str = None, description: str = None) -> str:
        if item_id not in self.progression_items:
            self.progression_items.add(item_id)
            self.collected_ids.add(item_id)
            
            # Enregistrement des statistiques de combat personnalises ou par dfaut
            if dmg_hp is not None or dmg_element is not None:
                self.register_combat_item_stats(item_id, item_name, dmg_hp, dmg_element, element_type, description)
            elif item_id in DEFAULT_COMBAT_ITEMS:
                d = DEFAULT_COMBAT_ITEMS[item_id]
                self.register_combat_item_stats(item_id, d["name"], d["dmg_hp"], d["dmg_element"], d["element_type"], d["description"])
            
            return f"Objet obtenu : \n{{red}}{item_name}{{reset}}"
        return f"Vous possedez deja : {item_name}"

    def has_item(self, item_id: str) -> bool:
        return (item_id in self.progression_items) or (item_id in self.lore_pages)

    def to_dict(self) -> dict:
        """Convertit l'tat de la progression en dictionnaire JSON-ready"""
        return {
            "pieces": self.pieces,
            "lore_pages": list(self.lore_pages),
            "progression_items": list(self.progression_items),
            "collected_ids": list(self.collected_ids),
            "current_chapter": self.current_chapter,
            "moral_alignment": self.moral_alignment,
            "has_sacrificed_luna": self.has_sacrificed_luna,
            "combat_items_data": self.combat_items_data
        }

    def from_dict(self, data: dict):
        """Reconstruit la progression complte  partir des donnes lues sur le disque"""
        self.pieces = data.get("pieces", 0)
        self.lore_pages = data.get("lore_pages", [])
        self.progression_items = set(data.get("progression_items", []))
        self.collected_ids = set(data.get("collected_ids", []))
        self.current_chapter = data.get("current_chapter", 1)
        self.moral_alignment = data.get("moral_alignment", "neutral")
        self.has_sacrificed_luna = data.get("has_sacrificed_luna", False)
        self.combat_items_data = data.get("combat_items_data", {})

# Instance globale pour tout le projet
inventory = InventoryManager()