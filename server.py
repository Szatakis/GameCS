#!/usr/bin/env python3  # Uruchamia serwer tym samym interpreterem Python, który wskazuje system.
"""Prosty, autorytatywny serwer LAN dla gry 2D uruchamianej w przeglądarce."""  # Opisuje rolę tego modułu.
import json  # Koduje i dekoduje komunikaty HTTP w formacie JSON.
import math  # Oblicza odległości, kierunki i kolizje.
import random  # Losuje kody pokoi i zachowanie botów.
import os  # Odczytuje opcjonalny port ustawiony przez plik startowy Windows.
import threading  # Chroni wspólny stan gry i uruchamia symulację.
import time  # Mierzy czas klatek, cooldownów i aktywności graczy.
import uuid  # Nadaje graczom unikalne identyfikatory.
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer  # Udostępnia HTTP bez zewnętrznych bibliotek.
from pathlib import Path  # Odczytuje plik strony względem lokalizacji serwera.
from urllib.parse import parse_qs, urlparse  # Parsuje adres i parametry zapytania.

WIDTH = 1920  # Ustala szerokość większej areny w jednostkach świata gry.
HEIGHT = 1200  # Ustala wysokość większej areny w jednostkach świata gry.
TICK_RATE = 0.05  # Ustawia krok symulacji na 20 klatek na sekundę.
ROUND_TO_WIN = 5  # Ustala liczbę wygranych rund potrzebnych do zwycięstwa w meczu.
PLAYER_SPEED = 230  # Ustala prędkość biegu gracza w pikselach na sekundę.
BOT_SPEED = 155  # Ustala prędkość ruchu bota w pikselach na sekundę.
MAGAZINE_SIZE = 12  # Ustala liczbę nabojów w magazynku.
RELOAD_TIME = 1.35  # Ustala czas przeładowania broni w sekundach.
MAX_PLAYERS = {"5v5": 10, "1v1": 2, "bot": 1}  # Określa limit ludzi w każdym trybie.
PORT = int(os.environ.get("PORT", os.environ.get("CS2D_PORT", "8000")))  # Render przekazuje port przez zmienną środowiskową PORT, a lokalnie używa domyślnego portu 8000.
WALLS = [  # Definiuje przeszkody na rozbudowanej arenie.
    {"x": 260, "y": 220, "w": 220, "h": 54},
    {"x": 1440, "y": 220, "w": 220, "h": 54},
    {"x": 260, "y": 926, "w": 220, "h": 54},
    {"x": 1440, "y": 926, "w": 220, "h": 54},
    {"x": 820, "y": 500, "w": 280, "h": 200},
    {"x": 540, "y": 560, "w": 150, "h": 80},
    {"x": 1230, "y": 560, "w": 150, "h": 80},
    {"x": 900, "y": 180, "w": 120, "h": 180},
    {"x": 900, "y": 840, "w": 120, "h": 180},
]
ROOMS = {}  # Przechowuje aktywne pokoje i ich stan gry.
LOCK = threading.RLock()  # Synchronizuje dostęp HTTP i wątek symulacji.
PAGE = Path(__file__).with_name("index.html")  # Wskazuje stronę klienta obok tego pliku.


def new_player(player_id, name, team, x, y, is_bot=False):  # Tworzy gracza lub bota ze stanem początkowym.
    return {  # Zwraca kompletny stan aktora.
        "id": player_id,  # Zapisuje identyfikator aktora.
        "name": name[:16],  # Ogranicza nazwę wyświetlaną w interfejsie.
        "team": team,  # Przypisuje gracza do czerwonej lub niebieskiej drużyny.
        "x": x,  # Ustawia początkową pozycję poziomą.
        "y": y,  # Ustawia początkową pozycję pionową.
        "hp": 100,  # Ustawia początkowe zdrowie.
        "ammo": MAGAZINE_SIZE,  # Załadowuje pełny magazynek na start.
        "reserve": 48,  # Ustawia zapas amunicji na rundę.
        "reload_ends_at": 0.0,  # Oznacza, że broń nie jest w trakcie przeładowania.
        "alive": True,  # Oznacza aktora jako żywego.
        "angle": 0.0,  # Ustawia początkowy kierunek patrzenia.
        "input": {"up": False, "down": False, "left": False, "right": False, "fire": False, "reload": False, "sprint": False, "aimX": x, "aimY": y},  # Przechowuje ostatnie sterowanie.
        "last_shot": 0.0,  # Zapobiega natychmiastowemu strzałowi przed upływem cooldownu.
        "last_seen": time.monotonic(),  # Zapisuje czas ostatniej aktywności sieciowej.
        "bot": is_bot,  # Rozróżnia bota od gracza połączonego z sieci.
        "kills": 0,  # Inicjalizuje licznik eliminacji.
        "bot_target_id": None,
        "bot_target_x": x,
        "bot_target_y": y,
        "bot_target_time": time.monotonic(),
        "bot_strafe": 1,
        "bot_strafe_until": 0.0,
        "bot_aim_jitter": 0.0,
    }  # Kończy tworzenie stanu aktora.


