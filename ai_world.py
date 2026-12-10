"""Gemini integration. AI supplies narrative only; game state is always validated in SQL."""
import asyncio, json, urllib.request, urllib.error
from config import GEMINI_API_KEY, GEMINI_MODEL

NPCS = {
 'farmer': ('کشاورز پیر', 'مهربان، عمل‌گرا و آشنا با گیاهان، کشت و جنگل‌ها'),
 'librarian': ('کتابدار', 'آرام، دقیق و علاقه‌مند به تاریخ، قاره‌ها و رازهای جهان'),
 'merchant': ('تاجر بازار', 'حسابگر اما منصف؛ درباره قیمت، کالا و تجارت صحبت می‌کند'),
 'guard': ('نگهبان دروازه', 'جدی، محتاط و متخصص امنیت مسیرها و خطر منطقه‌ها'),
 'blacksmith': ('آهنگر', 'کم‌حرف، فنی و متخصص تجهیزات و ساخت‌وساز'),
 'ranger': ('ردیاب', 'کنجکاو و باتجربه در شکار و شناخت موجودات'),
 'miner': ('معدن‌کار', 'سخت‌کوش و آشنا با رگه‌های سنگ و تونل‌های زیرزمینی'),
 'woodcutter': ('چوب‌بر', 'کم‌حرف و آشنا با جنگل و مسیرهای پنهان'),
 'alchemist': ('کیمیاگر', 'پژوهشگر گیاهان، معجون‌ها و واکنش‌های جادویی'),
 'elder': ('پیرمرد مرموز', 'رازدار، محتاط و مرتبط با افسانه‌های آغاز جهان'),
 'eldoria_elder': ('سامیار، پیرِ چاه', 'سالخورده، رازدار و نگران صدای زنگ زیر چاه؛ درباره مُهر سه‌شاخه و تاریخچه دهکده می‌داند.'),
 'eldoria_ranger': ('رها، دیده‌بان جنگل', 'باهوش، محتاط و آشنا با ردپاها، جانوران و مسیرهای جنگل نجواها.'),
 'eldoria_smith': ('وهان، آهنگر دوره‌گرد', 'عمل‌گرا و کم‌حرف؛ درباره فلزات، ابزارهای کهنه و برج دیده‌بان اطلاعات دارد.'),
 'eldoria_herbalist': ('میرا، گیاه‌شناس', 'کنجکاو و مهربان؛ گیاهان مهتابی و درمان‌های طبیعی را می‌شناسد.'),
 'eldoria_keeper': ('نگهبان بلورین', 'نگهبانی باستانی و دقیق؛ پاسخ‌هایش به انتخاب‌ها و شواهدی که بازیکن یافته وابسته است.'),
 'eldoria_fisher': ('آرمان، ماهیگیر رودآبی', 'صبور و محتاط؛ چراغ‌های عجیب زیر رود و جریان‌های پنهان را می‌شناسد.'),
 'eldoria_miner': ('دارا، معدن‌کار', 'کم‌حرف و باتجربه؛ درباره رگه‌های بلور سرخ و صداهای معدن خاکستر اطلاعات دارد.'),
 'eldoria_captain': ('سورن، فرمانده دژ باد', 'منضبط و وظیفه‌شناس؛ درباره مسیرهای مرتفع و خطرهای دژ باد می‌داند.'),
 'eldoria_sailor': ('نورا، دریانورد ساحل', 'جسور و نکته‌سنج؛ مسیر لاشه کشتی و محموله گمشده را می‌شناسد.'),
 'eldoria_archivist': ('اِلما، نگهبان بایگانی', 'دانشمند و رازدار؛ حافظه بلورها و تاریخ مهر سه‌شاخه را مطالعه می‌کند.')
}

async def gemini_text(prompt: str, timeout: int = 18) -> str | None:
    if not GEMINI_API_KEY:
        return None
    model = GEMINI_MODEL or 'gemini-2.5-flash'
    url = f'https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={GEMINI_API_KEY}'
    body = json.dumps({'contents':[{'parts':[{'text':prompt}]}], 'generationConfig':{'temperature':0.8,'maxOutputTokens':350}}).encode()
    def request():
        req=urllib.request.Request(url,data=body,headers={'Content-Type':'application/json'},method='POST')
        with urllib.request.urlopen(req,timeout=timeout) as response:
            data=json.loads(response.read().decode())
        return data['candidates'][0]['content']['parts'][0]['text'].strip()
    try:
        text=await asyncio.to_thread(request)
        return text[:2500] if text else None
    except Exception:
        return None

async def npc_reply(code: str, player_name: str, region: str, history: list[dict], user_text: str) -> str | None:
    npc=NPCS.get(code)
    if not npc: return None
    transcript='\n'.join(f"{x['speaker']}: {x['message']}" for x in history[-6:])
    prompt=("در بازی فانتزی INFINITE WORLD نقش یک NPC را بازی کن. فقط فارسی روان، حداکثر ۱۲۰ کلمه. "
      "در شخصیت خود بمان و مکالمه را طبیعی ادامه بده. اطلاعات بازی را جعل نکن؛ اگر از جزئیات نامطمئنی، صادقانه بگو نمی‌دانی. "
      "هرگز ادعا نکن طلا، آیتم، XP، سطح، مالکیت یا نتیجه نبرد را تغییر داده‌ای. فقط گفت‌وگو و پیشنهاد داستانی بده. "
      f"نام NPC: {npc[0]}. شخصیت: {npc[1]}. بازیکن: {player_name}. منطقه: {region}.\n"
      f"گفت‌وگوی قبلی:\n{transcript}\nبازیکن می‌گوید: {user_text}\nپاسخ NPC:")
    return await gemini_text(prompt)
