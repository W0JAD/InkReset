# InkReset

**Autor: AWNEX Group**

Prosty program dla Windows do resetowania liczników zużytego tuszu (waste ink counter) w drukarkach Epson. Działa podobnie jak WICReset, ale bez płatnych kluczy.

![Liczniki](docs/liczniki.png)

## Co potrafi
**Wykrywanie drukarek**
- przy starcie program sam znajduje drukarki Epson podłączone przez **USB** i w **sieci lokalnej**
- USB jest sprawdzane co 3 s: podłączenie albo odłączenie kabla od razu widać na liście
- drukarki są na liście z oznaczeniem USB/LAN; klikasz tę, na której chcesz pracować
- drukarkę sieciową można też dodać ręcznie po adresie IP

**Liczniki** (zakładka *Liczniki*)
- liczniki zużytego tuszu, poziom tuszu, numer seryjny, status
- **reset liczników** (zapis do EEPROM sprawdzany ponownym odczytem) i **reset tymczasowy** (komenda `rw`) dla drukarek z zablokowanym firmware

**Serwis** (zakładka *Serwis*)
- **test dysz**, **czyszczenie głowicy**, **czyszczenie intensywne**, **wzór testowy kolorów**
- **automatyczne wyłączanie** drukarki (wyłączone / 15 min … 12 godz.)
- **kopia zapasowa EEPROM** do pliku `.json`

**Informacje** (zakładka *Informacje*)
- firmware, ID głowicy, MAC, liczniki wydrukowanych stron, przejść głowicy, czyszczeń, wymian tuszu, data pierwszego wydruku, historia błędów krytycznych
- **zapis raportu** do pliku `.txt`

**Tryb demo** symuluje drukarki, więc programu można używać bez sprzętu.

> Wydruki serwisowe (test dysz, czyszczenie, wzór) idą przez sieć protokołem LPR. Przez USB idą przez zainstalowaną w Windows kolejkę drukarki Epson; kolejkę wybierasz w zakładce *Serwis* (program dobiera ją sam).

![Serwis](docs/serwis.png)
![Informacje](docs/informacje.png)

## Budowanie instalatora

Wynik: **`dist\InkReset-Setup-1.1.0.exe`**, polski instalator z ikoną, skrótem w menu Start i na pulpicie (opcjonalnie) oraz deinstalatorem w „Aplikacje i funkcje”.

### Sposób 1: na własnym komputerze z Windows
1. Zainstaluj **Pythona 3.12** z https://www.python.org i zaznacz „Add python.exe to PATH”.
2. Zainstaluj **Inno Setup 6** z https://jrsoftware.org/isdl.php (darmowy).
3. Rozpakuj folder `InkReset` i kliknij dwa razy **`build.bat`**.
4. Instalator pojawi się w `dist\`.

Wersję przenośną (jeden plik `dist\InkReset.exe`, bez instalacji) robi **`build_portable.bat`**.

### Sposób 2: automatycznie na GitHubie
Wrzuć folder do repozytorium. Workflow `.github/workflows/build.yml` zbuduje **instalator** i **wersję przenośną**. Pobierzesz je z **Actions → ostatnie uruchomienie → Artifacts**.

### Pliki instalatora
| Plik | Opis |
|---|---|
| `installer/InkReset.iss` | skrypt Inno Setup (nazwa, wersja, skróty, języki PL/EN) |
| `installer/info_pl.txt` | ekran z ważnymi informacjami przed instalacją |
| `installer/wizard*.bmp` | grafiki kreatora |
| `installer/version_info.txt` | wersja widoczna we właściwościach `InkReset.exe` |

Przy nowej wersji zmień numer w `InkReset.iss` (`AppVersion`), w `version_info.txt` i w `inkreset/app.py` (`VERSION`).

### Uruchomienie bez budowania (do testów)
```
pip install -r requirements.txt
python main.py           # normalnie
python main.py --demo    # tryb demo
```

## Jak używać
1. Wybierz **Wi‑Fi / LAN** i wpisz IP drukarki (albo kliknij **Szukaj**). Możesz też wybrać **USB**.
2. Kliknij **Wykryj** albo wybierz model z listy (można wpisać fragment nazwy).
3. **Odczytaj stan** pokaże liczniki. Czerwony pasek oznacza, że licznik jest pełny lub prawie pełny.
4. **Resetuj liczniki**, potem wyłącz drukarkę na 10 s i włącz ponownie.

> ⚠️ Po resecie **wymień lub wyczyść pochłaniacz tuszu** (waste ink pad) albo podłącz zewnętrzny pojemnik. Inaczej tusz może wyciec z drukarki.

## Struktura
| Plik | Opis |
|---|---|
| `main.py` | punkt startowy |
| `inkreset/app.py` | interfejs (customtkinter) |
| `inkreset/backend.py` | komunikacja z drukarką + tryb demo |
| `vendor/` | baza modeli i protokół Epson z projektu [epson_print_conf](https://github.com/Ircama/epson_print_conf) |
| `InkReset.spec`, `build.bat` | budowanie .exe (PyInstaller) |
| `assets/` | ikona |

## Licencja
Pliki w `vendor/` pochodzą z projektu epson_print_conf (Ircama) i są na licencji **EUPL‑1.2** (`vendor/LICENSE-EUPL-1.2.txt`). Jeśli rozpowszechniasz program (dajesz lub sprzedajesz `.exe` innym), EUPL wymaga udostępnienia kodu źródłowego całości na licencji EUPL lub zgodnej. Do własnego użytku w serwisie nie ma ograniczeń.
