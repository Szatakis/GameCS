@echo off
rem Przechodzi do folderu, w którym znajdują się serwer i pliki gry.
cd /d "%~dp0"
rem Zatrzymuje uruchamianie, jeśli nie udało się wejść do folderu gry.
if errorlevel 1 goto folder_error
rem Pozwala uruchomić serwer na innym porcie po podaniu go jako argumentu, np. start.bat 8001.
if not "%~1"=="" set "CS2D_PORT=%~1"
rem Sprawdza, czy w systemie jest dostępny launcher Pythona dla Windows.
where py >nul 2>&1
rem Wybiera launcher Pythona, jeśli jest dostępny.
if not errorlevel 1 goto use_py
rem Sprawdza, czy polecenie python jest dostępne w systemie.
where python >nul 2>&1
rem Wybiera polecenie python, jeśli launcher py nie jest dostępny.
if not errorlevel 1 goto use_python
rem Informuje o braku wymaganego środowiska Python.
echo Nie znaleziono Pythona. Zainstaluj Python 3 i uruchom ponownie start.bat.
rem Pozostawia okno otwarte, aby można było przeczytać komunikat.
pause
rem Zwraca kod błędu, bo serwer nie mógł zostać uruchomiony.
exit /b 1
:use_py
rem Uruchamia serwer Python 3 przez launcher Windows.
py -3 server.py
rem Przechodzi do wspólnego zakończenia po zatrzymaniu serwera.
goto finished
:use_python
rem Uruchamia serwer przez polecenie python.
python server.py
:finished
rem Wyświetla informację po zamknięciu serwera.
echo Serwer zostal zatrzymany.
rem Pozostawia okno otwarte po zamknięciu gry.
pause
rem Kończy działanie pliku startowego.
exit /b 0
:folder_error
rem Informuje, że nie można uruchomić gry z jej folderu.
echo Nie mozna otworzyc folderu gry.
rem Pozostawia okno otwarte, aby można było przeczytać błąd.
pause
rem Zwraca kod błędu folderu.
exit /b 1
