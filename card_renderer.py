"""Telegram-ready cards with Persian/Arabic shaping when optional bidi packages are installed."""
from PIL import Image, ImageDraw, ImageFont
from pathlib import Path
import os
BASE=Path(__file__).parent
FONT=str(BASE/'assets'/'DejaVuSans.ttf')
try:
 import arabic_reshaper
 from bidi.algorithm import get_display
 def rtl(text): return get_display(arabic_reshaper.reshape(str(text)))
except Exception:
 def rtl(text): return str(text)
def font(size,bold=False): return ImageFont.truetype(FONT,size)
def make_info_card(title, lines, eyebrow='INFINITE WORLD', output='/tmp/iw_info.png'):
 W,H=1080,720; im=Image.new('RGB',(W,H),(9,15,29)); d=ImageDraw.Draw(im)
 d.rounded_rectangle((24,24,W-24,H-24),radius=34,fill=(14,25,46),outline=(91,132,190),width=3)
 d.text((65,48),eyebrow,font=font(25),fill=(132,177,235))
 d.text((W-65,105),rtl(title),font=font(42),fill=(245,239,220),anchor='ra')
 d.line((65,170,W-65,170),fill=(70,101,145),width=2)
 y=220
 for line in lines[:9]:
  d.rounded_rectangle((65,y-10,W-65,y+42),radius=14,fill=(25,40,65),outline=(49,72,103))
  d.text((W-88,y),rtl(line),font=font(24),fill=(220,230,245),anchor='ra')
  y+=62
 d.text((W//2,660),'THE WORLD BEYOND LIMITS',font=font(18),fill=(111,145,190),anchor='mm')
 im.save(output,optimize=True); return output
def make_character_card(p, world=None, pet=None, output='/tmp/iw_character.png'):
 lines=[f"نژاد: {p.get('race','—')} | کلاس: {p.get('class_name','—')}",f"سطح: {p.get('level',1)} | عنوان: {p.get('title') or 'بدون عنوان'}",f"سلامتی: {p.get('hp',0)}/{p.get('max_hp',1)}",f"مانا: {p.get('mp',0)}/{p.get('max_mp',1)}",f"تجربه: {p.get('exp',0)}/{p.get('next_exp',100)}",f"طلا: {p.get('gold',0)}",f"موقعیت: {(world or {}).get('name','نامشخص')}",f"همراه: {pet['name']+' | '+str(pet['rank']) if pet else 'ندارد'}"]
 return make_info_card(str(p.get('character_name') or 'ماجراجو'),lines,'ADVENTURER PROFILE',output)
