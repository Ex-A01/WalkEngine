# core/inventory.py

class InventoryManager:
    def __init__(self):
        self.pieces = 0
        self.lore_pages = []
        self.progression_items = set()
        
        # --- NOUVEAU : Registre global des objets ramasss dans tout le jeu ---
        self.collected_ids = set() 

    def add_pieces(self, amount: int = 1) -> str:
        self.pieces += amount
        return f"Vous avez ramasse {{yellow}}{amount} piece(s){{reset}}.\n(Total: {self.pieces})"

    def add_lore_page(self, page_id: str, title: str = "Page Mysterieuse") -> str:
        if page_id not in self.lore_pages:
            self.lore_pages.append(page_id)
            self.collected_ids.add(page_id) # On marque l'ID comme collect
            return f"Nouvelle page d'histoire : \n{{green}}{title}{{reset}}"
        return "Vous possedez deja cette page."

    def add_progression_item(self, item_id: str, item_name: str) -> str:
        if item_id not in self.progression_items:
            self.progression_items.add(item_id)
            self.collected_ids.add(item_id) # On marque l'ID comme collect
            return f"Objet obtenu : \n{{red}}{item_name}{{reset}}"
        return f"Vous possedez deja : {item_name}"

    def has_item(self, item_id: str) -> bool:
        return (item_id in self.progression_items) or (item_id in self.lore_pages)

    # --- NOUVEAU : SRIALISATION POUR SAUVEGARDE ---
    def to_dict(self) -> dict:
        """Convertit l'tat de la progression en dictionnaire JSON-ready"""
        return {
            "pieces": self.pieces,
            "lore_pages": list(self.lore_pages),
            "progression_items": list(self.progression_items),
            "collected_ids": list(self.collected_ids)
        }

    def from_dict(self, data: dict):
        """Reconstruit la progression complte  partir des donnes lues sur le disque"""
        self.pieces = data.get("pieces", 0)
        self.lore_pages = data.get("lore_pages", [])
        self.progression_items = set(data.get("progression_items", []))
        self.collected_ids = set(data.get("collected_ids", []))

# Instance globale pour tout le projet
inventory = InventoryManager()