"""V17: deterministic, persistent procedural frontier world with unbounded coordinate expansion."""
import asyncio, hashlib, math, random

BIOMES = [
    ('جنگل مه‌آلود','جنگل','چوب و گیاهان کمیاب'), ('دشت کهربایی','دشت','غلات و جانوران دشتی'),
    ('کوهستان شکسته','کوهستان','سنگ معدن و غار'), ('باتلاق زمزمه‌گر','باتلاق','گیاهان دارویی و موجودات سمی'),
    ('بیابان شیشه‌ای','بیابان','بلور و آثار مدفون'), ('ساحل مهتابی','ساحل','ماهی و مسیرهای دریایی'),
    ('دره آذرین','آتشفشانی','سنگ آذرین و فلزات'), ('یخزار خاموش','یخزار','کریستال یخی و شکارچیان سردسیر'),
    ('ویرانه فراموش‌شده','ویرانه',' relics و گنجینه‌های باستانی'), ('جنگل بلورین','بلورین','کریستال و چوب جادویی')]
CONTINENTS = ['الدوریا','آتش‌فام','یخ‌سپید','سبزینه','شفق','آسمان','ژرفا','تاج اژدها']
PREFIX = ['سایه','سپیده','خاکستر','مه','زمرد','خاموش','سرخ','آبی','گمشده','کهن']
SUFFIX = ['آرام','شکسته','بی‌پایان','فراموشی','سپید','خونین','پنهان','آذر','ماه','باد']

def _stable(text):
    return int(hashlib.sha256(text.encode()).hexdigest()[:16], 16)

def _continent(x,y):
    angle=(math.atan2(y,x)+math.pi)/(2*math.pi)
    return CONTINENTS[min(7,int(angle*8))]