def spawn_player(player, room):  # Ustawia aktora na właściwym polu startowym.
    team_index = 0 if player["team"] == "red" else 1  # Wybiera stronę areny na podstawie drużyny.
    base_x = 110 if team_index == 0 else WIDTH - 110  # Ustawia punkt startowy przy odpowiedniej krawędzi.
    offset = random.randint(-180, 180)  # Rozsuwa graczy startujących w tej samej drużynie.
    player["x"] = base_x  # Ustawia pozycję poziomą odrodzenia.
    player["y"] = max(55, min(HEIGHT - 55, HEIGHT / 2 + offset))  # Ustawia bezpieczną pozycję pionową.
    player["hp"] = 100  # Przywraca pełne zdrowie.
    player["ammo"] = MAGAZINE_SIZE  # Daje pełny magazynek na początku rundy.
    player["reserve"] = 48  # Uzupełnia zapas amunicji przed nową rundą.
    player["reload_ends_at"] = 0.0  # Anuluje przeładowanie z poprzedniej rundy.
    player["alive"] = True  # Wskrzesza aktora na początek rundy.


def make_room(mode):  # Przygotowuje nowy pokój dla wybranego trybu.
    room = {  # Tworzy obiekt stanu rozgrywki.
        "mode": mode,  # Zapamiętuje wybrany tryb.
        "players": {},  # Inicjalizuje słownik ludzi i botów.
        "bullets": [],  # Inicjalizuje listę aktywnych pocisków.
        "scores": {"red": 0, "blue": 0},  # Zeruje wynik rund dla obu drużyn.
        "round": 1,  # Rozpoczyna pierwszy numer rundy.
        "round_ends_at": 0.0,  # Oznacza, że runda obecnie trwa.
        "winner": None,  # Oznacza brak zwycięzcy całego meczu.
        "created": time.monotonic(),  # Umożliwia usuwanie pustych pokoi.
        "last_tick": time.monotonic(),  # Inicjalizuje pomiar czasu symulacji.
    }  # Kończy tworzenie pokoju.
    if mode == "bot":  # Sprawdza, czy pokój ma zawierać przeciwnika sterowanego przez komputer.
        bot = new_player("bot", "BOT", "blue", WIDTH - 110, HEIGHT / 2, True)  # Tworzy przeciwnika komputerowego.
        room["players"]["bot"] = bot  # Dodaje bota do stanu pokoju.
    return room  # Zwraca przygotowany pokój.


def circle_hits_wall(x, y, radius=15):  # Sprawdza, czy aktor nachodzi na prostokątną przeszkodę.
    for wall in WALLS:  # Sprawdza wszystkie ściany areny.
        closest_x = max(wall["x"], min(x, wall["x"] + wall["w"]))  # Znajduje najbliższy punkt ściany poziomą.
        closest_y = max(wall["y"], min(y, wall["y"] + wall["h"]))  # Znajduje najbliższy punkt ściany pionowo.
        if math.hypot(x - closest_x, y - closest_y) < radius:  # Porównuje odległość z promieniem aktora.
            return True  # Zgłasza kolizję ze ścianą.
    return False  # Potwierdza, że aktor nie dotyka żadnej ściany.


def move_player(player, dx, dy, speed, dt):  # Przesuwa aktora i blokuje go na ścianach oraz granicach mapy.
    next_x = max(20, min(WIDTH - 20, player["x"] + dx * speed * dt))  # Oblicza nową pozycję poziomą.
    next_y = max(20, min(HEIGHT - 20, player["y"] + dy * speed * dt))  # Oblicza nową pozycję pionową.
    if not circle_hits_wall(next_x, player["y"]):  # Sprawdza ruch poziomy osobno, aby umożliwić ślizganie przy ścianie.
        player["x"] = next_x  # Zatwierdza nieblokowany ruch poziomy.
    if not circle_hits_wall(player["x"], next_y):  # Sprawdza ruch pionowy osobno, aby umożliwić ślizganie przy ścianie.
        player["y"] = next_y  # Zatwierdza nieblokowany ruch pionowy.


