"""V18 persistent long-tail content: procedural bestiary, hunts, daily contracts, crafting, events and adaptive prices."""
import asyncio, random, hashlib

MONSTERS = [
 ('moss_slime','اسلایم خزه‌ای','جنگل',1,18,5,12,'herb',1,3),
 ('ember_wolf','گرگ اخگری','آتشفشانی',4,35,10,24,'ore',1,2),
 ('marsh_stalker','کمین‌گر باتلاق','باتلاق',7,58,18,38,'herb',2,4),
 ('glass_scorpion','عقرب شیشه‌ای','بیابان',12,95,28,58,'ore',2,4),
 ('frost_wyrmling','اژدهای یخی جوان','یخزار',18,150,45,90,'crystal',1,2),
 ('ruin_knight','شوالیه ویرانه','ویرانه',25,230,70,130,'relic',1,1),
 ('storm_harpy','هارپی توفانی','کوهستان',32,320,95,180,'feather',1,3),
 ('abyss_horror','وحشت ژرفا','ساحل',45,520,150,260,'relic',1,2),
 ('ancient_drake','دریک باستانی','اژدهایی',60,900,260,480,'scale',1,2),
 ('world_devourer','جهان‌خوار','هر زیست‌بوم',80,1600,500,900,'core',1,1),
]
ITEMS={'herb':'گیاه دارویی','ore':'سنگ معدن','crystal':'کریستال یخی','relic':'یادگار باستانی','feather':'پر توفانی','scale':'فلس اژدها','core':'هسته جهان‌خوار','potion':'معجون کوچک','iron_sword':'شمشیر آهنی'}
RECIPES={'potion':{'name':'معجون کوچک','needs':{'herb':3},'price':10},'iron_sword':{'name':'شمشیر آهنی','needs':{'ore':5,'wood':2},'price':25}}

async def initialize_v18(pool):
 async with pool.acquire() as c:
  await c.execute('''
  CREATE TABLE IF NOT EXISTS monster_catalog(code TEXT PRIMARY KEY,name TEXT NOT NULL,biome TEXT NOT NULL,min_level INT NOT NULL,hp INT NOT NULL,attack INT NOT NULL,reward_exp INT NOT NULL,drop_item TEXT NOT NULL,drop_min INT NOT NULL,drop_max INT NOT NULL);
  CREATE TABLE IF NOT EXISTS player_bestiary(telegram_id BIGINT NOT NULL REFERENCES players ON DELETE CASCADE,monster_code TEXT NOT NULL REFERENCES monster_catalog(code),kills INT NOT NULL DEFAULT 0,last_killed TIMESTAMPTZ DEFAULT NOW(),PRIMARY KEY(telegram_id,monster_code));
  CREATE TABLE IF NOT EXISTS world_event_v18(id BIGSERIAL PRIMARY KEY,event_code TEXT NOT NULL,title TEXT NOT NULL,description TEXT NOT NULL,kind TEXT NOT NULL,region_code TEXT,starts_at TIMESTAMPTZ NOT NULL,ends_at TIMESTAMPTZ NOT NULL,status TEXT NOT NULL DEFAULT 'active',reward_gold INT NOT NULL DEFAULT 0,created_at TIMESTAMPTZ DEFAULT NOW());
  CREATE TABLE IF NOT EXISTS world_event_participants_v18(event_id BIGINT NOT NULL REFERENCES world_event_v18 ON DELETE CASCADE,telegram_id BIGINT NOT NULL REFERENCES players ON DELETE CASCADE,score INT NOT NULL DEFAULT 0,claimed BOOLEAN NOT NULL DEFAULT FALSE,PRIMARY KEY(event_id,telegram_id));
  CREATE TABLE IF NOT EXISTS world_item_prices(item_code TEXT PRIMARY KEY,item_name TEXT NOT NULL,base_price INT NOT NULL,current_price INT NOT NULL,stock INT NOT NULL DEFAULT 100,updated_at TIMESTAMPTZ DEFAULT NOW());
  CREATE TABLE IF NOT EXISTS player_crafting_log(id BIGSERIAL PRIMARY KEY,telegram_id BIGINT NOT NULL REFERENCES players ON DELETE CASCADE,item_code TEXT NOT NULL,quantity INT NOT NULL,created_at TIMESTAMPTZ DEFAULT NOW());
  CREATE INDEX IF NOT EXISTS idx_world_event_active ON world_event_v18(status,ends_at);
  ''')
  for m in MONSTERS:
   await c.execute('INSERT INTO monster_catalog(code,name,biome,min_level,hp,attack,reward_exp,drop_item,drop_min,drop_max) VALUES($1,$2,$3,$4,$5,$6,$7,$8,$9,$10) ON CONFLICT(code) DO UPDATE SET name=EXCLUDED.name,biome=EXCLUDED.biome,min_level=EXCLUDED.min_level,hp=EXCLUDED.hp,attack=EXCLUDED.attack,reward_exp=EXCLUDED.reward_exp,drop_item=EXCLUDED.drop_item,drop_min=EXCLUDED.drop_min,drop_max=EXCLUDED.drop_max',*m)
  for code,name,price in [('herb','گیاه دارویی',8),('ore','سنگ معدن',15),('crystal','کریستال یخی',40),('relic','یادگار باستانی',120),('feather','پر توفانی',28),('scale','فلس اژدها',90),('core','هسته جهان‌خوار',500),('potion','معجون کوچک',35),('wood','چوب',6)]:
   await c.execute('INSERT INTO world_item_prices(item_code,item_name,base_price,current_price,stock) VALUES($1,$2,$3,$3,100) ON CONFLICT DO NOTHING',code,name,price)

