# CS2D LAN

Prosta, przeglądarkowa strzelanka 2D działająca w sieci lokalnej. Serwer używa wyłącznie biblioteki standardowej Pythona; nie trzeba instalować dodatkowych pakietów.

## Uruchomienie na Windows

1. Skopiuj cały folder gry na komputer hosta — `start.bat`, `server.py` i `index.html` muszą pozostać razem.
2. Zainstaluj Python 3, jeśli nie jest dostępny w systemie hosta.
3. Uruchom `start.bat` dwukrotnym kliknięciem. Serwer domyślnie nasłuchuje na porcie `8000`; możesz też uruchomić `start.bat 8001`, aby wybrać inny port.
4. Host otwiera stronę `http://localhost:8000` (albo `http://localhost:PORT`, jeśli wybrano inny port).
5. Na komputerze hosta uruchom `ipconfig`, odczytaj adres IPv4 karty sieciowej i podaj go kolegom.
6. Pozostali gracze otwierają `http://IP-HOSTA:PORT` albo lokalną kopię `index.html`. W lobby każdy wpisuje ten sam adres IP hosta i port, np. `192.168.1.25` oraz `8000`, wybiera ten sam tryb i klika „Dołącz do meczu”. Host może wpisać `127.0.0.1`.
7. Jeśli Zapora Windows o to zapyta, zezwól Pythonowi na komunikację w sieci prywatnej. Wszyscy gracze muszą być w tej samej sieci Wi-Fi lub LAN.

Zatrzymanie serwera: `Ctrl+C` w oknie uruchomionego `start.bat`.

## Tryby gry

- **5 na 5** — jeden wspólny mecz dla maksymalnie 10 osób łączących się z tym samym serwerem; gracze są przypisywani do mniej licznej drużyny.
- **Turniej 1 na 1** — jeden wspólny pojedynek dla dwóch osób łączących się z tym samym serwerem.
- **1 na BOT** — osobny trening z komputerowym przeciwnikiem dla każdego gracza.

Mecz wygrywa pierwsza drużyna, która zdobędzie 5 rund. Gracze muszą wpisać adres hosta, ten sam port i wybrać ten sam tryb.

## Sterowanie

- **W A S D** lub **strzałki** — ruch.
- **Mysz** — celowanie.
- **Lewy przycisk myszy** — strzelanie.

Wymagana jest klawiatura i mysz. Gra jest prototypem — nie obsługuje kont, matchmakingu przez Internet ani dedykowanej ochrony antycheat.
