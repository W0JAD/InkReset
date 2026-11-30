"""InkReset - program serwisowy do drukarek Epson. Autor: AWNEX Group."""

from __future__ import annotations

import logging
import os
import queue
import sys
import threading
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox

import customtkinter as ctk

from inkreset import backend as be
from inkreset import icons

APP_NAME = "InkReset"
VERSION = "2.0.0"
AUTHOR = "AWNEX Group"
COPYRIGHT = f"© 2026 {AUTHOR}"

# --- Paleta ---------------------------------------------------------------
SIDEBAR = "#0a0e17"
BG = "#0f1522"
CARD = "#161d2d"
CARD_2 = "#1d2638"
CARD_HOVER = "#232e45"
CARD_SEL = "#1b2d52"
BORDER = "#26314a"
TEXT = "#e9eef8"
MUTED = "#8b96b0"
SUBTLE = "#5d6884"
ACCENT = "#4f8cff"
ACCENT_HOVER = "#3d76e6"
VIOLET = "#8b5cf6"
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
INK_PL = {"black": "Czarny", "cyan": "Cyjan", "magenta": "Magenta", "yellow": "Żółty",
          "photo black": "Foto czarny", "matte black": "Matowy czarny",
          "light cyan": "Jasny cyjan", "light magenta": "Jasna magenta", "red": "Czerwony",
          "gray": "Szary", "grey": "Szary"}

FONT = "Segoe UI" if sys.platform == "win32" else "Helvetica"
MONO = "Consolas" if sys.platform == "win32" else "Courier"
USB_POLL_S = 3.0
POWER_OFF = {"Wyłączone": 0, "15 min": 15, "30 min": 30, "1 godz.": 60,
             "2 godz.": 120, "4 godz.": 240, "8 godz.": 480, "12 godz.": 720}
PAGES = ("Liczniki", "Serwis", "Informacje")


def level_color(pct: float) -> str:
    if pct >= 90:
        return DANGER
    if pct >= 70:
        return WARN
    return OK


def ctk_img(img, size):
    return ctk.CTkImage(light_image=img, dark_image=img, size=size)


def F(size, bold=False):
    return (FONT, size, "bold") if bold else (FONT, size)


# ==========================================================================
#  Widżety
# ==========================================================================
class Card(ctk.CTkFrame):
    def __init__(self, master, title: str = "", subtitle: str = "", **kw):
        kw.setdefault("fg_color", CARD)
        super().__init__(master, corner_radius=16, border_width=1, border_color=BORDER, **kw)
        if title:
            ctk.CTkLabel(self, text=title, font=F(15, True), text_color=TEXT,
                         anchor="w").pack(fill="x", padx=22, pady=(18, 0))
        if subtitle:
            ctk.CTkLabel(self, text=subtitle, font=F(12), text_color=MUTED, anchor="w",
                         justify="left").pack(fill="x", padx=22, pady=(2, 0))


class Chip(ctk.CTkLabel):
    def __init__(self, master, text="", color=MUTED, **kw):
        super().__init__(master, text=text, font=F(11, True), text_color=color,
                         fg_color=CARD_2, corner_radius=8, height=24, **kw)

    def set(self, text, color=MUTED):
        self.configure(text=f"  {text}  ", text_color=color)


class Gauge(ctk.CTkFrame):
    """Pierścieniowy wskaźnik licznika z procentem w środku."""

    def __init__(self, master, name: str, size: int = 150):
        super().__init__(master, fg_color="transparent")
        self.size = size
        self.ring = ctk.CTkLabel(self, text="—", compound="center", font=F(24, True),
                                 text_color=MUTED,
                                 image=ctk_img(icons.gauge_image(0, OK, size * 2), (size, size)))
        self.ring.pack()
        ctk.CTkLabel(self, text=name, font=F(13, True), text_color=TEXT).pack(pady=(4, 0))
        self.state = ctk.CTkLabel(self, text="", font=F(11), text_color=MUTED)
        self.state.pack()

    def set(self, value: float):
        col = level_color(value)
        img = icons.gauge_image(round(value, 1), col, self.size * 2)
        self.ring.configure(image=ctk_img(img, (self.size, self.size)),
                            text=f"{value:.1f}%", text_color=TEXT)
        self.state.configure(
            text="pełny - wymagany reset" if value >= 100 else
            "prawie pełny" if value >= 90 else "do obserwacji" if value >= 70 else "w normie",
            text_color=col)