def choose_bot_input(bot, room, now):  # Ustawia kierunek ruchu i celowania bota.
    enemies = [p for p in room["players"].values() if p["alive"] and p["team"] != bot["team"]]  # Wybiera żywych przeciwników.
    if not enemies:  # Sprawdza, czy bot ma aktywny cel.
        bot["input"].update({"up": False, "down": False, "left": False, "right": False, "fire": False})  # Zatrzymuje bota bez celu.
        return  # Kończy aktualizację bota bez przeciwnika.
    target = min(enemies, key=lambda p: math.hypot(p["x"] - bot["x"], p["y"] - bot["y"]))
    dx = target["x"] - bot["x"]
    dy = target["y"] - bot["y"]
    distance = max(1.0, math.hypot(dx, dy))
    same_target = bot["bot_target_id"] == target["id"]
    elapsed = max(0.05, min(0.5, now - bot["bot_target_time"])) if same_target else 0.05
    target_vx = (target["x"] - bot["bot_target_x"]) / elapsed if same_target else 0.0
    target_vy = (target["y"] - bot["bot_target_y"]) / elapsed if same_target else 0.0
    bot["bot_target_id"] = target["id"]
    bot["bot_target_x"], bot["bot_target_y"] = target["x"], target["y"]
    bot["bot_target_time"] = now
    if now >= bot["bot_strafe_until"]:
        bot["bot_strafe"] = random.choice((-1, 1))
        bot["bot_strafe_until"] = now + random.uniform(0.65, 1.25)
        bot["bot_aim_jitter"] = random.uniform(-7, 7)

    def clear_shot(x1, y1, x2, y2, radius=3):
        for wall in WALLS:
            left, right = wall["x"] - radius, wall["x"] + wall["w"] + radius
            top, bottom = wall["y"] - radius, wall["y"] + wall["h"] + radius
            t_min, t_max = 0.0, 1.0
            for origin, delta, lower, upper in ((x1, x2 - x1, left, right), (y1, y2 - y1, top, bottom)):
                if abs(delta) < 1e-9:
                    if origin < lower or origin > upper:
                        break
                else:
                    near, far = (lower - origin) / delta, (upper - origin) / delta
                    t_min, t_max = max(t_min, min(near, far)), min(t_max, max(near, far))
                    if t_min > t_max:
                        break
            else:
                if t_max >= 0 and t_min <= 1:
                    return False
        return True

    visible = clear_shot(bot["x"], bot["y"], target["x"], target["y"])
    travel_time = min(0.45, distance / 570)
    bot["input"]["aimX"] = target["x"] + target_vx * travel_time + bot["bot_aim_jitter"]
    bot["input"]["aimY"] = target["y"] + target_vy * travel_time + bot["bot_aim_jitter"] * 0.6
    bot["input"]["fire"] = visible and distance < 760

    if visible:
        approach = 0.8 if distance > 310 else -0.75 if distance < 185 else 0.0
        move_x = dx / distance * approach - dy / distance * bot["bot_strafe"] * 0.62
        move_y = dy / distance * approach + dx / distance * bot["bot_strafe"] * 0.62
    else:
        nodes = [(bot["x"], bot["y"]), (target["x"], target["y"])]
        for wall in WALLS:
            for point in ((wall["x"] - 24, wall["y"] - 24),
                          (wall["x"] + wall["w"] + 24, wall["y"] - 24),
                          (wall["x"] - 24, wall["y"] + wall["h"] + 24),
                          (wall["x"] + wall["w"] + 24, wall["y"] + wall["h"] + 24)):
                if 24 <= point[0] <= WIDTH - 24 and 24 <= point[1] <= HEIGHT - 24 and not circle_hits_wall(*point, radius=16):
                    nodes.append(point)
        distances = [float("inf")] * len(nodes)
        previous = [None] * len(nodes)
        visited = set()
        distances[0] = 0.0
        for _ in nodes:
            current = min((i for i in range(len(nodes)) if i not in visited), key=lambda i: distances[i], default=None)
            if current is None or distances[current] == float("inf") or current == 1:
                break
            visited.add(current)
            for neighbor, point in enumerate(nodes):
                if neighbor in visited or neighbor == current:
                    continue
                if clear_shot(*nodes[current], *point, radius=15):
                    cost = distances[current] + math.hypot(point[0] - nodes[current][0], point[1] - nodes[current][1])
                    if cost < distances[neighbor]:
                        distances[neighbor], previous[neighbor] = cost, current
        route = 1
        while previous[route] not in (None, 0):
            route = previous[route]
        waypoint = nodes[route] if previous[1] is not None else nodes[1]
        move_x, move_y = waypoint[0] - bot["x"], waypoint[1] - bot["y"]

    magnitude = math.hypot(move_x, move_y) or 1.0
    move_x, move_y = move_x / magnitude, move_y / magnitude
    bot["input"]["left"] = move_x < -0.2
    bot["input"]["right"] = move_x > 0.2
    bot["input"]["up"] = move_y < -0.2
    bot["input"]["down"] = move_y > 0.2
    bot["input"]["sprint"] = not visible and distance > 360


