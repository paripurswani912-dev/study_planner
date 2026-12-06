"""Generate crisp PNG (192x192, 512x512) and Windows ICO icons matching icon.svg and the 5-colour palette."""

from __future__ import annotations

from pathlib import Path

from PIL import Image, ImageDraw

OUT_DIR = Path(__file__).resolve().parent.parent / "app" / "static" / "img"


def render_icon(size: int) -> Image.Image:
    """Render supersampled 4x notebook icon in the official 5-colour palette."""
    scale = 4
    canvas_size = size * scale
    img = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    def px(v: float) -> int:
        return int(round((v / 128.0) * canvas_size))

    # Background rounded square (#3A405A Twilight Indigo)
    draw.rounded_rectangle(
        [0, 0, canvas_size - 1, canvas_size - 1],
        radius=px(24),
        fill="#3A405A",
    )
    # Notebook page (#FAF9F7)
    draw.rounded_rectangle(
        [px(24), px(26), px(104), px(102)],
        radius=px(10),
        fill="#FAF9F7",
    )
    # Notebook spine (#AEC5EB Powder Blue)
    draw.rounded_rectangle(
        [px(24), px(26), px(40), px(102)],
        radius=px(4),
        fill="#AEC5EB",
    )
    # Content lines (#3A405A, #E9AFA3 Powder Blush, #F9DEC9 Powder Petal)
    draw.rounded_rectangle([px(50), px(42), px(92), px(50)], radius=px(4), fill="#3A405A")
    draw.rounded_rectangle([px(50), px(58), px(84), px(66)], radius=px(4), fill="#E9AFA3")
    draw.rounded_rectangle([px(50), px(74), px(88), px(82)], radius=px(4), fill="#F9DEC9")

    return img.resize((size, size), Image.Resampling.LANCZOS)


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    icon_192 = render_icon(192)
    icon_512 = render_icon(512)
    icon_192.save(OUT_DIR / "icon-192.png", format="PNG")
    icon_512.save(OUT_DIR / "icon-512.png", format="PNG")
    icon_512.save(
        OUT_DIR / "icon.ico",
        format="ICO",
        sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print(f"Generated icons in {OUT_DIR}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
