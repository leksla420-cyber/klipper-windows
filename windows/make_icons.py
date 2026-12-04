# Create the icons of the three programs (needs Pillow).
#   python3 make_icons.py OUTPUT_DIR FLUIDD_FAVICON
import shutil, sys
from PIL import Image, ImageDraw

def circle_icon(path, color, draw_symbol):
    big = 256
    im = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((8, 8, big - 8, big - 8), fill=color,
              outline=(255, 255, 255, 255), width=10)
    draw_symbol(d, big)
    im.save(path, sizes=[(s, s) for s in (16, 24, 32, 48, 64, 128, 256)])

def stop(d, big):
    s = 70
    d.rounded_rectangle((big/2 - s, big/2 - s, big/2 + s, big/2 + s),
                        radius=14, fill=(255, 255, 255, 255))

def play(d, big):
    d.polygon([(98, 70), (98, 186), (194, 128)], fill=(255, 255, 255, 255))

out, favicon = sys.argv[1], sys.argv[2]
shutil.copyfile(favicon, out + "/klipper.ico")
circle_icon(out + "/klipper_stop.ico", (211, 47, 47, 255), stop)
circle_icon(out + "/klipper_print.ico", (46, 125, 50, 255), play)
