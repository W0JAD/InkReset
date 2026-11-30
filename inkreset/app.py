"""InkReset - prosty program serwisowy do drukarek Epson."""

from __future__ import annotations

import logging
import os
import queue
import sys
import threading
import time
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox

import customtkinter as ctk

from inkreset import backend as be
from inkreset import icons

APP_NAME = "InkReset"
VERSION = "1.3.0"

# --- Paleta ---------------------------------------------------------------
BG = "#0f1420"
CARD = "#171e2e"
CARD_2 = "#1f2840"
CARD_SEL = "#1d3157"
BORDER = "#2a3550"
TEXT = "#e8ecf5"
MUTED = "#8a94ad"
ACCENT = "#3b82f6"
ACCENT_HOVER = "#2f6fd6"
DANGER = "#ef4444"
DANGER_HOVER = "#d63a3a"
OK = "#22c55e"
WARN = "#f59e0b"

INK_COLORS = {
    "black": "#d0d4dc", "photo black": "#d0d4dc", "matte black": "#a0a4ac",
    "cyan": "#22d3ee", "light cyan": "#7dd3fc", "magenta": "#e879f9",
    "light magenta": "#f0abfc", "yellow": "#facc15", "red": "#ef4444",
    "gray": "#9ca3af", "grey": "#9ca3af",
}

FONT = "Segoe UI" if sys.platform == "win32" else "Helvetica"
MONO = "Consolas" if sys.platform == "win32" else "Courier"
USB_POLL_S = 3.0
POWER_OFF = {"Wyłączone": 0, "15 min": 15, "30 min": 30, "1 godz.": 60,
             "2 godz.": 120, "4 godz.": 240, "8 godz.": 480, "12 godz.": 720}


def level_color(pct: float) -> str:
    if pct >= 90:
        return DANGER
    if pct >= 70:
        return WARN
    return OK


class Card(ctk.CTkFrame):
    def __init__(self, master, title: str = "", **kw):
        super().__init__(master, fg_color=CARD, corner_radius=14,
                         border_width=1, border_color=BORDER, **kw)
        if title:
            ctk.CTkLabel(self, text=title, font=(FONT, 15, "bold"), text_color=TEXT,
                         anchor="w").pack(fill="x", padx=20, pady=(16, 8))


class WasteBar(ctk.CTkFrame):
    def __init__(self, master, name: str):
        super().__init__(master, fg_color="transparent")
        top = ctk.CTkFrame(self, fg_color="transparent")
        top.pack(fill="x")
        ctk.CTkLabel(top, text=name, font=(FONT, 13), text_color=TEXT).pack(side="left")
        self.pct = ctk.CTkLabel(top, text="—", font=(FONT, 13, "bold"), text_color=MUTED)
        self.pct.pack(side="right")
        self.bar = ctk.CTkProgressBar(self, height=12, corner_radius=6,
                                      fg_color=CARD_2, progress_color=OK)
        self.bar.pack(fill="x", pady=(6, 0))
        self.bar.set(0)

    def set(self, value: float):
        color = level_color(value)
        self.bar.configure(progress_color=color)
        self.bar.set(min(value, 100) / 100)
        self.pct.configure(text=f"{value:.1f} %", text_color=color)


class DeviceTile(ctk.CTkFrame):
    """Klikalny kafelek wykrytej drukarki."""

    def __init__(self, master, dev: be.Device, on_click):
        super().__init__(master, fg_color=CARD_2, corner_radius=10, border_width=1,
                         border_color=BORDER, cursor="hand2")
        self.dev = dev
        img = icons.printer_image(icons.kind_of(dev.name, dev.model), dev.transport,
                                  size=96, dim=not dev.model)
        self.icon = ctk.CTkImage(light_image=img, dark_image=img, size=(48, 48))
        badge = ctk.CTkLabel(self, text="", image=self.icon, width=48)
        badge.pack(side="left", padx=(10, 10), pady=8)
        txt = ctk.CTkFrame(self, fg_color="transparent")
        txt.pack(side="left", fill="x", expand=True, pady=8)
        name = dev.name.replace("EPSON ", "").replace(" Series", "") or "Epson"
        ctk.CTkLabel(txt, text=name, font=(FONT, 13, "bold"), text_color=TEXT,
                     anchor="w").pack(fill="x")
        sub = dev.where + "  •  "
        if be.is_unverified(dev.model):
            sub_ok, sub_col = f"jak {be.RELATED_MODELS[dev.model]} (niezweryfikowane)", WARN
        elif dev.model:
            sub_ok, sub_col = f"obsługiwana ({dev.model})", OK
        else:
            sub_ok, sub_col = "model spoza bazy", WARN
        row = ctk.CTkFrame(txt, fg_color="transparent")
        row.pack(fill="x")
        ctk.CTkLabel(row, text=sub, font=(FONT, 11), text_color=MUTED).pack(side="left")
        ctk.CTkLabel(row, text=sub_ok, font=(FONT, 11), text_color=sub_col).pack(side="left")
        for w in (self, badge, txt, row, *txt.winfo_children(), *row.winfo_children()):
            w.bind("<Button-1>", lambda _e: on_click(dev))

    def select(self, on: bool):
        self.configure(fg_color=CARD_SEL if on else CARD_2,
                       border_color=ACCENT if on else BORDER)