async def hunt(pool,uid):
 async with pool.acquire() as c:
  async with c.transaction():
   p=await c.fetchrow('SELECT level,gold FROM players WHERE telegram_id=$1 FOR UPDATE',uid)
   if not p:return 'ابتدا شخصیت بساز.'
   rows=await c.fetch('SELECT * FROM monster_catalog WHERE min_level<=$1 ORDER BY min_level',p['level'])
   if not rows:return 'هنوز موجود مناسبی برای شکار پیدا نشد.'
   # Distance/risk affects available encounters but player level is always checked server-side.
   m=random.choice(rows[-min(4,len(rows)):]); damage=random.randint(0,max(1,m['attack']//2))
   if damage>=100:return 'شکار ناموفق بود؛ قبل از شکار تجهیزات و وضعیتت را بررسی کن.'
   qty=random.randint(m['drop_min'],m['drop_max']); gold=random.randint(3,10)+m['min_level']
   await c.execute('INSERT INTO player_bestiary(telegram_id,monster_code,kills) VALUES($1,$2,1) ON CONFLICT(telegram_id,monster_code) DO UPDATE SET kills=player_bestiary.kills+1,last_killed=NOW()',uid,m['code'])
   await c.execute('INSERT INTO inventory(telegram_id,item_code,item_name,quantity) VALUES($1,$2,$3,$4) ON CONFLICT DO NOTHING',uid,m['drop_item'],ITEMS.get(m['drop_item'],m['drop_item']),qty)
   # Existing inventory schema has no guaranteed unique constraint; normalize by updating first, insert if absent.
   exists=await c.fetchval('SELECT id FROM inventory WHERE telegram_id=$1 AND item_code=$2 ORDER BY id LIMIT 1',uid,m['drop_item'])
   if exists:
    await c.execute('UPDATE inventory SET quantity=quantity+$2 WHERE id=$1',exists,qty)
   await c.execute('UPDATE players SET gold=gold+$2,updated_at=NOW() WHERE telegram_id=$1',uid,gold)
   from progression_v14 import grant_exp
   await grant_exp(c,uid,m['reward_exp'])
   q=await c.fetchrow("UPDATE player_dynamic_quests SET progress=LEAST(goal,progress+1),status=CASE WHEN progress+1>=goal THEN 'completed' ELSE status END,completed_at=CASE WHEN progress+1>=goal THEN NOW() ELSE completed_at END WHERE telegram_id=$1 AND offer_date=CURRENT_DATE AND status='active' AND objective='hunt' RETURNING quest_name,progress,goal",uid)
   quest_note=f"\n📜 قرارداد تکمیل شد: {q['quest_name']}" if q and q['progress']>=q['goal'] else (f"\nپیشرفت قرارداد: {q['progress']}/{q['goal']}" if q else '')
   return f"⚔️ شکار موفق: {m['name']}\n💰 {gold} طلا | ✨ {m['reward_exp']} تجربه\n🎁 {ITEMS.get(m['drop_item'],m['drop_item'])} ×{qty}\nآسیب احتمالی: {damage}{quest_note}"

async def bestiary(pool,uid):
 async with pool.acquire() as c:
  rows=await c.fetch('SELECT m.name,b.kills FROM player_bestiary b JOIN monster_catalog m ON m.code=b.monster_code WHERE b.telegram_id=$1 ORDER BY b.kills DESC,m.min_level',uid)
  total=await c.fetchval('SELECT COUNT(*) FROM monster_catalog')
  return f'📚 دفترچه موجودات: {len(rows)}/{total}\n'+'\n'.join(f"• {r['name']} — {r['kills']} شکار" for r in rows) if rows else f'📚 هنوز موجودی شکار نکرده‌ای. از /hunt شروع کن.\nموجودات ثبت‌شده در جهان: {total}'

async def daily_contract(pool,uid):
 async with pool.acquire() as c:
  p=await c.fetchrow('SELECT level FROM players WHERE telegram_id=$1',uid)
  if not p:return 'ابتدا شخصیت بساز.'
  row=await c.fetchrow("SELECT * FROM player_dynamic_quests WHERE telegram_id=$1 AND offer_date=CURRENT_DATE AND status IN ('offered','active') LIMIT 1",uid)
  if row:return f"📜 قرارداد روزانه: {row['quest_name']}\n{row['description']}\nپیشرفت: {row['progress']}/{row['goal']}\nپاداش: {row['reward_gold']} طلا و {row['reward_exp']} تجربه\nبرای پذیرش: /contract_accept"
  goal=random.randint(3,7); gold=goal*(20+p['level']*2); exp=goal*(15+p['level']*3)
  code='hunt_'+str(random.randint(100000,999999))
  await c.execute("INSERT INTO player_dynamic_quests(telegram_id,quest_code,quest_name,description,objective,goal,reward_gold,reward_exp) VALUES($1,$2,$3,$4,'hunt',$5,$6,$7)",uid,code,'پاک‌سازی مسیرهای وحشی',f'در طبیعت {goal} موجود شکار کن.',goal,gold,exp)
  return f'📜 قرارداد روزانه جدید\nدر طبیعت {goal} موجود شکار کن.\nپاداش: {gold} طلا و {exp} تجربه\nبرای پذیرش: /contract_accept'

async def accept_contract(pool,uid):
 async with pool.acquire() as c:
  r=await c.fetchrow("UPDATE player_dynamic_quests SET status='active',accepted_at=NOW() WHERE telegram_id=$1 AND offer_date=CURRENT_DATE AND status='offered' RETURNING quest_name,goal",uid)
  return f"قرارداد «{r['quest_name']}» پذیرفته شد؛ هدف {r['goal']} شکار." if r else 'قرارداد آماده پذیرش نداری.'

async def craft(pool,uid,recipe_code,qty=1):
 recipe=RECIPES.get(recipe_code)
 if not recipe:return 'دستور ساخت شناخته‌شده نیست. دستورها: potion و iron_sword.'
 qty=max(1,min(20,int(qty)))
 async with pool.acquire() as c:
  async with c.transaction():
   p=await c.fetchrow('SELECT gold FROM players WHERE telegram_id=$1 FOR UPDATE',uid)
   if not p:return 'ابتدا شخصیت بساز.'
   total=recipe['price']*qty
   if p['gold']<total:return f'برای ساخت به {total} طلا نیاز داری.'
   ids={}
   for item,amount in recipe['needs'].items():
    row=await c.fetchrow('SELECT id,quantity FROM inventory WHERE telegram_id=$1 AND item_code=$2 ORDER BY id LIMIT 1 FOR UPDATE',uid,item)
    if not row or row['quantity']<amount*qty:return f'مواد کافی نداری: {ITEMS.get(item,item)} ×{amount*qty}'
    ids[item]=row['id']
   await c.execute('UPDATE players SET gold=gold-$2 WHERE telegram_id=$1',uid,total)
   for item,amount in recipe['needs'].items(): await c.execute('UPDATE inventory SET quantity=quantity-$2 WHERE id=$1',ids[item],amount*qty)
   await c.execute('INSERT INTO inventory(telegram_id,item_code,item_name,quantity) VALUES($1,$2,$3,$4)',uid,recipe_code,recipe['name'],qty)
   await c.execute('INSERT INTO player_crafting_log(telegram_id,item_code,quantity) VALUES($1,$2,$3)',uid,recipe_code,qty)
   return f"🛠 ساخت انجام شد: {recipe['name']} ×{qty}"

async def prices(pool):
 async with pool.acquire() as c:
  rows=await c.fetch('SELECT item_name,current_price,stock FROM world_item_prices ORDER BY current_price DESC')
  return '📈 بازار پویا\n'+'\n'.join(f"{r['item_name']}: {r['current_price']} طلا | موجودی بازار: {r['stock']}" for r in rows)

async def event_worker(pool):
 while True:
  try:
   async with pool.acquire() as c:
    await c.execute("UPDATE world_event_v18 SET status='ended' WHERE status='active' AND ends_at<=NOW()")
    active=await c.fetchval("SELECT COUNT(*) FROM world_event_v18 WHERE status='active'")
    if active<2 and random.random()<0.35:
     title,desc,kind=random.choice([
      ('هجوم موجودات','موجودات وحشی در مسیرهای دوردست دیده شده‌اند. با /hunt در رویداد مشارکت کن.','hunt'),
      ('بارش شهاب‌سنگ','قطعات کمیاب در بازار و طبیعت پیدا شده‌اند.','gather'),
      ('کاروان بازرگانی','بازار موقتاً پررونق شده و قیمت‌ها تغییر می‌کنند.','trade'),
      ('بیداری ویرانه','یک ویرانه باستانی برای مدت کوتاهی فعال شده است.','explore')])
     await c.execute("INSERT INTO world_event_v18(event_code,title,description,kind,starts_at,ends_at,reward_gold) VALUES($1,$2,$3,$4,NOW(),NOW()+INTERVAL '3 hours',$5)",hashlib.sha1((title+str(random.random())).encode()).hexdigest()[:12],title,desc,kind,random.randint(100,500))
    # Price responds to stock; bounded so players cannot be price-manipulated without limit.
    await c.execute('''UPDATE world_item_prices SET current_price=GREATEST(1,LEAST(base_price*5,ROUND(base_price*(100.0/GREATEST(20,stock)))::int)),stock=GREATEST(5,LEAST(300,stock+floor(random()*7-3)::int)),updated_at=NOW()''')
  except asyncio.CancelledError: raise
  except Exception:
   import logging; logging.getLogger('infinite_world').exception('V18 world content worker failed')
  await asyncio.sleep(300)

async def active_events(pool):
 async with pool.acquire() as c:
  rows=await c.fetch("SELECT title,description,ends_at FROM world_event_v18 WHERE status='active' AND ends_at>NOW() ORDER BY ends_at")
  return '🌍 رویدادهای فعال\n'+'\n'.join(f"• {r['title']}\n{r['description']}\nتا {r['ends_at'].strftime('%H:%M')}" for r in rows) if rows else 'فعلاً رویداد فعالی نیست؛ رویدادهای بعدی به‌صورت خودکار ایجاد می‌شوند.'

async def claim_contract(pool,uid):
 async with pool.acquire() as c:
  async with c.transaction():
   q=await c.fetchrow("SELECT * FROM player_dynamic_quests WHERE telegram_id=$1 AND offer_date=CURRENT_DATE AND status='completed' FOR UPDATE",uid)
   if not q:return 'قرارداد تکمیل‌شده‌ای برای دریافت پاداش نداری.'
   await c.execute('UPDATE players SET gold=gold+$2 WHERE telegram_id=$1',uid,q['reward_gold'])
   from progression_v14 import grant_exp
   await grant_exp(c,uid,q['reward_exp'])
   await c.execute("UPDATE player_dynamic_quests SET status='claimed' WHERE telegram_id=$1 AND quest_code=$2 AND offer_date=CURRENT_DATE",uid,q['quest_code'])
   return f"🎉 پاداش قرارداد دریافت شد: {q['reward_gold']} طلا و {q['reward_exp']} تجربه."

async def join_event(pool,uid):
 async with pool.acquire() as c:
  async with c.transaction():
   ev=await c.fetchrow("SELECT * FROM world_event_v18 WHERE status='active' AND ends_at>NOW() ORDER BY ends_at LIMIT 1 FOR UPDATE")
   if not ev:return 'رویداد فعالی وجود ندارد.'
   await c.execute('INSERT INTO world_event_participants_v18(event_id,telegram_id,score) VALUES($1,$2,1) ON CONFLICT(event_id,telegram_id) DO UPDATE SET score=world_event_participants_v18.score+1',ev['id'],uid)
   return f"در رویداد «{ev['title']}» ثبت شدی. با فعالیت‌های جهان امتیازت افزایش می‌یابد؛ امتیاز فعلی با /eventstatus قابل مشاهده است."

async def event_status(pool,uid):
 async with pool.acquire() as c:
  rows=await c.fetch("SELECT e.title,p.score,p.claimed FROM world_event_participants_v18 p JOIN world_event_v18 e ON e.id=p.event_id WHERE p.telegram_id=$1 AND e.status='active'",uid)
  return '📊 مشارکت رویداد\n'+'\n'.join(f"{r['title']}: {r['score']} امتیاز" for r in rows) if rows else 'در رویداد فعالی شرکت نکرده‌ای.'
