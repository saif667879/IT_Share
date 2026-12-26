"""Generate crisp flat vector and raster icons for IT Share.

Design:
- Outer background: Pure flat white (#FFFFFF)
- Center shape: Crisp turquoise rounded square (#00BFA5) with balanced padding and ZERO glow/blur/shadow
- Arrows inside: Two crisp, bold pure white (#FFFFFF) bidirectional arrows centered neatly inside the square

Outputs:
- it_share/assets/icon.svg
- it_share/assets/icon.png (512x512)
- it_share/assets/apple-touch-icon.png (180x180)
- it_share/assets/favicon-32.png (32x32)
- it_share/assets/icon.ico (16, 24, 32, 48, 64, 128, 256)
"""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw

PRIMARY_RGB = (0, 191, 165, 255)
WHITE_RGB = (255, 255, 255, 255)

SVG_CONTENT = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="512" height="512">
  <!-- Pure flat white outer background -->
  <rect x="0" y="0" width="512" height="512" fill="#FFFFFF"/>
  <!-- Crisp turquoise rounded square with balanced padding (zero glow/shadow) -->
  <rect x="44" y="44" width="424" height="424" rx="92" fill="#00BFA5"/>
  <!-- Top bold white arrow pointing right -->
  <path d="M 128 202 H 294 V 154 L 384 216 L 294 278 V 230 H 128 Z" fill="#FFFFFF"/>
  <!-- Bottom bold white arrow pointing left -->
  <path d="M 384 310 H 218 V 358 L 128 296 L 218 234 V 282 H 384 Z" fill="#FFFFFF"/>
</svg>
"""


def _draw_crisp_icon(size: int) -> Image.Image:
    """Render supersampled 4x flat vector icon and downsample with LANCZOS for razor-sharp edges."""
    scale = 4
    s = size * scale
    img = Image.new("RGBA", (s, s), WHITE_RGB)
    draw = ImageDraw.Draw(img)

    def px(val: float) -> float:
        return val / 512.0 * s

    def pt(x: float, y: float) -> tuple[float, float]:
        return (px(x), px(y))

    # Centered turquoise rounded square with clean balanced padding
    pad = px(44)
    radius = px(92)
    draw.rounded_rectangle(
        [pad, pad, s - pad, s - pad],
        radius=radius,
        fill=PRIMARY_RGB,
    )

    # Top bold pure white arrow pointing right
    top_arrow = [
        pt(128, 202),
        pt(294, 202),
        pt(294, 154),
        pt(384, 216),
        pt(294, 278),
        pt(294, 230),
        pt(128, 230),
    ]
    draw.polygon(top_arrow, fill=WHITE_RGB)

    # Bottom bold pure white arrow pointing left
    bot_arrow = [
        pt(384, 310),
        pt(218, 310),
        pt(218, 358),
        pt(128, 296),
        pt(218, 234),
        pt(218, 282),
        pt(384, 282),
    ]
    draw.polygon(bot_arrow, fill=WHITE_RGB)

    return img.resize((size, size), Image.Resampling.LANCZOS)


def generate_all(assets_dir: Path) -> None:
    assets_dir.mkdir(parents=True, exist_ok=True)
    (assets_dir / "icon.svg").write_text(SVG_CONTENT, encoding="utf-8")

    icon_512 = _draw_crisp_icon(512)
    icon_512.save(assets_dir / "icon.png", format="PNG")

    icon_180 = _draw_crisp_icon(180)
    icon_180.save(assets_dir / "apple-touch-icon.png", format="PNG")

    icon_32 = _draw_crisp_icon(32)
    icon_32.save(assets_dir / "favicon-32.png", format="PNG")

    # Multi-resolution Windows ICO
    ico_sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    icon_512.save(assets_dir / "icon.ico", format="ICO", sizes=ico_sizes)


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    generate_all(root / "it_share" / "assets")
    print("Generated all IT Share brand icons successfully.")