class DeviceTile(ctk.CTkFrame):
    """Klikalny kafelek wykrytej drukarki (panel boczny)."""

    def __init__(self, master, dev: be.Device, on_click):
        super().__init__(master, fg_color="transparent", corner_radius=12, border_width=1,
                         border_color=SIDEBAR, cursor="hand2")
        self.dev, self.selected = dev, False
        img = icons.printer_image(icons.kind_of(dev.name, dev.model), dev.transport,
                                  size=88, dim=not dev.model)
        self.icon = ctk_img(img, (44, 44))
        pic = ctk.CTkLabel(self, text="", image=self.icon, width=44)
        pic.pack(side="left", padx=(10, 10), pady=9)
        txt = ctk.CTkFrame(self, fg_color="transparent")
        txt.pack(side="left", fill="x", expand=True, pady=8, padx=(0, 8))
        name = dev.name.replace("EPSON ", "").replace(" Series", "") or "Epson"
        ctk.CTkLabel(txt, text=name, font=F(13, True), text_color=TEXT, anchor="w").pack(fill="x")
        if be.is_unverified(dev.model):
            dot, sub = WARN, f"jak {be.RELATED_MODELS[dev.model]} (niezweryf.)"
        elif dev.model:
            dot, sub = OK, "w bazie"
        else:
            dot, sub = WARN, "spoza bazy"
        where = "USB" if dev.transport == "usb" else dev.ip
        line = ctk.CTkFrame(txt, fg_color="transparent")
        line.pack(fill="x")
        ctk.CTkLabel(line, text="●", font=F(10), text_color=dot, width=10).pack(side="left")
        ctk.CTkLabel(line, text=f" {where}  ·  {sub}", font=F(11), text_color=MUTED,
                     anchor="w").pack(side="left")
        for w in (self, pic, txt, line, *txt.winfo_children(), *line.winfo_children()):
            w.bind("<Button-1>", lambda _e: on_click(dev))
            w.bind("<Enter>", lambda _e: self._hover(True))
            w.bind("<Leave>", lambda _e: self._hover(False))

    def _hover(self, on):
        if not self.selected:
            self.configure(fg_color=CARD if on else "transparent")

    def select(self, on: bool):
        self.selected = on
        self.configure(fg_color=CARD_SEL if on else "transparent",
                       border_color=ACCENT if on else SIDEBAR)


class ToolCard(ctk.CTkFrame):
    """Kafelek funkcji serwisowej: ikona, tytuł, opis; cały klikalny."""

    def __init__(self, master, kind, color, title, desc, command):
        super().__init__(master, fg_color=CARD_2, corner_radius=14, border_width=1,
                         border_color=BORDER, cursor="hand2")
        self.command, self.enabled = command, True
        self.img = ctk_img(icons.tool_icon(kind, color, 80), (40, 40))
        pic = ctk.CTkLabel(self, text="", image=self.img)
        pic.pack(side="left", padx=(14, 12), pady=14)
        col = ctk.CTkFrame(self, fg_color="transparent")
        col.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.t = ctk.CTkLabel(col, text=title, font=F(13, True), text_color=TEXT, anchor="w")
        self.t.pack(fill="x")
        ctk.CTkLabel(col, text=desc, font=F(11), text_color=MUTED, anchor="w",
                     justify="left").pack(fill="x")
        for w in (self, pic, col, *col.winfo_children()):
            w.bind("<Button-1>", lambda _e: self.enabled and self.command())
            w.bind("<Enter>", lambda _e: self.enabled and self.configure(fg_color=CARD_HOVER,
                                                                           border_color=ACCENT))
            w.bind("<Leave>", lambda _e: self.configure(fg_color=CARD_2, border_color=BORDER))

    def configure(self, require_redraw=False, **kw):
        if "state" in kw:
            self.enabled = kw.pop("state") != "disabled"
            self.t.configure(text_color=TEXT if self.enabled else SUBTLE)
        if kw:
            super().configure(require_redraw, **kw)


# ==========================================================================
#  Okna dialogowe
# ==========================================================================
class Dialog(ctk.CTkToplevel):
    def __init__(self, app, title, w, h):
        super().__init__(app, fg_color=BG)
        self.app = app
        self.title(title)
        x = app.winfo_rootx() + (app.winfo_width() - w) // 2
        y = app.winfo_rooty() + (app.winfo_height() - h) // 3
        self.geometry(f"{w}x{h}+{max(x, 0)}+{max(y, 0)}")
        self.resizable(False, False)
        self.transient(app)
        if sys.platform == "win32":
            ico = os.path.join(be._BASE, "assets", "icon.ico")
            if os.path.exists(ico):
                self.after(250, lambda: self.iconbitmap(ico))
        self.after(150, self._grab)

    def _grab(self):
        try:
            self.grab_set()
            self.lift()
            self.focus_force()
        except Exception:
            pass


class AboutDialog(Dialog):
    def __init__(self, app):
        super().__init__(app, f"O programie {APP_NAME}", 440, 430)
        self.logo = ctk_img(icons.logo_image(144), (72, 72))
        ctk.CTkLabel(self, text="", image=self.logo).pack(pady=(30, 8))
        ctk.CTkLabel(self, text=APP_NAME, font=F(24, True), text_color=TEXT).pack()
        ctk.CTkLabel(self, text=f"wersja {VERSION}", font=F(12), text_color=MUTED).pack()
        ctk.CTkLabel(self, text="Serwis i reset liczników tuszu drukarek Epson",
                     font=F(13), text_color=TEXT).pack(pady=(14, 0))
        box = ctk.CTkFrame(self, fg_color=CARD, corner_radius=12, border_width=1, border_color=BORDER)
        box.pack(fill="x", padx=30, pady=18)
        for k, v in (("Autor", AUTHOR), ("Prawa autorskie", COPYRIGHT),
                     ("Baza modeli", "epson_print_conf (EUPL-1.2)")):
            row = ctk.CTkFrame(box, fg_color="transparent")
            row.pack(fill="x", padx=16, pady=4)
            ctk.CTkLabel(row, text=k, font=F(12), text_color=MUTED).pack(side="left")
            ctk.CTkLabel(row, text=v, font=F(12, True), text_color=TEXT).pack(side="right")
        app._btn(self, "Zamknij", self.destroy, height=38, width=140).pack(pady=(0, 20))


