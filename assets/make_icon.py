"""Draws Nerd's icon (assets/nerd.ico, all Windows sizes): a navy graph-paper square, a highlighter swipe, an N."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

NAVY, GRID, YELLOW = (27, 42, 74), (52, 74, 116), (255, 228, 92)
S = 512
img = Image.new('RGBA', (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)
d.rounded_rectangle((0, 0, S - 1, S - 1), radius=112, fill=NAVY)
for x in range(64, S, 64):   # the graph paper
    d.line((x, 24, x, S - 24), fill=GRID, width=4)
    d.line((24, x, S - 24, x), fill=GRID, width=4)

swipe = Image.new('RGBA', (S, S), (0, 0, 0, 0))   # a highlighter stroke, slightly tilted like a real one
ImageDraw.Draw(swipe).rounded_rectangle((92, 118, 420, 398), radius=34, fill=YELLOW)
img.alpha_composite(swipe.rotate(-6, resample=Image.BICUBIC, center=(256, 276)))

font = ImageFont.truetype('C:/Windows/Fonts/bahnschrift.ttf', 300)
font.set_variation_by_name('Bold')
d = ImageDraw.Draw(img)
d.text((256, 256), 'N', font=font, fill=NAVY, anchor='mm')

out = Path(__file__).with_name('nerd.ico')
img.save(out, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
img.save(out.with_name('nerd.png'))
print('wrote', out)
