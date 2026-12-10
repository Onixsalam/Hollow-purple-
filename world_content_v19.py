"""V19: integrated long-term world content. All rewards and state changes are server-validated."""
import asyncio, random, hashlib, logging
from world_content_v18 import MONSTERS, ITEMS, RECIPES as BASE_RECIPES

RECIPES = {
 'potion': {'name':'معجون کوچک','needs':{'herb':3},'price':10,'kind':'consumable'},
 'iron_sword': {'name':'شمشیر آهنی','needs':{'ore':5,'wood':2},'price':25,'kind':'equipment'},
 'frost_tonic': {'name':'اکسیر یخ','needs':{'herb':2,'crystal':1},'price':45,'kind':'consumable'},
 'storm_charm': {'name':'طلسم توفان','needs':{'feather':3,'ore':2},'price':70,'kind':'accessory'},
 'drake_armor': {'name':'زره دریک','needs':{'scale':4,'ore':8,'relic':1},'price':180,'kind':'equipment'},
 'ancient_core': {'name':'هسته باستانی','needs':{'relic':3,'core':1},'price':500,'kind':'material'},
}

async def initialize_v19(pool):
    async with pool.acquire() as c:
        await c.execute('''
        CREATE TABLE IF NOT EXISTS world_event_rewards(
          event_id BIGINT NOT NULL REFERENCES world_event_v18(id) ON DELETE CASCADE,
          telegram_id BIGINT NOT NULL REFERENCES players(telegram_id) ON DELETE CASCADE,
          gold INT NOT NULL, claimed BOOLEAN NOT NULL DEFAULT FALSE,
          PRIMARY KEY(event_id,telegram_id));
        CREATE TABLE IF NOT EXISTS player_hunt_cooldowns(
          telegram_id BIGINT PRIMARY KEY REFERENCES players(telegram_id) ON DELETE CASCADE,
          next_hunt_at TIMESTAMPTZ NOT NULL DEFAULT NOW());
        CREATE TABLE IF NOT EXISTS world_content_audit(
          id BIGSERIAL PRIMARY KEY, telegram_id BIGINT, action TEXT NOT NULL,
          detail JSONB NOT NULL DEFAULT '{}'::jsonb, created_at TIMESTAMPTZ DEFAULT NOW());
        ALTER TABLE world_event_v18 ADD COLUMN IF NOT EXISTS resolved_at TIMESTAMPTZ;
        ALTER TABLE world_event_v18 ADD COLUMN IF NOT EXISTS total_score BIGINT NOT NULL DEFAULT 0;
        ''')
        for code,recipe in RECIPES.items():
            await c.execute('''INSERT INTO world_item_prices(item_code,item_name,base_price,current_price,stock)
              VALUES($1,$2,$3,$3,30) ON CONFLICT(item_code) DO NOTHING''',code,recipe['name'],recipe['price']*2)

async def _progress_event(c, uid, kind, amount=1):
    ev=await c.fetchrow("SELECT * FROM world_event_v18 WHERE status='active' AND ends_at>NOW() AND kind IN ($1,'all') ORDER BY ends_at LIMIT 1 FOR UPDATE",kind)
    if not ev: return None
    await c.execute('''INSERT INTO world_event_participants_v18(event_id,telegram_id,score)
      VALUES($1,$2,$3) ON CONFLICT(event_id,telegram_id)
      DO UPDATE SET score=world_event_participants_v18.score+EXCLUDED.score''',ev['id'],uid,amount)
    await c.execute('UPDATE world_event_v18 SET total_score=total_score+$2 WHERE id=$1',ev['id'],amount)
    return ev