class RestartGuide(ctk.CTkToplevel):
    """Okno z instrukcją wyłączenia i włączenia drukarki po resecie."""

    STEPS = [
        ("Wyłącz drukarkę", "Naciśnij przycisk zasilania ⏻ na drukarce i poczekaj, aż zgaśnie.\n"
                            "Nie wyciągaj kabla zasilania, gdy drukarka pracuje."),
        ("Odczekaj 10 sekund", "Drukarka zapisze zmiany i całkowicie się wyłączy."),
        ("Włącz drukarkę", "Naciśnij ⏻ ponownie. Uruchamianie trwa ok. 30-60 s -\n"
                           "drukarka może przy tym chwilę pracować głowicą."),
        ("Sprawdź liczniki", "Kliknij przycisk poniżej. Drukarkę USB program wykryje\n"
                             "i odczyta sam, gdy tylko się włączy."),
    ]

    def __init__(self, app: "App", title: str, note: str = ""):
        super().__init__(app, fg_color=BG)
        self.app = app
        self.title(title)
        self.geometry("520x560")
        self.resizable(False, False)
        self.transient(app)
        ctk.CTkLabel(self, text="✓  " + title, font=(FONT, 18, "bold"), text_color=OK,
                     anchor="w").pack(fill="x", padx=24, pady=(22, 2))
        ctk.CTkLabel(self, text="Aby drukarka zaczęła działać, uruchom ją ponownie:",
                     font=(FONT, 13), text_color=MUTED, anchor="w").pack(fill="x", padx=24)
        self.num_lbls = []
        for i, (head, sub) in enumerate(self.STEPS, start=1):
            row = ctk.CTkFrame(self, fg_color=CARD, corner_radius=12, border_width=1,
                               border_color=BORDER)
            row.pack(fill="x", padx=24, pady=(10 if i == 1 else 6, 0))
            num = ctk.CTkLabel(row, text=str(i), width=34, height=34, corner_radius=17,
                               fg_color=ACCENT, text_color="white", font=(FONT, 14, "bold"))
            num.pack(side="left", padx=12, pady=10)
            self.num_lbls.append(num)
            col = ctk.CTkFrame(row, fg_color="transparent")
            col.pack(side="left", fill="x", expand=True, pady=8)
            ctk.CTkLabel(col, text=head, font=(FONT, 13, "bold"), text_color=TEXT,
                         anchor="w").pack(fill="x")
            ctk.CTkLabel(col, text=sub, font=(FONT, 11), text_color=MUTED, anchor="w",
                         justify="left").pack(fill="x")
        if note:
            ctk.CTkLabel(self, text=note, font=(FONT, 11), text_color=WARN, justify="left",
                         anchor="w", wraplength=470).pack(fill="x", padx=24, pady=(12, 0))
        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(side="bottom", fill="x", padx=24, pady=20)
        self.check_btn = app._btn(btns, "Sprawdź liczniki", self.check, height=40)
        self.check_btn.pack(side="left", fill="x", expand=True)
        app._btn(btns, "Zamknij", self.destroy, secondary=True, height=40,
                 width=110).pack(side="left", padx=(10, 0))
        self.protocol("WM_DELETE_WINDOW", self.destroy)
        self.after(150, self._grab)

    def _grab(self):
        try:
            self.grab_set()
            self.lift()
            self.focus_force()
        except Exception:
            pass

    def mark(self, step: int):
        """Zaznacz kroki do `step` jako wykonane."""
        for i, lbl in enumerate(self.num_lbls, start=1):
            if i <= step:
                lbl.configure(text="✓", fg_color=OK)

    def check(self):
        self.destroy()
        self.app.on_read()

    def destroy(self):
        if getattr(self.app, "guide", None) is self:
            self.app.guide = None
            self.app.awaiting_restart = None
        try:
            self.grab_release()
        except Exception:
            pass
        super().destroy()


