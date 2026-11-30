"""Ikony drukarek rysowane w kodzie (Pillow), bez plików graficznych."""

from __future__ import annotations

import re
from functools import lru_cache

from PIL import Image, ImageDraw

SS = 4  # nadpróbkowanie - gładkie krawędzie po zmniejszeniu

USB_COLOR = "#3b82f6"
LAN_COLOR = "#7c3aed"
INKS = ("#1f2937", "#22d3ee", "#e879f9", "#facc15")  # K C M Y


def kind_of(name: str, model: str | None) -> str:
    """'tank' dla drukarek z tankami tuszu (L, ET, M), inaczej 'cart' (kartridże)."""
    text = f"{model or ''} {name or ''}".upper().replace("EPSON", " ")
    return "tank" if re.search(r"(^|\s)(L\d|ET-|M\d)", text) else "cart"


@lru_cache(maxsize=32)
def printer_image(kind: str = "cart", link: str = "usb", size: int = 56,
                  dim: bool = False) -> Image.Image:
    """Ikona drukarki: kind 'tank'/'cart', link 'usb'/'net'."""
    S = size * SS
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    u = S / 56  # jednostka siatki 56x56

    def R(x0, y0, x1, y1):
        return [x0 * u, y0 * u, x1 * u, y1 * u]

    body_top, body = ("#94a3b8", "#cbd5e1") if dim else ("#dbe4f0", "#f1f5f9")
    shade = "#64748b" if dim else "#94a3b8"

    # kartka wychodząca z góry
    d.rounded_rectangle(R(15, 5, 37, 20), radius=2 * u, fill="white", outline="#cbd5e1", width=int(u))
    for y in (9, 12.5, 16):
        d.line(R(19, y, 33 if y < 16 else 28, y), fill="#94a3b8", width=int(1.2 * u))

    # korpus
    width_body = 44 if kind == "cart" else 40
    d.rounded_rectangle(R(4, 17, width_body, 41), radius=6 * u, fill=body)
    d.rounded_rectangle(R(4, 17, width_body, 25), radius=6 * u, fill=body_top)
    d.rectangle(R(4, 21, width_body, 25), fill=body_top)
    # szczelina wydruku i taca
    d.rounded_rectangle(R(10, 30, width_body - 6, 34), radius=1.5 * u, fill="#334155")
    d.rounded_rectangle(R(12, 33, width_body - 8, 38), radius=1 * u, fill="white", outline="#cbd5e1", width=int(u))
    # dioda zasilania
    d.ellipse(R(width_body - 8, 20, width_body - 5, 23), fill="#22c55e")
    # podstawa
    d.rounded_rectangle(R(7, 40, width_body - 3, 44), radius=1.5 * u, fill=shade)

    if kind == "tank":
        # blok tanków z boku, z widocznym poziomem tuszu
        d.rounded_rectangle(R(40, 22, 52, 43), radius=2.5 * u, fill="#e2e8f0", outline=shade, width=int(u))
        for i, col in enumerate(INKS):
            x = 42 + i * 2.6
            d.rounded_rectangle(R(x, 25, x + 2, 41), radius=0.8 * u, fill="#f8fafc")
            d.rounded_rectangle(R(x, 31 - i % 2 * 3, x + 2, 41), radius=0.8 * u, fill=col)
    else:
        # kolorowe kropki tuszu na panelu
        for i, col in enumerate(INKS):
            x = 9 + i * 4.2
            d.ellipse(R(x, 20, x + 2.8, 22.8), fill=col)

    # plakietka połączenia
    color = USB_COLOR if link == "usb" else LAN_COLOR
    d.ellipse(R(36, 38, 54, 56), fill=color, outline="#0f1420", width=int(2 * u))
    w = int(1.6 * u)
    if link == "usb":
        # symbol USB: trzon, rozgałęzienia, kółko i kwadrat
        d.line(R(45, 41.5, 45, 52.5), fill="white", width=w)
        d.polygon([(45 * u, 40.5 * u), (43.2 * u, 43.5 * u), (46.8 * u, 43.5 * u)], fill="white")
        d.line([(45 * u, 49 * u), (41.5 * u, 46.5 * u), (41.5 * u, 45 * u)], fill="white", width=w)
        d.line([(45 * u, 47.5 * u), (48.5 * u, 45.5 * u), (48.5 * u, 44 * u)], fill="white", width=w)
        d.ellipse(R(40.4, 43.4, 42.6, 45.6), fill="white")
        d.rectangle(R(47.4, 42.6, 49.6, 44.6), fill="white")
        d.ellipse(R(43.6, 51.4, 46.4, 54.2), fill="white")
    else:
        # symbol Wi-Fi: łuki i kropka
        for r in (7, 4.5):
            d.arc(R(45 - r, 50 - r, 45 + r, 50 + r), 225, 315, fill="white", width=w)
        d.ellipse(R(43.7, 49.2, 46.3, 51.8), fill="white")

    return im.resize((size, size), Image.LANCZOS)


# ---------------------------------------------------------------------------
#  Grafiki interfejsu: logo, wskaźniki kołowe, ikony funkcji
# ---------------------------------------------------------------------------
def _hex(c: str):
    c = c.lstrip("#")
    return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))