async def hunt(pool,uid):
    async with pool.acquire() as c:
      async with c.transaction():
        p=await c.fetchrow('SELECT * FROM players WHERE telegram_id=$1 FOR UPDATE',uid)
        if not p or not p['character_name']: return 'ابتدا شخصیت بساز.'
        cd=await c.fetchrow('SELECT next_hunt_at FROM player_hunt_cooldowns WHERE telegram_id=$1 FOR UPDATE',uid)
        if cd and cd['next_hunt_at']>await c.fetchval('SELECT NOW()'):
            return f"برای شکار بعدی کمی صبر کن؛ زمان آزاد شدن: {cd['next_hunt_at'].strftime('%H:%M:%S')}"
        rows=await c.fetch('SELECT * FROM monster_catalog WHERE min_level<=$1 ORDER BY min_level',p['level'])
        if not rows:return 'برای سطح فعلی موجود مناسبی پیدا نشد.'
        m=random.choice(rows[-min(4,len(rows)):])
        power=max(1,p['str_stat']*2+p['agi']+p['int_stat']+p['level']*3)
        player_hp=max(1,p['hp']); enemy_hp=m['hp']; rounds=0; damage_taken=0
        while enemy_hp>0 and player_hp>0 and rounds<12:
            rounds+=1; enemy_hp-=max(3,power//random.randint(4,7))
            if enemy_hp>0:
                hit=max(1,m['attack']-p['vit']-p['agi']//2+random.randint(-2,4))
                player_hp-=hit; damage_taken+=hit
        won=enemy_hp<=0
        await c.execute('INSERT INTO player_hunt_cooldowns(telegram_id,next_hunt_at) VALUES($1,NOW()+INTERVAL \'20 seconds\') ON CONFLICT(telegram_id) DO UPDATE SET next_hunt_at=NOW()+INTERVAL \'20 seconds\'',uid)
        await c.execute('UPDATE players SET hp=GREATEST(1,LEAST(max_hp,$2)),updated_at=NOW() WHERE telegram_id=$1',uid,player_hp)
        if not won:
            await c.execute("INSERT INTO world_content_audit(telegram_id,action,detail) VALUES($1,'hunt_failed',jsonb_build_object('monster',$2,'damage',$3))",uid,m['code'],damage_taken)
            return f"⚔️ شکار ناموفق بود؛ {m['name']} عقب راندت.\n❤️ جان باقی‌مانده: {max(1,player_hp)}\nآسیب دریافت‌شده: {damage_taken}\nپس از بازیابی دوباره تلاش کن."
        qty=random.randint(m['drop_min'],m['drop_max']); gold=random.randint(3,10)+m['min_level']
        await c.execute('INSERT INTO player_bestiary(telegram_id,monster_code,kills) VALUES($1,$2,1) ON CONFLICT(telegram_id,monster_code) DO UPDATE SET kills=player_bestiary.kills+1,last_killed=NOW()',uid,m['code'])
        await c.execute('INSERT INTO inventory(telegram_id,item_code,item_name,quantity) VALUES($1,$2,$3,$4) ON CONFLICT(telegram_id,item_code) DO UPDATE SET quantity=inventory.quantity+EXCLUDED.quantity',uid,m['drop_item'],ITEMS.get(m['drop_item'],m['drop_item']),qty)
        await c.execute('UPDATE players SET gold=gold+$2 WHERE telegram_id=$1',uid,gold)
        from progression_v14 import grant_exp
        await grant_exp(c,uid,m['reward_exp'])
        q=await c.fetchrow("UPDATE player_dynamic_quests SET progress=LEAST(goal,progress+1),status=CASE WHEN progress+1>=goal THEN 'completed' ELSE status END,completed_at=CASE WHEN progress+1>=goal THEN NOW() ELSE completed_at END WHERE telegram_id=$1 AND offer_date=CURRENT_DATE AND status='active' AND objective='hunt' RETURNING quest_name,progress,goal",uid)
        ev=await _progress_event(c,uid,'hunt',max(1,m['min_level']//5+1))
        await c.execute("INSERT INTO world_content_audit(telegram_id,action,detail) VALUES($1,'hunt_win',jsonb_build_object('monster',$2,'rounds',$3,'gold',$4))",uid,m['code'],rounds,gold)
        note=f"\n📜 قرارداد: {q['progress']}/{q['goal']}" if q else ''
        if ev: note+=f"\n🌍 مشارکت در رویداد «{ev['title']}» ثبت شد."
        return f"⚔️ پیروزی پس از {rounds} نوبت: {m['name']}\n💰 {gold} طلا | ✨ {m['reward_exp']} تجربه\n🎁 {ITEMS.get(m['drop_item'],m['drop_item'])} ×{qty}\n❤️ جان باقی‌مانده: {max(1,player_hp)} | آسیب: {damage_taken}{note}"

async def bestiary(pool,uid):
    async with pool.acquire() as c:
      rows=await c.fetch('SELECT m.name,b.kills FROM player_bestiary b JOIN monster_catalog m ON m.code=b.monster_code WHERE b.telegram_id=$1 ORDER BY b.kills DESC,m.min_level',uid)
      total=await c.fetchval('SELECT COUNT(*) FROM monster_catalog')
    return f"📚 دفترچه موجودات: {len(rows)}/{total}\n"+'\n'.join(f"• {r['name']} — {r['kills']} شکار" for r in rows) if rows else f'📚 هنوز موجودی شکار نکرده‌ای. /hunt\nموجودات کاتالوگ: {total}'

async def daily_contract(pool,uid):
    async with pool.acquire() as c:
      async with c.transaction():
        p=await c.fetchrow('SELECT level FROM players WHERE telegram_id=$1 FOR UPDATE',uid)
        if not p:return 'ابتدا شخصیت بساز.'
        row=await c.fetchrow("SELECT * FROM player_dynamic_quests WHERE telegram_id=$1 AND offer_date=CURRENT_DATE AND status IN ('offered','active','completed','claimed') ORDER BY quest_code LIMIT 1",uid)
        if row:return f"📜 {row['quest_name']}\n{row['description']}\nپیشرفت: {row['progress']}/{row['goal']}\nپاداش: {row['reward_gold']} طلا و {row['reward_exp']} تجربه\nوضعیت: {row['status']}"
        poolq=[('hunt','پاک‌سازی مسیرهای وحشی','در طبیعت موجود شکار کن.'),('gather','گردآوری منابع','با خرید از بازار یا جمع‌آوری منابع، نیاز کارگاه را تأمین کن.'),('explore','کشف افق تازه','به منطقه‌ای تازه سفر کن.')]
        obj,name,desc=random.choice(poolq); goal=random.randint(3,6) if obj=='hunt' else random.randint(1,2)
        gold=goal*(20+p['level']*2); exp=goal*(15+p['level']*3); code=hashlib.sha1(f'{uid}:{obj}:{__import__("datetime").date.today()}'.encode()).hexdigest()[:16]
        await c.execute("INSERT INTO player_dynamic_quests(telegram_id,quest_code,quest_name,description,objective,goal,reward_gold,reward_exp) VALUES($1,$2,$3,$4,$5,$6,$7,$8) ON CONFLICT DO NOTHING",uid,code,name,desc,obj,goal,gold,exp)
        return f'📜 قرارداد روزانه\n{name}\n{desc}\nهدف: {goal}\nپاداش: {gold} طلا و {exp} تجربه\nبا /contract_accept فعالش کن.'

async def accept_contract(pool,uid):
    async with pool.acquire() as c:
      r=await c.fetchrow("UPDATE player_dynamic_quests SET status='active',accepted_at=NOW() WHERE telegram_id=$1 AND offer_date=CURRENT_DATE AND status='offered' RETURNING quest_name,goal",uid)
    return f"قرارداد «{r['quest_name']}» فعال شد؛ هدف {r['goal']}" if r else 'قرارداد آماده پذیرش نداری.'

async def claim_contract(pool,uid):
    async with pool.acquire() as c:
      async with c.transaction():
        q=await c.fetchrow("SELECT * FROM player_dynamic_quests WHERE telegram_id=$1 AND offer_date=CURRENT_DATE AND status='completed' FOR UPDATE",uid)
        if not q:return 'قرارداد تکمیل‌شده‌ای برای دریافت پاداش نداری.'
        await c.execute('UPDATE players SET gold=gold+$2 WHERE telegram_id=$1',uid,q['reward_gold'])
        from progression_v14 import grant_exp
        await grant_exp(c,uid,q['reward_exp'])
        await c.execute("UPDATE player_dynamic_quests SET status='claimed' WHERE telegram_id=$1 AND quest_code=$2 AND offer_date=CURRENT_DATE",uid,q['quest_code'])
        return f"🎉 پاداش دریافت شد: {q['reward_gold']} طلا و {q['reward_exp']} تجربه."

async def craft(pool,uid,recipe_code,qty=1):
    recipe=RECIPES.get(recipe_code)
    if not recipe:return 'دستور نامعتبر. دستورها: '+', '.join(RECIPES)
    qty=int(qty)
    if qty<1 or qty>20:return 'تعداد باید بین ۱ تا ۲۰ باشد.'
    async with pool.acquire() as c:
      async with c.transaction():
        p=await c.fetchrow('SELECT gold FROM players WHERE telegram_id=$1 FOR UPDATE',uid)
        if not p:return 'ابتدا شخصیت بساز.'
        total=recipe['price']*qty
        if p['gold']<total:return f'برای ساخت به {total} طلا نیاز داری.'
        for item,amount in recipe['needs'].items():
          row=await c.fetchrow('SELECT quantity FROM inventory WHERE telegram_id=$1 AND item_code=$2 FOR UPDATE',uid,item)
          if not row or row['quantity']<amount*qty:return f'مواد کافی نداری: {ITEMS.get(item,item)} ×{amount*qty}'
        await c.execute('UPDATE players SET gold=gold-$2 WHERE telegram_id=$1',uid,total)
        for item,amount in recipe['needs'].items(): await c.execute('UPDATE inventory SET quantity=quantity-$3 WHERE telegram_id=$1 AND item_code=$2',uid,item,amount*qty)
        await c.execute('INSERT INTO inventory(telegram_id,item_code,item_name,quantity) VALUES($1,$2,$3,$4) ON CONFLICT(telegram_id,item_code) DO UPDATE SET quantity=inventory.quantity+EXCLUDED.quantity',uid,recipe_code,recipe['name'],qty)
        await c.execute('INSERT INTO player_crafting_log(telegram_id,item_code,quantity) VALUES($1,$2,$3)',uid,recipe_code,qty)
        q=await c.fetchrow("UPDATE player_dynamic_quests SET progress=LEAST(goal,progress+1),status=CASE WHEN progress+1>=goal THEN 'completed' ELSE status END,completed_at=CASE WHEN progress+1>=goal THEN NOW() ELSE completed_at END WHERE telegram_id=$1 AND offer_date=CURRENT_DATE AND status='active' AND objective='craft' RETURNING quest_name,progress,goal",uid)
        ev=await _progress_event(c,uid,'craft',1)
        return f"🛠 {recipe['name']} ×{qty} ساخته شد. هزینه: {total} طلا"+(f"\nقرارداد: {q['progress']}/{q['goal']}" if q else '')+(f"\n🌍 مشارکت در رویداد «{ev['title']}» ثبت شد." if ev else '')

async def prices(pool):
    async with pool.acquire() as c:
      rows=await c.fetch('SELECT item_name,current_price,stock FROM world_item_prices ORDER BY current_price DESC')
    return '📈 بازار پویا\n'+'\n'.join(f"{r['item_name']}: {r['current_price']} طلا | موجودی: {r['stock']}" for r in rows)

async def active_events(pool):
    async with pool.acquire() as c:
      rows=await c.fetch("SELECT id,title,description,kind,ends_at,total_score FROM world_event_v18 WHERE status='active' AND ends_at>NOW() ORDER BY ends_at")
    return '🌍 رویدادهای فعال\n'+'\n'.join(f"#{r['id']} {r['title']} [{r['kind']}]\n{r['description']}\nپایان: {r['ends_at'].strftime('%H:%M')} | امتیاز کل: {r['total_score']}" for r in rows) if rows else 'فعلاً رویدادی فعال نیست.'

async def join_event(pool,uid):
    async with pool.acquire() as c:
      async with c.transaction():
        ev=await c.fetchrow("SELECT * FROM world_event_v18 WHERE status='active' AND ends_at>NOW() ORDER BY ends_at LIMIT 1 FOR UPDATE")
        if not ev:return 'رویداد فعالی وجود ندارد.'
        await c.execute('INSERT INTO world_event_participants_v18(event_id,telegram_id,score) VALUES($1,$2,0) ON CONFLICT DO NOTHING',ev['id'],uid)
        return f"در رویداد «{ev['title']}» ثبت‌نام شدی. مشارکت با فعالیت مرتبط ثبت می‌شود؛ پس از پایان با /eventclaim جایزه را دریافت کن."

async def event_status(pool,uid):
    async with pool.acquire() as c:
      rows=await c.fetch("SELECT e.id,e.title,p.score,e.status,p.claimed FROM world_event_participants_v18 p JOIN world_event_v18 e ON e.id=p.event_id WHERE p.telegram_id=$1 ORDER BY e.id DESC LIMIT 10",uid)
    return '📊 مشارکت رویداد\n'+'\n'.join(f"#{r['id']} {r['title']}: {r['score']} امتیاز | {r['status']}" for r in rows) if rows else 'هنوز در رویدادی شرکت نکرده‌ای.'

async def claim_event(pool,uid):
    async with pool.acquire() as c:
      async with c.transaction():
        rows=await c.fetch("SELECT e.id,e.reward_gold,p.score,p.claimed FROM world_event_participants_v18 p JOIN world_event_v18 e ON e.id=p.event_id WHERE p.telegram_id=$1 AND e.status='ended' AND p.claimed=FALSE FOR UPDATE OF p",uid)
        if not rows:return 'جایزه رویداد پایان‌یافته‌ای برای دریافت نداری.'
        total=0
        for r in rows:
          reward=max(1,int(r['reward_gold']*min(2.0,0.5+r['score']/20)))
          await c.execute('UPDATE players SET gold=gold+$2 WHERE telegram_id=$1',uid,reward)
          await c.execute('UPDATE world_event_participants_v18 SET claimed=TRUE WHERE event_id=$1 AND telegram_id=$2',r['id'],uid)
          total+=reward
        return f'🎁 مجموع پاداش رویدادها: {total} طلا.'

async def event_worker(pool):
    while True:
      try:
        async with pool.acquire() as c:
          await c.execute("UPDATE world_event_v18 SET status='ended',resolved_at=NOW() WHERE status='active' AND ends_at<=NOW()")
          active=await c.fetchval("SELECT COUNT(*) FROM world_event_v18 WHERE status='active'")
          if active<2 and random.random()<0.45:
            title,desc,kind=random.choice([
              ('هجوم موجودات','با شکار موجودات به دفاع از مسیرها کمک کن.','hunt'),
              ('کاروان بازرگانی','با خریدوفروش در بازار به کاروان کمک کن.','trade'),
              ('جست‌وجوی آثار','با ساخت تجهیزات به آماده‌سازی اکتشاف کمک کن.','craft'),
              ('اکتشاف مرزها','به مناطق تازه سفر کن و مسیرها را ثبت کن.','explore')])
            await c.execute("INSERT INTO world_event_v18(event_code,title,description,kind,starts_at,ends_at,reward_gold) VALUES($1,$2,$3,$4,NOW(),NOW()+INTERVAL '3 hours',$5)",hashlib.sha1((title+str(random.random())).encode()).hexdigest()[:12],title,desc,kind,random.randint(150,600))
          await c.execute('''UPDATE world_item_prices SET current_price=GREATEST(1,LEAST(base_price*5,ROUND(base_price*(100.0/GREATEST(20,stock)))::int)),stock=GREATEST(5,LEAST(300,stock+floor(random()*7-3)::int)),updated_at=NOW()''')
          await c.execute('''UPDATE npc_market_stock n SET base_price=GREATEST(1,COALESCE((SELECT current_price FROM world_item_prices p WHERE p.item_code=n.item_code),n.base_price)),updated_at=NOW()''')
      except asyncio.CancelledError: raise
      except Exception: logging.exception('V19 world worker failed')
      await asyncio.sleep(300)

async def record_explore(pool,uid):
    async with pool.acquire() as c:
      async with c.transaction():
        q=await c.fetchrow("UPDATE player_dynamic_quests SET progress=LEAST(goal,progress+1),status=CASE WHEN progress+1>=goal THEN 'completed' ELSE status END,completed_at=CASE WHEN progress+1>=goal THEN NOW() ELSE completed_at END WHERE telegram_id=$1 AND offer_date=CURRENT_DATE AND status='active' AND objective='explore' RETURNING quest_name,progress,goal",uid)
        ev=await _progress_event(c,uid,'explore',1)
        return (f"قرارداد اکتشاف: {q['progress']}/{q['goal']}\n" if q else '')+(f"مشارکت رویداد «{ev['title']}» ثبت شد." if ev else '')

async def record_trade(pool,uid):
    async with pool.acquire() as c:
      async with c.transaction():
        q=await c.fetchrow("UPDATE player_dynamic_quests SET progress=LEAST(goal,progress+1),status=CASE WHEN progress+1>=goal THEN 'completed' ELSE status END,completed_at=CASE WHEN progress+1>=goal THEN NOW() ELSE completed_at END WHERE telegram_id=$1 AND offer_date=CURRENT_DATE AND status='active' AND objective='gather' RETURNING quest_name,progress,goal",uid)
        ev=await _progress_event(c,uid,'trade',1)
        return (f"قرارداد تأمین: {q['progress']}/{q['goal']}\n" if q else '')+(f"مشارکت رویداد «{ev['title']}» ثبت شد." if ev else '')
