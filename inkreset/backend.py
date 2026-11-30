"""Warstwa komunikacji z drukarką.

Cała wiedza o modelach (klucze EEPROM, adresy liczników) pochodzi z biblioteki
epson_print_conf (vendor/, licencja EUPL-1.2). Ten moduł opakowuje ją w proste
metody, z których korzysta interfejs: wykrywanie drukarek, odczyt, reset,
funkcje serwisowe i wydruki konserwacyjne.
"""

from __future__ import annotations

import datetime
import json
import logging
import os
import random
import sys
import threading
from dataclasses import dataclass, field
from typing import Callable, Optional

# vendor/ obok pakietu (w trybie developerskim) lub w katalogu exe (PyInstaller)
_BASE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_VENDOR = os.path.join(_BASE, "vendor")
if _VENDOR not in sys.path:
    sys.path.insert(0, _VENDOR)

log = logging.getLogger("inkreset")

#: Jedna rozmowa z drukarkami naraz (wykrywanie w tle + akcje użytkownika).
IO_LOCK = threading.RLock()

WASTE_NAMES = {
    "main_waste": "Główny pochłaniacz",
    "borderless_waste": "Druk bez marginesów",
    "first_waste": "Pochłaniacz 1",
    "second_waste": "Pochłaniacz 2",
    "third_waste": "Pochłaniacz 3",
}

STAT_NAMES = {
    "Maintenance required level of waste ink counter": "Próg serwisowy licznika tuszu",
    "Manual cleaning counter": "Czyszczenia ręczne",
    "Timer cleaning counter": "Czyszczenia automatyczne (czasowe)",
    "Power cleaning counter": "Czyszczenia intensywne",
    "Total print pass counter": "Przejścia głowicy (łącznie)",
    "Total print page counter": "Wydrukowane strony (łącznie)",
    "Total scan counter": "Zeskanowane strony (łącznie)",
    "First TI received time": "Data pierwszego wydruku",
    "Power off timer": "Automatyczne wyłączanie [min]",
    "MAC Address": "Adres MAC",
}


#: Modele spoza bazy epson_print_conf, które serwisowe programy Epsona obsługują
#: razem z modelem z bazy (ta sama rodzina, ten sam program serwisowy). Używają
#: kluczy i adresów modelu bazowego, ale NIE są potwierdzone na sprzęcie, więc
#: interfejs oznacza je jako niezweryfikowane i wymusza kopię EEPROM przed zapisem.
RELATED_MODELS = {
    "XP-243": "XP-342", "XP-245": "XP-342", "XP-247": "XP-342",
    "XP-442": "XP-342", "XP-445": "XP-342",
}

BACKUP_DIR = os.path.join(os.path.expanduser("~"), "Documents", "InkReset", "kopie")


def is_unverified(model: Optional[str]) -> bool:
    return bool(model) and model in RELATED_MODELS


class PrinterError(Exception):
    """Błąd zrozumiały dla użytkownika."""


@dataclass
class Device:
    """Drukarka znaleziona podczas wykrywania (albo dodana ręcznie)."""
    transport: str                 # "usb" lub "net"
    name: str = ""                 # nazwa podana przez drukarkę
    model: Optional[str] = None    # model z bazy (None = nieobsługiwany)
    ip: str = ""
    usb_path: str = ""
    usb_backend: str = ""

    @property
    def key(self) -> str:
        return f"usb:{self.usb_path}" if self.transport == "usb" else f"net:{self.ip}"

    @property
    def where(self) -> str:
        return "USB" if self.transport == "usb" else f"Wi‑Fi/LAN • {self.ip}"


@dataclass
class PrinterInfo:
    model: str = ""
    serial: str = ""
    status: str = ""
    waste: dict = field(default_factory=dict)   # nazwa -> procent
    inks: list = field(default_factory=list)    # (kolor, procent)


_registered = False


def _lib():
    global _registered
    try:
        import epson_print_conf as epc
    except Exception as exc:  # brak zależności
        raise PrinterError(f"Nie można załadować biblioteki drukarek: {exc}") from exc
    if not _registered:
        conf = epc.EpsonPrinter.PRINTER_CONFIG
        for name, base in RELATED_MODELS.items():
            if name not in conf:
                conf[name] = {"same-as": base}
        _registered = True
    return epc


def is_epson(name: str) -> bool:
    return "EPSON" in (name or "").upper()


def known_models() -> list[str]:
    return sorted(_lib().EpsonPrinter().valid_printers)