@lru_cache(maxsize=8)
def logo_image(size: int = 44) -> Image.Image:
    """Logo: zaokrąglony kwadrat z gradientem i kroplą."""
    S = size * SS
    grad = Image.new("RGBA", (S, S))
    gd = ImageDraw.Draw(grad)
    a, b = _hex("#4f8cff"), _hex("#8b5cf6")
    for i in range(2 * S):   # gradient po przekątnej
        t = i / (2 * S - 1)
        col = tuple(int(x + (y - x) * t) for x, y in zip(a, b)) + (255,)
        gd.line([(i, 0), (0, i)], fill=col, width=2)
    mask = Image.new("L", (S, S), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, S - 1, S - 1], radius=int(S * 0.28), fill=255)
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    im.paste(grad, (0, 0), mask)
    d = ImageDraw.Draw(im)
    u = S / 44
    d.polygon([(22 * u, 9 * u), (13.5 * u, 23 * u), (30.5 * u, 23 * u)], fill="white")
    d.ellipse([13.5 * u, 16 * u, 30.5 * u, 34 * u], fill="white")
    d.ellipse([17.5 * u, 24 * u, 20.5 * u, 29 * u], fill=(255, 255, 255, 0))
    d.ellipse([17.2 * u, 23.5 * u, 20.8 * u, 29.5 * u], fill="#6d7dff")
    return im.resize((size, size), Image.LANCZOS)


@lru_cache(maxsize=64)
def gauge_image(pct: float, color: str, size: int = 150, track: str = "#232c40",
                thickness: float = 0.10) -> Image.Image:
    """Pierścieniowy wskaźnik 0-100 % (łuk 270°, od dołu-lewej)."""
    S = size * SS
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    w = int(S * thickness)
    box = [SS, SS, S - SS, S - SS]          # PIL rysuje grubość łuku do środka
    start, sweep = 135, 270
    d.arc(box, start, start + sweep, fill=track, width=w)
    p = max(0.0, min(pct, 100.0)) / 100
    if p > 0:
        end = start + sweep * p
        d.arc(box, start, end, fill=color, width=w)
        # zaokrąglone końce łuku
        import math
        r = (box[2] - box[0]) / 2 - w / 2     # promień osi pierścienia
        cx, cy = S / 2, S / 2
        for ang in (start, end):
            x = cx + r * math.cos(math.radians(ang))
            y = cy + r * math.sin(math.radians(ang))
            d.ellipse([x - w / 2, y - w / 2, x + w / 2, y + w / 2], fill=color)
    return im.resize((size, size), Image.LANCZOS)


@lru_cache(maxsize=64)
def tool_icon(kind: str, color: str = "#4f8cff", size: int = 40) -> Image.Image:
    """Ikony funkcji serwisowych na kolorowym, zaokrąglonym tle."""
    S = size * SS
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    u = S / 40
    rgb = _hex(color)
    d.rounded_rectangle([0, 0, S - 1, S - 1], radius=int(11 * u), fill=rgb + (46,))
    w = max(1, int(2.2 * u))

    def drop(cx, cy, r, fill):
        d.polygon([(cx * u, (cy - 2.1 * r) * u), ((cx - r * 0.95) * u, (cy - 0.3 * r) * u),
                   ((cx + r * 0.95) * u, (cy - 0.3 * r) * u)], fill=fill)
        d.ellipse([(cx - r) * u, (cy - r) * u, (cx + r) * u, (cy + r) * u], fill=fill)

    if kind == "nozzle":        # wzór testu dysz: schodkowe linie
        for i, x in enumerate((11, 16, 21, 26, 31)):
            top = 11 + (i % 2) * 3
            d.line([x * u, top * u, x * u, (top + 15) * u], fill=color, width=w)
        d.line([9 * u, 31 * u, 31 * u, 31 * u], fill=color, width=w)
    elif kind == "clean":       # kropla + iskra
        drop(18, 23, 6.5, color)
        for dx, dy in ((0, -4), (0, 4), (-4, 0), (4, 0)):
            d.line([29 * u, 13 * u, (29 + dx) * u, (13 + dy) * u], fill=color, width=w)
    elif kind == "power":       # dwie krople
        drop(15, 24, 5.5, color)
        drop(26, 20, 5.5, color)
    elif kind == "colors":      # cztery kolory
        for (x, y), c in zip(((10, 10), (21, 10), (10, 21), (21, 21)),
                             ("#22d3ee", "#e879f9", "#facc15", "#e5e7eb")):
            d.rounded_rectangle([x * u, y * u, (x + 9) * u, (y + 9) * u], radius=int(2.5 * u), fill=c)
    elif kind == "timer":       # zegar
        d.ellipse([10 * u, 10 * u, 30 * u, 30 * u], outline=color, width=w)
        d.line([20 * u, 20 * u, 20 * u, 14 * u], fill=color, width=w)
        d.line([20 * u, 20 * u, 24.5 * u, 22.5 * u], fill=color, width=w)
    elif kind == "backup":      # dyskietka
        d.rounded_rectangle([10 * u, 10 * u, 30 * u, 30 * u], radius=int(3 * u), outline=color, width=w)
        d.rectangle([14 * u, 10 * u, 25 * u, 17 * u], fill=color)
        d.rounded_rectangle([14 * u, 21 * u, 26 * u, 30 * u], radius=int(1.5 * u), outline=color, width=w)
    elif kind == "reset":       # strzałka w kółku
        d.arc([10 * u, 10 * u, 30 * u, 30 * u], 40, 340, fill=color, width=w)
        d.polygon([(30.5 * u, 9.5 * u), (31 * u, 18 * u), (23 * u, 15.5 * u)], fill=color)
    elif kind == "info":
        d.ellipse([10 * u, 10 * u, 30 * u, 30 * u], outline=color, width=w)
        d.ellipse([18.6 * u, 13.5 * u, 21.4 * u, 16.3 * u], fill=color)
        d.line([20 * u, 19 * u, 20 * u, 26.5 * u], fill=color, width=w)
    return im.resize((size, size), Image.LANCZOS)
