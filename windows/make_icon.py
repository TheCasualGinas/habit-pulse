from pathlib import Path
from PIL import Image, ImageDraw


def generate_icon(out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Outer rounded dark badge
    pad = 12
    draw.rounded_rectangle(
        [pad, pad, size - pad, size - pad],
        radius=54,
        fill=(11, 15, 25, 255),
        outline=(16, 245, 160, 230),
        width=10,
    )

    # Subtle inner neon ring
    draw.rounded_rectangle(
        [pad + 18, pad + 18, size - pad - 18, size - pad - 18],
        radius=40,
        fill=(16, 24, 40, 255),
        outline=(0, 229, 255, 110),
        width=4,
    )

    # Center geometric diamond core (emerald + cyan highlight)
    cx, cy = size // 2, size // 2
    r_outer = 62
    diamond_outer = [
        (cx, cy - r_outer),
        (cx + r_outer, cy),
        (cx, cy + r_outer),
        (cx - r_outer, cy),
    ]
    draw.polygon(diamond_outer, fill=(16, 245, 160, 255))

    # Top-right cyan bevel facet
    facet = [
        (cx, cy - r_outer),
        (cx + r_outer, cy),
        (cx, cy),
    ]
    draw.polygon(facet, fill=(0, 229, 255, 255))

    # Inner dark punch for crisp geometric pulse emblem
    r_inner = 20
    diamond_inner = [
        (cx, cy - r_inner),
        (cx + r_inner, cy),
        (cx, cy + r_inner),
        (cx - r_inner, cy),
    ]
    draw.polygon(diamond_inner, fill=(11, 15, 25, 255))

    png_path = out_dir / "habit_pulse.png"
    ico_path = out_dir / "habit_pulse.ico"
    img.save(png_path, format="PNG")
    img.save(
        ico_path,
        format="ICO",
        sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)],
    )
    print(f"Generated icons: {ico_path} and {png_path}")


if __name__ == "__main__":
    generate_icon(Path(__file__).parent / "assets")
