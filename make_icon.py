"""Generates assets/icon.png (run once; main.py works without it too)."""
from PIL import Image, ImageDraw
from config import ASSETS_DIR

img = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle((4, 4, 124, 124), radius=26, fill=(30, 41, 59, 255))
d.ellipse((28, 28, 92, 92), outline=(56, 189, 248, 255), width=8)
d.line((80, 80, 108, 108), fill=(56, 189, 248, 255), width=10)
d.line((44, 60, 76, 60), fill=(250, 204, 21, 255), width=6)
d.line((44, 74, 66, 74), fill=(250, 204, 21, 255), width=6)
img.save(ASSETS_DIR / "icon.png")
print("saved", ASSETS_DIR / "icon.png")
