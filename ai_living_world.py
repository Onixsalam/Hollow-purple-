"""Persistent Gemini-driven world expansion. Gemini writes lore; Python validates and persists it."""
import json, re, hashlib
from ai_world import gemini_text

CONTINENTS = {
 'drakmor': ('Drakmor','دراک‌مور','سرزمین اژدهایان، دژهای آتشفشانی و پیمان‌های خونین'),
 'abyssal': ('Abyssal','ابیـسال','اقیانوس‌های ژرف، شهرهای غرق‌شده و موجودات اعماق'),
 'sylvaris': ('Sylvaris','سیلواریس','جنگل‌های زنده، درختان کهن و تمدن‌های الفی'),
 'nocturne': ('Nocturne','نوکتورن','سرزمین شب ابدی، شهرهای سایه و رازهای فراموش‌شده'),
 'celestia': ('Celestia','سلستیا','قلمروهای مرتفع، معابد نور و جزایر آسمانی'),
 'frozen_wastes': ('Frozen Wastes','سرزمین‌های یخ‌زده','یخچال‌های بی‌پایان، قبایل شمالی و جانوران باستانی'),
 'the_void': ('The Void','خلأ','مرزهای واقعیت، خرابه‌های نخستین و پدیده‌های ناشناخته')
}

async def initialize(pool):
    async with pool.acquire() as c:
        await c.execute('''
        CREATE TABLE IF NOT EXISTS living_locations(
          code TEXT PRIMARY KEY, continent_code TEXT NOT NULL, name TEXT NOT NULL,
          description TEXT NOT NULL, danger TEXT NOT NULL DEFAULT 'نامشخص', min_level INT NOT NULL DEFAULT 1,
          lore JSONB NOT NULL DEFAULT '{}'::jsonb, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW());
        CREATE TABLE IF NOT EXISTS living_npcs(
          code TEXT PRIMARY KEY, continent_code TEXT NOT NULL, location_code TEXT NOT NULL REFERENCES living_locations(code) ON DELETE CASCADE,
          name TEXT NOT NULL, role TEXT NOT NULL, personality TEXT NOT NULL, secret TEXT NOT NULL DEFAULT '',
          created_at TIMESTAMPTZ NOT NULL DEFAULT NOW());
        CREATE TABLE IF NOT EXISTS living_player_discoveries(
          telegram_id BIGINT NOT NULL REFERENCES players(telegram_id) ON DELETE CASCADE,
          location_code TEXT NOT NULL REFERENCES living_locations(code) ON DELETE CASCADE,
          discovered_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), PRIMARY KEY(telegram_id,location_code));
        CREATE TABLE IF NOT EXISTS living_player_npc_memory(
          telegram_id BIGINT NOT NULL REFERENCES players(telegram_id) ON DELETE CASCADE,
          npc_code TEXT NOT NULL REFERENCES living_npcs(code) ON DELETE CASCADE,
          affinity INT NOT NULL DEFAULT 0, last_topic TEXT NOT NULL DEFAULT '', updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
          PRIMARY KEY(telegram_id,npc_code));
        CREATE TABLE IF NOT EXISTS living_chat_history(
          id BIGSERIAL PRIMARY KEY, telegram_id BIGINT NOT NULL REFERENCES players(telegram_id) ON DELETE CASCADE,
          npc_code TEXT NOT NULL REFERENCES living_npcs(code) ON DELETE CASCADE,
          speaker TEXT NOT NULL, message TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW());
        CREATE INDEX IF NOT EXISTS idx_living_chat ON living_chat_history(telegram_id,npc_code,id DESC);
        ''')


def _slug(text, fallback):
    s=re.sub(r'[^a-z0-9]+','_',str(text).lower()).strip('_')
    return (s[:28] or fallback)

def _clean(value, limit=500):
    return re.sub(r'[<>\x00-\x08]', '', str(value or '')).strip()[:limit]

