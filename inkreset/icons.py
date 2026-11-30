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