async def _ensure_frontier(c, node_code):
    cur=await c.fetchrow('SELECT n.x,n.y,n.region_code,w.continent FROM world_nodes n JOIN world_regions w ON w.code=n.region_code WHERE n.code=$1',node_code)
    if not cur: return []
    origin=await c.fetchrow('SELECT x,y FROM world_world_origin WHERE id=1')
    ox,oy=(origin['x'],origin['y']) if origin else (cur['x'],cur['y'])
    created=[]
    for dx,dy in [(0,-1),(1,-1),(1,0),(1,1),(0,1),(-1,1),(-1,0),(-1,-1)]:
        x,y=cur['x']+dx,cur['y']+dy
        code=f'frontier_{x}_{y}'
        exists=await c.fetchval('SELECT 1 FROM world_nodes WHERE code=$1',code)
        if not exists:
            seed=_stable(f'{x}:{y}:infinite-world-v17'); rng=random.Random(seed)
            biome,terrain,resource=BIOMES[seed%len(BIOMES)]
            name=f'{PREFIX[(seed>>8)%len(PREFIX)]} {SUFFIX[(seed>>16)%len(SUFFIX)]} — {biome}'
            # Progression grows with distance from the origin; there is deliberately no world boundary.
            distance=max(0,math.sqrt((x-ox)**2+(y-oy)**2))
            min_level=max(1,int(distance//12)*2+1)
            danger='آرام' if min_level<5 else ('خطرناک' if min_level<20 else 'مرگبار')
            continent=_continent(x-ox,y-oy)
            await c.execute('''INSERT INTO world_regions(code,continent,name,description,danger,min_level)
              VALUES($1,$2,$3,$4,$5,$6) ON CONFLICT(code) DO NOTHING''',code,continent,name,f'زیست‌بوم {biome}. منابع شاخص: {resource}. این منطقه به‌صورت رویه‌ای تولید شده است.',danger,min_level)
            await c.execute('''INSERT INTO world_nodes(code,region_code,x,y,terrain,danger,generated,seed)
              VALUES($1,$1,$2,$3,$4,$5,TRUE,$6) ON CONFLICT(code) DO NOTHING''',code,x,y,terrain,min_level,seed)
        # Bidirectional adjacent route. Travel time grows with terrain risk, not world edge.
        target=await c.fetchrow('SELECT min_level FROM world_regions WHERE code=$1',code)
        source=await c.fetchval('SELECT min_level FROM world_regions WHERE code=$1',cur['region_code'])
        travel_minutes=5+min(55,max(0,target['min_level']//3))
        await c.execute('''INSERT INTO world_routes(from_code,to_code,travel_minutes,min_level) VALUES($1,$2,$3,$4) ON CONFLICT DO NOTHING''',node_code,code,travel_minutes,target['min_level'])
        await c.execute('''INSERT INTO world_routes(from_code,to_code,travel_minutes,min_level) VALUES($1,$2,$3,$4) ON CONFLICT DO NOTHING''',code,node_code,travel_minutes,source or 1)
        created.append(code)
    return created

async def initialize_v17(pool):
    async with pool.acquire() as c:
        await c.execute('''
        ALTER TABLE world_nodes ADD COLUMN IF NOT EXISTS generated BOOLEAN NOT NULL DEFAULT FALSE;
        ALTER TABLE world_nodes ADD COLUMN IF NOT EXISTS seed BIGINT NOT NULL DEFAULT 0;
        CREATE TABLE IF NOT EXISTS world_exploration_log(
          id BIGSERIAL PRIMARY KEY, telegram_id BIGINT NOT NULL REFERENCES players ON DELETE CASCADE,
          region_code TEXT NOT NULL REFERENCES world_regions(code) ON DELETE CASCADE,
          explored_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), UNIQUE(telegram_id,region_code));
        CREATE TABLE IF NOT EXISTS world_player_discoveries(
          telegram_id BIGINT NOT NULL REFERENCES players ON DELETE CASCADE,
          region_code TEXT NOT NULL REFERENCES world_regions(code) ON DELETE CASCADE,
          discovered_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), PRIMARY KEY(telegram_id,region_code));
        CREATE TABLE IF NOT EXISTS world_world_origin(id INT PRIMARY KEY CHECK(id=1),x INT NOT NULL,y INT NOT NULL);
        ''')
        await c.execute("INSERT INTO world_world_origin(id,x,y) SELECT 1,x,y FROM world_nodes WHERE code='doria_village' ON CONFLICT(id) DO NOTHING")
        # Mark generated nodes by naming convention; all existing content remains intact.
        await c.execute("UPDATE world_nodes SET generated=TRUE WHERE code LIKE 'frontier_%'")

async def travel(pool, uid, destination):
    async with pool.acquire() as c:
        async with c.transaction():
            p=await c.fetchrow('SELECT level FROM players WHERE telegram_id=$1 FOR UPDATE',uid)
            if not p: return 'ابتدا شخصیت بساز.'
            t=await c.fetchrow('SELECT node_code,travel_to,arrives_at FROM player_travel WHERE telegram_id=$1 FOR UPDATE',uid)
            if not t:
                await c.execute("INSERT INTO player_travel(telegram_id,node_code) VALUES($1,'doria_village') ON CONFLICT DO NOTHING",uid)
                t={'node_code':'doria_village','travel_to':None,'arrives_at':None}
            if t['travel_to'] and t['arrives_at']:
                if t['arrives_at']>await c.fetchval('SELECT NOW()'): return 'هنوز در سفر هستی؛ برای وضعیت از /where استفاده کن.'
                await c.execute('UPDATE player_travel SET node_code=travel_to,travel_to=NULL,arrives_at=NULL WHERE telegram_id=$1',uid)
                t={'node_code':t['travel_to'],'travel_to':None,'arrives_at':None}
            # Generate adjacent frontier before validating destination.
            await _ensure_frontier(c,t['node_code'])
            route=await c.fetchrow('''SELECT r.*,n.region_code,w.name FROM world_routes r JOIN world_nodes n ON n.code=r.to_code
              JOIN world_regions w ON w.code=n.region_code WHERE r.from_code=$1 AND r.to_code=$2''',t['node_code'],destination)
            if not route: return 'این مقصد در همسایگی تو نیست. با /where مسیرهای اطراف را ببین و مرحله‌به‌مرحله اکتشاف کن.'
            if p['level']<route['min_level']: return f"برای ورود به این منطقه سطح {route['min_level']} لازم است."
            await c.execute('''UPDATE player_travel SET travel_to=$2,arrives_at=NOW()+($3||' minutes')::interval,updated_at=NOW() WHERE telegram_id=$1''',uid,destination,route['travel_minutes'])
            return f"🧭 سفر به {route['name']} آغاز شد؛ حدود {route['travel_minutes']} دقیقه. پس از رسیدن /where را بزن."

async def where(pool,uid):
    async with pool.acquire() as c:
        async with c.transaction():
            await c.execute('''UPDATE player_travel SET node_code=travel_to,travel_to=NULL,arrives_at=NULL,updated_at=NOW()
              WHERE telegram_id=$1 AND travel_to IS NOT NULL AND arrives_at<=NOW()''',uid)
            r=await c.fetchrow('''SELECT n.code,n.x,n.y,w.name,w.continent,t.travel_to,t.arrives_at
              FROM player_travel t JOIN world_nodes n ON n.code=t.node_code JOIN world_regions w ON w.code=n.region_code
              WHERE t.telegram_id=$1 FOR UPDATE OF t''',uid)
            if not r: return 'موقعیت هنوز ثبت نشده.'
            if r['travel_to']:
                return f"📍 در مسیر هستی؛ مقصد: {r['travel_to']} | زمان رسیدن: {r['arrives_at'].strftime('%H:%M')}"
            await _ensure_frontier(c,r['code'])
            await c.execute('''INSERT INTO world_player_discoveries(telegram_id,region_code) VALUES($1,$2) ON CONFLICT DO NOTHING''',uid,r['code'])
            await c.execute('''INSERT INTO discoveries(telegram_id,region_code) VALUES($1,$2) ON CONFLICT DO NOTHING''',uid,r['code'])
            routes=await c.fetch('''SELECT n.code,w.name,w.min_level,r.travel_minutes FROM world_routes r
              JOIN world_nodes n ON n.code=r.to_code JOIN world_regions w ON w.code=n.region_code
              WHERE r.from_code=$1 ORDER BY w.min_level,n.code''',r['code'])
            total=await c.fetchval('SELECT COUNT(*) FROM world_player_discoveries WHERE telegram_id=$1',uid)
            return (f"📍 {r['name']}\nقاره: {r['continent']} | مختصات: {r['x']},{r['y']}\nمناطق کشف‌شده توسط تو: {total}\n\n🧭 هشت مسیر اطراف:\n"+
              '\n'.join(f"• {x['name']} — کد: {x['code']} | سطح {x['min_level']} | {x['travel_minutes']} دقیقه" for x in routes)+
              '\n\nبرای سفر: /travel کد_منطقه\nجهان مرز ثابت ندارد؛ با حرکت، مناطق تازه تولید می‌شوند.')

async def npc_autonomy_worker(app, db, interval=60):
    """Retain V16 NPC worker implementation through delegated import."""
    from world_engine_v16 import npc_autonomy_worker as old_worker
    await old_worker(app,db,interval)
