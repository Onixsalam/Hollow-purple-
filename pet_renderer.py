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
    # Species-aware fantasy illustration. Each family has a distinct silhouette;
    # unknown species are deterministically classified from their own name.
    import hashlib
    cx, cy = 545, 410
    sp = (species + ' ' + name).lower()
    seed = int(hashlib.sha256(sp.encode('utf-8')).hexdigest()[:8], 16)
    palette = [((75,205,166),(190,250,225)),((225,112,75),(255,210,150)),
               ((105,185,235),(205,240,255)),((145,125,205),(225,205,255)),
               ((190,165,105),(245,225,165)),((100,175,125),(205,245,190))]
    body, glow = palette[seed % len(palette)]
    families = {
      'insect': ('سوسک','حشره','beetle','insect','عنکبوت','spider','مورچه','ant','پروانه','butterfly'),
      'bird': ('پرنده','عقاب','شاهین','کلاغ','جغد','bird','eagle','hawk','raven','owl','phoenix'),
      'aquatic': ('ماهی','کوسه','نهنگ','اختاپوس','آبزی','fish','shark','whale','octopus','aquatic'),
      'reptile': ('مار','مارمولک','تمساح','کروکودیل','snake','lizard','reptile','serpent'),
      'dragon': ('اژدها','dragon','wyvern'),
      'spirit': ('روح','شبح','سایه','نامیرا','روحی','spirit','ghost','shadow','undead','wraith'),
      'stone': ('سنگ','صخره','گولم','فلزی','معدنی','stone','rock','golem','metal','crystal'),
      'beast': ('گرگ','روباه','گربه','شیر','خرس','پلنگ','سگ','wolf','fox','cat','lion','bear','panther','dog'),
      'slime': ('اسلایم','slime','ژله')
    }
    family = next((fam for fam, words in families.items() if any(w in sp for w in words)), 'beast' if seed % 2 else 'spirit')
    d.ellipse((300,555,830,645), fill=(22,38,63), outline=(63,102,145), width=3)
    d.ellipse((410,515,680,590), fill=(7,13,26))
    outline=(220,240,255)
    if family == 'insect':
        d.ellipse((455,330,635,535), fill=body, outline=outline, width=6)
        d.ellipse((480,270,610,390), fill=glow, outline=outline, width=5)
        d.line((505,290,475,225), fill=body, width=10); d.line((585,290,620,225), fill=body, width=10)
        d.arc((455,355,635,515), 80, 280, fill=outline, width=7)
        for x in (440,650):
            d.line((x,405,x-55,455), fill=body, width=13); d.line((x,455,x-45,500), fill=body, width=11)
        for x in (495,595): d.ellipse((500+(x-500),335,520+(x-500),360), fill=(10,20,35))
    elif family == 'bird':
        d.ellipse((465,330,625,535), fill=body, outline=outline, width=6)
        d.polygon([(475,390),(330,330),(395,470),(485,485)], fill=glow, outline=outline)
        d.polygon([(615,390),(760,330),(695,470),(605,485)], fill=glow, outline=outline)
        d.polygon([(525,320),(545,245),(570,320)], fill=body, outline=outline)
        d.polygon([(535,390),(610,390),(570,435)], fill=(245,190,90))
        d.ellipse((515,365,535,390), fill=(10,20,35)); d.ellipse((585,365,605,390), fill=(10,20,35))
    elif family == 'aquatic':
        d.ellipse((390,340,700,520), fill=body, outline=outline, width=6)
        d.polygon([(400,425),(300,350),(315,500)], fill=glow, outline=outline)
        for y in (385,430,475): d.arc((450,y,650,y+55),180,350,fill=glow,width=5)
        d.ellipse((575,380,600,405), fill=(10,20,35))
    elif family == 'reptile':
        d.ellipse((430,350,670,520), fill=body, outline=outline, width=6)
        d.polygon([(590,390),(730,350),(690,445),(620,455)], fill=body, outline=outline)
        for x in (480,570): d.polygon([(x,360),(x+25,300),(x+55,365)], fill=glow, outline=outline)
        d.ellipse((590,385,612,405), fill=(10,20,35))
        for x in range(470,650,35): d.arc((x,430,x+35,470),0,180,fill=glow,width=4)
    elif family == 'dragon':
        d.ellipse((435,330,660,540), fill=body, outline=outline, width=6)
        d.polygon([(465,380),(340,270),(390,455),(500,470)], fill=glow, outline=outline)
        d.polygon([(630,380),(755,270),(705,455),(595,470)], fill=glow, outline=outline)
        d.polygon([(475,340),(450,245),(525,315)], fill=body, outline=outline)
        d.polygon([(615,340),(650,245),(565,315)], fill=body, outline=outline)
        d.ellipse((500,405,525,430), fill=(10,20,35)); d.ellipse((580,405,605,430), fill=(10,20,35))
    elif family == 'spirit':
        d.polygon([(450,520),(465,365),(500,300),(590,285),(645,365),(660,520),(620,490),(580,545),(540,495),(490,545)], fill=body, outline=outline)
        d.ellipse((500,380,535,415), fill=(120,235,255)); d.ellipse((575,380,610,415), fill=(120,235,255))
        d.arc((510,420,605,485),0,180,fill=glow,width=8)
    elif family == 'stone':
        d.polygon([(440,520),(420,390),(485,300),(610,300),(680,405),(650,530),(545,565)], fill=body, outline=outline)
        for x,y in ((485,360),(590,420),(520,475)): d.line((x,y,x+35,y+25),fill=glow,width=8)
        d.ellipse((490,390,525,425),fill=(110,235,255)); d.ellipse((580,390,615,425),fill=(110,235,255))
    elif family == 'slime':
        d.ellipse((405,300,685,555), fill=body, outline=outline, width=7)
        d.ellipse((470,355,500,390), fill=(10,20,35)); d.ellipse((590,355,620,390), fill=(10,20,35))
        d.arc((510,400,585,465),0,180,fill=(10,40,45),width=6)
    else: # quadruped beast silhouette
        d.ellipse((420,365,675,525), fill=body, outline=outline, width=6)
        d.ellipse((570,300,700,430), fill=body, outline=outline, width=6)
        d.polygon([(590,325),(575,245),(640,300)], fill=body, outline=outline)
        d.polygon([(650,315),(700,250),(695,350)], fill=body, outline=outline)
        for x in (465,610): d.rounded_rectangle((x,475,x+38,565), radius=13, fill=body, outline=outline, width=4)
        d.arc((390,390,500,510),100,280,fill=glow,width=15)
        d.ellipse((625,350,645,375), fill=(10,20,35))
    # universal eye glints and species-colored magical accents
    for sx,sy in ((365,270),(760,250),(700,330),(390,475)):
        d.line((sx-12,sy,sx+12,sy),fill=glow,width=4); d.line((sx,sy-12,sx,sy+12),fill=glow,width=4)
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
