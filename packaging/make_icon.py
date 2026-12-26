"""Draws app.ico from the same shapes as site/icon.svg. Needs Pillow; run only when the icon changes."""

from pathlib import Path

from PIL import Image, ImageDraw

SCALE = 16
SLIPS = [("#f3b8c4", 20, 9), ("#f9e38c", 15, 6), ("#2438a8", 10, 3)]


def slip(draw: ImageDraw.ImageDraw, color: str, x: float, y: float) -> None:
    teeth = [(34, 47), (28.3, 42.5), (22.7, 47), (17, 42.5), (11.3, 47), (5.7, 42.5), (0, 47)]
    draw.polygon([((x + dx) * SCALE, (y + dy) * SCALE) for dx, dy in [(0, 0), (34, 0), *teeth]], fill=color)


def main() -> None:
    image = Image.new("RGBA", (64 * SCALE, 64 * SCALE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    for color, x, y in SLIPS:
        slip(draw, color, x, y)
    tick = [(18.5, 23.5), (25, 30), (36.5, 17.5)]
    draw.line([(x * SCALE, y * SCALE) for x, y in tick], fill="white", width=5 * SCALE, joint="curve")
    for x, y in tick:
        draw.ellipse([(x - 2.5) * SCALE, (y - 2.5) * SCALE, (x + 2.5) * SCALE, (y + 2.5) * SCALE], fill="white")
    # Trim the empty border so the icon fills its square in the taskbar.
    image = image.crop((6 * SCALE, 2 * SCALE, 58 * SCALE, 58 * SCALE)).resize((256, 256), Image.LANCZOS)
    image.save(Path(__file__).with_name("app.ico"), sizes=[(n, n) for n in (16, 20, 24, 32, 40, 48, 64, 128, 256)])


if __name__ == "__main__":
    main()