class App(ctk.CTk):
    def __init__(self, demo: bool = False, autoscan: bool = True):
        super().__init__(fg_color=BG)
        ctk.set_appearance_mode("dark")
        self.title(f"{APP_NAME} {VERSION}")
        self.geometry("1120x820")
        self.minsize(1000, 760)
        if sys.platform == "win32":
            ico = os.path.join(be._BASE, "assets", "icon.ico")
            if os.path.exists(ico):
                # customtkinter ustawia własną ikonę po ~200 ms, więc nadpisujemy później
                self.after(300, lambda: self.iconbitmap(ico))

        self.busy = False
        self.backend: be.Backend | None = None
        self.devices: dict[str, be.Device] = {}
        self.tiles: dict[str, DeviceTile] = {}
        self.selected: str | None = None
        self.model = tk.StringVar()
        self.manual_ip = tk.StringVar()
        self.queue_var = tk.StringVar()
        self.poweroff = tk.StringVar(value="30 min")
        self.demo = tk.BooleanVar(value=demo)
        self.models: list[str] = []
        self.events: queue.Queue = queue.Queue()   # wątki -> okno
        self.scan_gen = 0                         # unieważnia stare wyniki wykrywania
        self.net_scanning = False
        self.last_key: str | None = None          # ostatnio wybrana drukarka
        self.awaiting_restart: str | None = None  # czekamy, aż ta drukarka się uruchomi
        self.guide: RestartGuide | None = None
        self._stop = threading.Event()

        self._build()
        self._load_models()
        self.log("Program gotowy. Szukam podłączonych drukarek…")
        self.after(100, self._pump)
        if autoscan:
            self.after(400, self.discover)
            threading.Thread(target=self._usb_poller, daemon=True).start()
        self.protocol("WM_DELETE_WINDOW", self._quit)

    # ================================================================== UI
    def _build(self):
        header = ctk.CTkFrame(self, fg_color="transparent")
        header.pack(fill="x", padx=24, pady=(20, 12))
        logo = ctk.CTkFrame(header, width=44, height=44, corner_radius=12, fg_color=ACCENT)
        logo.pack(side="left")
        logo.pack_propagate(False)
        drop = tk.Canvas(logo, width=22, height=28, bg=ACCENT, highlightthickness=0)
        drop.place(relx=.5, rely=.5, anchor="center")
        drop.create_polygon(11, 1, 3, 15, 19, 15, fill="white", outline="")
        drop.create_oval(3, 9, 19, 26, fill="white", outline="")
        titles = ctk.CTkFrame(header, fg_color="transparent")
        titles.pack(side="left", padx=14)
        ctk.CTkLabel(titles, text=APP_NAME, font=(FONT, 22, "bold"), text_color=TEXT).pack(anchor="w")
        ctk.CTkLabel(titles, text="Serwis i reset liczników tuszu • drukarki Epson",
                     font=(FONT, 12), text_color=MUTED).pack(anchor="w")
        ctk.CTkSwitch(header, text="Tryb demo", variable=self.demo, font=(FONT, 12),
                      text_color=MUTED, progress_color=ACCENT,
                      command=self._on_demo).pack(side="right")

        body = ctk.CTkFrame(self, fg_color="transparent")
        body.pack(fill="both", expand=True, padx=24)
        body.grid_columnconfigure(0, weight=2, uniform="c")
        body.grid_columnconfigure(1, weight=3, uniform="c")
        body.grid_rowconfigure(0, weight=1)

        self._build_devices(body)
        self._build_tabs(body)

        logcard = ctk.CTkFrame(self, fg_color=CARD, corner_radius=14, border_width=1,
                               border_color=BORDER)
        logcard.pack(fill="x", padx=24, pady=(12, 20))
        self.logbox = ctk.CTkTextbox(logcard, height=104, fg_color=CARD, text_color=MUTED,
                                     font=(MONO, 12), wrap="word")
        self.logbox.pack(fill="both", padx=10, pady=8)
        for tag, col in (("ok", OK), ("err", DANGER), ("warn", WARN)):
            self.logbox.tag_config(tag, foreground=col)
        self.logbox.configure(state="disabled")

    # --- lewa kolumna: drukarki
    def _build_devices(self, body):
        card = Card(body)
        card.grid(row=0, column=0, sticky="nsew", padx=(0, 12))
        top = ctk.CTkFrame(card, fg_color="transparent")
        top.pack(fill="x", padx=20, pady=(16, 2))
        ctk.CTkLabel(top, text="Drukarki", font=(FONT, 15, "bold"), text_color=TEXT).pack(side="left")
        self.refresh_btn = self._btn(top, "⟳  Odśwież", self.discover, secondary=True,
                                     width=96, height=30)
        self.refresh_btn.pack(side="right")
        self.scan_lbl = ctk.CTkLabel(card, text="", font=(FONT, 11), text_color=MUTED, anchor="w")
        self.scan_lbl.pack(fill="x", padx=20)

        self.dev_list = ctk.CTkScrollableFrame(card, fg_color="transparent", height=200,
                                               scrollbar_button_color=BORDER)
        self.dev_list.pack(fill="both", expand=True, padx=12, pady=(6, 6))
        self.no_dev = ctk.CTkLabel(self.dev_list, text="Nie znaleziono jeszcze drukarek.\n"
                                   "Podłącz drukarkę USB lub sprawdź, czy jest w tej samej sieci.",
                                   font=(FONT, 12), text_color=MUTED, justify="left")
        self.no_dev.pack(anchor="w", padx=8, pady=8)

        ctk.CTkLabel(card, text="Dodaj drukarkę sieciową po adresie IP", font=(FONT, 12),
                     text_color=MUTED, anchor="w").pack(fill="x", padx=20)
        row = ctk.CTkFrame(card, fg_color="transparent")
        row.pack(fill="x", padx=20, pady=(4, 12))
        ctk.CTkEntry(row, textvariable=self.manual_ip, height=34, placeholder_text="np. 192.168.1.50",
                     font=(FONT, 13), fg_color=CARD_2, border_color=BORDER).pack(
            side="left", fill="x", expand=True)
        self.add_btn = self._btn(row, "Dodaj", self.on_add_ip, secondary=True, width=70, height=34)
        self.add_btn.pack(side="left", padx=(8, 0))

        ctk.CTkLabel(card, text="Model (z bazy obsługiwanych)", font=(FONT, 12),
                     text_color=MUTED, anchor="w").pack(fill="x", padx=20)
        self.model_box = ctk.CTkComboBox(
            card, variable=self.model, values=[], height=34, font=(FONT, 13),
            fg_color=CARD_2, border_color=BORDER, button_color=BORDER,
            dropdown_fg_color=CARD_2, dropdown_font=(FONT, 12),
            command=lambda _v: self._reset_backend())
        self.model_box.pack(fill="x", padx=20, pady=(4, 2))
        self.model_box.bind("<KeyRelease>", self._filter_models)
        self.model_count = ctk.CTkLabel(card, text="", font=(FONT, 11), text_color=MUTED, anchor="w")
        self.model_count.pack(fill="x", padx=20)

        self.read_btn = self._btn(card, "Odczytaj stan", self.on_read, height=42)
        self.read_btn.pack(fill="x", padx=20, pady=(12, 6))
        self.progress = ctk.CTkProgressBar(card, mode="indeterminate", height=4,
                                           progress_color=CARD, fg_color=CARD)
        self.progress.pack(fill="x", padx=20, pady=(0, 14))

    # --- prawa kolumna: zakładki
    def _build_tabs(self, body):
        tabs = ctk.CTkTabview(body, fg_color=CARD, corner_radius=14, border_width=1,
                              border_color=BORDER, segmented_button_fg_color=CARD_2,
                              segmented_button_selected_color=ACCENT,
                              segmented_button_selected_hover_color=ACCENT_HOVER,
                              segmented_button_unselected_color=CARD_2,
                              text_color=TEXT, anchor="nw")
        tabs.grid(row=0, column=1, sticky="nsew")
        tabs._segmented_button.configure(font=(FONT, 13, "bold"))
        self.tabs = tabs
        self._tab_counters(tabs.add("  Liczniki  "))
        self._tab_service(tabs.add("  Serwis  "))
        self._tab_info(tabs.add("  Informacje  "))

    def _section(self, master, title, sub=""):
        ctk.CTkLabel(master, text=title, font=(FONT, 13, "bold"), text_color=TEXT,
                     anchor="w").pack(fill="x", padx=12, pady=(10, 0))
        if sub:
            ctk.CTkLabel(master, text=sub, font=(FONT, 11), text_color=MUTED, anchor="w",
                         justify="left").pack(fill="x", padx=12)

    def _tab_counters(self, tab):
        info = ctk.CTkFrame(tab, fg_color=CARD_2, corner_radius=10)
        info.pack(fill="x", padx=12, pady=(6, 12))
        info.grid_columnconfigure((1, 2, 3), weight=1)
        self.big_icon = ctk.CTkLabel(info, text="", width=64)
        self.big_icon.grid(row=0, column=0, rowspan=2, padx=(12, 0), pady=6)
        self.info_vals = {}
        for i, key in enumerate(["Model", "Nr seryjny", "Status"], start=1):
            ctk.CTkLabel(info, text=key, font=(FONT, 11), text_color=MUTED).grid(
                row=0, column=i, sticky="w", padx=14, pady=(10, 0))
            v = ctk.CTkLabel(info, text="—", font=(FONT, 14, "bold"), text_color=TEXT)
            v.grid(row=1, column=i, sticky="w", padx=14, pady=(0, 10))
            self.info_vals[key] = v

        self._section(tab, "Liczniki zużytego tuszu")
        self.waste_box = ctk.CTkFrame(tab, fg_color="transparent")
        self.waste_box.pack(fill="x", padx=12, pady=(8, 10))
        self._empty(self.waste_box, "Brak danych - wybierz drukarkę i kliknij „Odczytaj stan”.")

        self._section(tab, "Poziom tuszu")
        self.ink_box = ctk.CTkFrame(tab, fg_color="transparent")
        self.ink_box.pack(fill="x", padx=12, pady=(8, 8))
        self._empty(self.ink_box, "—")

        ctk.CTkLabel(tab, text="ⓘ  Po resecie wyłącz drukarkę, odczekaj 10 s i włącz ją ponownie.",
                     font=(FONT, 11), text_color=MUTED, anchor="w").pack(
            side="bottom", fill="x", padx=14, pady=(0, 8))
        actions = ctk.CTkFrame(tab, fg_color="transparent")
        actions.pack(side="bottom", fill="x", padx=12, pady=(0, 6))
        self.reset_btn = self._btn(actions, "Resetuj liczniki", self.on_reset, danger=True, height=44)
        self.reset_btn.pack(side="left", fill="x", expand=True)
        self.temp_btn = self._btn(actions, "Reset tymczasowy", self.on_temp_reset,
                                  secondary=True, height=44, width=150)
        self.temp_btn.pack(side="left", padx=(10, 0))

    def _tab_service(self, tab):
        self._section(tab, "Głowica drukująca",
                      "Do testu dysz i wzoru kolorów włóż do drukarki kartkę A4.")
        grid = ctk.CTkFrame(tab, fg_color="transparent")
        grid.pack(fill="x", padx=12, pady=(8, 4))
        grid.grid_columnconfigure((0, 1), weight=1)
        self.svc_btns = []
        items = [
            ("Test dysz", "Drukuje wzór kontrolny dysz", self.on_nozzle),
            ("Czyszczenie głowicy", "Standardowe czyszczenie", lambda: self.on_clean(False)),
            ("Czyszczenie intensywne", "Zużywa dużo tuszu", lambda: self.on_clean(True)),
            ("Wzór testowy kolorów", "Strona testowa jakości", self.on_color_test),
        ]
        for i, (t, sub, cmd) in enumerate(items):
            b = ctk.CTkButton(grid, text=f"{t}\n{sub}", command=cmd, height=56, corner_radius=10,
                              font=(FONT, 12, "bold"), fg_color=CARD_2, hover_color=BORDER,
                              text_color=TEXT, border_width=1, border_color=BORDER)
            b.grid(row=i // 2, column=i % 2, sticky="ew", padx=4, pady=4)
            self.svc_btns.append(b)

        self.queue_row = ctk.CTkFrame(tab, fg_color="transparent")
        ctk.CTkLabel(self.queue_row, text="Zapasowo - kolejka Windows:", font=(FONT, 12),
                     text_color=MUTED).pack(side="left")
        self.queue_box = ctk.CTkComboBox(self.queue_row, variable=self.queue_var, values=[""],
                                         height=30, font=(FONT, 12), fg_color=CARD_2,
                                         border_color=BORDER, button_color=BORDER,
                                         dropdown_fg_color=CARD_2,
                                         command=lambda _v: self._reset_backend())
        self.queue_box.pack(side="left", fill="x", expand=True, padx=(8, 0))

        self._section(tab, "Ustawienia drukarki")
        row = ctk.CTkFrame(tab, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=(8, 4))
        ctk.CTkLabel(row, text="Automatyczne wyłączanie:", font=(FONT, 12), text_color=TEXT).pack(side="left")
        ctk.CTkOptionMenu(row, variable=self.poweroff, values=list(POWER_OFF), width=120, height=30,
                          font=(FONT, 12), fg_color=CARD_2, button_color=BORDER,
                          dropdown_fg_color=CARD_2).pack(side="left", padx=8)
        b = self._btn(row, "Zapisz", self.on_poweroff, secondary=True, width=80, height=30)
        b.pack(side="left")
        self.svc_btns.append(b)

        self._section(tab, "Kopia zapasowa",
                      "Zapisz zawartość pamięci EEPROM do pliku - warto zrobić przed resetem.")
        b = self._btn(tab, "Zapisz kopię EEPROM…", self.on_backup, secondary=True, height=36)
        b.pack(anchor="w", padx=12, pady=(8, 4))
        self.svc_btns.append(b)

    def _tab_info(self, tab):
        row = ctk.CTkFrame(tab, fg_color="transparent")
        row.pack(fill="x", padx=12, pady=(6, 8))
        self.info_btn = self._btn(row, "Odczytaj informacje", self.on_info, height=36)
        self.info_btn.pack(side="left")
        self.report_btn = self._btn(row, "Zapisz raport…", self.on_report, secondary=True, height=36)
        self.report_btn.pack(side="left", padx=8)
        self.info_list = ctk.CTkScrollableFrame(tab, fg_color=CARD_2, corner_radius=10,
                                                scrollbar_button_color=BORDER)
        self.info_list.pack(fill="both", expand=True, padx=12, pady=(0, 8))
        self.info_list.grid_columnconfigure(1, weight=1)
        self.info_rows: list[tuple[str, str]] = []
        ctk.CTkLabel(self.info_list, text="Numer seryjny, firmware, liczniki stron, czyszczeń,\n"
                     "wymian tuszu i historia błędów.", font=(FONT, 12), text_color=MUTED,
                     justify="left").grid(row=0, column=0, sticky="w", padx=10, pady=10)

    # ============================================================ pomocnicze
    def _btn(self, master, text, cmd, secondary=False, danger=False, **kw):
        if danger:
            colors = dict(fg_color=DANGER, hover_color=DANGER_HOVER, text_color="white")
        elif secondary:
            colors = dict(fg_color=CARD_2, hover_color=BORDER, text_color=TEXT,
                          border_width=1, border_color=BORDER)
        else:
            colors = dict(fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="white")
        kw.setdefault("height", 38)
        return ctk.CTkButton(master, text=text, command=cmd, corner_radius=10,
                             font=(FONT, 13, "bold"), **colors, **kw)

    def _empty(self, frame, text):
        for w in frame.winfo_children():
            w.destroy()
        ctk.CTkLabel(frame, text=text, font=(FONT, 12), text_color=MUTED, anchor="w").pack(fill="x")

    def _spin(self, on: bool):
        if on:
            self.progress.configure(progress_color=ACCENT)
            self.progress.start()
        else:
            self.progress.stop()
            self.progress.configure(progress_color=CARD)

    def log(self, msg: str, tag: str = ""):
        self.logbox.configure(state="normal")
        self.logbox.insert("end", datetime.now().strftime("%H:%M:%S  "))
        self.logbox.insert("end", msg + "\n", tag)
        self.logbox.see("end")
        self.logbox.configure(state="disabled")

    def _post(self, fn, *args):
        """Wywołaj fn(*args) w wątku okna (z dowolnego wątku)."""
        self.events.put((fn, args))

    def _pump(self):
        try:
            while True:
                fn, args = self.events.get_nowait()
                try:
                    fn(*args)
                except Exception:
                    logging.exception("Błąd w obsłudze zdarzenia")
        except queue.Empty:
            pass
        if not self._stop.is_set():
            self.after(100, self._pump)

    def _quit(self):
        self._stop.set()
        self._reset_backend()
        self.destroy()

    def _load_models(self):
        try:
            self.models = be.known_models()
        except be.PrinterError as exc:
            self.models = sorted({d.model for d in be.DEMO_DEVICES if d.model})
            if not self.demo.get():
                self.log(str(exc), "err")
        self.model_box.configure(values=self.models[:60] or [""])
        self.model_count.configure(text=f"Obsługiwanych modeli w bazie: {len(self.models)}")

    def _filter_models(self, _e=None):
        q = self.model.get().strip().upper()
        match = [m for m in self.models if q in m.upper()] if q else self.models
        self.model_box.configure(values=match[:60] or ["(brak dopasowań)"])
        self._reset_backend()

    def _on_demo(self):
        self._reset_backend()
        self.log("Tryb demo włączony - program symuluje drukarki, nic nie jest wysyłane."
                 if self.demo.get() else "Tryb demo wyłączony.", "warn" if self.demo.get() else "")
        self.discover()

    def _reset_backend(self):
        if self.backend is not None:
            try:
                self.backend.close()
            except Exception:
                pass
        self.backend = None

    def _get_backend(self) -> be.Backend:
        if self.selected is None or self.selected not in self.devices:
            raise be.PrinterError("Wybierz drukarkę z listy po lewej (lub dodaj ją po IP).")
        if self.backend is None:
            cls = be.DemoBackend if self.demo.get() else be.Backend
            self.backend = cls(self.devices[self.selected], self.model.get().strip() or None,
                               self.queue_var.get().strip())
        return self.backend

    def _all_buttons(self):
        return [self.read_btn, self.reset_btn, self.temp_btn, self.info_btn,
                self.add_btn, *self.svc_btns]

    def run_bg(self, label: str, fn, on_ok, need_model=True):
        """Uruchom operację na wybranej drukarce w tle, nie blokując okna."""
        if self.busy:
            return
        try:
            backend = self._get_backend()
            if need_model and not backend.model:
                raise be.PrinterError("Ta drukarka nie ma modelu z bazy - wybierz model ręcznie.")
        except be.PrinterError as exc:
            self.log(str(exc), "err")
            return
        self._set_busy(True)
        self.log(label + "…")

        def work():
            try:
                result, err = fn(backend), None
            except be.PrinterError as exc:
                result, err = None, str(exc)
            except Exception as exc:
                logging.exception("Błąd operacji")
                result, err = None, f"Nieoczekiwany błąd: {exc}"
            self._post(self._done, result, err, on_ok)

        threading.Thread(target=work, daemon=True).start()

    def _set_busy(self, on: bool):
        self.busy = on
        self._spin(on)
        for b in self._all_buttons():
            b.configure(state="disabled" if on else "normal")

    def _done(self, result, err, on_ok):
        self._set_busy(False)
        if err:
            self.log(err, "err")
            self._reset_backend()
        else:
            on_ok(result)

    # ========================================================= wykrywanie
    def discover(self):
        """Pełne wykrywanie: USB + sieć lokalna."""
        self.scan_gen += 1
        gen = self.scan_gen
        self._reset_backend()
        self.devices.clear()
        self.selected = None
        self._render_devices()
        self.scan_lbl.configure(text="Szukam drukarek USB i w sieci lokalnej…", text_color=ACCENT)
        self.refresh_btn.configure(state="disabled")
        self._known_usb: set = set()

        if self.demo.get():
            for i, d in enumerate(be.DEMO_DEVICES):
                self.after(500 + 700 * i, lambda d=d: gen == self.scan_gen and self._add_device(d, gen))
            self.after(500 + 700 * len(be.DEMO_DEVICES), lambda: self._scan_finished(gen))
            return

        def work_usb():
            try:
                paths = be.list_usb_paths()
                self._known_usb = set(paths)
                for backend, path in paths:
                    self._post(self._add_device, be.identify_usb(backend, path), gen)
            except Exception as exc:
                self._post(self.log, f"Wykrywanie USB: {exc}", "warn")

        def work_net():
            self.net_scanning = True
            try:
                for d in be.scan_network():
                    self._post(self._add_device, d, gen)
            except Exception as exc:
                self._post(self.log, f"Wyszukiwanie w sieci: {exc}", "warn")
            finally:
                self.net_scanning = False

        def work():
            t1 = threading.Thread(target=work_usb, daemon=True)
            t2 = threading.Thread(target=work_net, daemon=True)
            t1.start(); t2.start(); t1.join(); t2.join()
            self._post(self._scan_finished, gen)

        threading.Thread(target=work, daemon=True).start()

    def _scan_finished(self, gen):
        if gen != self.scan_gen:
            return
        self.refresh_btn.configure(state="normal")
        n = len(self.devices)
        self.scan_lbl.configure(
            text=f"Znaleziono: {n}  •  USB sprawdzane automatycznie co {USB_POLL_S:.0f} s",
            text_color=MUTED)
        if not n:
            self.log("Nie znaleziono drukarek. Podłącz drukarkę USB albo dodaj ją po adresie IP.", "warn")

    def _add_device(self, dev: be.Device, gen=None):
        if gen is not None and gen != self.scan_gen:
            return
        new = dev.key not in self.devices
        self.devices[dev.key] = dev
        self._render_devices()
        if new:
            self.log(f"Wykryto: {dev.name} ({dev.where})" +
                     ("" if dev.model else " - model spoza bazy"), "ok" if dev.model else "warn")
        if dev.key == self.awaiting_restart:
            self.log("Drukarka ponownie włączona - za chwilę odczytam liczniki…", "ok")
            if self.guide:
                self.guide.mark(3)
            self.awaiting_restart = None
            self.selected = None
            self.select_device(dev)

            def auto_read():
                if self.guide:
                    self.guide.destroy()
                self.on_read()
            self.after(8000, auto_read)   # chwila na dokończenie startu drukarki
            return
        if self.selected is None and (dev.key == self.last_key or (dev.model and self.last_key is None)):
            self.select_device(dev)

    def _remove_device(self, key):
        dev = self.devices.pop(key, None)
        if dev:
            if key == self.awaiting_restart:
                self.log(f"Drukarka {dev.name} wyłączona. Odczekaj 10 s i włącz ją ponownie.", "ok")
                if self.guide:
                    self.guide.mark(1)
            else:
                self.log(f"Odłączono: {dev.name}", "warn")
            if self.selected == key:
                self.selected = None
                self._reset_backend()
            self._render_devices()

    def _render_devices(self):
        for t in self.tiles.values():
            t.destroy()
        self.tiles.clear()
        if not self.devices:
            self.no_dev.pack(anchor="w", padx=8, pady=8)
            return
        self.no_dev.pack_forget()
        for key, dev in sorted(self.devices.items(), key=lambda kv: (kv[1].transport != "usb", kv[1].name)):
            tile = DeviceTile(self.dev_list, dev, self.select_device)
            tile.pack(fill="x", pady=4, padx=4)
            tile.select(key == self.selected)
            self.tiles[key] = tile

    def select_device(self, dev: be.Device):
        if self.busy:
            return
        if self.selected != dev.key:
            self.selected = dev.key
            self.last_key = dev.key
            self._reset_backend()
            self.model.set(dev.model or "")
            self._clear_results()
            self.log(f"Wybrano: {dev.name} ({dev.where})")
            if be.is_unverified(dev.model):
                self.log(f"{dev.model}: model pokrewny {be.RELATED_MODELS[dev.model]} - "
                         "niezweryfikowany. Najpierw „Odczytaj stan”.", "warn")
            elif not dev.model:
                self.log("Model spoza bazy: odczyt i reset liczników są niedostępne. "
                         "Działa „Reset tymczasowy” i wydruki serwisowe.", "warn")
        for k, t in self.tiles.items():
            t.select(k == self.selected)
        img = icons.printer_image(icons.kind_of(dev.name, dev.model), dev.transport,
                                  size=128, dim=not dev.model)
        self._big_img = ctk.CTkImage(light_image=img, dark_image=img, size=(56, 56))
        self.big_icon.configure(image=self._big_img)
        self._update_queue_row(dev)

    def _update_queue_row(self, dev):
        if dev.transport == "usb" and sys.platform == "win32":
            queues = be.windows_print_queues()
            self.queue_box.configure(values=queues or ["(brak drukarek Epson w Windows)"])
            if self.queue_var.get() not in queues:
                self.queue_var.set(be.best_queue(queues, dev.model))
            self.queue_row.pack(fill="x", padx=12, pady=(4, 0), after=self.svc_btns[0].master)
        else:
            self.queue_row.pack_forget()

    def _usb_poller(self):
        """Wątek: co kilka sekund sprawdza, czy podłączono/odłączono drukarkę USB."""
        self._known_usb = set()
        while not self._stop.wait(USB_POLL_S):
            if self.demo.get() or self.busy or self.refresh_btn.cget("state") == "disabled":
                continue
            try:
                paths = set(be.list_usb_paths())
            except Exception:
                continue
            gen = self.scan_gen
            for backend, path in paths - self._known_usb:
                try:
                    self._post(self._add_device, be.identify_usb(backend, path), gen)
                except Exception as exc:
                    self._post(self.log, f"USB: {exc}", "warn")
            for _backend, path in self._known_usb - paths:
                self._post(self._remove_device, f"usb:{path}")
            self._known_usb = paths

    def on_add_ip(self):
        ip = self.manual_ip.get().strip()
        if not ip:
            self.log("Wpisz adres IP drukarki.", "err")
            return
        if self.demo.get():
            self._add_device(be.Device("net", name="EPSON L355 Series", model="L355", ip=ip))
            return
        self.add_btn.configure(state="disabled")
        self.log(f"Sprawdzam {ip}…")

        def work():
            try:
                dev = be.probe_ip(ip)
                self._post(self._add_device, dev)
                self._post(self.select_device, dev)
            except be.PrinterError as exc:
                self._post(self.log, str(exc), "err")
            finally:
                self._post(lambda: self.add_btn.configure(state="normal"))

        threading.Thread(target=work, daemon=True).start()

    # ============================================================= liczniki
    def _clear_results(self):
        for v in self.info_vals.values():
            v.configure(text="—")
        self._empty(self.waste_box, "Brak danych - kliknij „Odczytaj stan”.")
        self._empty(self.ink_box, "—")

    def on_read(self):
        self.tabs.set("  Liczniki  ")
        self.run_bg("Odczyt stanu drukarki", lambda b: b.read(), self._show)

    def _show(self, info: be.PrinterInfo):
        self.info_vals["Model"].configure(text=info.model or "—")
        self.info_vals["Nr seryjny"].configure(text=info.serial or "—")
        self.info_vals["Status"].configure(text=info.status or "—")

        for w in self.waste_box.winfo_children():
            w.destroy()
        for key, val in info.waste.items():
            bar = WasteBar(self.waste_box, be.WASTE_NAMES.get(key, key))
            bar.pack(fill="x", pady=(0, 12))
            bar.set(val)
        worst = max(info.waste.values(), default=0)
        if worst >= 100:
            self.log(f"Liczniki pełne ({worst:.1f} %) - drukarka jest zablokowana, wymagany reset.", "err")
        elif worst >= 90:
            self.log(f"Liczniki prawie pełne ({worst:.1f} %) - zalecany reset.", "warn")
        else:
            self.log(f"Odczyt zakończony. Najwyższy licznik: {worst:.1f} %.", "ok")

        for w in self.ink_box.winfo_children():
            w.destroy()
        if not info.inks:
            self._empty(self.ink_box, "Drukarka nie podaje poziomu tuszu.")
            return
        row = ctk.CTkFrame(self.ink_box, fg_color="transparent")
        row.pack(fill="x")
        for name, level in info.inks:
            col = ctk.CTkFrame(row, fg_color="transparent")
            col.pack(side="left", expand=True, fill="x", padx=4)
            bar = ctk.CTkProgressBar(col, orientation="vertical", width=14, height=54,
                                     fg_color=CARD_2,
                                     progress_color=INK_COLORS.get(name.lower(), ACCENT))
            bar.set(max(0, min(level, 100)) / 100)
            bar.pack()
            ctk.CTkLabel(col, text=f"{name}\n{level}%", font=(FONT, 11), text_color=MUTED).pack()

    def on_reset(self):
        model = self.model.get().strip()
        if be.is_unverified(model) and not messagebox.askyesno(
            "Model niezweryfikowany",
            f"{model} nie jest potwierdzony w bazie. Program użyje kluczy i adresów "
            f"modelu {be.RELATED_MODELS[model]} - programy serwisowe Epsona obsługują "
            "oba modele razem, ale nikt jeszcze nie sprawdził tego w InkReset.\n\n"
            "Zabezpieczenia:\n"
            "• najpierw program sprawdzi, czy klucz odczytu pasuje (inaczej przerwie),\n"
            "• zrobi kopię EEPROM w Dokumenty\\InkReset\\kopie,\n"
            "• każdy zapis jest sprawdzany ponownym odczytem.\n\n"
            "Upewnij się, że „Odczytaj stan” pokazał sensowne wartości liczników.\n"
            "Kontynuować na własną odpowiedzialność?",
            icon="warning", parent=self,
        ):
            return
        if not messagebox.askyesno(
            "Potwierdź reset",
            "Liczniki zużytego tuszu zostaną wyzerowane.\n\n"
            "Po resecie trzeba będzie WYŁĄCZYĆ drukarkę, odczekać 10 sekund "
            "i WŁĄCZYĆ ją ponownie - program poprowadzi Cię krok po kroku.\n\n"
            "Pamiętaj: wymień lub wyczyść pochłaniacz tuszu (waste ink pad) albo "
            "podłącz zewnętrzny pojemnik - inaczej tusz może wyciec z drukarki.\n\n"
            "Kontynuować?",
            icon="warning", parent=self,
        ):
            return

        def ok(cells):
            for c in cells:
                self.log("  " + c)
            self.log("Liczniki wyzerowane. Teraz WYŁĄCZ drukarkę, odczekaj 10 s i WŁĄCZ ją ponownie.", "ok")
            self.show_restart_guide("Liczniki wyzerowane",
                                    "Pamiętaj o wymianie lub wyczyszczeniu pochłaniacza tuszu.")
        self.run_bg("Zerowanie liczników", lambda b: b.reset(), ok)

    def on_temp_reset(self):
        if not messagebox.askyesno(
            "Reset tymczasowy",
            "Reset tymczasowy (komenda serwisowa „rw”) działa także na drukarkach "
            "z zablokowanym firmware, ale odblokowuje drukarkę tylko na pewien czas "
            "lub ograniczoną liczbę wydruków.\n\nKontynuować?", parent=self):
            return

        def ok(_r):
            self.log("Reset tymczasowy przyjęty. Teraz WYŁĄCZ drukarkę, odczekaj 10 s i WŁĄCZ ją ponownie.", "ok")
            self.show_restart_guide("Reset tymczasowy przyjęty",
                                    "Reset tymczasowy działa przez ograniczony czas lub liczbę wydruków.")
        self.run_bg("Reset tymczasowy", lambda b: b.temporary_reset(), ok, need_model=False)

    def show_restart_guide(self, title: str, note: str = ""):
        self._reset_backend()     # zwolnij połączenie - drukarka zaraz się wyłączy
        dev = self.devices.get(self.selected or "")
        self.awaiting_restart = dev.key if dev and dev.transport == "usb" else None
        if self.guide:
            self.guide.destroy()
        self.guide = RestartGuide(self, title, note)
        if self.demo.get() and self.awaiting_restart:
            # symulacja: drukarka znika z USB, a po chwili wraca
            self.after(2500, lambda k=dev.key: self._remove_device(k))
            self.after(5000, lambda d=dev: self._add_device(d))

    # =============================================================== serwis
    def on_nozzle(self):
        self.run_bg("Wysyłanie testu dysz", lambda b: b.nozzle_check(),
                    lambda via: self.log(f"Test dysz wysłany ({via}). Sprawdź wydruk - przerwy w "
                                         "liniach oznaczają zatkane dysze.", "ok"), need_model=False)

    def on_clean(self, power: bool):
        if power and not messagebox.askyesno(
            "Czyszczenie intensywne",
            "Czyszczenie intensywne zużywa dużo tuszu i mocno zapełnia licznik "
            "zużytego tuszu. Używaj go tylko, gdy zwykłe czyszczenie nie pomogło.\n\n"
            "Kontynuować?", icon="warning", parent=self):
            return
        name = "Czyszczenie intensywne" if power else "Czyszczenie głowicy"
        self.run_bg(name, lambda b: b.head_cleaning(0, power),
                    lambda via: self.log(f"{name} uruchomione ({via}). Poczekaj, aż drukarka "
                                         "skończy (ok. 1-2 min), potem zrób test dysz.", "ok"),
                    need_model=False)

    def on_color_test(self):
        self.run_bg("Wysyłanie wzoru testowego", lambda b: b.color_test(),
                    lambda via: self.log(f"Wzór testowy kolorów wysłany ({via}).", "ok"),
                    need_model=False)

    def on_poweroff(self):
        label = self.poweroff.get()
        mins = POWER_OFF[label]
        self.run_bg(f"Ustawianie automatycznego wyłączania: {label}",
                    lambda b: b.set_poweroff_timer(mins),
                    lambda _r: self.log(f"Automatyczne wyłączanie ustawione: {label}.", "ok"))

    def on_backup(self):
        try:
            backend = self._get_backend()
        except be.PrinterError as exc:
            self.log(str(exc), "err")
            return
        stamp = datetime.now().strftime("%Y%m%d_%H%M")
        path = filedialog.asksaveasfilename(
            parent=self, title="Zapisz kopię EEPROM", defaultextension=".json",
            initialfile=f"eeprom_{backend.model or 'epson'}_{stamp}.json",
            filetypes=[("Kopia EEPROM", "*.json")])
        if not path:
            return
        self.run_bg("Odczyt pamięci EEPROM (może potrwać do minuty)",
                    lambda b: b.backup_eeprom(path),
                    lambda n: self.log(f"Zapisano kopię {n} bajtów EEPROM: {path}", "ok"))

    # ========================================================== informacje
    def on_info(self):
        self.run_bg("Odczyt informacji serwisowych", lambda b: b.service_info(), self._show_info)

    def _show_info(self, rows):
        self.info_rows = rows
        for w in self.info_list.winfo_children():
            w.destroy()
        for i, (k, v) in enumerate(rows):
            ctk.CTkLabel(self.info_list, text=k, font=(FONT, 12), text_color=MUTED,
                         anchor="w").grid(row=i, column=0, sticky="w", padx=(10, 16), pady=3)
            ctk.CTkLabel(self.info_list, text=v, font=(FONT, 12, "bold"), text_color=TEXT,
                         anchor="w", wraplength=330, justify="left").grid(
                row=i, column=1, sticky="w", pady=3)
        self.log(f"Odczytano {len(rows)} pozycji informacji serwisowych.", "ok")

    def on_report(self):
        if not self.info_rows:
            self.log("Najpierw kliknij „Odczytaj informacje”.", "err")
            return
        path = filedialog.asksaveasfilename(
            parent=self, title="Zapisz raport", defaultextension=".txt",
            initialfile=f"raport_{datetime.now():%Y%m%d_%H%M}.txt",
            filetypes=[("Plik tekstowy", "*.txt")])
        if not path:
            return
        with open(path, "w", encoding="utf-8") as f:
            f.write(f"{APP_NAME} {VERSION} - raport serwisowy {datetime.now():%Y-%m-%d %H:%M}\n\n")
            width = max(len(k) for k, _ in self.info_rows)
            for k, v in self.info_rows:
                f.write(f"{k.ljust(width)} : {v}\n")
        self.log(f"Raport zapisany: {path}", "ok")


def selftest(out_path: str) -> int:
    """Sprawdza zbudowany program (używane w GitHub Actions): moduły, baza modeli, okno."""
    lines, ok = [], True

    def check(name, fn):
        nonlocal ok
        try:
            lines.append(f"OK   {name}: {fn()}")
        except Exception as exc:
            ok = False
            lines.append(f"FAIL {name}: {exc!r}")

    check("baza modeli", lambda: f"{len(be.known_models())} modeli")
    check("dopasowanie modelu", lambda: be.match_model("EPSON L3150 Series"))

    def related():
        m = be.match_model("EPSON XP-243 245 247 Series")
        epc = be._lib()
        p, base = epc.EpsonPrinter(model=m), epc.EpsonPrinter(model="XP-342")
        same = all(p.parm.get(k) == base.parm.get(k)
                   for k in ("read_key", "write_key", "main_waste", "raw_waste_reset"))
        if m != "XP-243" or not same:
            raise RuntimeError(f"model={m}, zgodny z XP-342={same}")
        return f"{m} -> XP-342"
    check("model pokrewny XP-24x", related)
    def usb():
        if be.usb_available():
            return "dostępne"
        if sys.platform == "win32":
            raise RuntimeError("biblioteka USB niedostępna")
        return "BRAK (nie Windows)"
    check("USB", usb)
    check("wyszukiwanie w sieci", lambda: __import__("find_printers").PrinterScanner.__name__)
    check("ESC/P2", lambda: len(__import__("epson_escp2.epson_encode", fromlist=["x"])
                                .EpsonEscp2().check_nozzles()))
    check("LPR", lambda: __import__("pyprintlpr").LprClient.__name__)
    if sys.platform == "win32":
        check("kolejki Windows", lambda: be.windows_print_queues())
    check("ikony", lambda: icons.printer_image("tank", "usb", 48).size)

    def window():
        app = App(demo=True, autoscan=False)
        app.update()
        RestartGuide(app, "test").update()
        app._quit()
        return "utworzone"
    check("okno", window)
    with open(out_path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    return 0 if ok else 1


def main():
    logging.basicConfig(level=logging.WARNING)
    if "--selftest" in sys.argv:
        i = sys.argv.index("--selftest")
        sys.exit(selftest(sys.argv[i + 1] if len(sys.argv) > i + 1 else "selftest.txt"))
    app = App(demo="--demo" in sys.argv)
    app.mainloop()


if __name__ == "__main__":
    main()