async def generate_continent(pool, continent_code, player_level=1):
    if continent_code not in CONTINENTS: return None, 'کد قاره معتبر نیست.'
    en, fa, theme=CONTINENTS[continent_code]
    async with pool.acquire() as c:
        count=await c.fetchval('SELECT COUNT(*) FROM living_locations WHERE continent_code=$1',continent_code)
        if count >= 30: return None, 'این قاره در حال حاضر ۳۰ مکان تولیدشده دارد؛ برای جلوگیری از تولید بی‌رویه، فعلاً همین مقدار نگه داشته شده است.'
        existing=await c.fetch('SELECT name,description FROM living_locations WHERE continent_code=$1 ORDER BY created_at DESC LIMIT 12',continent_code)
    existing_text='؛ '.join(x['name'] for x in existing) or 'هنوز مکانی ساخته نشده'
    prompt=f'''تو طراح جهان فانتزی INFINITE WORLD هستی. برای قاره {en} ({fa}) یک بسته محتوای تازه بساز.
تم قاره: {theme}. سطح فعلی بازیکن: {max(1,min(100,int(player_level)))}.
مکان‌های قبلی که نباید تکرار شوند: {existing_text}.
فقط یک JSON معتبر بده، بدون Markdown و متن اضافه، با این ساختار:
{{"location":{{"name":"نام فارسی کوتاه","description":"توصیف ۲ تا ۳ جمله‌ای","danger":"E/D/C/B/A/S","min_level":1,"lore":"راز یا نشانه محیطی"}},"npcs":[{{"name":"نام","role":"نقش","personality":"ویژگی رفتاری","secret":"راز کوچک و غیرقطعی"}},{{"name":"نام دوم","role":"نقش","personality":"ویژگی رفتاری","secret":"راز کوچک"}}],"hook":"یک سرنخ داستانی که بازیکن را به ادامه تشویق کند"}}
قوانین: محتوا فارسی، منسجم با قاره، بدون کپی مکان‌های قبلی، مناسب نوجوانان، بدون محتوای جنسی/گرافیکی. هیچ پاداش، طلا، XP، آیتم یا نتیجه مبارزه تعیین نکن. فقط همین یک مکان و دقیقاً دو NPC تولید کن.'''
    raw=await gemini_text(prompt, timeout=28)
    if not raw: return None, 'Gemini پاسخ نداد. اتصال API و مقدار GEMINI_API_KEY و GEMINI_MODEL را بررسی کن.'
    try:
        data=json.loads(raw[raw.find('{'):raw.rfind('}')+1])
        loc=data['location']; npcs=data['npcs']
        if not isinstance(npcs,list) or len(npcs)!=2: raise ValueError('NPC count')
        name=_clean(loc['name'],80); desc=_clean(loc['description'],700)
        if len(name)<2 or len(desc)<20: raise ValueError('location fields')
        danger=str(loc.get('danger','D')).upper()
        if danger not in {'E','D','C','B','A','S'}: danger='D'
        min_level=max(1,min(100,int(loc.get('min_level',player_level))))
        hook=_clean(data.get('hook',''),400)
    except Exception:
        return None, 'ساختار پاسخ Gemini معتبر نبود؛ دوباره تلاش کن.'
    digest=hashlib.sha1((continent_code+'|'+name).encode()).hexdigest()[:10]
    loc_code=f'ai_{continent_code}_{digest}'
    async with pool.acquire() as c:
        async with c.transaction():
            await c.execute('''INSERT INTO living_locations(code,continent_code,name,description,danger,min_level,lore)
              VALUES($1,$2,$3,$4,$5,$6,$7::jsonb) ON CONFLICT(code) DO NOTHING''',loc_code,continent_code,name,desc,danger,min_level,json.dumps({'hook':hook,'lore':_clean(loc.get('lore',''),400)},ensure_ascii=False))
            saved=[]
            for i,n in enumerate(npcs):
                nname=_clean(n.get('name'),70); role=_clean(n.get('role'),70); personality=_clean(n.get('personality'),250); secret=_clean(n.get('secret'),250)
                if not nname or not role or not personality: continue
                ncode=f'{loc_code}_npc{i+1}'
                await c.execute('''INSERT INTO living_npcs(code,continent_code,location_code,name,role,personality,secret)
                  VALUES($1,$2,$3,$4,$5,$6,$7) ON CONFLICT(code) DO NOTHING''',ncode,continent_code,loc_code,nname,role,personality,secret)
                saved.append({'code':ncode,'name':nname,'role':role})
    return {'code':loc_code,'name':name,'description':desc,'danger':danger,'min_level':min_level,'hook':hook,'npcs':saved,'continent':fa}, None

async def continent_status(pool):
    async with pool.acquire() as c:
        rows=await c.fetch('''SELECT continent_code,COUNT(*) AS locations FROM living_locations GROUP BY continent_code''')
    counts={r['continent_code']:r['locations'] for r in rows}
    return [(k,v[0],v[1],counts.get(k,0)) for k,v in CONTINENTS.items()]

