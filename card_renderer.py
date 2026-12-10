"""Generate Telegram-ready character cards with Pillow and proper Persian shaping."""
from PIL import Image, ImageDraw, ImageFont
import os, textwrap

W,H=1080,720
BASE=os.path.dirname(__file__)
FONT=os.path.join(BASE,'assets','DejaVuSans.ttf')
BOLD=FONT

def rtl(s): return str(s)
def font(size,bold=False):
    return ImageFont.truetype(BOLD if bold else FONT,size)
def make_character_card(p, world=None, pet=None, output='/tmp/iw_character.png'):
    im=Image.new('RGB',(W,H),(9,14,30)); px=im.load()
    # subtle navy-to-indigo gradient
    for y in range(H):
        for x in range(W):
            glow=max(0,1-(((x-850)**2+(y-80)**2)**0.5)/850)
            px[x,y]=(int(9+10*glow),int(14+12*glow),int(30+38*glow))
    d=ImageDraw.Draw(im)
    d.rounded_rectangle((34,34,W-34,H-34),radius=34,outline=(91,120,190),width=3,fill=(12,20,40))
    d.text((70,58),'INFINITE WORLD',font=font(28,True),fill=(160,190,255))
    d.text((W-70,60),rtl('بطاقة الشخصية'),font=font(28,True),fill=(238,242,255),anchor='ra',direction='rtl')
    d.line((70,112,W-70,112),fill=(64,85,130),width=2)
    name=str(p.get('character_name') or 'Adventurer')
    d.text((70,145),name,font=font(52,True),fill=(255,255,255))
    d.text((72,215),f"{p.get('race','—')}  |  {p.get('class_name','—')}",font=font(25),fill=(170,190,225))
    level=f"LEVEL {p.get('level',1)}"
    d.rounded_rectangle((790,150,990,220),radius=24,fill=(39,61,105),outline=(115,151,225),width=2)
    d.text((890,185),level,font=font(27,True),fill=(255,225,145),anchor='mm')
    # bars
    def bar(y,label,val,maxv,fill):
        maxv=max(1,int(maxv or 1)); val=max(0,int(val or 0)); ratio=min(1,val/maxv)
        d.text((75,y),rtl(f'{label}: {val}/{maxv}'),font=font(23,True),fill=(230,235,250),direction='rtl')
        d.rounded_rectangle((75,y+42,1005,y+62),radius=10,fill=(35,45,68))
        d.rounded_rectangle((75,y+42,75+int(930*ratio),y+62),radius=10,fill=fill)
    bar(300,'سلامتی',p.get('hp',0),p.get('max_hp',1),(68,190,130))
    bar(400,'مانا',p.get('mp',0),p.get('max_mp',1),(80,145,235))
    d.text((75,520),rtl(f"تجربه: {p.get('exp',0)} / {p.get('next_exp',100)}"),font=font(23),fill=(215,225,245),direction='rtl')
    d.text((75,570),rtl(f"طلا: {p.get('gold',0)}"),font=font(23,True),fill=(255,211,105),direction='rtl')
    d.text((1005,520),rtl(f"موقعیت: {(world or {}).get('name','نامشخص')}"),font=font(23),fill=(215,225,245),anchor='ra',direction='rtl')
    petline=f"همراه: {pet['name']} | رتبه {pet['rank']} | سطح {pet['level']}" if pet else 'همراه فعال: ندارد'
    d.text((1005,570),rtl(petline),font=font(21),fill=(180,205,235),anchor='ra',direction='rtl')
    d.text((W//2,655),'THE WORLD BEYOND LIMITS',font=font(18,True),fill=(105,130,175),anchor='mm')
    im.save(output,optimize=True)
    return output