class RestartGuide(Dialog):
    """Okno z instrukcją wyłączenia i włączenia drukarki po resecie."""

    STEPS = [
        ("Wyłącz drukarkę", "Naciśnij przycisk zasilania ⏻ i poczekaj, aż drukarka zgaśnie.\n"
                            "Nie wyciągaj kabla zasilania, gdy drukarka pracuje."),
        ("Odczekaj 10 sekund", "Drukarka zapisze zmiany i całkowicie się wyłączy."),
        ("Włącz drukarkę", "Naciśnij ⏻ ponownie. Uruchamianie trwa ok. 30-60 s -\n"
                           "drukarka może przy tym chwilę pracować głowicą."),
        ("Sprawdź liczniki", "Drukarkę USB program wykryje i odczyta sam, gdy tylko\n"
                             "się włączy. Dla drukarki sieciowej kliknij przycisk poniżej."),
    ]

    def __init__(self, app: "App", title: str, note: str = ""):
        super().__init__(app, title, 540, 590)
        head = ctk.CTkFrame(self, fg_color="transparent")
        head.pack(fill="x", padx=26, pady=(24, 4))
        self.ok_img = ctk_img(icons.tool_icon("reset", OK, 88), (44, 44))
        ctk.CTkLabel(head, text="", image=self.ok_img).pack(side="left")
        tt = ctk.CTkFrame(head, fg_color="transparent")
        tt.pack(side="left", padx=12)
        ctk.CTkLabel(tt, text=title, font=F(19, True), text_color=TEXT, anchor="w").pack(fill="x")
        ctk.CTkLabel(tt, text="Aby drukarka zaczęła działać, uruchom ją ponownie:",
                     font=F(12), text_color=MUTED, anchor="w").pack(fill="x")
        self.num_lbls = []
        for i, (h, sub) in enumerate(self.STEPS, start=1):
            row = ctk.CTkFrame(self, fg_color=CARD, corner_radius=14, border_width=1, border_color=BORDER)
            row.pack(fill="x", padx=26, pady=(14 if i == 1 else 7, 0))
            num = ctk.CTkLabel(row, text=str(i), width=36, height=36, corner_radius=18,
                               fg_color=ACCENT, text_color="white", font=F(14, True))
            num.pack(side="left", padx=14, pady=12)
            self.num_lbls.append(num)
            col = ctk.CTkFrame(row, fg_color="transparent")
            col.pack(side="left", fill="x", expand=True, pady=10)
            ctk.CTkLabel(col, text=h, font=F(13, True), text_color=TEXT, anchor="w").pack(fill="x")
            ctk.CTkLabel(col, text=sub, font=F(11), text_color=MUTED, anchor="w",
                         justify="left").pack(fill="x")
        if note:
            ctk.CTkLabel(self, text="⚠  " + note, font=F(12), text_color=WARN, justify="left",
                         anchor="w", wraplength=480).pack(fill="x", padx=26, pady=(14, 0))
        btns = ctk.CTkFrame(self, fg_color="transparent")
        btns.pack(side="bottom", fill="x", padx=26, pady=22)
        app._btn(btns, "Sprawdź liczniki", self.check, height=42).pack(side="left", fill="x", expand=True)
        app._btn(btns, "Zamknij", self.destroy, secondary=True, height=42,
                 width=120).pack(side="left", padx=(10, 0))
        self.protocol("WM_DELETE_WINDOW", self.destroy)

    def mark(self, step: int):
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


