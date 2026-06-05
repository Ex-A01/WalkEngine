# core/combat_system.py
import math
import random
import numpy as np
import pyrr
import moderngl
import glfw
from core.inventory import inventory

class CombatMove:
    """Modlise une action d'attaque, de dialogue ou de dfense dbloque dynamiquement"""
    def __init__(self, name, move_type, item_id=None, description="...", dmg_hp=0, dmg_element=0, element_type="lumiere", self_sacrifice=0, qte_speed_mult=1.0, qte_width_mult=1.0):
        self.name = name
        self.move_type = move_type  # "basic", "item", "defense"
        self.item_id = item_id
        self.description = description
        self.dmg_hp = dmg_hp
        self.dmg_element = dmg_element
        self.element_type = element_type
        self.self_sacrifice = self_sacrifice  # Points de vie retirs au joueur si utilis (Satanisme)
        self.qte_speed_mult = qte_speed_mult  # Plus il est haut, plus le curseur bouge vite
        self.qte_width_mult = qte_width_mult  # Plus il est bas, plus la zone verte est troite

class EnemyArchetype:
    """Conteneur d'tat double jauge pour les entits ou traumatismes"""
    def __init__(self, name, max_hp, max_element=100, element_type="lumiere", dialogue_clues=None):
        self.name = name
        
        # Jauge de Vie (HP)
        self.hp = max_hp
        self.max_hp = max_hp
        
        # Jauge d'lment (ex : Lumire, Raison, Volont...)
        self.element_type = element_type
        self.max_element = float(max_element)
        
        # Comportement initial selon le chapitre :
        # Ch. I : On commence  0, il faut la REMPLIR.
        # Autres Ch. : On commence au max, il faut la VIDER (pacifisme) ou vider les HP (meurtre).
        if inventory.current_chapter == 1:
            self.element = 0.0
        else:
            self.element = float(max_element)
            
        self.dialogue_clues = dialogue_clues if dialogue_clues else []
        self.last_action_text = ""

