"""Generate painted 2D world textures, signs, bills, ledger, and rig parts for 02-window-tax.
Runs outside Blender before baking:
    python -I wt_assets.py
"""
import os, sys, math, subprocess
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
TEX = os.path.join(HERE, "tex")
os.makedirs(TEX, exist_ok=True)


def _font(size, bold=True):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
        "/system/fonts/Roboto-Bold.ttf",
    ]
    for p in candidates:
        if os.path.exists(p):
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _centered(draw, box, text, font, fill="#1a1410"):
    x0, y0, x1, y1 = box
    bb = draw.multiline_textbbox((0, 0), text, font=font, align="center", spacing=10)
    w, h = bb[2] - bb[0], bb[3] - bb[1]
    draw.multiline_text(((x0 + x1 - w) / 2, (y0 + y1 - h) / 2), text, font=font, fill=fill, align="center", spacing=10)


def make_bill(filename, header, amount, badge=None, accent="#8c1e24"):
    im = Image.new("RGBA", (900, 1100), (235, 220, 186, 255))
    d = ImageDraw.Draw(im)
    # Border & weathered lines
    d.rectangle([24, 24, 876, 1076], outline="#2c2218", width=10)
    d.rectangle([42, 42, 858, 1058], outline="#7a6448", width=4)
    _centered(d, (60, 80, 840, 260), "CROWN TAX OFFICE\n1696", _font(54), "#1f1812")
    d.line([100, 275, 800, 275], fill="#3a2c20", width=6)
    _centered(d, (60, 310, 840, 560), header, _font(86), accent)
    _centered(d, (60, 570, 840, 770), amount, _font(74), "#1f1812")
    # Wax seal
    d.ellipse([620, 820, 800, 1000], fill=accent, outline="#1f1812", width=8)
    _centered(d, (620, 820, 800, 1000), "TAX", _font(48), "#f5e6c8")
    if badge:
        d.rectangle([80, 830, 540, 980], fill="#f8e8c8", outline=accent, width=10)
        _centered(d, (80, 830, 540, 980), badge, _font(64), accent)
    im.save(os.path.join(TEX, filename))


def make_decree():
    im = Image.new("RGBA", (1024, 1280), (240, 226, 192, 255))
    d = ImageDraw.Draw(im)
    d.rectangle([28, 28, 996, 1252], outline="#241c14", width=12)
    d.rectangle([48, 48, 976, 1232], outline="#a88228", width=5)
    _centered(d, (80, 90, 944, 260), "ROYAL DECREE\n1696", _font(72), "#5a1428")
    d.line([120, 280, 904, 280], fill="#241c14", width=6)
    body = "WINDOW TAX ACT\n\nBASE HOUSE:  2 SHILLINGS\n10+ WINDOWS:  +4 SHILLINGS\n20+ WINDOWS:  +8 SHILLINGS"
    _centered(d, (80, 340, 944, 920), body, _font(54), "#1f1812")
    d.ellipse([390, 960, 634, 1204], fill="#9e1c28", outline="#1a1210", width=9)
    _centered(d, (390, 960, 634, 1204), "KING", _font(58), "#f5dc9c")
    im.save(os.path.join(TEX, "decree.png"))


def make_fake_window():
    """Painted blind bricked-up window with painted curtains so mansion looks grand."""
    im = Image.new("RGBA", (600, 900), (146, 76, 56, 255))
    d = ImageDraw.Draw(im)
    # Brick courses behind paint
    for row in range(18):
        y = row * 50
        off = 45 if row % 2 else 0
        for col in range(-1, 7):
            x = col * 110 + off
            shade = 132 + ((row * 17 + col * 31) % 28)
            d.rectangle([x + 3, y + 3, x + 105, y + 45], fill=(shade, int(shade * 0.52), int(shade * 0.38), 255), outline="#4a2a1e", width=3)
    # Painted window surround + dark faux pane
    d.rectangle([40, 40, 560, 860], outline="#e8dfd0", width=26)
    d.rectangle([66, 66, 534, 834], fill="#242e3c", outline="#181418", width=6)
    # Painted dramatic red curtains tied back on bricks
    d.polygon([(66, 66), (300, 66), (255, 420), (150, 540), (185, 834), (66, 834)], fill="#9c242c", outline="#1a1216")
    d.polygon([(534, 66), (300, 66), (345, 420), (450, 540), (415, 834), (534, 834)], fill="#9c242c", outline="#1a1216")
    for x in (110, 155, 200, 400, 445, 490):
        d.line([(x, 80), (x + (15 if x < 300 else -15), 820)], fill="#6a141a", width=6)
    # Painted white sash bars on top
    d.line([(300, 66), (300, 834)], fill="#eee6d8", width=16)
    d.line([(66, 450), (534, 450)], fill="#eee6d8", width=16)
    d.rectangle([40, 40, 560, 860], outline="#181418", width=6)
    im.save(os.path.join(TEX, "fake_window.png"))