# ==========================================================================
#  Okno główne
# ==========================================================================
class App(ctk.CTk):
    def __init__(self, demo: bool = False, autoscan: bool = True):
        super().__init__(fg_color=BG)
        ctk.set_appearance_mode("dark")
        self.title(f"{APP_NAME} {VERSION} — {AUTHOR}")
        self.geometry("1220x800")
        self.minsize(1100, 720)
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
        self.page = tk.StringVar(value=PAGES[0])
        self.models: list[str] = []
        self.events: queue.Queue = queue.Queue()   # wątki -> okno
        self.scan_gen = 0                         # unieważnia stare wyniki wykrywania
        self.net_scanning = False
        self.last_key: str | None = None          # ostatnio wybrana drukarka
        self.awaiting_restart: str | None = None  # czekamy, aż ta drukarka się uruchomi
        self.guide: RestartGuide | None = None
        self.log_open = False
        self._stop = threading.Event()

        self.grid_columnconfigure(1, weight=1)
        self.grid_rowconfigure(0, weight=1)
        self._build_sidebar()
        self._build_main()
        self._load_models()
        self.log("Program gotowy. Szukam podłączonych drukarek…")
        self.after(100, self._pump)
        if autoscan:
            self.after(400, self.discover)
            threading.Thread(target=self._usb_poller, daemon=True).start()
        self.protocol("WM_DELETE_WINDOW", self._quit)

    # ------------------------------------------------------------ panel boczny
    def _build_sidebar(self):
        sb = ctk.CTkFrame(self, fg_color=SIDEBAR, corner_radius=0, width=310)
        sb.grid(row=0, column=0, sticky="nsw")
        sb.grid_propagate(False)
        sb.pack_propagate(False)

        brand = ctk.CTkFrame(sb, fg_color="transparent")
        brand.pack(fill="x", padx=20, pady=(22, 18))
        self._logo = ctk_img(icons.logo_image(88), (44, 44))
        ctk.CTkLabel(brand, text="", image=self._logo).pack(side="left")
        bt = ctk.CTkFrame(brand, fg_color="transparent")
        bt.pack(side="left", padx=12)
        ctk.CTkLabel(bt, text=APP_NAME, font=F(20, True), text_color=TEXT, anchor="w").pack(fill="x")
        ctk.CTkLabel(bt, text=f"by {AUTHOR}", font=F(11), text_color=MUTED, anchor="w").pack(fill="x")

        head = ctk.CTkFrame(sb, fg_color="transparent")
        head.pack(fill="x", padx=20, pady=(4, 0))
        ctk.CTkLabel(head, text="DRUKARKI", font=F(11, True), text_color=SUBTLE).pack(side="left")
        self.refresh_btn = ctk.CTkButton(head, text="⟳", width=30, height=28, corner_radius=8,
                                         font=F(15, True), fg_color="transparent",
                                         hover_color=CARD, text_color=MUTED, command=self.discover)
        self.refresh_btn.pack(side="right")
        self.scan_lbl = ctk.CTkLabel(sb, text="", font=F(11), text_color=MUTED, anchor="w")
        self.scan_lbl.pack(fill="x", padx=20)

        self.dev_list = ctk.CTkScrollableFrame(sb, fg_color="transparent",
                                               scrollbar_button_color=CARD_2,
                                               scrollbar_button_hover_color=BORDER)
        self.dev_list.pack(fill="both", expand=True, padx=8, pady=(6, 4))
        self.no_dev = ctk.CTkLabel(self.dev_list, text="Szukam drukarek…\n\nPodłącz drukarkę USB "
                                   "lub sprawdź,\nczy jest w tej samej sieci.",
                                   font=F(12), text_color=MUTED, justify="left")
        self.no_dev.pack(anchor="w", padx=12, pady=8)

        # dodawanie po IP (rozwijane)
        self.add_toggle = ctk.CTkButton(sb, text="＋  Dodaj drukarkę po IP", anchor="w", height=34,
                                        corner_radius=10, font=F(12, True), fg_color="transparent",
                                        hover_color=CARD, text_color=ACCENT, command=self._toggle_add)
        self.add_toggle.pack(fill="x", padx=12)
        self.add_row = ctk.CTkFrame(sb, fg_color="transparent")
        ctk.CTkEntry(self.add_row, textvariable=self.manual_ip, height=34, corner_radius=10,
                     placeholder_text="np. 192.168.1.50", font=F(12), fg_color=CARD,
                     border_color=BORDER).pack(side="left", fill="x", expand=True)
        self.add_btn = self._btn(self.add_row, "Dodaj", self.on_add_ip, width=64, height=34)
        self.add_btn.pack(side="left", padx=(6, 0))

        foot = ctk.CTkFrame(sb, fg_color="transparent")
        foot.pack(side="bottom", fill="x", padx=20, pady=(6, 16))
        ctk.CTkFrame(sb, fg_color=BORDER, height=1).pack(side="bottom", fill="x", padx=20, pady=(8, 4))
        row = ctk.CTkFrame(foot, fg_color="transparent")
        row.pack(fill="x")
        ctk.CTkSwitch(row, text="Tryb demo", variable=self.demo, font=F(12), text_color=MUTED,
                      progress_color=ACCENT, command=self._on_demo, switch_width=36,
                      switch_height=18).pack(side="left")
        ctk.CTkButton(row, text="O programie", width=96, height=28, corner_radius=8, font=F(12),
                      fg_color="transparent", hover_color=CARD, text_color=MUTED,
                      command=lambda: AboutDialog(self)).pack(side="right")
        ctk.CTkLabel(foot, text=f"v{VERSION}  ·  {COPYRIGHT}", font=F(10), text_color=SUBTLE,
                     anchor="w").pack(fill="x", pady=(8, 0))

    def _toggle_add(self):
        if self.add_row.winfo_ismapped():
            self.add_row.pack_forget()
        else:
            self.add_row.pack(fill="x", padx=20, pady=(2, 8), after=self.add_toggle)

    # ----------------------------------------------------------- część główna
    def _build_main(self):
        main = ctk.CTkFrame(self, fg_color="transparent")
        main.grid(row=0, column=1, sticky="nsew", padx=26, pady=(22, 16))
        main.grid_columnconfigure(0, weight=1)
        main.grid_rowconfigure(2, weight=1)

        # --- karta wybranej drukarki
        hero = Card(main)
        hero.grid(row=0, column=0, sticky="ew")
        inner = ctk.CTkFrame(hero, fg_color="transparent")
        inner.pack(fill="x", padx=20, pady=(16, 10))
        self.hero_img = ctk.CTkLabel(inner, text="", width=72)
        self.hero_img.pack(side="left")
        self._set_hero_icon(None)
        txt = ctk.CTkFrame(inner, fg_color="transparent")
        txt.pack(side="left", fill="x", expand=True, padx=16)
        self.hero_name = ctk.CTkLabel(txt, text="Nie wybrano drukarki", font=F(21, True),
                                      text_color=TEXT, anchor="w")
        self.hero_name.pack(fill="x")
        chips = ctk.CTkFrame(txt, fg_color="transparent")
        chips.pack(fill="x", pady=(6, 0))
        self.chip_conn = Chip(chips)
        self.chip_conn.pack(side="left")
        self.chip_model = Chip(chips)
        self.chip_model.pack(side="left", padx=6)
        self.chip_status = Chip(chips)
        self.chip_status.pack(side="left")
        self.chip_conn.set("Wybierz drukarkę z listy po lewej")
        self.read_btn = self._btn(inner, "Odczytaj stan", self.on_read, height=46, width=170)
        self.read_btn.pack(side="right")
        mrow = ctk.CTkFrame(hero, fg_color="transparent")
        mrow.pack(fill="x", padx=20, pady=(0, 14))
        ctk.CTkLabel(mrow, text="Model w bazie:", font=F(12), text_color=MUTED).pack(side="left")
        self.model_box = ctk.CTkComboBox(
            mrow, variable=self.model, values=[], height=30, width=170, font=F(12),
            corner_radius=8, fg_color=CARD_2, border_color=BORDER, button_color=BORDER,
            dropdown_fg_color=CARD_2, dropdown_font=F(12), command=lambda _v: self._reset_backend())
        self.model_box.pack(side="left", padx=8)
        self.model_box.bind("<KeyRelease>", self._filter_models)
        self.model_count = ctk.CTkLabel(mrow, text="", font=F(11), text_color=SUBTLE)
        self.model_count.pack(side="left", padx=4)
        self.progress = ctk.CTkProgressBar(hero, mode="indeterminate", height=3, corner_radius=0,
                                           progress_color=CARD, fg_color=CARD)
        self.progress.pack(fill="x", side="bottom", padx=16, pady=(0, 2))

        # --- nawigacja
        nav = ctk.CTkSegmentedButton(main, values=list(PAGES), variable=self.page,
                                     command=self._show_page, height=38, font=F(13, True),
                                     corner_radius=12, fg_color=CARD, selected_color=ACCENT,
                                     selected_hover_color=ACCENT_HOVER, unselected_color=CARD,
                                     unselected_hover_color=CARD_2, text_color=TEXT)
        nav.grid(row=1, column=0, sticky="w", pady=(16, 12))

        # --- strony
        self.page_host = ctk.CTkFrame(main, fg_color="transparent")
        self.page_host.grid(row=2, column=0, sticky="nsew")
        self.pages = {
            "Liczniki": self._page_counters(self.page_host),
            "Serwis": self._page_service(self.page_host),
            "Informacje": self._page_info(self.page_host),
        }
        self._show_page(PAGES[0])

        # --- dziennik (zwijany)
        self._build_log(main)

    def _set_hero_icon(self, dev):
        if dev is None:
            img = icons.printer_image("cart", "usb", 144, dim=True)
        else:
            img = icons.printer_image(icons.kind_of(dev.name, dev.model), dev.transport,
                                      144, dim=not dev.model)
        self._hero_icon = ctk_img(img, (72, 72))
        self.hero_img.configure(image=self._hero_icon)

    def _show_page(self, name):
        self.page.set(name)
        for n, p in self.pages.items():
            if n == name:
                p.pack(fill="both", expand=True)
            else:
                p.pack_forget()

    # --- strona: Liczniki
    def _page_counters(self, host):
        page = ctk.CTkFrame(host, fg_color="transparent")
        page.grid_columnconfigure(0, weight=3)
        page.grid_columnconfigure(1, weight=2)
        page.grid_rowconfigure(0, weight=1)

        waste = Card(page, "Liczniki zużytego tuszu",
                     "Po przekroczeniu 100% drukarka blokuje się i wymaga resetu.")
        waste.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        self.waste_box = ctk.CTkFrame(waste, fg_color="transparent")
        self.waste_box.pack(fill="both", expand=True, padx=16, pady=10)
        self._empty(self.waste_box, "Kliknij „Odczytaj stan”, aby zobaczyć liczniki.")

        side = Card(page, "Tusz")
        side.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        self.ink_box = ctk.CTkFrame(side, fg_color="transparent")
        self.ink_box.pack(fill="both", expand=True, padx=16, pady=10)
        self._empty(self.ink_box, "—")
        self.serial_lbl = ctk.CTkLabel(side, text="", font=F(11), text_color=MUTED, anchor="w")
        self.serial_lbl.pack(fill="x", padx=22, pady=(0, 14))

        actions = Card(page)
        actions.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(16, 0))
        arow = ctk.CTkFrame(actions, fg_color="transparent")
        arow.pack(fill="x", padx=18, pady=16)
        self.reset_img = ctk_img(icons.tool_icon("reset", DANGER, 80), (40, 40))
        ctk.CTkLabel(arow, text="", image=self.reset_img).pack(side="left")
        at = ctk.CTkFrame(arow, fg_color="transparent")
        at.pack(side="left", padx=12, fill="x", expand=True)
        ctk.CTkLabel(at, text="Reset liczników", font=F(14, True), text_color=TEXT,
                     anchor="w").pack(fill="x")
        ctk.CTkLabel(at, text="Przed zapisem program sam zrobi kopię EEPROM. Po resecie wyłącz "
                     "drukarkę,\nodczekaj 10 s i włącz ją ponownie - poprowadzimy Cię krok po kroku.",
                     font=F(11), text_color=MUTED, anchor="w", justify="left").pack(fill="x")
        self.temp_btn = self._btn(arow, "Reset tymczasowy", self.on_temp_reset, secondary=True,
                                  height=44, width=160)
        self.temp_btn.pack(side="right")
        self.reset_btn = self._btn(arow, "Resetuj liczniki", self.on_reset, danger=True,
                                   height=44, width=180)
        self.reset_btn.pack(side="right", padx=(0, 10))
        return page

    # --- strona: Serwis
    def _page_service(self, host):
        page = ctk.CTkFrame(host, fg_color="transparent")
        head = Card(page, "Głowica drukująca",
                    "Do testu dysz i wzoru kolorów włóż do drukarki kartkę A4.")
        head.pack(fill="x")
        grid = ctk.CTkFrame(head, fg_color="transparent")
        grid.pack(fill="x", padx=16, pady=(12, 16))
        grid.grid_columnconfigure((0, 1), weight=1, uniform="t")
        self.svc_btns = []
        items = [
            ("nozzle", ACCENT, "Test dysz", "Drukuje wzór kontrolny - przerwy\noznaczają zatkane dysze",
             self.on_nozzle),
            ("clean", "#22d3ee", "Czyszczenie głowicy", "Standardowe czyszczenie,\ntrwa ok. 1 minuty",
             lambda: self.on_clean(False)),
            ("power", WARN, "Czyszczenie intensywne", "Gdy zwykłe nie pomaga -\nzużywa dużo tuszu",
             lambda: self.on_clean(True)),
            ("colors", VIOLET, "Wzór testowy kolorów", "Strona testowa jakości\nwydruku",
             self.on_color_test),
        ]
        for i, (k, c, t, d, cmd) in enumerate(items):
            card = ToolCard(grid, k, c, t, d, cmd)
            card.grid(row=i // 2, column=i % 2, sticky="ew", padx=6, pady=6)
            self.svc_btns.append(card)
        self.queue_row = ctk.CTkFrame(head, fg_color="transparent")
        ctk.CTkLabel(self.queue_row, text="Zapasowo - kolejka Windows:", font=F(11),
                     text_color=MUTED).pack(side="left")
        self.queue_box = ctk.CTkComboBox(self.queue_row, variable=self.queue_var, values=[""],
                                         height=28, font=F(11), corner_radius=8, fg_color=CARD_2,
                                         border_color=BORDER, button_color=BORDER,
                                         dropdown_fg_color=CARD_2,
                                         command=lambda _v: self._reset_backend())
        self.queue_box.pack(side="left", fill="x", expand=True, padx=(8, 0))

        low = ctk.CTkFrame(page, fg_color="transparent")
        low.pack(fill="x", pady=(16, 0))
        low.grid_columnconfigure((0, 1), weight=1, uniform="l")

        st = Card(low)
        st.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        r1 = ctk.CTkFrame(st, fg_color="transparent")
        r1.pack(fill="x", padx=18, pady=(16, 4))
        self._timer_img = ctk_img(icons.tool_icon("timer", ACCENT, 80), (40, 40))
        ctk.CTkLabel(r1, text="", image=self._timer_img).pack(side="left")
        t1 = ctk.CTkFrame(r1, fg_color="transparent")
        t1.pack(side="left", padx=12)
        ctk.CTkLabel(t1, text="Automatyczne wyłączanie", font=F(13, True), text_color=TEXT,
                     anchor="w").pack(fill="x")
        ctk.CTkLabel(t1, text="Po jakim czasie bezczynności\ndrukarka sama się wyłączy",
                     font=F(11), text_color=MUTED, anchor="w", justify="left").pack(fill="x")
        r2 = ctk.CTkFrame(st, fg_color="transparent")
        r2.pack(fill="x", padx=18, pady=(8, 16))
        ctk.CTkOptionMenu(r2, variable=self.poweroff, values=list(POWER_OFF), height=34,
                          corner_radius=10, font=F(12), fg_color=CARD_2, button_color=BORDER,
                          button_hover_color=CARD_HOVER, dropdown_fg_color=CARD_2).pack(
            side="left", fill="x", expand=True)
        b = self._btn(r2, "Zapisz", self.on_poweroff, secondary=True, width=90, height=34)
        b.pack(side="left", padx=(8, 0))
        self.svc_btns.append(b)

        bk = Card(low)
        bk.grid(row=0, column=1, sticky="nsew", padx=(8, 0))
        r1 = ctk.CTkFrame(bk, fg_color="transparent")
        r1.pack(fill="x", padx=18, pady=(16, 4))
        self._bk_img = ctk_img(icons.tool_icon("backup", OK, 80), (40, 40))
        ctk.CTkLabel(r1, text="", image=self._bk_img).pack(side="left")
        t1 = ctk.CTkFrame(r1, fg_color="transparent")
        t1.pack(side="left", padx=12)
        ctk.CTkLabel(t1, text="Kopia zapasowa EEPROM", font=F(13, True), text_color=TEXT,
                     anchor="w").pack(fill="x")
        ctk.CTkLabel(t1, text="Zapisz pamięć drukarki do pliku.\nKopie automatyczne: "
                     "Dokumenty\\InkReset", font=F(11), text_color=MUTED, anchor="w",
                     justify="left").pack(fill="x")
        b = self._btn(bk, "Zapisz kopię…", self.on_backup, secondary=True, height=34)
        b.pack(fill="x", padx=18, pady=(8, 16))
        self.svc_btns.append(b)
        return page

    # --- strona: Informacje
    def _page_info(self, host):
        page = Card(host)
        top = ctk.CTkFrame(page, fg_color="transparent")
        top.pack(fill="x", padx=20, pady=(16, 10))
        self._info_img = ctk_img(icons.tool_icon("info", ACCENT, 80), (40, 40))
        ctk.CTkLabel(top, text="", image=self._info_img).pack(side="left")
        tt = ctk.CTkFrame(top, fg_color="transparent")
        tt.pack(side="left", padx=12)
        ctk.CTkLabel(tt, text="Informacje serwisowe", font=F(15, True), text_color=TEXT,
                     anchor="w").pack(fill="x")
        ctk.CTkLabel(tt, text="Firmware, liczniki stron i czyszczeń, wymiany tuszu, historia błędów",
                     font=F(11), text_color=MUTED, anchor="w").pack(fill="x")
        self.report_btn = self._btn(top, "Zapisz raport…", self.on_report, secondary=True, height=36)
        self.report_btn.pack(side="right")
        self.info_btn = self._btn(top, "Odczytaj informacje", self.on_info, height=36)
        self.info_btn.pack(side="right", padx=8)
        self.info_list = ctk.CTkScrollableFrame(page, fg_color="transparent",
                                                scrollbar_button_color=CARD_2)
        self.info_list.pack(fill="both", expand=True, padx=14, pady=(0, 14))
        self.info_list.grid_columnconfigure(1, weight=1)
        self.info_rows: list[tuple[str, str]] = []
        ctk.CTkLabel(self.info_list, text="Kliknij „Odczytaj informacje”.", font=F(12),
                     text_color=MUTED).grid(row=0, column=0, sticky="w", padx=8, pady=8)
        return page

    # --- dziennik
    def _build_log(self, main):
        bar = ctk.CTkFrame(main, fg_color=CARD, corner_radius=12, border_width=1, border_color=BORDER)
        bar.grid(row=3, column=0, sticky="ew", pady=(14, 0))
        top = ctk.CTkFrame(bar, fg_color="transparent", height=36)
        top.pack(fill="x", padx=12, pady=4)
        self.log_dot = ctk.CTkLabel(top, text="●", font=F(12), text_color=SUBTLE, width=14)
        self.log_dot.pack(side="left")
        self.log_last = ctk.CTkLabel(top, text="", font=F(12), text_color=MUTED, anchor="w")
        self.log_last.pack(side="left", fill="x", expand=True, padx=8)
        self.log_toggle = ctk.CTkButton(top, text="Dziennik  ▴", width=100, height=26,
                                        corner_radius=8, font=F(11, True), fg_color="transparent",
                                        hover_color=CARD_2, text_color=MUTED,
                                        command=self._toggle_log)
        self.log_toggle.pack(side="right")
        self.logbox = ctk.CTkTextbox(bar, height=130, fg_color=CARD, text_color=MUTED,
                                     font=(MONO, 12), wrap="word", corner_radius=0)
        for tag, col in (("ok", OK), ("err", DANGER), ("warn", WARN)):
            self.logbox.tag_config(tag, foreground=col)
        self.logbox.configure(state="disabled")

    def _toggle_log(self):
        self.log_open = not self.log_open
        if self.log_open:
            self.logbox.pack(fill="x", padx=10, pady=(0, 8))
            self.log_toggle.configure(text="Dziennik  ▾")
            self.logbox.see("end")
        else:
            self.logbox.pack_forget()
            self.log_toggle.configure(text="Dziennik  ▴")

    # ============================================================ pomocnicze
    def _btn(self, master, text, cmd, secondary=False, danger=False, **kw):
        if danger:
            colors = dict(fg_color=DANGER, hover_color=DANGER_HOVER, text_color="white")
        elif secondary:
            colors = dict(fg_color=CARD_2, hover_color=CARD_HOVER, text_color=TEXT,
                          border_width=1, border_color=BORDER)
        else:
            colors = dict(fg_color=ACCENT, hover_color=ACCENT_HOVER, text_color="white")
        kw.setdefault("height", 38)
        return ctk.CTkButton(master, text=text, command=cmd, corner_radius=10,
                             font=F(13, True), **colors, **kw)

    def _empty(self, frame, text):
        for w in frame.winfo_children():
            w.destroy()
        ctk.CTkLabel(frame, text=text, font=F(12), text_color=MUTED, anchor="w").pack(
            fill="x", padx=6, pady=6)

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
        col = {"ok": OK, "err": DANGER, "warn": WARN}.get(tag, MUTED)
        self.log_dot.configure(text_color=col if tag else SUBTLE)
        self.log_last.configure(text=msg if len(msg) < 130 else msg[:127] + "…",
                                text_color=col if tag in ("err", "warn") else MUTED)
        if tag == "err" and not self.log_open:
            self._toggle_log()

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
        self.model_count.configure(text=f"{len(self.models)} obsługiwanych modeli")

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
        self._update_hero(None)
        self.scan_lbl.configure(text="Szukam w USB i w sieci lokalnej…", text_color=ACCENT)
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
        self.scan_lbl.configure(text=f"Znaleziono: {n}  ·  USB sprawdzane na bieżąco",
                                text_color=MUTED)
        if not n:
            self.no_dev.configure(text="Nie znaleziono drukarek Epson.\n\nPodłącz drukarkę USB "
                                  "albo dodaj\ndrukarkę sieciową po adresie IP.")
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
                self._update_hero(None, keep_name=dev)
            self._render_devices()

    def _render_devices(self):
        for t in self.tiles.values():
            t.destroy()
        self.tiles.clear()
        if not self.devices:
            self.no_dev.pack(anchor="w", padx=12, pady=8)
            return
        self.no_dev.pack_forget()
        for key, dev in sorted(self.devices.items(), key=lambda kv: (kv[1].transport != "usb", kv[1].name)):
            tile = DeviceTile(self.dev_list, dev, self.select_device)
            tile.pack(fill="x", pady=3, padx=4)
            tile.select(key == self.selected)
            self.tiles[key] = tile

    def _update_hero(self, dev, keep_name=None):
        if dev is None:
            self._set_hero_icon(keep_name)
            if keep_name:
                self.hero_name.configure(text=keep_name.name.replace("EPSON ", "").replace(" Series", ""))
                self.chip_conn.set("rozłączona - czekam na drukarkę", WARN)
            else:
                self.hero_name.configure(text="Nie wybrano drukarki")
                self.chip_conn.set("Wybierz drukarkę z listy po lewej")
            self.chip_model.configure(text="")
            self.chip_status.configure(text="")
            return
        self._set_hero_icon(dev)
        self.hero_name.configure(text=dev.name.replace("EPSON ", "Epson ").replace(" Series", ""))
        self.chip_conn.set("USB" if dev.transport == "usb" else f"Wi‑Fi / LAN · {dev.ip}",
                           ACCENT if dev.transport == "usb" else VIOLET)
        if be.is_unverified(dev.model):
            self.chip_model.set(f"jak {be.RELATED_MODELS[dev.model]} · niezweryfikowany", WARN)
        elif dev.model:
            self.chip_model.set(f"✓ {dev.model} w bazie", OK)
        else:
            self.chip_model.set("model spoza bazy", WARN)
        self.chip_status.set("stan nieodczytany", SUBTLE)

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
        self._update_hero(dev)
        self._update_queue_row(dev)

    def _update_queue_row(self, dev):
        if dev.transport == "usb" and sys.platform == "win32":
            queues = be.windows_print_queues()
            self.queue_box.configure(values=queues or ["(brak drukarek Epson w Windows)"])
            if self.queue_var.get() not in queues:
                self.queue_var.set(be.best_queue(queues, dev.model))
            self.queue_row.pack(fill="x", padx=22, pady=(0, 14))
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
        self._empty(self.waste_box, "Kliknij „Odczytaj stan”, aby zobaczyć liczniki.")
        self._empty(self.ink_box, "—")
        self.serial_lbl.configure(text="")

    def on_read(self):
        self._show_page("Liczniki")
        self.run_bg("Odczyt stanu drukarki", lambda b: b.read(), self._show)

    def _show(self, info: be.PrinterInfo):
        st = info.status or "odczytano"
        self.chip_status.set(f"● {st}", OK if "gotow" in st.lower() or "ready" in st.lower()
                             or "idle" in st.lower() else MUTED)
        self.serial_lbl.configure(text=f"Numer seryjny:  {info.serial or '—'}")

        for w in self.waste_box.winfo_children():
            w.destroy()
        row = ctk.CTkFrame(self.waste_box, fg_color="transparent")
        row.pack(expand=True)
        for key, val in info.waste.items():
            g = Gauge(row, be.WASTE_NAMES.get(key, key))
            g.pack(side="left", padx=18, pady=4)
            g.set(val)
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
        row.pack(expand=True)
        for name, level in info.inks:
            col = ctk.CTkFrame(row, fg_color="transparent")
            col.pack(side="left", padx=8)
            ctk.CTkLabel(col, text=f"{level}%", font=F(12, True), text_color=TEXT).pack()
            bar = ctk.CTkProgressBar(col, orientation="vertical", width=26, height=120,
                                     corner_radius=9, fg_color=CARD_2,
                                     progress_color=INK_COLORS.get(name.lower(), ACCENT))
            bar.set(max(0, min(level, 100)) / 100)
            bar.pack(pady=4)
            ctk.CTkLabel(col, text=INK_PL.get(name.lower(), name), font=F(11),
                         text_color=MUTED).pack()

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
            bg = CARD_2 if i % 2 == 0 else "transparent"
            row = ctk.CTkFrame(self.info_list, fg_color=bg, corner_radius=8)
            row.grid(row=i, column=0, columnspan=2, sticky="ew", pady=1)
            row.grid_columnconfigure(1, weight=1)
            ctk.CTkLabel(row, text=k, font=F(12), text_color=MUTED, anchor="w", width=280).grid(
                row=0, column=0, sticky="w", padx=(12, 8), pady=6)
            ctk.CTkLabel(row, text=v, font=F(12, True), text_color=TEXT, anchor="w",
                         wraplength=420, justify="left").grid(row=0, column=1, sticky="w", pady=6)
        self.info_list.grid_columnconfigure(0, weight=1)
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
            f.write(f"{APP_NAME} {VERSION} ({AUTHOR}) - raport serwisowy "
                    f"{datetime.now():%Y-%m-%d %H:%M}\n\n")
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
        AboutDialog(app).update()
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
