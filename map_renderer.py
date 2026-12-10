from PIL import Image, ImageDraw, ImageFont
from pathlib import Path
try:
    import arabic_reshaper
    from bidi.algorithm import get_display
    def rtl(value): return get_display(arabic_reshaper.reshape(str(value)))
except Exception:
    def rtl(value): return str(value)

CONTINENTS = [
 ('الدوریا','قاره آغاز و جنگل‌های کهن'),('آتش‌فام','سرزمین آتشفشان‌ها و آهنگران'),
 ('یخ‌سپید','اقلیم یخچال‌ها و بندرها'),('سبزینه','جنگل‌های زنده و دشت‌ها'),
 ('شفق','ویرانه‌ها و معابد فراموش‌شده'),('آسمان','جزایر شناور و بادهای تند'),
 ('ژرفا','غارها و شهرهای زیرزمینی'),('تاج اژدها','قلمرو اژدهایان باستانی')]

def make_world_map(region_counts=None, discovered=None, output='/tmp/infinite_world_map.png'):
    region_counts=region_counts or {}; discovered=discovered or set()
    aliases={'دوریا':'الدوریا','یخ‌بندان':'یخ‌سپید','اژدها':'تاج اژدها'}
    W,H=1400,1000
    im=Image.new('RGB',(W,H),(12,20,36)); d=ImageDraw.Draw(im)
    font_path=Path(__file__).parent/'assets'/'DejaVuSans.ttf'
    try:
        title=ImageFont.truetype(str(font_path),42); head=ImageFont.truetype(str(font_path),27); body=ImageFont.truetype(str(font_path),19)
    except Exception:
        title=head=body=ImageFont.load_default()
    d.text((W//2,35),rtl('INFINITE WORLD — WORLD ATLAS'),font=title,fill=(230,235,255),anchor='mt')
    d.text((W//2,95),rtl('نقشه هشت قاره'),font=head,fill=(130,210,220),anchor='mt')
    coords=[(90,180),(740,180),(90,375),(740,375),(90,570),(740,570),(90,765),(740,765)]
    for i,((name,desc),(x,y)) in enumerate(zip(CONTINENTS,coords)):
        w,h=560,155; count=region_counts.get(name,region_counts.get(aliases.get(name,''),0)); unlocked=count>0
        fill=(30,65,75) if unlocked else (32,39,55)
        d.rounded_rectangle((x,y,x+w,y+h),radius=24,fill=fill,outline=(92,170,175) if unlocked else (75,85,105),width=3)
        # stylized island/terrain mark
        cx=x+75; cy=y+77
        d.ellipse((cx-38,cy-28,cx+38,cy+28),fill=(54,125,94) if unlocked else (66,75,91),outline=(170,205,170),width=2)
        d.ellipse((cx-18,cy-18,cx+22,cy+16),fill=(80,145,112) if unlocked else (85,95,110))
        d.text((x+135,y+20),rtl(f'{i+1:02d}  {name}'),font=head,fill=(245,235,205))
        d.text((x+135,y+62),rtl(desc),font=body,fill=(190,205,220))
        d.text((x+135,y+105),rtl(f'مناطق ثبت‌شده: {count}  |  '+('در دسترس' if count else 'در انتظار اکتشاف')),font=body,fill=(130,220,180) if count else (170,170,180))
    d.text((W//2,965),rtl('نقشه جهان — مسیرهای دقیق سفر از فهرست مناطق بازی انتخاب می‌شوند.'),font=body,fill=(150,165,190),anchor='mm')
    im.save(output,'PNG'); return output