async def list_locations(pool, continent_code):
    async with pool.acquire() as c:
        return await c.fetch('''SELECT l.*, EXISTS(SELECT 1 FROM living_player_discoveries d WHERE d.location_code=l.code AND d.telegram_id=$2) AS discovered
          FROM living_locations l WHERE l.continent_code=$1 ORDER BY l.created_at DESC LIMIT 30''',continent_code,0) # caller uses global listing only

async def discover_location(pool, uid, code, level):
    async with pool.acquire() as c:
        async with c.transaction():
            loc=await c.fetchrow('SELECT * FROM living_locations WHERE code=$1 FOR UPDATE',code)
            if not loc: return None,'این مکان وجود ندارد.'
            if int(level)<loc['min_level']: return None,f"برای ورود حداقل سطح {loc['min_level']} لازم است."
            await c.execute('INSERT INTO living_player_discoveries(telegram_id,location_code) VALUES($1,$2) ON CONFLICT DO NOTHING',uid,code)
            npcs=await c.fetch('SELECT code,name,role FROM living_npcs WHERE location_code=$1',code)
    return {'location':loc,'npcs':npcs},None

async def player_locations(pool, uid):
    async with pool.acquire() as c:
        return await c.fetch('''SELECT l.code,l.name,l.continent_code,l.danger,l.min_level,d.discovered_at
          FROM living_player_discoveries d JOIN living_locations l ON l.code=d.location_code
          WHERE d.telegram_id=$1 ORDER BY d.discovered_at DESC''',uid)

async def npc_chat(pool, uid, npc_code, player_name, message):
    async with pool.acquire() as c:
        npc=await c.fetchrow('SELECT n.*,l.name AS location_name FROM living_npcs n JOIN living_locations l ON l.code=n.location_code WHERE n.code=$1',npc_code)
        if not npc: return None,'این NPC پیدا نشد.'
        discovered=await c.fetchval('SELECT 1 FROM living_player_discoveries WHERE telegram_id=$1 AND location_code=$2',uid,npc['location_code'])
        if not discovered: return None,'اول باید مکان این NPC را کشف کنی.'
        hist=await c.fetch('SELECT speaker,message FROM living_chat_history WHERE telegram_id=$1 AND npc_code=$2 ORDER BY id DESC LIMIT 8',uid,npc_code)
        affinity=await c.fetchval('SELECT affinity FROM living_player_npc_memory WHERE telegram_id=$1 AND npc_code=$2',uid,npc_code) or 0
    transcript='\n'.join(f"{x['speaker']}: {x['message']}" for x in reversed(hist))
    prompt=f'''در INFINITE WORLD نقش NPC زیر را بازی کن. فقط فارسی طبیعی و حداکثر ۱۰۰ کلمه.
نام: {npc['name']}؛ نقش: {npc['role']}؛ شخصیت: {npc['personality']}؛ راز داستانی: {npc['secret']}؛ مکان: {npc['location_name']}.
بازیکن: {player_name}؛ میزان آشنایی: {affinity}.
مکالمه قبلی:\n{transcript}\nبازیکن گفت: {_clean(message,500)}
در نقش بمان، حافظه مکالمه را رعایت کن، راز را یک‌باره لو نده. هیچ تغییری در طلا، آیتم، XP، مأموریت یا نبرد ادعا نکن. اگر درخواست اقدام بازی شد، بگو از فرمان‌های بازی استفاده کند. پاسخ NPC:'''
    reply=await gemini_text(prompt,timeout=22)
    if not reply: return None,'NPC فعلاً پاسخ نمی‌دهد؛ کمی بعد دوباره امتحان کن.'
    async with pool.acquire() as c:
        async with c.transaction():
            await c.execute('INSERT INTO living_chat_history(telegram_id,npc_code,speaker,message) VALUES($1,$2,$3,$4),($1,$2,$5,$6)',uid,npc_code,'بازیکن',_clean(message,500),'NPC',reply[:1000])
            await c.execute('''INSERT INTO living_player_npc_memory(telegram_id,npc_code,affinity,last_topic) VALUES($1,$2,1,$3)
              ON CONFLICT(telegram_id,npc_code) DO UPDATE SET affinity=LEAST(100,living_player_npc_memory.affinity+1),last_topic=$3,updated_at=NOW()''',uid,npc_code,_clean(message,100))
    return reply,None

async def npc_list_for_player(pool, uid):
    async with pool.acquire() as c:
        return await c.fetch('''SELECT n.code,n.name,n.role,l.name AS location_name,l.continent_code
          FROM living_npcs n JOIN living_locations l ON l.code=n.location_code
          JOIN living_player_discoveries d ON d.location_code=l.code AND d.telegram_id=$1 ORDER BY l.name,n.name''',uid)