class CombatManager:
    """Machine  tats grant les combats rtro avec QTE dynamique, tension escaladante et dgradation d'tat"""
    def __init__(self, engine):
        self.engine = engine
        self.active = False
        
        # tats des transitions
        self.transition_state = "NONE"  # "IN", "ACTIVE", "OUT", "NONE"
        self.transition_timer = 0.0
        
        # tats des combattants
        self.player_hp = 100
        self.player_max_hp = 100
        self.active_enemy = None
        
        # --- MCANIQUES DE CHALLENGE ---
        self.tension_multiplier = 1.0  # Augmente  chaque tour (+0.15x)
        self.turn_count = 0
        
        # Systme QTE (Action Bar)
        self.qte_active = False
        self.qte_cursor = 0.0  # De 0.0  1.0
        self.qte_direction = 1  # 1 ou -1 (ping-pong)
        self.qte_speed = 3.5  # Vitesse d'oscillation du curseur
        self.qte_target_min = 0.55
        self.qte_target_max = 0.75
        self.pending_move = None
        self.qte_result_text = ""
        self.qte_multiplier = 1.0
        
        # Menus de combat
        self.menu_index = 0  # 0: Actions de Base, 1: Objets Spciaux, 2: Fuite
        self.submenu_index = 0
        self.in_submenu = False
        self.combat_log = ["Un combat etrange commence..."]
        
        self.turn_state = "PLAYER_TURN"  # PLAYER_TURN, ENEMY_TURN, RESOLUTION
        self.timer_state = 0.0
        self.enemy_texture = None
        
        self.last_keys = {}  # Empche la rptition folle du clavier

    def start_combat(self, enemy_name, max_hp, max_element=100, element_type="lumiere", texture_key="tex_monstre", dialogue_clues=None, **kwargs):
        """Initialise une phase de combat double jauge avec transition"""
        self.active_enemy = EnemyArchetype(enemy_name, max_hp, max_element, element_type, dialogue_clues)
        self.player_hp = self.player_max_hp
        
        # Rinitialisation de la tension
        self.tension_multiplier = 1.0
        self.turn_count = 1
        
        self.qte_active = False
        self.pending_move = None
        self.qte_result_text = ""
        
        # Association de la texture d'adversaire
        if hasattr(self.engine, 'loaded_textures') and texture_key in self.engine.loaded_textures:
            self.enemy_texture = self.engine.loaded_textures[texture_key]
        else:
            self.enemy_texture = None

        self.menu_index = 0
        self.submenu_index = 0
        self.in_submenu = False
        
        # Log d'accueil stylis selon le chapitre
        if inventory.current_chapter == 1:
            self.combat_log = [
                f"Vous approchez {enemy_name}.",
                f"Remplissez sa jauge de {element_type.upper()} pour l'apaiser."
            ]
        else:
            self.combat_log = [
                f"{enemy_name} vous agresse !",
                f"Videz sa jauge d'ELEMENT ({element_type.upper()}) pour l'epargner,",
                "Ou videz sa jauge de VIE pour en finir."
            ]

        self.turn_state = "PLAYER_TURN"
        self.active = True
        
        # Dclenchement de la transition d'entre J-RPG (flash + fade du fond de combat)
        self.transition_state = "IN"
        self.transition_timer = 0.8  # 0.8s d'intro J-RPG immersive

        if hasattr(self.engine, 'audio_manager') and self.engine.audio_manager:
            self.engine.audio_manager.target_duck_factor = 0.25
            self.engine.audio_manager.play_sfx("text_tick", volume=0.6)

    def get_basic_moves(self):
        """Retourne les actions de base disponibles  tout moment (QTE trs simples)"""
        moves = []
        if inventory.current_chapter == 1:
            moves.append(CombatMove("Parler", "basic", description="Tenter de dialoguer chaleureusement.", dmg_hp=0, dmg_element=15, qte_speed_mult=0.6, qte_width_mult=1.6))
            moves.append(CombatMove("Ecouter", "basic", description="Ecouter passivement et comprendre l'autre.", dmg_hp=0, dmg_element=10, qte_speed_mult=0.5, qte_width_mult=1.8))
        else:
            moves.append(CombatMove("Observer", "basic", description="Etudier les failles psychologiques de l'ennemi.", dmg_hp=0, dmg_element=12, qte_speed_mult=0.7, qte_width_mult=1.4))
            moves.append(CombatMove("Endurer", "defense", description="Se mettre en garde pour diviser par deux les prochains degats.", dmg_hp=0, dmg_element=0))
        return moves

    def get_inventory_moves(self):
        """Scanne l'inventaire en temps rel et gnre des actions de combat  partir des objets collects"""
        moves = []
        for item_id in inventory.progression_items:
            stats = inventory.combat_items_data.get(item_id)
            if stats:
                moves.append(CombatMove(
                    name=stats["name"],
                    move_type="item",
                    item_id=item_id,
                    description=stats["description"],
                    dmg_hp=stats.get("dmg_hp", 0),
                    dmg_element=stats.get("dmg_element", 0),
                    element_type=stats.get("element_type", "lumiere"),
                    qte_speed_mult=stats.get("qte_speed_mult", 1.0),
                    qte_width_mult=stats.get("qte_width_mult", 1.0)
                ))
        return moves

    def handle_inputs(self):
        if self.transition_state != "ACTIVE":
            return  # Aucun contrle n'est accept pendant les transitions d'entre ou de sortie

        def just_pressed(k):
            curr = (glfw.get_key(self.engine.window, k) == glfw.PRESS)
            prev = self.last_keys.get(k, False)
            self.last_keys[k] = curr
            return curr and not prev

        if not self.active or self.turn_state != "PLAYER_TURN":
            return

        # Interception des inputs si le QTE de timing est en cours
        if self.qte_active:
            if just_pressed(glfw.KEY_SPACE) or just_pressed(glfw.KEY_ENTER):
                self.resolve_qte()
            return

        if self.menu_index == 0:
            moves = self.get_basic_moves()
        else:
            moves = self.get_inventory_moves()
            if not moves:
                moves = [CombatMove("Aucun objet", "item", description="Vous n'avez aucun objet de combat equipable.", dmg_hp=0, dmg_element=0)]

        if not self.in_submenu:
            # Menu principal de combat
            if just_pressed(glfw.KEY_UP) or just_pressed(glfw.KEY_W):
                self.menu_index = (self.menu_index - 1) % 3
                self.play_tick()
            elif just_pressed(glfw.KEY_DOWN) or just_pressed(glfw.KEY_S):
                self.menu_index = (self.menu_index + 1) % 3
                self.play_tick()
            elif just_pressed(glfw.KEY_SPACE) or just_pressed(glfw.KEY_ENTER):
                self.play_select()
                if self.menu_index in [0, 1]:  # Actions ou Objets
                    self.in_submenu = True
                    self.submenu_index = 0
                elif self.menu_index == 2:  # Fuite
                    self.try_escape()
        else:
            # Sous-menu d'actions / Objets de combat
            if just_pressed(glfw.KEY_BACKSPACE) or just_pressed(glfw.KEY_ESCAPE):
                self.in_submenu = False
                self.play_tick()
                return

            if just_pressed(glfw.KEY_UP) or just_pressed(glfw.KEY_W):
                self.submenu_index = (self.submenu_index - 1) % len(moves)
                self.play_tick()
            elif just_pressed(glfw.KEY_DOWN) or just_pressed(glfw.KEY_S):
                self.submenu_index = (self.submenu_index + 1) % len(moves)
                self.play_tick()
            elif just_pressed(glfw.KEY_SPACE) or just_pressed(glfw.KEY_ENTER):
                self.play_select()
                self.trigger_qte(moves[self.submenu_index])

    def trigger_qte(self, move):
        """Active le QTE de timing avant de valider l'action slectionne"""
        if move.name == "Aucun objet" or move.name == "Endurer":
            # Pas de QTE pour les actions nulles ou purement dfensives
            self.qte_multiplier = 1.0
            self.execute_player_move(move)
            return

        self.pending_move = move
        self.qte_active = True
        self.qte_cursor = 0.0
        self.qte_direction = 1
        
        # Difficults rcupres dynamiquement de l'objet (ou par dfaut 1.0)
        speed_mult = getattr(move, "qte_speed_mult", 1.0)
        width_mult = getattr(move, "qte_width_mult", 1.0)
        
        # Vitesse module par la tension du combat ET par le coefficient de l'action
        self.qte_speed = 3.2 * max(1.0, self.tension_multiplier * 0.8) * speed_mult
        
        # Positionnement de la zone de russite alatoire
        self.qte_target_min = random.uniform(0.3, 0.6)
        
        # Largeur de la zone verte rduite si la tension augmente et selon l'objet
        target_width = max(0.08, (0.22 / self.tension_multiplier) * width_mult)
        self.qte_target_max = self.qte_target_min + target_width
        
        self.qte_result_text = ""

    def resolve_qte(self):
        """Calcule le score de prcision du QTE de l'action"""
        self.qte_active = False
        cursor = self.qte_cursor
        
        # Vrification Perfect
        if self.qte_target_min <= cursor <= self.qte_target_max:
            self.qte_multiplier = 1.5
            self.qte_result_text = "{yellow}!!! PERFECT !!! (+50% d'impact){reset}"
            if hasattr(self.engine, 'audio_manager') and self.engine.audio_manager:
                self.engine.audio_manager.play_sfx("collect_coin", randomize_pitch=True, volume=1.0)
        # Vrification Bien (marge d'erreur de 0.08 autour)
        elif (self.qte_target_min - 0.08) <= cursor <= (self.qte_target_max + 0.08):
            self.qte_multiplier = 1.0
            self.qte_result_text = "{green}BIEN !{reset}"
            self.play_tick()
        # Rat
        else:
            self.qte_multiplier = 0.5
            self.qte_result_text = "{red}RATE ! (-50% d'impact / Defense reduite){reset}"
            if hasattr(self.engine, 'audio_manager') and self.engine.audio_manager:
                self.engine.audio_manager.play_sfx("text_tick", randomize_pitch=False, volume=1.0)

        # Excute l'action avec le multiplicateur appliqu
        self.execute_player_move(self.pending_move)
        self.pending_move = None

    def execute_player_move(self, move):
        self.in_submenu = False
        self.combat_log.clear()

        # Application du sacrifice de PV (Laveyen)
        if move.self_sacrifice != 0:
            sacrifice_value = move.self_sacrifice
            if self.qte_multiplier == 1.5:
                sacrifice_value = int(sacrifice_value * 0.5)  # Perfect rduit le contrecoup douloureux
            self.player_hp = max(0, self.player_hp - sacrifice_value)
            if sacrifice_value > 0:
                self.combat_log.append(f"Vous sacrifiez {sacrifice_value} PV.")
            else:
                self.combat_log.append(f"Vous absorbez {abs(sacrifice_value)} PV.")

        # Affichage du rsultat QTE si actif
        if self.qte_result_text:
            self.combat_log.append(self.qte_result_text)

        # Prise en compte du multiplicateur de dgts combin (QTE x Tension)
        total_mult = self.qte_multiplier * self.tension_multiplier

        # 1. Application des dgts physiques (Vie / HP)
        if move.dmg_hp > 0:
            final_dmg_hp = int(move.dmg_hp * total_mult)
            self.active_enemy.hp = max(0, self.active_enemy.hp - final_dmg_hp)
            self.combat_log.append(f"Vous utilisez {move.name}.")
            self.combat_log.append(f"{self.active_enemy.name} perd {final_dmg_hp} HP.")

        # 2. Application de l'effet d'lment
        if move.dmg_element > 0:
            final_dmg_elem = int(move.dmg_element * total_mult)
            if inventory.current_chapter == 1:
                # Paradis : On remplit la jauge
                self.active_enemy.element = min(self.active_enemy.max_element, self.active_enemy.element + final_dmg_elem)
                self.combat_log.append(f"Vous offrez de la nostalgie et de l'harmonie.")
                self.combat_log.append(f"L'element {self.active_enemy.element_type.upper()} augmente de {final_dmg_elem} (Total: {int(self.active_enemy.element)}%).")
            else:
                # Combats : On vide la jauge
                self.active_enemy.element = max(0.0, self.active_enemy.element - final_dmg_elem)
                self.combat_log.append(f"Vous dissipez son hostilite.")
                self.combat_log.append(f"L'element {self.active_enemy.element_type.upper()} chute de {final_dmg_elem} (Reste: {int(self.active_enemy.element)}%).")

        # 3. Vrification des conditions de victoire instantanes
        if inventory.current_chapter == 1:
            if self.active_enemy.element >= self.active_enemy.max_element:
                self.turn_state = "RESOLUTION"
                self.timer_state = 1.5
                return
        else:
            # Pacifiste : lment tomb  0 OU Gnocide : HP tombs  0
            if self.active_enemy.element <= 0.0 or self.active_enemy.hp <= 0:
                self.turn_state = "RESOLUTION"
                self.timer_state = 1.5
                return

        # Passage du tour vers l'adversaire
        self.turn_state = "ENEMY_TURN"
        self.timer_state = 1.8

    def try_escape(self):
        self.combat_log.clear()
        if inventory.current_chapter == 1 or inventory.moral_alignment == "douleur":
            self.combat_log.append("Vous battez en retraite calmement.")
            self.turn_state = "RESOLUTION"
            self.timer_state = 1.2
        else:
            self.combat_log.append("La colere vous consume. Fuite impossible !")
            self.turn_state = "ENEMY_TURN"
            self.timer_state = 1.2

    def update(self, dt):
        if not self.active:
            return

        # Transition d'entre
        if self.transition_state == "IN":
            self.transition_timer -= dt
            if self.transition_timer <= 0:
                self.transition_state = "ACTIVE"
            return

        # Transition de sortie
        if self.transition_state == "OUT":
            self.transition_timer -= dt
            if self.transition_timer <= 0:
                self.transition_state = "NONE"
                self.active = False
            return

        # Mise  jour de l'oscillation du QTE
        if self.qte_active:
            self.qte_cursor += self.qte_speed * dt * self.qte_direction
            if self.qte_cursor > 1.0:
                self.qte_cursor = 1.0
                self.qte_direction = -1
            elif self.qte_cursor < 0.0:
                self.qte_cursor = 0.0
                self.qte_direction = 1

        # Logique de combat (active uniquement si transition_state == "ACTIVE")
        if self.turn_state == "ENEMY_TURN":
            self.timer_state -= dt
            if self.timer_state <= 0:
                self.execute_enemy_turn()
                
        elif self.turn_state == "RESOLUTION":
            self.timer_state -= dt
            if self.timer_state <= 0:
                self.resolve_combat()

    def execute_enemy_turn(self):
        self.combat_log.clear()
        
        # Incrmentation du tour et hausse de la tension globale
        self.turn_count += 1
        self.tension_multiplier += 0.15
        
        # Dtection de l'tat d'Agonie / dsespoir du monstre (Petscop Distortion)
        is_enemy_low = False
        if inventory.current_chapter != 1:
            is_enemy_low = (self.active_enemy.hp < (self.active_enemy.max_hp * 0.35)) or (self.active_enemy.element < (self.active_enemy.max_element * 0.35))

        if inventory.current_chapter == 1:
            # Paradis : Dialogues spculatifs non mortels
            clue = random.choice(self.active_enemy.dialogue_clues) if self.active_enemy.dialogue_clues else "L'entite observe en silence."
            self.combat_log.append(f"{self.active_enemy.name} :")
            self.combat_log.append(f"'{clue}'")
        else:
            # Combat classique modul par la Tension
            base_damage = 15
            
            if is_enemy_low:
                # Desperation State : Dgts doubls et dialogues glitchs
                base_damage = 25
                distorted_phrases = [
                    "S-S-SOUFFRANCE...",
                    "POURQUOI AS-TU FAIT CA ?",
                    "LUNA N'EST PLUS LA.",
                    "L'EGO EST UN MENSONGE."
                ]
                self.combat_log.append(f"{self.active_enemy.name} s'agite et tremble :")
                self.combat_log.append(f"'{random.choice(distorted_phrases)}'")
            
            # Application de la tension et de la pnalit de QTE rat
            final_damage = int(base_damage * self.tension_multiplier)
            if self.qte_result_text and "RATE" in self.qte_result_text:
                final_damage = int(final_damage * 1.35)  # +35% de dgts si QTE prcdent rat

            # Rduction si en posture de dfense (Endurer)
            basic_moves = self.get_basic_moves()
            if self.menu_index == 0 and self.in_submenu and len(basic_moves) > self.submenu_index:
                if basic_moves[self.submenu_index].name == "Endurer":
                    final_damage = int(final_damage * 0.5)
                
            self.player_hp = max(0, self.player_hp - final_damage)
            self.combat_log.append(f"{self.active_enemy.name} contre-attaque !")
            self.combat_log.append(f"Votre esprit subit {final_damage} degats.")
            
            if self.player_hp <= 0:
                self.combat_log.append("Votre ego s'est effondre dans la folie...")
                self.turn_state = "RESOLUTION"
                self.timer_state = 2.0
                return

        self.turn_state = "PLAYER_TURN"

    def resolve_combat(self):
        # Initialise la transition de sortie (fondu de fermeture de combat)
        self.transition_state = "OUT"
        self.transition_timer = 0.5  # 0.5 seconde de transition sortante

        if hasattr(self.engine, 'audio_manager') and self.engine.audio_manager:
            self.engine.audio_manager.target_duck_factor = 1.0

        if self.player_hp <= 0:
            if hasattr(self.engine, 'player_pos'):
                self.engine.player_pos = [0.0, 0.0, 2.0]
            if hasattr(self.engine, 'new_popup'):
                self.engine.new_popup("{red}Le traumatisme vous a repousse au depart.{reset}", style_index=0)
            if hasattr(self.engine, 'load_world'):
                self.engine.load_world()
        else:
            if hasattr(self.engine, 'new_popup'):
                if inventory.current_chapter == 1:
                    self.engine.new_popup(f"{{green}}{self.active_enemy.name} est apaise par la lumiere !{{reset}}", style_index=0)
                else:
                    if self.active_enemy.element <= 0.0:
                        self.engine.new_popup(f"{{blue}}Vous avez apaise et EPARGNE {self.active_enemy.name} ({self.active_enemy.element_type.upper()} epure).{{reset}}", style_index=0)
                    else:
                        self.engine.new_popup(f"{{red}}Vous avez ANNIHILI {self.active_enemy.name} par votre colere brute (HP a 0).{{reset}}", style_index=0)

    def draw(self, ui_box_program, text_program, font_renderer, screen_w, screen_h, global_time, textures_dict=None, **kwargs):
        if not self.active:
            return

        # 1. --- CALCUL DE L'OPACIT ET DE L'AFFICHAGE DU COMBAT ---
        bg_alpha = 1.0
        draw_ui = True

        if self.transition_state == "IN":
            if self.transition_timer > 0.5:
                # Flash blanc classique J-RPG rtro
                self.draw_full_screen_color(ui_box_program, screen_w, screen_h, (1.0, 1.0, 1.0, 1.0))
                return  # On cache les lments de combat pendant le flash d'entre
            else:
                # Fondu progressif vers le fond color
                bg_alpha = (0.5 - self.transition_timer) / 0.5
                draw_ui = False  # Pas encore d'interface pendant le fondu
        elif self.transition_state == "OUT":
            # Fondu de sortie vers le jeu 3D
            bg_alpha = self.transition_timer / 0.5
            draw_ui = False  # Masquage de l'UI pendant le fondu sortant

        # 2. --- RENDU DU FOND DE COMBAT POUR MASQUER LA SCNE 3D ---
        # Dtermination d'une couleur de fond moody selon le contexte
        if inventory.current_chapter == 1:
            bg_base_color = (0.02, 0.05, 0.03)  # Vert fort profond (Paradis)
        elif inventory.moral_alignment == "haine":
            bg_base_color = (0.06, 0.01, 0.02)  # Rouge bordeaux (Haine/Satanisme)
        else:
            bg_base_color = (0.02, 0.03, 0.07)  # Bleu nuit sombre (Douleur/Pacifiste)

        self.draw_full_screen_color(
            ui_box_program, 
            screen_w, 
            screen_h, 
            (bg_base_color[0], bg_base_color[1], bg_base_color[2], bg_alpha)
        )

        if not draw_ui:
            return

        # 3. --- RENDU DES LMENTS DE COMBAT ---
        # Thme de couleur de l'interface
        if inventory.current_chapter == 1:
            theme_color = "{green}"
        elif inventory.moral_alignment == "haine":
            theme_color = "{red}"
        else:
            theme_color = "{blue}"

        # Sprite de l'adversaire (avec bobbing PS1)
        icon_size = 140.0
        icon_x = screen_w // 2 - 70
        icon_y = screen_h // 2 - 20 + math.sin(global_time * 3.5) * 8.0

        resolved_texture = self.enemy_texture
        if not resolved_texture and textures_dict:
            resolved_texture = textures_dict.get("tex_monstre") or textures_dict.get("tex_npc")

        if resolved_texture:
            icon_vertices = np.array([
                icon_x, icon_y, 0.0, 0.0,
                icon_x + icon_size, icon_y, 1.0, 0.0,
                icon_x, icon_y + icon_size, 0.0, 1.0,
                icon_x, icon_y + icon_size, 0.0, 1.0,
                icon_x + icon_size, icon_y, 1.0, 0.0,
                icon_x + icon_size, icon_y + icon_size, 1.0, 1.0
            ], dtype='f4')

            vbo = None
            vao = None
            try:
                vbo = self.engine.ctx.buffer(icon_vertices.tobytes())
                vao = self.engine.ctx.vertex_array(ui_box_program, [
                    (vbo, '2f 2f', 'in_vert', 'in_uv')
                ])
                proj2d = pyrr.matrix44.create_orthogonal_projection(0, screen_w, 0, screen_h, -1, 1, dtype='f4')
                ui_box_program['u_proj2d'].write(proj2d)
                ui_box_program['u_box_pos'].value = (icon_x, icon_y)
                ui_box_program['u_box_size'].value = (icon_size, icon_size)
                ui_box_program['u_is_icon'].value = True 
                resolved_texture.use(location=0)
                ui_box_program['u_texture'].value = 0

                self.engine.ctx.disable(moderngl.DEPTH_TEST)
                vao.render()
                self.engine.ctx.enable(moderngl.DEPTH_TEST)
            except Exception:
                pass
            finally:
                if vbo is not None:
                    vbo.release()
                if vao is not None:
                    vao.release()

        # HUD du bas (bote noire / texture sol)
        hud_w = screen_w - 80
        hud_h = 180
        hud_x = 40
        hud_y = 40

        box_vertices = np.array([
            hud_x, hud_y, 0.0, 0.0,
            hud_x + hud_w, hud_y, 1.0, 0.0,
            hud_x, hud_y + hud_h, 0.0, 1.0,
            hud_x, hud_y + hud_h, 0.0, 1.0,
            hud_x + hud_w, hud_y, 1.0, 0.0,
            hud_x + hud_w, hud_y + hud_h, 1.0, 1.0
        ], dtype='f4')

        vbo_hud = None
        vao_hud = None
        try:
            vbo_hud = self.engine.ctx.buffer(box_vertices.tobytes())
            vao_hud = self.engine.ctx.vertex_array(ui_box_program, [
                (vbo_hud, '2f 2f', 'in_vert', 'in_uv')
            ])
            ui_box_program['u_box_pos'].value = (hud_x, hud_y)
            ui_box_program['u_box_size'].value = (hud_w, hud_h)
            ui_box_program['u_corner_size'].value = 8.0
            ui_box_program['u_scale'].value = 3.0
            ui_box_program['u_is_icon'].value = False

            bg_tex = textures_dict.get("tex_sol") if textures_dict else None
            if bg_tex:
                bg_tex.use(location=0)
            ui_box_program['u_texture'].value = 0

            self.engine.ctx.disable(moderngl.DEPTH_TEST)
            vao_hud.render()
            self.engine.ctx.enable(moderngl.DEPTH_TEST)
        except Exception:
            pass
        finally:
            if vbo_hud is not None:
                vbo_hud.release()
            if vao_hud is not None:
                vao_hud.release()

        # Rendu des textes d'historique dans le HUD (gauche) ou du QTE actif
        log_x = hud_x + 30
        
        # Rendu de la jauge de QTE active par-dessus le log
        if self.qte_active:
            font_renderer.render_string(
                program=text_program,
                text="{yellow}SYNC ACTION : Appuyez sur ESPACE dans la zone verte !{reset}",
                x=log_x,
                y=hud_y + hud_h - 40,
                screen_width=screen_w,
                screen_height=screen_h,
                scale=1.8,
                time=global_time
            )
            
            # Rendu de la barre QTE
            qte_w = 400
            qte_h = 24
            qte_x = log_x
            qte_y = hud_y + hud_h - 90
            
            # 1. Dessiner le fond gris
            self.draw_retro_solid_rect(ui_box_program, qte_x, qte_y, qte_w, qte_h, (0.15, 0.15, 0.15, 1.0), screen_w, screen_h)
            # 2. Dessiner la zone cible verte
            target_x = int(qte_x + (self.qte_target_min * qte_w))
            target_w = int((self.qte_target_max - self.qte_target_min) * qte_w)
            self.draw_retro_solid_rect(ui_box_program, target_x, qte_y, target_w, qte_h, (0.2, 0.8, 0.35, 1.0), screen_w, screen_h)
            # 3. Dessiner la marge d'erreur orange/jaune autour
            margin_x = int(qte_x + ((self.qte_target_min - 0.08) * qte_w))
            margin_w = int(0.08 * qte_w)
            self.draw_retro_solid_rect(ui_box_program, margin_x, qte_y, margin_w, qte_h, (0.9, 0.65, 0.1, 0.6), screen_w, screen_h)
            margin_r_x = target_x + target_w
            self.draw_retro_solid_rect(ui_box_program, margin_r_x, qte_y, margin_w, qte_h, (0.9, 0.65, 0.1, 0.6), screen_w, screen_h)
            # 4. Dessiner le curseur mobile blanc
            cursor_pos_x = int(qte_x + (self.qte_cursor * qte_w))
            self.draw_retro_solid_rect(ui_box_program, cursor_pos_x - 3, qte_y - 2, 6, qte_h + 4, (1.0, 1.0, 1.0, 1.0), screen_w, screen_h)

        else:
            for i, log_line in enumerate(self.combat_log):
                font_renderer.render_string(
                    program=text_program,
                    text=f"{{white}}{log_line}{{reset}}",
                    x=log_x,
                    y=hud_y + hud_h - 40 - (i * 35),
                    screen_width=screen_w,
                    screen_height=screen_h,
                    scale=1.8,
                    time=global_time
                )

        # Rendu des menus de contrle (droite, masqus si QTE actif)
        menu_x = hud_x + hud_w - 320
        menu_y = hud_y + hud_h - 40
        
        if self.turn_state == "PLAYER_TURN" and not self.qte_active:
            if not self.in_submenu:
                options = ["ACTIONS DE BASE", "OBJETS SPECIAUX", "RETRAIT / FUITE"]
                for i, opt in enumerate(options):
                    is_selected = (i == self.menu_index)
                    prefix = f"{theme_color}> " if is_selected else "{white}  "
                    font_renderer.render_string(
                        program=text_program,
                        text=f"{prefix}{opt}{{reset}}",
                        x=menu_x,
                        y=menu_y - (i * 35),
                        screen_width=screen_w,
                        screen_height=screen_h,
                        scale=1.8,
                        time=global_time
                    )
            else:
                if self.menu_index == 0:
                    moves = self.get_basic_moves()
                else:
                    moves = self.get_inventory_moves()
                    if not moves:
                        moves = [CombatMove("Aucun objet", "item", description="Inventaire vide.")]
                
                for i, move in enumerate(moves):
                    is_selected = (i == self.submenu_index)
                    prefix = f"{theme_color}> " if is_selected else "{white}  "
                    font_renderer.render_string(
                        program=text_program,
                        text=f"{prefix}{move.name}{{reset}}",
                        x=menu_x,
                        y=menu_y - (i * 35),
                        screen_width=screen_w,
                        screen_height=screen_h,
                        scale=1.8,
                        time=global_time
                    )

        # Rendu des jauges de Vie et d'lment (haut)
        bar_w = 400
        bar_h = 12
        bar_x = screen_w // 2 - bar_w // 2
        bar_y_hp = screen_h - 100
        bar_y_elem = screen_h - 145

        # En-tte de l'adversaire
        font_renderer.render_string(
            program=text_program,
            text=f"{{white}}{self.active_enemy.name.upper()}{{reset}}",
            x=bar_x,
            y=screen_h - 60,
            screen_width=screen_w,
            screen_height=screen_h,
            scale=1.8,
            time=global_time
        )

        # Jauge 1 : HP / Vie (Hors Paradis)
        hp_ratio = self.active_enemy.hp / self.active_enemy.max_hp
        label_hp = f"VIE : {self.active_enemy.hp} / {self.active_enemy.max_hp}"
        
        if inventory.current_chapter == 1:
            label_hp = "VIE : IMMORTEL (Jardin)"
            hp_ratio = 1.0

        font_renderer.render_string(
            program=text_program,
            text=f"{{red}}{label_hp}{{reset}}",
            x=bar_x,
            y=bar_y_hp + 15,
            screen_width=screen_w,
            screen_height=screen_h,
            scale=1.6,
            time=global_time
        )
        self.draw_retro_bar(ui_box_program, bar_x, bar_y_hp, bar_w, bar_h, hp_ratio, "{red}", screen_w, screen_h)

        # Jauge 2 : lment Dynamique (Lumire, Volont, Raison, etc.)
        elem_ratio = self.active_enemy.element / self.active_enemy.max_element
        label_elem = f"{self.active_enemy.element_type.upper()} : {int(self.active_enemy.element)}% / {int(self.active_enemy.max_element)}%"
        
        font_renderer.render_string(
            program=text_program,
            text=f"{{green}}{label_elem}{{reset}}",
            x=bar_x,
            y=bar_y_elem + 15,
            screen_width=screen_w,
            screen_height=screen_h,
            scale=1.6,
            time=global_time
        )
        self.draw_retro_bar(ui_box_program, bar_x, bar_y_elem, bar_w, bar_h, elem_ratio, "{green}", screen_w, screen_h)

        # Affichage de l'tat de Tension et de Tour du combat (Bas Gauche)
        tension_percent = int(self.tension_multiplier * 100)
        font_renderer.render_string(
            program=text_program,
            text=f"{{yellow}}TOUR : {self.turn_count} | TENSION COMBAT : {tension_percent}%{{reset}}",
            x=hud_x + 10,
            y=hud_y + hud_h + 15,
            screen_width=screen_w,
            screen_height=screen_h,
            scale=1.8,
            time=global_time
        )

        # Jauge de Vie du Joueur (Bas Droite, masque au Paradis)
        player_bar_x = screen_w - 380
        player_bar_y = hud_y + hud_h + 15
        
        if inventory.current_chapter != 1:
            player_ratio = self.player_hp / self.player_max_hp
            font_renderer.render_string(
                program=text_program,
                text=f"{{white}}SANTE MENTALE : {self.player_hp} / {self.player_max_hp}{{reset}}",
                x=player_bar_x,
                y=player_bar_y + 15,
                screen_width=screen_w,
                screen_height=screen_h,
                scale=1.8,
                time=global_time
            )
            self.draw_retro_bar(ui_box_program, player_bar_x, player_bar_y - 10, 340, 10, player_ratio, "{white}", screen_w, screen_h)

    def draw_full_screen_color(self, ui_box_program, screen_w, screen_h, color):
        """Dessine une couleur unie sur tout l'cran avec gestion d'alpha"""
        self.draw_retro_solid_rect(ui_box_program, 0.0, 0.0, screen_w, screen_h, color, screen_w, screen_h)

    def draw_retro_solid_rect(self, ui_box_program, x, y, w, h, color, screen_w, screen_h):
        """Mthode utilitaire pour dessiner un rectangle plat de couleur unie sur l'cran 2D"""
        if w <= 0 or h <= 0:
            return
            
        box_vertices = np.array([
            x, y, 0.0, 0.0,
            x + w, y, 1.0, 0.0,
            x, y + h, 0.0, 1.0,
            x, y + h, 0.0, 1.0,
            x + w, y, 1.0, 0.0,
            x + w, y + h, 1.0, 1.0
        ], dtype='f4')

        vbo = None
        vao = None
        try:
            vbo = self.engine.ctx.buffer(box_vertices.tobytes())
            vao = self.engine.ctx.vertex_array(ui_box_program, [
                (vbo, '2f 2f', 'in_vert', 'in_uv')
            ])

            proj2d = pyrr.matrix44.create_orthogonal_projection(0, screen_w, 0, screen_h, -1, 1, dtype='f4')
            ui_box_program['u_proj2d'].write(proj2d)
            ui_box_program['u_box_pos'].value = (x, y)
            ui_box_program['u_box_size'].value = (w, h)
            ui_box_program['u_is_icon'].value = False
            ui_box_program['u_use_solid_color'].value = True
            ui_box_program['u_solid_color'].value = color

            self.engine.ctx.disable(moderngl.DEPTH_TEST)
            vao.render()
            self.engine.ctx.enable(moderngl.DEPTH_TEST)
        except Exception:
            pass
        finally:
            if vbo is not None:
                vbo.release()
            if vao is not None:
                vao.release()

        ui_box_program['u_use_solid_color'].value = False

    def draw_retro_bar(self, ui_box_program, x, y, w, h, ratio, color_tag, screen_w, screen_h):
        fill_w = int(w * ratio)
        if fill_w <= 0:
            return

        box_vertices = np.array([
            x, y, 0.0, 0.0,
            x + fill_w, y, 1.0, 0.0,
            x, y + h, 0.0, 1.0,
            x, y + h, 0.0, 1.0,
            x + fill_w, y, 1.0, 0.0,
            x + fill_w, y + h, 1.0, 1.0
        ], dtype='f4')

        vbo = None
        vao = None
        try:
            vbo = self.engine.ctx.buffer(box_vertices.tobytes())
            vao = self.engine.ctx.vertex_array(ui_box_program, [
                (vbo, '2f 2f', 'in_vert', 'in_uv')
            ])

            proj2d = pyrr.matrix44.create_orthogonal_projection(0, screen_w, 0, screen_h, -1, 1, dtype='f4')
            ui_box_program['u_proj2d'].write(proj2d)
            ui_box_program['u_box_pos'].value = (x, y)
            ui_box_program['u_box_size'].value = (fill_w, h)
            ui_box_program['u_is_icon'].value = False
            ui_box_program['u_use_solid_color'].value = True

            if "green" in color_tag:
                ui_box_program['u_solid_color'].value = (0.2, 0.9, 0.3, 1.0)
            elif "red" in color_tag:
                ui_box_program['u_solid_color'].value = (0.9, 0.15, 0.15, 1.0)
            elif "blue" in color_tag:
                ui_box_program['u_solid_color'].value = (0.2, 0.45, 0.9, 1.0)
            else:
                ui_box_program['u_solid_color'].value = (0.9, 0.9, 0.9, 1.0)

            self.engine.ctx.disable(moderngl.DEPTH_TEST)
            vao.render()
            self.engine.ctx.enable(moderngl.DEPTH_TEST)
        except Exception:
            pass
        finally:
            if vbo is not None:
                vbo.release()
            if vao is not None:
                vao.release()

        ui_box_program['u_use_solid_color'].value = False

    def play_tick(self):
        if hasattr(self.engine, 'audio_manager') and self.engine.audio_manager:
            self.engine.audio_manager.play_sfx("text_tick", randomize_pitch=True, volume=0.5)

    def play_select(self):
        if hasattr(self.engine, 'audio_manager') and self.engine.audio_manager:
            self.engine.audio_manager.play_sfx("collect_coin", randomize_pitch=False, volume=0.4)