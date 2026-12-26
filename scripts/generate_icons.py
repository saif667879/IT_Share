"""Generate crisp flat vector and raster icons for IT Share.

Matches the IT pdf Scanner Windows desktop silhouette & color palette:
- Windows `.ico`, `icon.png`, `icon.svg`, `favicon-32.png`:
  - Transparent outer canvas (RGBA)
  - Pure white (#FFFFFF) rounded-square (squircle) container (corner radius ~23%, zero glow/shadow)
  - Crisp turquoise (#00BFA5) inner rounded square with balanced padding
  - Two bold pure white (#FFFFFF) bidirectional arrows centered inside
- iOS `apple-touch-icon.png`:
  - Opaque pure white (#FFFFFF) full background (iOS applies its own squircle mask)
"""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw

PRIMARY_RGB = (0, 191, 165, 255)
WHITE_RGB = (255, 255, 255, 255)
TRANSPARENT_RGBA = (0, 0, 0, 0)

SVG_CONTENT = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 512 512" width="512" height="512">
  <!-- Transparent outer canvas with pure white rounded-square (squircle) container (~23% radius) -->
  <rect x="8" y="8" width="496" height="496" rx="116" fill="#FFFFFF"/>
  <!-- Crisp turquoise inner rounded square with balanced padding (zero glow/shadow) -->
  <rect x="64" y="64" width="384" height="384" rx="84" fill="#00BFA5"/>
  <!-- Top bold white arrow pointing right -->
  <path d="M 136 194 H 288 V 162 L 376 210 L 288 258 V 226 H 136 Z" fill="#FFFFFF"/>
  <!-- Bottom bold white arrow pointing left -->
  <path d="M 376 286 H 224 V 254 L 136 302 L 224 350 V 318 H 376 Z" fill="#FFFFFF"/>
</svg>
"""


def _draw_crisp_icon(size: int, *, transparent_outer: bool = True) -> Image.Image:
    """Render supersampled 4x flat vector icon and downsample with LANCZOS for razor-sharp edges."""
    scale = 4
    s = size * scale
    bg = TRANSPARENT_RGBA if transparent_outer else WHITE_RGB
    img = Image.new("RGBA", (s, s), bg)
    draw = ImageDraw.Draw(img)

    def px(val: float) -> float:
        return val / 512.0 * s

    def pt(x: float, y: float) -> tuple[float, float]:
        return (px(x), px(y))

    # Pure white rounded-square (squircle) container on transparent outer canvas
    if transparent_outer:
        outer_pad = px(8)
        outer_radius = px(116)  # ~23% of 512px
        draw.rounded_rectangle(
            [outer_pad, outer_pad, s - outer_pad, s - outer_pad],
            radius=outer_radius,
            fill=WHITE_RGB,
        )

    # Centered turquoise rounded square with clean balanced padding
    inner_pad = px(64)
    inner_radius = px(84)
    draw.rounded_rectangle(
        [inner_pad, inner_pad, s - inner_pad, s - inner_pad],
        radius=inner_radius,
        fill=PRIMARY_RGB,
    )

    # Top bold pure white arrow pointing right
    top_arrow = [
        pt(136, 194),
        pt(288, 194),
        pt(288, 162),
        pt(376, 210),
        pt(288, 258),
        pt(288, 226),
        pt(136, 226),
    ]
    draw.polygon(top_arrow, fill=WHITE_RGB)

    # Bottom bold pure white arrow pointing left
    bot_arrow = [
        pt(376, 286),
        pt(224, 286),
        pt(224, 254),
        pt(136, 302),
        pt(224, 350),
        pt(224, 318),
        pt(376, 318),
    ]
    draw.polygon(bot_arrow, fill=WHITE_RGB)

    resized = img.resize((size, size), Image.Resampling.LANCZOS)
    if not transparent_outer:
        return resized.convert("RGB")
    return resized


def generate_all(assets_dir: Path) -> None:
    assets_dir.mkdir(parents=True, exist_ok=True)
    (assets_dir / "icon.svg").write_text(SVG_CONTENT, encoding="utf-8")

    # Transparent-corner squircle icons for Windows, web favicon, and desktop UI
    icon_512 = _draw_crisp_icon(512, transparent_outer=True)
    icon_512.save(assets_dir / "icon.png", format="PNG")

    icon_32 = _draw_crisp_icon(32, transparent_outer=True)
    icon_32.save(assets_dir / "favicon-32.png", format="PNG")

    # Multi-resolution Windows ICO with full alpha transparency on outer corners
    ico_sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    icon_512.save(assets_dir / "icon.ico", format="ICO", sizes=ico_sizes)

    # Opaque pure white background for iOS apple-touch-icon (iOS applies its own squircle mask)
    icon_180 = _draw_crisp_icon(180, transparent_outer=False)
    icon_180.save(assets_dir / "apple-touch-icon.png", format="PNG")


if __name__ == "__main__":
    root = Path(__file__).resolve().parent.parent
    generate_all(root / "it_share" / "assets")
    print("Generated all IT Share squircle brand icons successfully.")
