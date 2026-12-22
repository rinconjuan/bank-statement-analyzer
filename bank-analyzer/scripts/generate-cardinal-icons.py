"""Generate Windows and raster icons from the Cardinal mark geometry.

Requires Pillow for asset generation only.
"""
from pathlib import Path
from PIL import Image, ImageDraw, ImageOps

assets = Path(__file__).resolve().parents[1] / "assets"
size = 1024
scale = size / 256

def points(values):
    return [(round(x * scale), round(y * scale)) for x, y in values]

def gradient(top, bottom):
    strip = Image.linear_gradient("L").resize((size, size))
    return ImageOps.colorize(strip, top, bottom).convert("RGBA")

image = gradient("#24324a", "#101827")
mask = Image.new("L", (size, size))
ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), radius=round(52 * scale), fill=255)
image.putalpha(mask)
bird_mask = Image.new("L", (size, size))
ImageDraw.Draw(bird_mask).polygon(points([(40,162),(101,102),(128,53),(153,72),(182,66),(173,88),(214,104),(178,117),(156,156),(111,177),(63,194),(85,162)]), fill=255)
bird = gradient("#ff806b", "#db3549")
image.paste(bird, (0, 0), bird_mask)
draw = ImageDraw.Draw(image)
draw.polygon(points([(78,150),(135,114),(112,151),(91,162)]), fill="#172237")
draw.polygon(points([(173,88),(214,104),(178,106)]), fill="#ffac89")
draw.ellipse((153*scale,87*scale,161*scale,95*scale), fill="#172237")
image.save(assets / "cardinal.png")
image.save(assets / "cardinal.ico", sizes=[(n,n) for n in (16,24,32,48,64,128,256)])
