"""Draw the app icon: a blue rounded square with a white check mark.

    pip install pillow
    python tools/make_icon.py

Writes school_todo/assets/icon.png (window icon) and assets/icon.ico (Windows .exe).
"""

from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
SIZE = 1024  # draw large, then downsample for smooth edges


def draw() -> Image.Image:
    image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    pen = ImageDraw.Draw(image)
    pad = SIZE * 0.06
    pen.rounded_rectangle((pad, pad, SIZE - pad, SIZE - pad), radius=SIZE * 0.22, fill="#1681dc")
    # Three "list lines" with the top one checked off.
    lines = [(0.30, True), (0.50, False), (0.70, False)]
    for y_frac, checked in lines:
        y = SIZE * y_frac
        box = SIZE * 0.085
        x0 = SIZE * 0.22
        if checked:
            pen.ellipse((x0, y - box, x0 + 2 * box, y + box), fill="white")
            pen.line(
                [(x0 + box * 0.55, y + box * 0.05), (x0 + box * 0.9, y + box * 0.42), (x0 + box * 1.5, y - box * 0.42)],
                fill="#1681dc",
                width=int(SIZE * 0.032),
                joint="curve",
            )
        else:
            pen.ellipse((x0, y - box, x0 + 2 * box, y + box), outline="white", width=int(SIZE * 0.028))
        bar_left = x0 + 2 * box + SIZE * 0.07
        bar_alpha = 140 if checked else 255
        pen.rounded_rectangle(
            (bar_left, y - SIZE * 0.03, SIZE * 0.80, y + SIZE * 0.03),
            radius=SIZE * 0.03,
            fill=(255, 255, 255, bar_alpha),
        )
    return image


def main() -> None:
    icon = draw()
    png = ROOT / "school_todo" / "assets" / "icon.png"
    png.parent.mkdir(parents=True, exist_ok=True)
    icon.resize((256, 256), Image.LANCZOS).save(png)
    ico = ROOT / "assets" / "icon.ico"
    ico.parent.mkdir(parents=True, exist_ok=True)
    icon.save(ico, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    print(f"Wrote {png} and {ico}")


if __name__ == "__main__":
    main()