def update_room(room, now):  # Aktualizuje ruch, pociski, eliminacje i koniec rundy.
    dt = max(0.0, min(0.1, now - room["last_tick"]))  # Ogranicza skok symulacji po chwilowym zatrzymaniu serwera.
    room["last_tick"] = now  # Zapisuje czas bieżącej klatki.
    if room["winner"]:  # Sprawdza, czy cały mecz został już rozstrzygnięty.
        return  # Zatrzymuje symulację po wyłonieniu zwycięzcy.
    if room["round_ends_at"]:  # Sprawdza, czy trwa przerwa między rundami.
        if now >= room["round_ends_at"]:  # Sprawdza, czy przerwa dobiegła końca.
            room["round"] += 1  # Rozpoczyna kolejną rundę.
            room["round_ends_at"] = 0.0  # Wznawia aktywną rozgrywkę.
            room["bullets"].clear()  # Usuwa pociski pozostałe z poprzedniej rundy.
            for player in room["players"].values():  # Przygotowuje wszystkich aktorów do nowej rundy.
                spawn_player(player, room)  # Odrodza aktora z pełnym zdrowiem.
        return  # Pomija ruch podczas krótkiej przerwy między rundami.
    for player in list(room["players"].values()):  # Aktualizuje wszystkich graczy w pokoju.
        if not player["alive"]:  # Pomija poległych graczy do początku kolejnej rundy.
            continue  # Przechodzi do następnego gracza.
        if player["bot"]:  # Wybiera sterowanie automatyczne dla bota.
            choose_bot_input(player, room, now)  # Aktualizuje decyzje bota dla bieżącej klatki.
        controls = player["input"]  # Pobiera ostatnie sterowanie tego aktora.
        if player["reload_ends_at"] and now >= player["reload_ends_at"]:  # Sprawdza, czy przeładowanie dobiegło końca.
            loaded = min(MAGAZINE_SIZE - player["ammo"], player["reserve"])  # Oblicza liczbę nabojów do przeniesienia z zapasu.
            player["ammo"] += loaded  # Uzupełnia magazynek po zakończeniu przeładowania.
            player["reserve"] -= loaded  # Zmniejsza zapas o załadowane naboje.
            player["reload_ends_at"] = 0.0  # Oznacza koniec przeładowania.
        if controls["reload"] and not player["reload_ends_at"] and player["ammo"] < MAGAZINE_SIZE and player["reserve"] > 0:  # Rozpoczyna przeładowanie na żądanie.
            player["reload_ends_at"] = now + RELOAD_TIME  # Ustawia moment zakończenia przeładowania.
        if player["ammo"] == 0 and player["reserve"] > 0 and not player["reload_ends_at"]:  # Automatycznie przeładowuje pustą broń.
            player["reload_ends_at"] = now + RELOAD_TIME  # Ustawia czas automatycznego przeładowania.
        dx = int(controls["right"]) - int(controls["left"])  # Wylicza kierunek ruchu poziomego.
        dy = int(controls["down"]) - int(controls["up"])  # Wylicza kierunek ruchu pionowego.
        magnitude = math.hypot(dx, dy) or 1.0  # Normalizuje ruch po skosie do zwykłej prędkości.
        base_speed = BOT_SPEED if player["bot"] else PLAYER_SPEED  # Wybiera prędkość ruchu zależną od aktora.
        sprint_multiplier = 1.35 if controls["sprint"] and not controls["fire"] else 1.0  # Przyspiesza bieg, gdy gracz nie strzela.
        move_player(player, dx / magnitude, dy / magnitude, base_speed * sprint_multiplier, dt)  # Przesuwa aktora z uwzględnieniem sprintu.
        player["angle"] = math.atan2(controls["aimY"] - player["y"], controls["aimX"] - player["x"])  # Aktualizuje kierunek celowania.
        if controls["fire"] and player["ammo"] > 0 and not player["reload_ends_at"] and now - player["last_shot"] >= 0.32:  # Ogranicza szybkostrzelność i wymaga amunicji.
            player["last_shot"] = now  # Zapisuje moment oddania strzału.
            player["ammo"] -= 1  # Zużywa nabój podczas strzału.
            room["bullets"].append({"x": player["x"] + math.cos(player["angle"]) * 19, "y": player["y"] + math.sin(player["angle"]) * 19, "vx": math.cos(player["angle"]) * 570, "vy": math.sin(player["angle"]) * 570, "team": player["team"], "owner": player["id"], "ttl": 1.4})  # Tworzy pocisk lecący w stronę celownika.
    active_bullets = []  # Przygotowuje listę pocisków, które pozostaną aktywne.
    for bullet in room["bullets"]:  # Aktualizuje każdy pocisk.
        bullet["x"] += bullet["vx"] * dt  # Przesuwa pocisk poziomo.
        bullet["y"] += bullet["vy"] * dt  # Przesuwa pocisk pionowo.
        bullet["ttl"] -= dt  # Skraca czas życia pocisku.
        blocked = circle_hits_wall(bullet["x"], bullet["y"], 4)  # Sprawdza, czy pocisk trafił w przeszkodę.
        hit = False  # Inicjalizuje informację o trafieniu.
        for target in room["players"].values():  # Sprawdza trafienie każdego aktora.
            if not target["alive"] or target["team"] == bullet["team"]:  # Pomija poległych i członków własnej drużyny.
                continue  # Przechodzi do następnego aktora.
            if math.hypot(target["x"] - bullet["x"], target["y"] - bullet["y"]) < 19:  # Sprawdza trafienie w promień postaci.
                target["hp"] -= 34  # Zadaje obrażenia przeciwnikowi.
                hit = True  # Oznacza pocisk jako trafiający.
                if target["hp"] <= 0:  # Sprawdza, czy przeciwnik został wyeliminowany.
                    target["hp"] = 0  # Nie pozwala wyświetlać ujemnego zdrowia.
                    target["alive"] = False  # Oznacza przeciwnika jako poległego.
                    owner = room["players"].get(bullet["owner"])  # Odszukuje strzelca pocisku.
                    if owner:  # Sprawdza, czy strzelec nadal należy do pokoju.
                        owner["kills"] += 1  # Zwiększa statystykę eliminacji strzelca.
                break  # Jeden pocisk może trafić tylko jednego aktora.
        if bullet["ttl"] > 0 and not blocked and not hit and -10 < bullet["x"] < WIDTH + 10 and -10 < bullet["y"] < HEIGHT + 10:  # Zachowuje tylko aktywne pociski na mapie.
            active_bullets.append(bullet)  # Dodaje pocisk do następnej klatki.
    room["bullets"] = active_bullets  # Zastępuje listę pocisków aktywnym zestawem.
    present_teams = {player["team"] for player in room["players"].values()}  # Sprawdza, czy w pokoju są obie drużyny.
    living_teams = {player["team"] for player in room["players"].values() if player["alive"]}  # Zlicza drużyny mające żywych graczy.
    if len(present_teams) == 2 and len(living_teams) == 1:  # Przyznaje rundę tylko po dołączeniu obu drużyn.
        winning_team = next(iter(living_teams))  # Pobiera zwycięską drużynę.
        room["scores"][winning_team] += 1  # Dodaje punkt za wygraną rundę.
        room["round_ends_at"] = now + 2.2  # Ustawia krótką przerwę przed kolejną rundą.
        if room["scores"][winning_team] >= ROUND_TO_WIN:  # Sprawdza, czy drużyna wygrała cały mecz.
            room["winner"] = winning_team  # Zapisuje zwycięzcę meczu.


