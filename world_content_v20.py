"""V20 combat/event upgrade: skill-aware hunts and multi-phase world bosses."""
import asyncio, random, hashlib, logging
from world_content_v19 import *
from world_content_v19 import _progress_event

async def initialize_v20(pool):
    await initialize_v19(pool)
    async with pool.acquire() as c:
        await c.execute('''
        ALTER TABLE world_event_v18 ADD COLUMN IF NOT EXISTS boss_name TEXT;
        ALTER TABLE world_event_v18 ADD COLUMN IF NOT EXISTS boss_hp BIGINT NOT NULL DEFAULT 0;
        ALTER TABLE world_event_v18 ADD COLUMN IF NOT EXISTS boss_max_hp BIGINT NOT NULL DEFAULT 0;
        ALTER TABLE world_event_v18 ADD COLUMN IF NOT EXISTS boss_phase INT NOT NULL DEFAULT 0;
        ALTER TABLE world_event_v18 ADD COLUMN IF NOT EXISTS boss_defeated_at TIMESTAMPTZ;
        ALTER TABLE world_event_participants_v18 ADD COLUMN IF NOT EXISTS damage BIGINT NOT NULL DEFAULT 0;
        ALTER TABLE world_event_participants_v18 ADD COLUMN IF NOT EXISTS last_attack TIMESTAMPTZ;
        CREATE TABLE IF NOT EXISTS player_hunt_stats(
          telegram_id BIGINT PRIMARY KEY REFERENCES players(telegram_id) ON DELETE CASCADE,
          wins BIGINT NOT NULL DEFAULT 0, losses BIGINT NOT NULL DEFAULT 0,
          total_damage BIGINT NOT NULL DEFAULT 0, last_action TEXT NOT NULL DEFAULT 'attack');
        ''')