def usb_available() -> bool:
    try:
        return _lib().usb_library_available()
    except PrinterError:
        return False


def match_model(name: str) -> Optional[str]:
    """Dopasuj nazwę zwróconą przez drukarkę (np. 'EPSON L3150 Series') do bazy."""
    if not name:
        return None
    epc = _lib()
    valid = epc.EpsonPrinter().valid_printers
    for candidate in epc.get_printer_models(name):
        if candidate in valid:
            return candidate
    return None


# --------------------------------------------------------------------------
#  Wykrywanie
# --------------------------------------------------------------------------
def list_usb_paths() -> list[tuple[str, str]]:
    """Szybkie wyliczenie podłączonych drukarek Epson USB: [(backend, path)].

    Nie otwiera urządzeń, więc można to wołać co kilka sekund. Ta sama drukarka
    bywa widoczna przez kilka backendów i (na Windows) kilka interfejsów -
    zostawiamy jeden widok na urządzenie z pierwszego backendu, który coś
    zwrócił.
    """
    if not usb_available():
        return []
    epc = _lib()
    from epson_usb.backends import find_devices
    try:
        devices = find_devices()
    except Exception:
        return []
    if not devices:
        return []
    first_backend = devices[0].backend
    seen, out = set(), []
    for info in devices:
        if info.backend != first_backend:
            continue
        key = epc._usb_device_key(info)
        if key in seen:
            continue
        seen.add(key)
        out.append((info.backend, info.path))
    return out


def identify_usb(backend: str, path: str) -> Device:
    """Otwórz urządzenie USB i zapytaj o nazwę modelu."""
    epc = _lib()
    cls = epc.enable_usb_transport()
    dev = Device("usb", usb_path=path, usb_backend=backend)
    with IO_LOCK:
        p = cls(model=None, device=path, backend=backend)
        try:
            ident = p.get_device_identification() or {}
            dev.name = " ".join(ident.get("Model", [])) or "Drukarka Epson (USB)"
        except Exception as exc:
            log.warning("USB %s: %s", path, exc)
            dev.name = "Drukarka Epson (USB, brak odpowiedzi)"
        finally:
            p.close()
    dev.model = match_model(dev.name)
    return dev


def scan_network(subnet_hint: str = "") -> list[Device]:
    """Przeszukaj sieć lokalną (/24) w poszukiwaniu drukarek Epson."""
    _lib()
    from find_printers import PrinterScanner
    found = PrinterScanner().get_all_printers(subnet_hint)
    out = []
    for p in found:
        if not p.get("name") or not is_epson(p["name"]):
            continue   # pomijamy urządzenia innych firm (Brother, Kyocera, HP...)
        out.append(Device("net", name=p["name"], model=match_model(p["name"]), ip=p["ip"]))
    return out


def probe_ip(ip: str) -> Device:
    """Sprawdź jeden adres IP (drukarka dodana ręcznie)."""
    epc = _lib()
    with IO_LOCK:
        p = epc.EpsonPrinter(hostname=ip, timeout=3, retries=1)
        try:
            name = (p.get_snmp_info("Model") or {}).get("Model", "")
        except Exception as exc:
            raise PrinterError(f"Brak odpowiedzi z {ip} ({exc}).") from exc
    if not name:
        raise PrinterError(f"Pod adresem {ip} nie odpowiada drukarka Epson.")
    if not is_epson(name):
        raise PrinterError(f"Pod adresem {ip} jest „{name}” - to nie drukarka Epson.")
    return Device("net", name=name, model=match_model(name), ip=ip)


def windows_print_queues() -> list[str]:
    """Kolejki drukarek Epson zainstalowane w Windows (do wydruków serwisowych przez USB)."""
    if sys.platform != "win32":
        return []
    try:
        import win32print
    except ImportError:
        return []
    flags = win32print.PRINTER_ENUM_LOCAL | win32print.PRINTER_ENUM_CONNECTIONS
    return [p[2] for p in win32print.EnumPrinters(flags) if "epson" in p[2].lower()]


def best_queue(queues: list[str], model: Optional[str]) -> str:
    if not queues:
        return ""
    if model:
        for q in queues:
            if model.lower() in q.lower().replace(" series", ""):
                return q
    return queues[0]


# --------------------------------------------------------------------------
#  Operacje na wybranej drukarce
# --------------------------------------------------------------------------
def _timeout_guard(fn: Callable):
    def wrapper(*a, **kw):
        try:
            with IO_LOCK:
                return fn(*a, **kw)
        except TimeoutError as exc:
            raise PrinterError(f"Drukarka nie odpowiada ({exc}).") from exc
    wrapper.__name__ = fn.__name__
    return wrapper


