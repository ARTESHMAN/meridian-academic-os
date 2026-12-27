#!/usr/bin/env python3
"""Generate Meridian desktop icons (.png and multi-size .ico) matching frontend/public/icon.svg."""
from pathlib import Path
from PIL import Image, ImageDraw

OUT_DIR = Path(__file__).resolve().parent / "assets"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def render_icon(size: int = 512) -> Image.Image:
    # Supersample 2x for crisp anti-aliased curves
    s = size * 2
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))

    # Diagonal gradient from #6366f1 to #0ea5e9
    grad = Image.new("RGBA", (s, s))
    px = grad.load()
    c1 = (0x63, 0x66, 0xF1)
    c2 = (0x0E, 0xA5, 0xE9)
    denom = max(1, (s - 1) * 2)
    for y in range(s):
        for x in range(s):
            t = (x + y) / denom
            r = int(c1[0] + (c2[0] - c1[0]) * t)
            g = int(c1[1] + (c2[1] - c1[1]) * t)
            b = int(c1[2] + (c2[2] - c1[2]) * t)
            px[x, y] = (r, g, b, 255)

    # Rounded square mask (rx=112 out of 512)
    mask = Image.new("L", (s, s), 0)
    mdraw = ImageDraw.Draw(mask)
    radius = int(s * (112 / 512))
    mdraw.rounded_rectangle([(0, 0), (s - 1, s - 1)], radius=radius, fill=255)
    img.paste(grad, (0, 0), mask)

    # Four-point star matching SVG path:
    # M256 96 l34 106 106 34 -106 34 -34 106 -34-106 -106-34 106-34 z
    scale = s / 512.0
    pts_svg = [
        (256, 96),
        (290, 202),
        (396, 236),
        (290, 270),
        (256, 376),
        (222, 270),
        (116, 236),
        (222, 202),
    ]
    pts = [(x * scale, y * scale) for x, y in pts_svg]
    draw = ImageDraw.Draw(img)
    draw.polygon(pts, fill=(255, 255, 255, 255))

    return img.resize((size, size), Image.Resampling.LANCZOS)


def main() -> None:
    base = render_icon(512)
    base.save(OUT_DIR / "meridian.png", format="PNG")
    base.resize((256, 256), Image.Resampling.LANCZOS).save(OUT_DIR / "meridian-256.png", format="PNG")
    base.save(
        OUT_DIR / "meridian.ico",
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print(f"Generated icons in {OUT_DIR}")


if __name__ == "__main__":
    main()