def snapshot(room, player_id):  # Przygotowuje bezpieczny stan pokoju do wysłania klientowi.
    players = []  # Inicjalizuje listę graczy widoczną w interfejsie.
    for player in room["players"].values():  # Przechodzi przez graczy pokoju.
        players.append({key: player[key] for key in ("id", "name", "team", "x", "y", "hp", "alive", "angle", "kills", "ammo", "reserve") } | {"reloading": bool(player["reload_ends_at"])})  # Udostępnia wyłącznie dane potrzebne do wyświetlenia i HUD.
    return {"mode": room["mode"], "players": players, "bullets": room["bullets"], "scores": room["scores"], "round": room["round"], "roundEndsAt": max(0, room["round_ends_at"] - time.monotonic()), "winner": room["winner"], "you": player_id, "walls": WALLS, "width": WIDTH, "height": HEIGHT, "required": MAX_PLAYERS[room["mode"]]}  # Zwraca aktualny stan gry.


class GameHandler(BaseHTTPRequestHandler):  # Obsługuje stronę gry i komunikaty API.
    protocol_version = "HTTP/1.1"  # Umożliwia ponowne używanie połączeń HTTP.

    def send_json(self, status, data):  # Wysyła odpowiedź JSON z właściwymi nagłówkami.
        body = json.dumps(data, separators=(",", ":")).encode("utf-8")  # Koduje odpowiedź do kompaktowego JSON.
        self.send_response(status)  # Ustawia kod odpowiedzi HTTP.
        self.send_header("Content-Type", "application/json; charset=utf-8")  # Oznacza odpowiedź jako JSON UTF-8.
        self.send_header("Content-Length", str(len(body)))  # Ustawia długość treści odpowiedzi.
        self.send_header("Cache-Control", "no-store")  # Zapobiega buforowaniu stanu rozgrywki.
        self.send_header("Access-Control-Allow-Origin", "*")  # Pozwala klientom otwartym z innego adresu połączyć się z serwerem LAN.
        self.end_headers()  # Kończy nagłówki odpowiedzi.
        self.wfile.write(body)  # Wysyła zakodowany stan do klienta.

    def read_json(self):  # Odczytuje i waliduje niewielkie żądanie JSON.
        length = int(self.headers.get("Content-Length", "0"))  # Odczytuje wielkość żądania.
        if length < 1 or length > 16384:  # Odrzuca brakujące lub nadmiernie duże żądania.
            raise ValueError("Nieprawidłowy rozmiar żądania.")  # Zgłasza czytelny błąd walidacji.
        data = json.loads(self.rfile.read(length).decode("utf-8"))  # Dekoduje treść żądania jako JSON.
        if not isinstance(data, dict):  # Wymaga obiektu JSON jako głównej struktury.
            raise ValueError("Żądanie musi być obiektem JSON.")  # Zgłasza błąd niepoprawnego formatu.
        return data  # Zwraca zwalidowane dane.

    def do_GET(self):  # Obsługuje stronę startową oraz odczyt stanu gry.
        url = urlparse(self.path)  # Rozdziela ścieżkę i parametry adresu.
        if url.path == "/":  # Sprawdza żądanie strony gry.
            try:  # Obsługuje brak pliku strony wprost.
                body = PAGE.read_bytes()  # Odczytuje stronę z katalogu serwera.
            except OSError as error:  # Przechwytuje wyłącznie konkretny błąd dostępu do pliku.
                self.send_json(500, {"error": "Nie można odczytać index.html: " + str(error)})  # Zwraca błąd serwera widoczny dla klienta.
                return  # Kończy obsługę żądania strony.
            self.send_response(200)  # Ustawia udaną odpowiedź strony.
            self.send_header("Content-Type", "text/html; charset=utf-8")  # Ustawia typ MIME strony.
            self.send_header("Content-Length", str(len(body)))  # Ustawia rozmiar strony.
            self.send_header("Access-Control-Allow-Origin", "*")  # Pozwala pobrać stronę także klientowi z innego źródła.
            self.end_headers()  # Kończy nagłówki strony.
            self.wfile.write(body)  # Wysyła stronę do przeglądarki.
            return  # Kończy obsługę strony.
        if url.path == "/api/state":  # Sprawdza żądanie aktualnego stanu pokoju.
            query = parse_qs(url.query)  # Parsuje parametry identyfikatora pokoju i gracza.
            room_id = query.get("room", [""])[0]  # Odczytuje kod pokoju.
            player_id = query.get("player", [""])[0]  # Odczytuje identyfikator gracza.
            with LOCK:  # Chroni spójny odczyt stanu pokoju.
                room = ROOMS.get(room_id)  # Wyszukuje istniejący pokój.
                if not room or player_id not in room["players"]:  # Sprawdza, czy gracz nadal należy do pokoju.
                    self.send_json(404, {"error": "Pokój lub gracz już nie istnieje."})  # Informuje klienta o utracie sesji.
                    return  # Kończy obsługę błędnego odczytu.
                room["players"][player_id]["last_seen"] = time.monotonic()  # Odświeża aktywność gracza.
                self.send_json(200, snapshot(room, player_id))  # Zwraca aktualny stan gry.
            return  # Kończy obsługę stanu gry.
        self.send_json(404, {"error": "Nie znaleziono żądanej ścieżki."})  # Zwraca jasny komunikat dla nieznanej ścieżki.

    def do_OPTIONS(self):  # Obsługuje kontrolne żądania przeglądarki przed wywołaniem API z innego źródła.
        self.send_response(204)  # Potwierdza, że serwer obsługuje zapytania między źródłami.
        self.send_header("Access-Control-Allow-Origin", "*")  # Zezwala na połączenie z dowolnej strony-klienta.
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")  # Ogranicza połączenie do metod używanych przez grę.
        self.send_header("Access-Control-Allow-Headers", "Content-Type")  # Zezwala na nagłówek JSON wysyłany przez przeglądarkę.
        self.send_header("Content-Length", "0")  # Informuje przeglądarkę, że odpowiedź nie ma treści.
        self.end_headers()  # Kończy nagłówki odpowiedzi kontrolnej.

    def do_POST(self):  # Obsługuje dołączanie, sterowanie, restart i opuszczanie pokoju.
        try:  # Zamienia błędy wejściowe w zrozumiałe odpowiedzi HTTP.
            data = self.read_json()  # Odczytuje żądanie jako obiekt JSON.
        except (ValueError, json.JSONDecodeError, UnicodeDecodeError) as error:  # Przechwytuje błędne dane wejściowe.
            self.send_json(400, {"error": "Nieprawidłowe żądanie: " + str(error)})  # Zwraca błąd walidacji klienta.
            return  # Kończy obsługę błędnego żądania.
        if self.path == "/api/join":  # Obsługuje utworzenie pokoju lub dołączenie do niego.
            self.join_game(data)  # Przekazuje walidację i dołączanie do pomocniczej metody.
            return  # Kończy obsługę dołączania.
        room_id = str(data.get("room", ""))  # Pobiera kod pokoju z żądania.
        player_id = str(data.get("player", ""))  # Pobiera identyfikator gracza z żądania.
        with LOCK:  # Chroni wspólny stan przed równoległymi żądaniami.
            room = ROOMS.get(room_id)  # Wyszukuje pokój należący do żądania.
            player = room["players"].get(player_id) if room else None  # Wyszukuje aktora tylko w istniejącym pokoju.
            if not player:  # Sprawdza, czy gracz może wykonać operację.
                self.send_json(404, {"error": "Nie znaleziono gracza w tym pokoju."})  # Zwraca informację o nieistniejącej sesji.
                return  # Kończy obsługę żądania.
            player["last_seen"] = time.monotonic()  # Odświeża aktywność gracza.
            if self.path in ("/api/input", "/api/tick"):  # Obsługuje sterowanie lub pojedyncze żądanie synchronizacji.
                if player["bot"]:  # Blokuje próby ręcznego sterowania botem.
                    self.send_json(403, {"error": "Sterowanie botem nie jest dozwolone."})  # Zwraca odmowę dostępu do bota.
                    return  # Kończy obsługę sterowania botem.
                controls = data.get("input", {})  # Odczytuje przesłane przyciski i współrzędne celowania.
                if not isinstance(controls, dict):  # Sprawdza format wejścia sterowania.
                    self.send_json(400, {"error": "Pole input musi być obiektem JSON."})  # Informuje o niewłaściwym formacie wejścia.
                    return  # Kończy obsługę nieprawidłowego sterowania.
                for key in ("up", "down", "left", "right", "fire", "reload", "sprint"):  # Ogranicza sterowanie do znanych przycisków.
                    player["input"][key] = controls.get(key) is True  # Akceptuje jedynie jawne wartości logiczne.
                for key, fallback in (("aimX", player["x"]), ("aimY", player["y"])):  # Waliduje współrzędne celownika.
                    value = controls.get(key, fallback)  # Odczytuje współrzędną lub używa bieżącej pozycji.
                    if isinstance(value, (int, float)) and math.isfinite(value):  # Odrzuca tekst, nieskończoność i NaN.
                        player["input"][key] = max(-1000, min(2000, float(value)))  # Ogranicza współrzędne do rozsądnego zakresu.
                if self.path == "/api/tick":  # Sprawdza, czy klient od razu oczekuje stanu pokoju.
                    self.send_json(200, snapshot(room, player_id))  # Zwraca stan gry bez drugiego żądania HTTP.
                else:  # Obsługuje starszy endpoint wysyłający wyłącznie wejście.
                    self.send_json(200, {"ok": True})  # Potwierdza przyjęcie sterowania.
                return  # Kończy obsługę aktualizacji wejścia.
            if self.path == "/api/restart":  # Obsługuje ponowne uruchomienie meczu.
                if not room["winner"]:  # Pozwala restartować wyłącznie zakończony mecz.
                    self.send_json(409, {"error": "Mecz nadal trwa."})  # Informuje o braku możliwości restartu.
                    return  # Kończy obsługę przedwczesnego restartu.
                room["scores"] = {"red": 0, "blue": 0}  # Zeruje wynik meczu.
                room["round"] = 1  # Przywraca numer pierwszej rundy.
                room["winner"] = None  # Usuwa wynik poprzedniego meczu.
                room["round_ends_at"] = 0.0  # Wznawia rundę bez oczekiwania.
                room["bullets"].clear()  # Usuwa pociski poprzedniego meczu.
                for actor in room["players"].values():  # Przygotowuje wszystkich graczy do nowego meczu.
                    spawn_player(actor, room)  # Przywraca zdrowie i pozycję startową.
                self.send_json(200, {"ok": True})  # Potwierdza restart meczu.
                return  # Kończy obsługę restartu.
            if self.path == "/api/leave":  # Obsługuje wyjście gracza z pokoju.
                del room["players"][player_id]  # Usuwa gracza z bieżącego pokoju.
                if not any(not actor["bot"] for actor in room["players"].values()):  # Sprawdza, czy pozostał człowiek.
                    ROOMS.pop(room_id, None)  # Usuwa pokój bez graczy, także powiązanego bota.
                self.send_json(200, {"ok": True})  # Potwierdza opuszczenie pokoju.
                return  # Kończy obsługę wyjścia.
        self.send_json(404, {"error": "Nie znaleziono żądanej operacji."})  # Informuje o nieobsługiwanej ścieżce API.

    def join_game(self, data):  # Waliduje tryb i zapisuje gracza w pokoju.
        mode = data.get("mode")  # Odczytuje wybrany tryb gry.
        if mode not in MAX_PLAYERS:  # Dopuszcza wyłącznie znane tryby.
            self.send_json(400, {"error": "Wybierz tryb 5v5, 1v1 lub 1vBOT."})  # Zwraca listę poprawnych trybów.
            return  # Kończy obsługę nieznanego trybu.
        room_id = "BOT-" + uuid.uuid4().hex[:5].upper() if mode == "bot" else "LAN-" + mode.upper()  # Łączy graczy na tym samym serwerze w jeden mecz trybu.
        name = str(data.get("name", "Gracz")).strip()[:16] or "Gracz"  # Oczyszcza i ogranicza nazwę gracza.
        with LOCK:  # Chroni tworzenie pokoi i przydział drużyn.
            room = ROOMS.get(room_id)  # Sprawdza, czy pokój już istnieje.
            if room and room["mode"] != mode:  # Blokuje mieszanie różnych trybów w jednym pokoju.
                self.send_json(409, {"error": "Ten kod pokoju jest już używany w innym trybie."})  # Informuje o konflikcie trybu.
                return  # Kończy obsługę konfliktu.
            if not room:  # Sprawdza, czy trzeba utworzyć pokój.
                room = make_room(mode)  # Inicjalizuje nowy pokój w wybranym trybie.
                ROOMS[room_id] = room  # Zapisuje pokój pod jego kodem.
            humans = [actor for actor in room["players"].values() if not actor["bot"]]  # Pobiera ludzi już dołączonych do pokoju.
            if len(humans) >= MAX_PLAYERS[mode]:  # Sprawdza, czy pokój nie jest pełny.
                self.send_json(409, {"error": "Pokój jest pełny."})  # Informuje klienta o limicie.
                return  # Kończy obsługę pełnego pokoju.
            if mode == "5v5":  # Dobiera drużynę tak, aby liczba graczy była wyrównana.
                red_count = sum(actor["team"] == "red" for actor in humans)  # Liczy graczy czerwonej drużyny.
                blue_count = sum(actor["team"] == "blue" for actor in humans)  # Liczy graczy niebieskiej drużyny.
                team = "red" if red_count <= blue_count else "blue"  # Wybiera drużynę z mniejszą liczbą graczy.
            else:  # Ustawia drużyny dla pojedynku jeden na jednego.
                team = "red" if not humans else "blue"  # Pierwszy gracz jest czerwony, kolejny niebieski.
            player_id = uuid.uuid4().hex  # Generuje prywatny identyfikator nowego gracza.
            x = 110 if team == "red" else WIDTH - 110  # Wybiera stronę areny dla nowego gracza.
            player = new_player(player_id, name, team, x, HEIGHT / 2)  # Przygotowuje początkowy stan gracza.
            room["players"][player_id] = player  # Dodaje gracza do pokoju.
            self.send_json(200, {"room": room_id, "player": player_id, "mode": mode, "team": team})  # Zwraca dane sesji przeglądarce.

    def log_message(self, format_string, *args):  # Ogranicza logowanie do żądań serwera, bez sekretów sesji.
        return  # Pomija szum standardowego logu HTTP.


