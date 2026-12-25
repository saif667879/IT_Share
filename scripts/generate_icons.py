"""Generate crisp flat vector and raster icons for IT Share.

Pure white background with clean turquoise (#00BFA5) bidirectional transfer arrows
and zero fuzzy glow. Outputs:
- it_share/assets/icon.svg
- it_share/assets/icon.png (512x512)
- it_share/assets/apple-touch-icon.png (180x180)
- it_share/assets/favicon-32.png (32x32)
- it_share/assets/icon.ico (16, 24, 32, 48, 64, 128, 256)
"""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw

PRIMARY_HEX = "#00BFA5"
PRIMARY_RGB = (0, 191, 165, 255)
WHITE_RGB = (255, 255, 255, 255)

SVG_CONTENT = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="512" height="512">
  <rect x="0" y="0" width="512" height="512" rx="112" fill="#FFFFFF"/>
  <!-- Top arrow pointing right -->
  <path d="M 104 196 H 332 V 142 L 424 212 L 332 282 V 228 H 104 Z"
        fill="#00BFA5" stroke="#00BFA5" stroke-width="12" stroke-linejoin="round"/>
  <!-- Bottom arrow pointing left -->
  <path d="M 408 316 H 180 V 370 L 88 300 L 180 230 V 284 H 408 Z"
        fill="#00BFA5" stroke="#00BFA5" stroke-width="12" stroke-linejoin="round"/>
</svg>
"""


def _draw_crisp_icon(size: int) -> Image.Image:
    """Render supersampled 4x flat vector icon and downsample with LANCZOS for razor-sharp edges."""
    scale = 4
    s = size * scale
    img = Image.new("RGBA", (s, s), WHITE_RGB)
    draw = ImageDraw.Draw(img)

    # Coordinate helper normalized to 512x512 canvas
    def pt(x: float, y: float) -> tuple[float, float]:
        return (x / 512.0 * s, y / 512.0 * s)

    # Subtle outer border for light-mode visibility on white surfaces (only 0% glow, flat crisp)
    # Keep pure white background as requested.

    # Top arrow pointing right (shaft + head)
    shaft_h = 34
    top_y = 192
    top_arrow = [
        pt(96, top_y - shaft_h / 2),
        pt(318, top_y - shaft_h / 2),
        pt(318, top_y - 62),
        pt(424, top_y),
        pt(318, top_y + 62),
        pt(318, top_y + shaft_h / 2),
        pt(96, top_y + shaft_h / 2),
    ]
    draw.polygon(top_arrow, fill=PRIMARY_RGB)

    # Bottom arrow pointing left (shaft + head)
    bot_y = 320
    bot_arrow = [
        pt(416, bot_y - shaft_h / 2),
        pt(194, bot_y - shaft_h / 2),
        pt(194, bot_y - 62),
        pt(88, bot_y),
        pt(194, bot_y + 62),
        pt(194, bot_y + shaft_h / 2),
        pt(416, bot_y + shaft_h / 2),
    ]
    draw.polygon(bot_arrow, fill=PRIMARY_RGB)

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
