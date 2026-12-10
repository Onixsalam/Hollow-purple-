"""V16 persistent world simulation: routes, dungeon rooms, autonomous NPC economy."""
import random, datetime

async def initialize_v16(pool):
    async with pool.acquire() as c:
        await c.execute('''
        ALTER TABLE dungeon_parties ADD COLUMN IF NOT EXISTS room_no INT NOT NULL DEFAULT 1;
        ALTER TABLE dungeon_parties ADD COLUMN IF NOT EXISTS room_count INT NOT NULL DEFAULT 5;
        ALTER TABLE dungeon_parties ADD COLUMN IF NOT EXISTS dungeon_seed BIGINT NOT NULL DEFAULT 0;
        CREATE TABLE IF NOT EXISTS dungeon_room_log(
          id BIGSERIAL PRIMARY KEY, party_id BIGINT NOT NULL REFERENCES dungeon_parties(id) ON DELETE CASCADE,
          room_no INT NOT NULL, room_type TEXT NOT NULL, enemy_name TEXT NOT NULL,
          cleared BOOLEAN NOT NULL DEFAULT FALSE, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), UNIQUE(party_id,room_no));
        CREATE TABLE IF NOT EXISTS world_nodes(
          code TEXT PRIMARY KEY, region_code TEXT NOT NULL REFERENCES world_regions(code) ON DELETE CASCADE,
          x INT NOT NULL, y INT NOT NULL, terrain TEXT NOT NULL DEFAULT 'plain', danger INT NOT NULL DEFAULT 1);
        CREATE TABLE IF NOT EXISTS world_routes(
          from_code TEXT NOT NULL REFERENCES world_nodes(code) ON DELETE CASCADE,
          to_code TEXT NOT NULL REFERENCES world_nodes(code) ON DELETE CASCADE,
          travel_minutes INT NOT NULL DEFAULT 5, min_level INT NOT NULL DEFAULT 1,
          PRIMARY KEY(from_code,to_code));
        CREATE TABLE IF NOT EXISTS npc_agents(
          npc_code TEXT PRIMARY KEY, display_name TEXT NOT NULL, home_region TEXT REFERENCES world_regions(code),
          current_region TEXT REFERENCES world_regions(code), role TEXT NOT NULL, gold BIGINT NOT NULL DEFAULT 100,
          energy INT NOT NULL DEFAULT 100, mood TEXT NOT NULL DEFAULT 'عادی',
          goal TEXT NOT NULL DEFAULT 'کار روزانه', last_action TEXT NOT NULL DEFAULT '',
          next_action_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW());
        CREATE TABLE IF NOT EXISTS npc_agent_inventory(
          npc_code TEXT NOT NULL REFERENCES npc_agents(npc_code) ON DELETE CASCADE,
          item_code TEXT NOT NULL, quantity INT NOT NULL DEFAULT 0, PRIMARY KEY(npc_code,item_code));
        CREATE TABLE IF NOT EXISTS npc_agent_transactions(
          id BIGSERIAL PRIMARY KEY, seller TEXT NOT NULL, buyer TEXT NOT NULL, item_code TEXT NOT NULL,
          quantity INT NOT NULL, unit_price INT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW());
        CREATE TABLE IF NOT EXISTS player_travel(
          telegram_id BIGINT PRIMARY KEY REFERENCES players ON DELETE CASCADE,
          node_code TEXT NOT NULL REFERENCES world_nodes(code), travel_to TEXT REFERENCES world_nodes(code),
          arrives_at TIMESTAMPTZ, updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW());
        ''')
        # One navigable node for every known region, then connect nearby regions within each continent.
        rows=await c.fetch('SELECT code,continent,min_level FROM world_regions ORDER BY continent,code')
        for i,r in enumerate(rows):
            await c.execute('''INSERT INTO world_nodes(code,region_code,x,y,terrain,danger)
              VALUES($1,$1,$2,$3,$4,$5) ON CONFLICT(code) DO NOTHING''',r['code'],(i%4)*220+100,(i//4)*170+100,'wilds',max(1,r['min_level']//5))
        groups={}
        for r in rows: groups.setdefault(r['continent'],[]).append(r)
        for group in groups.values():
            for a,b in zip(group,group[1:]):
                mins=max(3,abs(a['min_level']-b['min_level'])+5)
                await c.execute('INSERT INTO world_routes(from_code,to_code,travel_minutes,min_level) VALUES($1,$2,$3,$4) ON CONFLICT DO NOTHING',a['code'],b['code'],mins,b['min_level'])
                await c.execute('INSERT INTO world_routes(from_code,to_code,travel_minutes,min_level) VALUES($1,$2,$3,$4) ON CONFLICT DO NOTHING',b['code'],a['code'],mins,a['min_level'])
        npcs=[('farmer','آرمان کشاورز','doria_village','farmer'),('merchant','لیانا بازرگان','doria_village','merchant'),('guard','دارن نگهبان','north_watch','guard'),('blacksmith','بوران آهنگر','ember_capital','blacksmith'),('miner','گوران معدن‌کار','crystal_lake','miner'),('ranger','سیلوا دیده‌بان','whisper_forest','ranger'),('alchemist','میرا کیمیاگر','moon_grove','alchemist'),('librarian','اِلین کتابدار','doria_village','librarian'),('woodcutter','رادین هیزم‌شکن','verdant_reach','woodcutter')]
        for code,name,region,role in npcs:
            await c.execute('''INSERT INTO npc_agents(npc_code,display_name,home_region,current_region,role)
              VALUES($1,$2,$3,$3,$4) ON CONFLICT(npc_code) DO NOTHING''',code,name,region,role)
        await c.execute('''INSERT INTO player_travel(telegram_id,node_code)
          SELECT p.telegram_id,'doria_village' FROM players p ON CONFLICT DO NOTHING''')

async def travel(pool, uid, destination):
    async with pool.acquire() as c:
        async with c.transaction():
            p=await c.fetchrow('SELECT level FROM players WHERE telegram_id=$1 FOR UPDATE',uid)
            if not p: return 'ابتدا شخصیت بساز.'
            cur=await c.fetchrow('SELECT node_code FROM player_travel WHERE telegram_id=$1 FOR UPDATE',uid)
            if not cur:
                await c.execute("INSERT INTO player_travel(telegram_id,node_code) VALUES($1,'doria_village')",uid); cur={'node_code':'doria_village'}
            route=await c.fetchrow('''SELECT r.*,n.region_code FROM world_routes r JOIN world_nodes n ON n.code=r.to_code
              WHERE r.from_code=$1 AND r.to_code=$2''',cur['node_code'],destination)
            if not route: return 'این مسیر مستقیم نیست. ابتدا مقصدهای مجاور را با /where ببین.'
            if p['level']<route['min_level']: return f"برای این مسیر حداقل سطح {route['min_level']} لازم است."
            await c.execute('UPDATE player_travel SET travel_to=$2,arrives_at=NOW()+($3||\' minutes\')::interval,updated_at=NOW() WHERE telegram_id=$1',uid,destination,route['travel_minutes'])
            return f"🚶 سفر آغاز شد؛ حدود {route['travel_minutes']} دقیقه دیگر به مقصد می‌رسی."

async def where(pool,uid):
    async with pool.acquire() as c:
        await c.execute('''UPDATE player_travel SET node_code=travel_to,travel_to=NULL,arrives_at=NULL,updated_at=NOW()
          WHERE telegram_id=$1 AND arrives_at<=NOW()''',uid)
        r=await c.fetchrow('''SELECT n.code,w.name,w.continent,t.travel_to,t.arrives_at
          FROM player_travel t JOIN world_nodes n ON n.code=t.node_code JOIN world_regions w ON w.code=n.region_code
          WHERE t.telegram_id=$1''',uid)
        if not r: return 'موقعیت هنوز ثبت نشده.'
        if r['travel_to']:
            return f"📍 در مسیر هستی. مقصد: {r['travel_to']} | زمان رسیدن: {r['arrives_at'].strftime('%H:%M')}"
        routes=await c.fetch('''SELECT n.code,w.name,r.min_level,r.travel_minutes FROM world_routes r
          JOIN world_nodes n ON n.code=r.to_code JOIN world_regions w ON w.code=n.region_code WHERE r.from_code=$1 ORDER BY r.travel_minutes''',r['code'])
        return '📍 موقعیت فعلی: '+r['name']+' | قاره: '+r['continent']+'\nمسیرهای قابل دسترس:\n'+'\n'.join(f"• {x['name']} ({x['code']}) — سطح {x['min_level']} — {x['travel_minutes']} دقیقه" for x in routes)

async def npc_autonomy_worker(app, db, interval=60):
    """Rule-based autonomous agents; deterministic economy/state changes, no fabricated AI authority."""
    while True:
        try:
            async with db.pool.acquire() as c:
                due=await c.fetch("SELECT * FROM npc_agents WHERE next_action_at<=NOW() ORDER BY next_action_at LIMIT 30 FOR UPDATE SKIP LOCKED")
                for n in due:
                    action=random.choice(['gather','craft','trade','travel','rest','social'])
                    if action=='gather':
                        item={'farmer':'food','miner':'ore','woodcutter':'wood','ranger':'herb'}.get(n['role'],'materials')
                        qty=random.randint(1,4)
                        await c.execute('''INSERT INTO npc_agent_inventory(npc_code,item_code,quantity) VALUES($1,$2,$3)
                          ON CONFLICT(npc_code,item_code) DO UPDATE SET quantity=npc_agent_inventory.quantity+EXCLUDED.quantity''',n['npc_code'],item,qty)
                        detail=f'{qty} واحد {item} جمع‌آوری کرد'
                    elif action=='trade':
                        stock=await c.fetchrow('SELECT item_code,quantity FROM npc_agent_inventory WHERE npc_code=$1 AND quantity>1 ORDER BY quantity DESC LIMIT 1',n['npc_code'])
                        if stock:
                            buyer=await c.fetchrow('SELECT npc_code FROM npc_agents WHERE npc_code<>$1 AND gold>20 ORDER BY RANDOM() LIMIT 1',n['npc_code'])
                            if buyer:
                                price=random.randint(5,15); qty=1
                                await c.execute('UPDATE npc_agent_inventory SET quantity=quantity-1 WHERE npc_code=$1 AND item_code=$2',n['npc_code'],stock['item_code'])
                                await c.execute('''INSERT INTO npc_agent_inventory(npc_code,item_code,quantity) VALUES($1,$2,1)
                                  ON CONFLICT(npc_code,item_code) DO UPDATE SET quantity=npc_agent_inventory.quantity+1''',buyer['npc_code'],stock['item_code'])
                                await c.execute('UPDATE npc_agents SET gold=gold+$2 WHERE npc_code=$1',n['npc_code'],price)
                                await c.execute('UPDATE npc_agents SET gold=gold-$2 WHERE npc_code=$1',buyer['npc_code'],price)
                                await c.execute('INSERT INTO npc_agent_transactions(seller,buyer,item_code,quantity,unit_price) VALUES($1,$2,$3,1,$4)',n['npc_code'],buyer['npc_code'],stock['item_code'],price)
                                detail=f"یک واحد {stock['item_code']} به {buyer['npc_code']} فروخت"
                            else: detail='برای معامله خریدار پیدا نکرد'
                        else: detail='موجودی کافی برای معامله نداشت'
                    elif action=='rest':
                        await c.execute('UPDATE npc_agents SET energy=LEAST(100,energy+15),mood=$2 WHERE npc_code=$1',n['npc_code'],'آرام')
                        detail='استراحت کرد'
                    elif action=='travel':
                        dest=await c.fetchrow('SELECT to_code FROM world_routes WHERE from_code=$1 ORDER BY RANDOM() LIMIT 1',n['current_region'])
                        if dest:
                            await c.execute('UPDATE npc_agents SET current_region=$2 WHERE npc_code=$1',n['npc_code'],dest['to_code']); detail='به منطقه دیگری سفر کرد'
                        else: detail='در منطقه خود ماند'
                    elif action=='craft':
                        await c.execute("UPDATE npc_agent_inventory SET quantity=quantity-2 WHERE npc_code=$1 AND item_code IN ('ore','wood') AND quantity>=2",n['npc_code'])
                        detail='برای ساخت ابزار مواد اولیه را بررسی کرد'
                    else: detail='با ساکنان منطقه تعامل کرد'
                    await c.execute('''UPDATE npc_agents SET last_action=$2,goal=$3,energy=GREATEST(0,energy-3),
                      next_action_at=NOW()+($4||' minutes')::interval,updated_at=NOW() WHERE npc_code=$1''',n['npc_code'],detail,action,random.randint(5,20))
        except Exception:
            import logging; logging.getLogger('infinite_world').exception('NPC autonomy worker failed')
        await __import__('asyncio').sleep(interval)