class Backend:
    """Prawdziwa drukarka przez sieć (SNMP/LPR) lub USB (D4)."""

    demo = False

    def __init__(self, device: Device, model: Optional[str] = None, queue: str = ""):
        self.device = device
        self.model = model or device.model
        self.queue = queue          # kolejka Windows dla wydruków przez USB
        self._printer = None

    def _open(self, model: Optional[str]):
        epc = _lib()
        d = self.device
        if d.transport == "usb":
            cls = epc.enable_usb_transport()
            return cls(model=model, device=d.usb_path or None, backend=d.usb_backend or None)
        if not d.ip:
            raise PrinterError("Podaj adres IP drukarki.")
        return epc.EpsonPrinter(model=model, hostname=d.ip, timeout=3, retries=1)

    def _get(self):
        if not self.model:
            raise PrinterError("Wybierz model drukarki.")
        if self._printer is None:
            self._printer = self._open(self.model)
            if not self._printer.parm:
                raise PrinterError(f"Model {self.model} nie jest obsługiwany.")
        return self._printer

    def close(self):
        if self._printer is not None and hasattr(self._printer, "close"):
            try:
                self._printer.close()
            except Exception:
                pass
        self._printer = None

    # -- liczniki -----------------------------------------------------------
    @_timeout_guard
    def read(self) -> PrinterInfo:
        p = self._get()
        info = PrinterInfo(model=self.model)
        status = p.get_printer_status() or {}
        if "status" in status:
            info.status = str(status["status"][1])
        for _c, _ic, name, _ink, level in status.get("ink_level", []):
            info.inks.append((name, level))
        info.serial = p.get_serial_number() or status.get("serial_number_info") or "?"
        waste = p.get_waste_ink_levels()
        if waste is None:
            raise PrinterError(
                "Nie udało się odczytać liczników. Drukarka może mieć zablokowany "
                "firmware - spróbuj przez USB albo użyj resetu tymczasowego."
            )
        info.waste = waste
        return info

    def auto_backup(self) -> str:
        """Kopia EEPROM przed zapisem, w Dokumenty/InkReset/kopie."""
        os.makedirs(BACKUP_DIR, exist_ok=True)
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        path = os.path.join(BACKUP_DIR, f"eeprom_{self.model}_{stamp}.json")
        self.backup_eeprom(path)
        return path

    @_timeout_guard
    def reset(self) -> list[str]:
        p = self._get()
        if is_unverified(self.model):
            levels = p.get_waste_ink_levels()
            if not levels or any(not 0 <= v <= 250 for v in levels.values()):
                raise PrinterError(
                    f"Klucze modelu {RELATED_MODELS[self.model]} nie pasują do tej drukarki "
                    f"(odczyt liczników: {levels}). Reset przerwany - nic nie zostało zapisane.")
        try:
            backup = self.auto_backup()
        except PrinterError as exc:
            raise PrinterError(f"Nie udało się zrobić kopii EEPROM przed resetem - "
                               f"reset przerwany dla bezpieczeństwa. ({exc})") from exc
        report: list = []
        ok = p.reset_waste_ink_levels(report=report)
        if ok is None:
            raise PrinterError("Ten model nie ma zdefiniowanych adresów liczników.")
        if not ok:
            raise PrinterError(
                "Drukarka odrzuciła zapis albo nie potwierdziła zmian. "
                "Możliwy zablokowany firmware - spróbuj przez USB lub resetu tymczasowego."
            )
        lines = [f"kopia EEPROM przed resetem: {backup}"]
        return lines + [
            f"adres 0x{oid:X}: {'?' if prev is None else f'0x{prev:02X}'} -> 0x{val:02X}"
            + ("" if changed else " (bez zmian)")
            for oid, prev, val, changed in report
        ]

    @_timeout_guard
    def temporary_reset(self) -> None:
        # komenda "rw" potrzebuje tylko numeru seryjnego - działa też dla modeli spoza bazy
        p = self._get() if self.model else self._open(None)
        try:
            ok = p.temporary_reset_waste()
        finally:
            if p is not self._printer and hasattr(p, "close"):
                p.close()
        if not ok:
            raise PrinterError("Drukarka nie potwierdziła resetu tymczasowego.")

    # -- informacje serwisowe --------------------------------------------
    @_timeout_guard
    def service_info(self) -> list[tuple[str, str]]:
        """Lista (nazwa, wartość) do zakładki „Informacje”."""
        p = self._get()
        rows: list[tuple[str, str]] = []

        def add(label, getter):
            try:
                v = getter()
            except TimeoutError:
                raise
            except Exception as exc:
                log.debug("%s: %s", label, exc)
                v = None
            if v not in (None, "", [], {}, [None]):
                rows.append((label, v))
            return v

        add("Model", lambda: self.model)
        add("Numer seryjny", p.get_serial_number)
        add("Firmware", p.get_firmware_version)
        add("ID głowicy", p.get_printer_head_id)
        add("Wi‑Fi MAC", p.get_wifi_mac_address)
        stats = add("_stats", p.get_stats)
        if rows and rows[-1][0] == "_stats":
            rows.pop()
        for k, v in (stats or {}).items():
            if v is not None:
                rows.append((STAT_NAMES.get(k, k), v))
        irc = add("_irc", p.get_ink_replacement_counters)
        if rows and rows[-1][0] == "_irc":
            rows.pop()
        for color, counter, value in sorted(irc or []):
            if value >= 0:
                rows.append((f"Wymiany tuszu – {color} ({counter})", value))
        err = add("_err", p.get_last_printer_fatal_errors)
        if rows and rows[-1][0] == "_err":
            rows.pop()
        if err and err != [None]:
            codes = [e for e in err if e and e not in ("00", "FF")]
            rows.append(("Ostatnie błędy krytyczne", ", ".join(codes) if codes else "brak"))
        return [(k, str(v)) for k, v in rows]

    @_timeout_guard
    def set_poweroff_timer(self, minutes: int) -> None:
        r = self._get().write_poweroff_timer(minutes)
        if not r:
            raise PrinterError("Ten model nie obsługuje zmiany czasu automatycznego wyłączania.")

    @_timeout_guard
    def backup_eeprom(self, path: str, end: int = 0xFF) -> int:
        p = self._get()
        data = p.dump_eeprom(0, end)
        ok = {f"0x{k:03X}": v for k, v in data.items() if v is not None}
        if not ok:
            raise PrinterError("Nie udało się odczytać pamięci EEPROM.")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({
                "program": "InkReset",
                "model": self.model,
                "date": datetime.datetime.now().isoformat(timespec="seconds"),
                "eeprom": ok,
            }, f, indent=1)
        return len(ok)

    # -- wydruki konserwacyjne -------------------------------------------
    def _send_job(self, data: bytes, label: str) -> str:
        """Wyślij zadanie ESC/P2 do drukarki. Zwraca opis użytej drogi."""
        d = self.device
        if d.transport == "net":
            from pyprintlpr import LprClient
            errors = []
            for port in ("LPR", 9100):        # LPR (515), potem RAW (9100)
                try:
                    with LprClient(d.ip, port=port, label=label, timeout=60) as lpr:
                        lpr.send(data)
                    return f"sieć ({'LPR' if port == 'LPR' else 'RAW 9100'})"
                except Exception as exc:
                    errors.append(f"{port}: {exc}")
            raise PrinterError("Nie udało się wysłać zadania przez sieć - " + "; ".join(errors))

        errors = []
        with IO_LOCK:
            # Nasze połączenie serwisowe (D4) blokuje kanał wydruku - zwolnij je.
            self.close()
            # 1) bezpośrednio do urządzenia USB
            try:
                self._usb_write(data)
                return "USB (bezpośrednio)"
            except Exception as exc:
                log.warning("USB direct write: %s", exc)
                errors.append(f"USB: {exc}")
        # 2) przez kolejkę wydruku Windows (sterownik Epson)
        if sys.platform == "win32":
            q = self.queue or best_queue(windows_print_queues(), self.model)
            if q:
                try:
                    self._spool(q, data, label)
                    return f"kolejka Windows „{q}”"
                except Exception as exc:
                    errors.append(f"kolejka „{q}”: {exc}")
            else:
                errors.append("brak kolejki drukarki Epson w Windows")
        raise PrinterError("Nie udało się wysłać zadania do drukarki. " + " | ".join(errors) +
                           ". Sprawdź, czy drukarka jest włączona i nic na niej nie drukuje.")

    def _usb_write(self, data: bytes) -> None:
        from epson_usb.backends import open_transport
        d = self.device
        t = open_transport(d.usb_path or None, backend=d.usb_backend or None)
        try:
            view, sent = memoryview(data), 0
            while sent < len(data):
                n = t.write(bytes(view[sent:sent + 4096]), timeout_ms=15000)
                if not n:
                    raise PrinterError("drukarka nie przyjmuje danych")
                sent += n
        finally:
            t.close()

    @staticmethod
    def _spool(queue_name: str, data: bytes, label: str) -> None:
        import win32print
        h = win32print.OpenPrinter(queue_name)
        try:
            win32print.StartDocPrinter(h, 1, (f"InkReset - {label}", None, "RAW"))
            win32print.StartPagePrinter(h)
            win32print.WritePrinter(h, data)
            win32print.EndPagePrinter(h)
            win32print.EndDocPrinter(h)
        finally:
            win32print.ClosePrinter(h)

    def _escp2(self):
        try:
            from epson_escp2.epson_encode import EpsonEscp2
        except Exception as exc:
            raise PrinterError(f"Brak modułu ESC/P2: {exc}") from exc
        return EpsonEscp2()

    def nozzle_check(self) -> str:
        return self._send_job(self._escp2().check_nozzles(type=0), "Test dysz")

    def head_cleaning(self, group: int = 0, power: bool = False) -> str:
        data = self._escp2().clean_nozzles(group, power_clean=power)
        if not data:
            raise PrinterError("Nieprawidłowa grupa dysz.")
        return self._send_job(data, "Czyszczenie intensywne" if power else "Czyszczenie głowicy")

    def color_test(self) -> str:
        return self._send_job(self._escp2().test_color_pattern(), "Wzór testowy kolorów")