async def hunt(pool, uid, action='attack', skill_code=None):
    async with pool.acquire() as c:
      async with c.transaction():
        p=await c.fetchrow('SELECT * FROM players WHERE telegram_id=$1 FOR UPDATE',uid)
        if not p or not p['character_name']: return 'ابتدا شخصیت بساز.'
        cd=await c.fetchrow('SELECT next_hunt_at FROM player_hunt_cooldowns WHERE telegram_id=$1 FOR UPDATE',uid)
        now=await c.fetchval('SELECT NOW()')
        if cd and cd['next_hunt_at']>now: return f"برای شکار بعدی صبر کن؛ {cd['next_hunt_at'].strftime('%H:%M:%S')}"
        monsters=await c.fetch('SELECT * FROM monster_catalog WHERE min_level<=$1 ORDER BY min_level',p['level'])
        if not monsters:return 'برای سطح فعلی موجود مناسبی پیدا نشد.'
        m=random.choice(monsters[-min(4,len(monsters)):])
        skills=await c.fetch('SELECT skill_code,skill_name,skill_type,description FROM player_skills WHERE telegram_id=$1 ORDER BY learned_at',uid)
        skill=None
        if action.startswith('skill'):
            if not skills:return 'هنوز مهارتی یاد نگرفته‌ای؛ /hunt attack یا /hunt guard را امتحان کن.'
            if not skill_code: return 'روش: /hunt skill CODE — کد مهارت را از کارت مهارت بردار.'
            skill=next((s for s in skills if s['skill_code'].lower()==skill_code.lower()),None)
            if not skill:return 'این مهارت را یاد نگرفته‌ای.'
        power=max(4,p['str_stat']*2+p['agi']+p['int_stat']+p['level']*3)
        enemy_hp=m['hp']; player_hp=max(1,p['hp']); mp=max(0,p['mp']); max_mp=p['max_mp']; rounds=0; total_damage=0; guarded=(action=='guard')
        while enemy_hp>0 and player_hp>0 and rounds<12:
            rounds+=1
            if rounds==1 and skill:
                costs={'arcane_bolt':8,'mana_guard':8,'heavy_strike':5,'guard_stance':5,'precise_shot':6,'quick_step':4,'shadow_cut':6,'vanish':5}
                heals={'mana_guard':18,'guard_stance':15,'quick_step':8,'vanish':10}
                cost=costs.get(skill['skill_code'],8)
                if mp<cost:return f'مانای کافی نداری؛ این مهارت {cost} مانا می‌خواهد. مانای فعلی: {mp}'
                mp-=cost
                if skill['skill_code'] in heals:
                    player_hp=min(p['max_hp'],player_hp+heals[skill['skill_code']]); guarded=skill['skill_code'] in ('guard_stance','vanish')
                multipliers={'arcane_bolt':2.0,'heavy_strike':1.9,'precise_shot':1.8,'quick_step':1.45,'shadow_cut':1.9,'vanish':1.5,'mana_guard':0.65,'guard_stance':0.65}
                multiplier=multipliers.get(skill['skill_code'],1.4)
                hit=max(3,int(power*multiplier)+random.randint(0,p['int_stat']+p['level']))
            elif rounds==1 and guarded:
                hit=max(2,power//3+random.randint(0,p['vit']))
            else:
                hit=max(3,power//random.randint(4,6)+random.randint(0,p['agi']))
            enemy_hp-=hit; total_damage+=hit
            if enemy_hp>0:
                incoming=max(1,m['attack']-p['vit']-p['agi']//3+random.randint(-2,4))
                if guarded: incoming=max(1,incoming//2)
                player_hp-=incoming
        won=enemy_hp<=0
        await c.execute("INSERT INTO player_hunt_cooldowns(telegram_id,next_hunt_at) VALUES($1,NOW()+INTERVAL '20 seconds') ON CONFLICT(telegram_id) DO UPDATE SET next_hunt_at=NOW()+INTERVAL '20 seconds'",uid)
        await c.execute('UPDATE players SET hp=GREATEST(1,LEAST(max_hp,$2)),mp=$3,updated_at=NOW() WHERE telegram_id=$1',uid,player_hp,mp)
        await c.execute("INSERT INTO player_hunt_stats(telegram_id,wins,losses,total_damage,last_action) VALUES($1,$2,$3,$4,$5) ON CONFLICT(telegram_id) DO UPDATE SET wins=player_hunt_stats.wins+EXCLUDED.wins,losses=player_hunt_stats.losses+EXCLUDED.losses,total_damage=player_hunt_stats.total_damage+EXCLUDED.total_damage,last_action=EXCLUDED.last_action",uid,int(won),int(not won),total_damage,action)
        if not won:
            await c.execute("INSERT INTO world_content_audit(telegram_id,action,detail) VALUES($1,'hunt_failed',jsonb_build_object('monster',$2,'damage',$3,'action',$4))",uid,m['code'],total_damage,action)
            return f"⚔️ شکار ناموفق؛ {m['name']} مقاومت کرد.\n❤️ جان: {max(1,player_hp)} | 💧 مانا: {mp}\nآسیب واردشده: {total_damage}. بازیابی کن و دوباره تلاش کن."
        qty=random.randint(m['drop_min'],m['drop_max']); gold=random.randint(3,10)+m['min_level']
        await c.execute('INSERT INTO player_bestiary(telegram_id,monster_code,kills) VALUES($1,$2,1) ON CONFLICT(telegram_id,monster_code) DO UPDATE SET kills=player_bestiary.kills+1,last_killed=NOW()',uid,m['code'])
        await c.execute('INSERT INTO inventory(telegram_id,item_code,item_name,quantity) VALUES($1,$2,$3,$4) ON CONFLICT(telegram_id,item_code) DO UPDATE SET quantity=inventory.quantity+EXCLUDED.quantity',uid,m['drop_item'],ITEMS.get(m['drop_item'],m['drop_item']),qty)
        await c.execute('UPDATE players SET gold=gold+$2 WHERE telegram_id=$1',uid,gold)
        from progression_v14 import grant_exp
        await grant_exp(c,uid,m['reward_exp'])
        q=await c.fetchrow("UPDATE player_dynamic_quests SET progress=LEAST(goal,progress+1),status=CASE WHEN progress+1>=goal THEN 'completed' ELSE status END,completed_at=CASE WHEN progress+1>=goal THEN NOW() ELSE completed_at END WHERE telegram_id=$1 AND offer_date=CURRENT_DATE AND status='active' AND objective='hunt' RETURNING progress,goal",uid)
        ev=await _progress_event(c,uid,'hunt',max(1,m['min_level']//5+1))
        text=f"⚔️ پیروزی پس از {rounds} نوبت: {m['name']}\nروش: {'مهارت '+skill['skill_name'] if skill else ('دفاع و ضدحمله' if guarded else 'حمله عادی')}\n💥 آسیب واردشده: {total_damage}\n💰 {gold} طلا | ✨ {m['reward_exp']} تجربه\n🎁 {ITEMS.get(m['drop_item'],m['drop_item'])} ×{qty}\n❤️ جان: {max(1,player_hp)} | 💧 مانا: {mp}"
        if q:text+=f"\n📜 قرارداد: {q['progress']}/{q['goal']}"
        if ev:text+=f"\n🌍 مشارکت رویداد «{ev['title']}» ثبت شد."
        return text

async def event_attack(pool, uid, event_id):
    async with pool.acquire() as c:
      async with c.transaction():
        p=await c.fetchrow('SELECT * FROM players WHERE telegram_id=$1 FOR UPDATE',uid)
        if not p:return 'ابتدا شخصیت بساز.'
        e=await c.fetchrow("SELECT * FROM world_event_v18 WHERE id=$1 AND status='active' AND ends_at>NOW() FOR UPDATE",event_id)
        if not e:return 'این رویداد یا باس فعال نیست.'
        if not e['boss_name'] or e['boss_hp']<=0:return 'این رویداد باس رزمی ندارد.'
        prev=await c.fetchrow('SELECT last_attack FROM world_event_participants_v18 WHERE event_id=$1 AND telegram_id=$2 FOR UPDATE',event_id,uid)
        if prev and prev['last_attack'] and prev['last_attack']>await c.fetchval('SELECT NOW()-INTERVAL \'30 seconds\''):
            return 'برای حمله بعدی ۳۰ ثانیه صبر کن.'
        dmg=max(5,p['str_stat']*3+p['agi']+p['int_stat']*2+p['level']*2+random.randint(0,15))
        phase=e['boss_phase']; hp=max(0,e['boss_hp']-dmg); new_phase=phase
        if hp>0 and e['boss_max_hp']>0:
            pct=hp/e['boss_max_hp']
            new_phase=2 if pct<=0.30 else (1 if pct<=0.65 else 0)
        await c.execute('''INSERT INTO world_event_participants_v18(event_id,telegram_id,score,damage,last_attack)
          VALUES($1,$2,$3,$3,NOW()) ON CONFLICT(event_id,telegram_id) DO UPDATE SET score=world_event_participants_v18.score+EXCLUDED.score,damage=world_event_participants_v18.damage+EXCLUDED.damage,last_attack=NOW()''',event_id,uid,max(1,dmg//10))
        if hp<=0:
            await c.execute("UPDATE world_event_v18 SET boss_hp=0,boss_phase=3,status='ended',resolved_at=NOW(),boss_defeated_at=NOW(),total_score=total_score+$2 WHERE id=$1",event_id,dmg)
            return f'🏆 {e["boss_name"]} شکست خورد! ضربه نهایی تو: {dmg}. جایزه را پس از پایان از /eventclaim بگیر.'
        await c.execute('UPDATE world_event_v18 SET boss_hp=$2,boss_phase=$3,total_score=total_score+$4 WHERE id=$1',event_id,hp,new_phase,dmg)
        phase_names=['مرحله اول: بیداری','مرحله دوم: خشم','مرحله سوم: آخرین ایستادگی']
        return f'⚔️ به {e["boss_name"]} آسیب {dmg} وارد کردی.\n❤️ جان باس: {hp:,}/{e["boss_max_hp"]:,}\n🔥 {phase_names[new_phase]}'

async def active_events(pool):
    async with pool.acquire() as c:
      rows=await c.fetch("SELECT id,title,description,kind,ends_at,total_score,boss_name,boss_hp,boss_max_hp,boss_phase FROM world_event_v18 WHERE status='active' AND ends_at>NOW() ORDER BY ends_at")
    if not rows:return 'فعلاً رویدادی فعال نیست.'
    out=[]
    for r in rows:
      line=f"#{r['id']} {r['title']} [{r['kind']}]\n{r['description']}\nپایان: {r['ends_at'].strftime('%H:%M')} | امتیاز کل: {r['total_score']}"
      if r['boss_name']:line+=f"\n👑 {r['boss_name']} | ❤️ {r['boss_hp']:,}/{r['boss_max_hp']:,} | فاز {r['boss_phase']+1 if r['boss_hp'] else 'شکست‌خورده'}\nحمله: /eventattack {r['id']}"
      out.append(line)
    return '🌍 رویدادهای فعال\n\n'.join(out)

async def event_worker(pool):
    while True:
      try:
        async with pool.acquire() as c:
          await c.execute("UPDATE world_event_v18 SET status='ended',resolved_at=NOW() WHERE status='active' AND ends_at<=NOW()")
          active=await c.fetchval("SELECT COUNT(*) FROM world_event_v18 WHERE status='active'")
          if active<2 and random.random()<0.55:
            kind,title,desc=random.choice([
              ('hunt','هجوم هیولاها','موجودات به مرزهای جهان حمله کرده‌اند.'),
              ('trade','کاروان بزرگ','بازار برای پشتیبانی کاروان به معامله‌گران نیاز دارد.'),
              ('craft','آماده‌سازی اکتشاف','کارگاه‌ها باید تجهیزات اکتشاف را آماده کنند.'),
              ('explore','مرز ناشناخته','گروه‌های کاوشگر به ثبت مسیرهای تازه نیاز دارند.')])
            boss=random.random()<0.55
            boss_name=random.choice(['اژدهای آخرالزمان','تایتان شکسته','ملکه سایه‌ها','لویاتان ژرفا']) if boss else None
            boss_hp=random.randint(12000,35000) if boss else 0
            await c.execute("INSERT INTO world_event_v18(event_code,title,description,kind,starts_at,ends_at,reward_gold,boss_name,boss_hp,boss_max_hp) VALUES($1,$2,$3,$4,NOW(),NOW()+INTERVAL '3 hours',$5,$6,$7,$7)",hashlib.sha1((title+str(random.random())).encode()).hexdigest()[:12],title,desc,kind,random.randint(300,1200),boss_name,boss_hp)
          await c.execute('''UPDATE world_item_prices SET current_price=GREATEST(1,LEAST(base_price*5,ROUND(base_price*(100.0/GREATEST(20,stock)))::int)),stock=GREATEST(5,LEAST(300,stock+floor(random()*7-3)::int)),updated_at=NOW()''')
          await c.execute('''UPDATE npc_market_stock n SET base_price=GREATEST(1,COALESCE((SELECT current_price FROM world_item_prices p WHERE p.item_code=n.item_code),n.base_price)),updated_at=NOW()''')
      except asyncio.CancelledError:raise
      except Exception:logging.exception('V20 world worker failed')
      await asyncio.sleep(300)