def game_loop():  # Uruchamia stałą symulację wszystkich aktywnych pokoi.
    while True:  # Pracuje przez cały czas działania serwera.
        started = time.monotonic()  # Mierzy czas początku klatki symulacji.
        with LOCK:  # Blokuje pokoje podczas aktualizacji ich stanu.
            for room_id, room in list(ROOMS.items()):  # Przechodzi po wszystkich pokojach.
                stale = [player_id for player_id, player in room["players"].items() if not player["bot"] and started - player["last_seen"] > 35]  # Wykrywa klientów rozłączonych przez ponad 35 sekund.
                for player_id in stale:  # Usuwa nieaktywne połączenia.
                    room["players"].pop(player_id, None)  # Usuwa gracza, który przestał odpowiadać.
                if not any(not player["bot"] for player in room["players"].values()):  # Sprawdza, czy w pokoju pozostał człowiek.
                    ROOMS.pop(room_id, None)  # Usuwa pusty pokój.
                    continue  # Pomija symulację usuniętego pokoju.
                update_room(room, started)  # Wykonuje krok symulacji pokoju.
        elapsed = time.monotonic() - started  # Oblicza czas wykonania tej klatki.
        time.sleep(max(0.001, TICK_RATE - elapsed))  # Utrzymuje stałe tempo pracy bez obciążania procesora.