# --------------------------------------------------------------------------
#  Tryb demo
# --------------------------------------------------------------------------
DEMO_DEVICES = [
    Device("usb", name="EPSON L3150 Series", model="L3150", usb_path="demo-usb-1", usb_backend="demo"),
    Device("net", name="EPSON XP-205 207 Series", model="XP-205", ip="192.168.1.50"),
    Device("usb", name="EPSON XP-243 245 247 Series", model="XP-243", usb_path="demo-usb-2", usb_backend="demo"),
    Device("net", name="EPSON ET-2850 Series", model=None, ip="192.168.1.77"),
]


class DemoBackend(Backend):
    """Symulowana drukarka - do pokazania programu bez sprzętu."""

    demo = True
    _waste: dict = {}

    def _state(self):
        return DemoBackend._waste.setdefault(
            self.device.key, {"main_waste": 97.4, "borderless_waste": 61.2})

    def read(self):
        if not self.model:
            raise PrinterError("Wybierz model drukarki.")
        return PrinterInfo(
            model=self.model, serial="X5E1234567", status="Gotowa (demo)",
            waste=dict(self._state()),
            inks=[("Black", 72), ("Cyan", 45), ("Magenta", 58), ("Yellow", 81)],
        )

    def reset(self):
        DemoBackend._waste[self.device.key] = {k: 0.0 for k in self._state()}
        return ["adres 0x30: 0x8F -> 0x00", "adres 0x31: 0x17 -> 0x00", "adres 0x2F: 0x01 -> 0x00"]

    def temporary_reset(self):
        DemoBackend._waste[self.device.key] = {k: round(random.uniform(0, 3), 1) for k in self._state()}

    def service_info(self):
        return [
            ("Model", self.model), ("Numer seryjny", "X5E1234567"),
            ("Firmware", "FL24I8 08 Oct 2024"), ("Wi‑Fi MAC", "64-C6-D2-AB-12-34"),
            ("Wydrukowane strony (łącznie)", "8 412"), ("Przejścia głowicy (łącznie)", "512 993"),
            ("Czyszczenia ręczne", "14"), ("Czyszczenia intensywne", "2"),
            ("Czyszczenia automatyczne (czasowe)", "37"), ("Data pierwszego wydruku", "12 Mar 2021"),
            ("Automatyczne wyłączanie [min]", "30"), ("Ostatnie błędy krytyczne", "brak"),
        ]

    def set_poweroff_timer(self, minutes):
        pass

    def backup_eeprom(self, path, end=0xFF):
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"program": "InkReset", "model": self.model, "demo": True,
                       "eeprom": {f"0x{i:03X}": random.randint(0, 255) for i in range(end + 1)}}, f, indent=1)
        return end + 1

    def _send_job(self, data, label):
        log.info("demo: %s (%d B)", label, len(data))
        return "USB (demo)" if self.device.transport == "usb" else "sieć (demo)"

    def _escp2(self):
        class _Fake:
            def check_nozzles(self, type=0): return b"demo"
            def clean_nozzles(self, group, power_clean=False): return b"demo"
            def test_color_pattern(self): return b"demo"
        return _Fake()