def make_rule_scroll():
    im = Image.new("RGBA", (1024, 768), (242, 230, 198, 255))
    d = ImageDraw.Draw(im)
    d.rectangle([20, 20, 1004, 748], outline="#241c14", width=10)
    _centered(d, (40, 40, 984, 150), "THE LOOPHOLE", _font(64), "#1f1812")
    d.line([512, 170, 512, 700], fill="#241c14", width=6)
    # Left: glass = taxed
    d.rectangle([90, 210, 430, 530], fill="#6ab4d8", outline="#241c14", width=10)
    d.line([(260, 210), (260, 530)], fill="#f2ead8", width=14)
    d.line([(90, 370), (430, 370)], fill="#f2ead8", width=14)
    _centered(d, (60, 560, 460, 710), "GLASS = TAXED", _font(44), "#b41c24")
    # Right: brick = 0
    d.rectangle([594, 210, 934, 530], fill="#a8543c", outline="#241c14", width=10)
    for r in range(6):
        y = 215 + r * 52
        d.line([(596, y), (932, y)], fill="#52261a", width=4)
    _centered(d, (564, 560, 964, 710), "BRICK = ZERO", _font(44), "#1f7a34")
    im.save(os.path.join(TEX, "rule_scroll.png"))


def make_ledger():
    im = Image.new("RGBA", (900, 1100), (244, 234, 206, 255))
    d = ImageDraw.Draw(im)
    d.rectangle([24, 24, 876, 1076], outline="#2c2218", width=8)
    _centered(d, (60, 70, 840, 200), "TAX LEDGER", _font(68), "#1f1812")
    d.line([90, 210, 810, 210], fill="#2c2218", width=6)
    rows = [
        "10+ WINDOWS ...... 4 SHILLINGS",
        "20+ WINDOWS ...... 8 SHILLINGS",
        "--------------------------------",
        "THIS HOUSE:",
        "GLASS COUNTED:  9",
        "TAX OWED:       0",
    ]
    y = 260
    for r in rows:
        col = "#9e1c24" if "0" in r else "#241c14"
        d.text((90, y), r, font=_font(44), fill=col)
        y += 105
    im.save(os.path.join(TEX, "ledger_page.png"))


def make_sign():
    im = Image.new("RGBA", (900, 300), (235, 224, 198, 255))
    d = ImageDraw.Draw(im)
    d.rectangle([14, 14, 886, 286], outline="#1f1812", width=12)
    _centered(d, (20, 20, 880, 280), "KING'S LANE · 1696", _font(64), "#1f1812")
    im.save(os.path.join(TEX, "street_sign.png"))


def build_parts():
    toonparts = os.path.join(HERE, "rig", "toonparts.py")
    roles = ["he_wt", "inspector", "king", "neighbor1", "neighbor2", "mason"]
    subprocess.run([sys.executable, "-I", toonparts, "parts"] + roles, check=True)


if __name__ == "__main__":
    make_bill("bill_due.png", "TAX DUE", "8 SHILLINGS")
    make_bill("bill_2x.png", "PENALTY 2X", "16 SHILLINGS", badge="DOUBLED!")
    make_decree()
    make_fake_window()
    make_rule_scroll()
    make_ledger()
    make_sign()
    build_parts()
    print("wt_assets DONE ->", TEX, flush=True)