def main():  # Uruchamia serwer dostępny w sieci lokalnej.
    if not 1 <= PORT <= 65535:  # Sprawdza, czy port mieści się w zakresie TCP.
        raise SystemExit("Port musi być liczbą z zakresu 1–65535.")  # Kończy uruchamianie z jasnym komunikatem o błędnym porcie.
    threading.Thread(target=game_loop, daemon=True, name="game-loop").start()  # Startuje symulację w tle.
    server = ThreadingHTTPServer(("0.0.0.0", PORT), GameHandler)  # Nasłuchuje na wszystkich kartach sieciowych wybranego portu.
    print(f"CS2D LAN działa: http://localhost:{PORT}")  # Podaje adres lokalny dla komputera hosta.
    print(f"Inni gracze: otwórzcie grę i wpiszcie IP hosta oraz port {PORT}.")  # Przypomina, jakie dane podać w lobby.
    try:  # Pozwala serwerowi zakończyć się po Ctrl+C.
        server.serve_forever()  # Obsługuje żądania przeglądarek do zatrzymania programu.
    except KeyboardInterrupt:  # Rozpoznaje standardowe zatrzymanie z klawiatury.
        print("\nZamykanie serwera gry.")  # Potwierdza zatrzymanie serwera.
    finally:  # Zamyka port także po błędzie pracy serwera.
        server.server_close()  # Zwalnia używany port.


if __name__ == "__main__":  # Uruchamia serwer tylko przy bezpośrednim starcie pliku.
    main()  # Startuje pętlę sieciową gry.
