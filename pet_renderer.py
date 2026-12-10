"""Create a Telegram-ready illustrated scene for companion training."""
from PIL import Image, ImageDraw, ImageFont
from pathlib import Path
import math, os

W, H = 1080, 720
BASE = Path(__file__).resolve().parent
FONT_PATH = BASE / 'assets' / 'DejaVuSans.ttf'

def _font(size):
    try:
        return ImageFont.truetype(str(FONT_PATH), size)
    except OSError:
        return ImageFont.load_default()

def _label(draw, xy, text, size, fill, anchor=None):
    draw.text(xy, str(text), font=_font(size), fill=fill, anchor=anchor,
              direction='rtl' if any('\u0600' <= c <= '\u06ff' for c in str(text)) else None)

def make_pet_training_card(pet, gold=0, output=None):
    """Render a stylized fantasy training illustration with the pet's live stats."""
    if output is None:
        output = f'/tmp/iw_pet_training_{os.getpid()}.png'
    im = Image.new('RGB', (W, H), (9, 17, 34))
    px = im.load()
    for y in range(H):
        for x in range(W):
            glow = max(0.0, 1.0 - math.sqrt(((x-760)/850)**2 + ((y-260)/650)**2))
            px[x, y] = (int(9+15*glow), int(17+30*glow), int(34+48*glow))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle((28, 28, W-28, H-28), radius=34, fill=(13, 26, 48), outline=(83, 133, 190), width=4)
    d.text((68, 54), 'INFINITE WORLD', font=_font(28), fill=(157, 202, 255))
    _label(d, (1008, 58), 'گزارش تمرین همراه', 29, (245, 248, 255), 'ra')
    d.line((65, 110, 1015, 110), fill=(61, 93, 139), width=3)

    species = str(pet.get('species') or 'موجود')
    name = str(pet.get('name') or 'همراه')
    # Training arena and floor
    d.ellipse((300, 555, 830, 645), fill=(22, 38, 63), outline=(63, 102, 145), width=3)
    for i in range(5):
        d.arc((360+i*12, 490+i*12, 770-i*12, 640-i*3), 190, 350, fill=(39, 72, 105), width=2)
    # Motion rays
    for i in range(6):
        yy = 245 + i*34
        d.line((260, yy, 350, yy-18), fill=(64, 119, 170), width=4)
        d.line((735, yy-15, 830, yy+5), fill=(64, 119, 170), width=4)
    # Distinct fantasy companion body; slime-like base with species accents
    cx, cy = 545, 410
    body = (75, 205, 166)
    sp = species.lower()
    if any(k in sp for k in ('آتش','fire','dragon','اژدها')): body=(225,112,75)
    elif any(k in sp for k in ('یخ','ice','بلور','crystal')): body=(105,185,235)
    elif any(k in sp for k in ('سایه','shadow','undead','نامیرا')): body=(132,120,190)
    elif any(k in sp for k in ('نور','angel','فرشته')): body=(232,205,120)
    # shadow and body
    d.ellipse((410, 515, 680, 590), fill=(7, 13, 26))
    d.ellipse((405, 300, 685, 555), fill=body, outline=(205, 245, 255), width=7)
    d.ellipse((450, 330, 555, 390), fill=tuple(min(255,c+35) for c in body))
    # ears/horns according to creature family
    if any(k in sp for k in ('dragon','اژدها','demon','شیطان')):
        d.polygon([(445,330),(425,245),(500,310)], fill=body, outline=(230,240,255))
        d.polygon([(640,330),(665,245),(585,310)], fill=body, outline=(230,240,255))
    elif any(k in sp for k in ('beast','گربه','گرگ','fox','روباه')):
        d.polygon([(435,350),(420,255),(505,315)], fill=body, outline=(230,240,255))
        d.polygon([(650,350),(675,255),(585,315)], fill=body, outline=(230,240,255))
    # eyes, smile, blush
    d.ellipse((475,405,505,440), fill=(12,24,38)); d.ellipse((585,405,615,440), fill=(12,24,38))
    d.ellipse((484,410,493,420), fill='white'); d.ellipse((594,410,603,420), fill='white')
    d.arc((515,425,575,475), 10, 170, fill=(22,45,55), width=5)
    d.ellipse((445,455,475,470), fill=(245,145,145)); d.ellipse((620,455,650,470), fill=(245,145,145))
    # tiny dumbbell and sparkle
    d.rounded_rectangle((710,405,855,430), radius=10, fill=(160,181,205))
    d.rounded_rectangle((700,385,730,450), radius=8, fill=(218,190,115))
    d.rounded_rectangle((835,385,865,450), radius=8, fill=(218,190,115))
    for sx,sy in ((365,270),(760,250),(700,330),(390,475)):
        d.line((sx-12,sy,sx+12,sy),fill=(255,220,130),width=4)
        d.line((sx,sy-12,sx,sy+12),fill=(255,220,130),width=4)
    # bottom stats panel
    d.rounded_rectangle((65, 610, 1015, 675), radius=18, fill=(21, 39, 67), outline=(70, 105, 150), width=2)
    level = int(pet.get('level') or 1); xp = int(pet.get('xp') or 0); bond = int(pet.get('bond') or 0)
    _label(d, (95, 628), f'سطح {level}  |  تجربه {xp}  |  صمیمیت {bond}/100', 23, (240,245,255))
    d.text((985, 632), f"RANK {pet.get('rank','E')}", font=_font(21), fill=(255,218,135), anchor='ra')
    _label(d, (1008, 142), f'{name}  •  {species}', 27, (215,232,255), 'ra')
    d.text((68, 145), 'TRAINING SESSION', font=_font(18), fill=(119,157,202))
    im.save(output, 'PNG', optimize=True)
    return str(output)
