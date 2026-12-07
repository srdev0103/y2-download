"""Draws assets/icon.png (1024x1024). PyInstaller turns it into .icns / .ico when Pillow is installed.

Run:  python scripts/make_icon.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

SCALE = 2  # draw large, then shrink, for smooth edges
SIZE = 1024 * SCALE
TILE = 824 * SCALE  # macOS icon grid: the tile leaves a margin for the shadow
RADIUS = 186 * SCALE
TOP, BOTTOM = (99, 102, 241), (139, 92, 246)  # indigo to violet


def main() -> None:
    gradient = Image.linear_gradient('L').resize((TILE, TILE))
    tile = Image.composite(Image.new('RGB', (TILE, TILE), BOTTOM), Image.new('RGB', (TILE, TILE), TOP), gradient)

    mask = Image.new('L', (TILE, TILE), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, TILE - 1, TILE - 1), RADIUS, fill=255)

    draw = ImageDraw.Draw(tile)
    width = 78 * SCALE
    c = TILE // 2

    def stroke(points):
        draw.line(points, fill='white', width=width, joint='curve')
        for x, y in (points[0], points[-1]):
            r = width // 2
            draw.ellipse((x - r, y - r, x + r, y + r), fill='white')

    stroke([(c, int(TILE * .22)), (c, int(TILE * .60))])                                   # shaft
    stroke([(int(TILE * .32), int(TILE * .44)), (c, int(TILE * .62)), (int(TILE * .68), int(TILE * .44))])  # head
    stroke([(int(TILE * .28), int(TILE * .79)), (int(TILE * .72), int(TILE * .79))])           # tray

    icon = Image.new('RGBA', (SIZE, SIZE), (0, 0, 0, 0))
    offset = (SIZE - TILE) // 2
    icon.paste(tile, (offset, offset), mask)
    out = Path(__file__).resolve().parent.parent / 'assets' / 'icon.png'
    icon.resize((1024, 1024), Image.LANCZOS).save(out)
    print(f'wrote {out}')


if __name__ == '__main__':
    main()
