"""Eldoria chapter expansion: persistent expeditions, side quests and guardian trial."""
import json
from progression_v14 import grant_exp

NEW_PLACES = [
 ('eldoria_river','آبادی رودآبی','آبادی کوچکی کنار رود؛ ماهیگیران از چراغ‌هایی می‌گویند که شب‌ها زیر آب حرکت می‌کنند.','آرام',2,'river',1,1),
 ('eldoria_ashmine','معدن خاکستر','معدنی متروک با رگه‌های بلور سرخ و صدای ضربه از ژرفای آن.','خطرناک',5,'mine',3,2),
 ('eldoria_windfort','دژ باد','دژی بر فراز پرتگاه که باد از پنجره‌های شکسته‌اش عبور می‌کند.','خطرناک',6,'fortress',5,1),
 ('eldoria_broken_coast','ساحل شکسته','ساحلی سنگی با لاشه کشتی و صندوق‌هایی که جزر و مد آشکارشان می‌کند.','خطرناک',5,'coast',6,3),
 ('eldoria_echo_archive','بایگانی پژواک','کتابخانه‌ای زیرزمینی که خاطره‌های ثبت‌شده در بلورها را نگه می‌دارد.','مرگبار',8,'archive',6,2),
 ('eldoria_skybridge','پل آسمانی','پل سنگی میان دو قله؛ آخرین گذرگاه امن پیش از مرزهای ناشناخته.','مرگبار',9,'bridge',7,1),
]
NEW_NPCS = [
 ('eldoria_fisher','آرمان، ماهیگیر رودآبی','eldoria_river','fisher'),
 ('eldoria_miner','دارا، معدن‌کار','eldoria_ashmine','miner'),
 ('eldoria_captain','سورن، فرمانده دژ باد','eldoria_windfort','captain'),
 ('eldoria_sailor','نورا، دریانورد ساحل','eldoria_broken_coast','sailor'),
 ('eldoria_archivist','اِلما، نگهبان بایگانی','eldoria_echo_archive','archivist'),
]
ROUTES = [
 ('eldoria_doria','eldoria_river',5,2),('eldoria_river','eldoria_ashmine',9,5),
 ('eldoria_watch','eldoria_windfort',10,6),('eldoria_river','eldoria_broken_coast',12,5),
 ('eldoria_ashmine','eldoria_echo_archive',12,8),('eldoria_windfort','eldoria_skybridge',14,9),
 ('eldoria_broken_coast','eldoria_echo_archive',13,8),('eldoria_guardian','eldoria_skybridge',10,9),
]

async def initialize_v28(pool):
    async with pool.acquire() as c:
        await c.execute('''
        CREATE TABLE IF NOT EXISTS eldoria_v28_state(
          telegram_id BIGINT PRIMARY KEY REFERENCES players ON DELETE CASCADE,
          data JSONB NOT NULL DEFAULT '{}'::jsonb, updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW());
        CREATE TABLE IF NOT EXISTS eldoria_v28_log(
          id BIGSERIAL PRIMARY KEY, telegram_id BIGINT NOT NULL REFERENCES players ON DELETE CASCADE,
          event_code TEXT NOT NULL, detail TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW());
        ''')
        for code,name,desc,danger,level,terrain,x,y in NEW_PLACES:
            await c.execute('''INSERT INTO world_regions(code,continent,name,description,danger,min_level)
              VALUES($1,'الدوریا',$2,$3,$4,$5) ON CONFLICT(code) DO UPDATE SET
              name=EXCLUDED.name,description=EXCLUDED.description,danger=EXCLUDED.danger,min_level=EXCLUDED.min_level''',code,name,desc,danger,level)
            await c.execute('''INSERT INTO world_nodes(code,region_code,x,y,terrain,danger,generated,seed)
              VALUES($1,$1,$2,$3,$4,$5,FALSE,0) ON CONFLICT(code) DO NOTHING''',code,x,y,terrain,level)
        for a,b,mins,lvl in ROUTES:
            await c.execute('INSERT INTO world_routes(from_code,to_code,travel_minutes,min_level) VALUES($1,$2,$3,$4) ON CONFLICT DO NOTHING',a,b,mins,lvl)
            await c.execute('INSERT INTO world_routes(from_code,to_code,travel_minutes,min_level) VALUES($1,$2,$3,$4) ON CONFLICT DO NOTHING',b,a,mins,lvl)
        for code,name,region,role in NEW_NPCS:
            await c.execute('''INSERT INTO npc_agents(npc_code,display_name,home_region,current_region,role)
              VALUES($1,$2,$3,$3,$4) ON CONFLICT(npc_code) DO NOTHING''',code,name,region,role)

async def get_state(con, uid):
    row = await con.fetchrow('SELECT data FROM eldoria_v28_state WHERE telegram_id=$1',uid)
    return dict(row['data'] or {}) if row else {}

async def save_state(con, uid, data):
    await con.execute('''INSERT INTO eldoria_v28_state(telegram_id,data) VALUES($1,$2::jsonb)
      ON CONFLICT(telegram_id) DO UPDATE SET data=EXCLUDED.data,updated_at=NOW()''',uid,json.dumps(data,ensure_ascii=False))

async def handle(q, uid, d, db, say, kb, make_info_card):
    if d == 'eldoria:expedition':
        text='🧭 دفتر عملیات الدوریا\n\nسه زنجیره فرعی در کنار داستان اصلی وجود دارد: چراغ‌های رودآبی، معدن خاموش و محموله گمشده ساحل. پیشرفت هرکدام برای خودت ذخیره می‌شود.'
        return await say(q,text,kb([[('🌊 چراغ‌های رودآبی','eldoria:quest:river'),('⛏️ معدن خاموش','eldoria:quest:mine')],[('⚓ محموله گمشده','eldoria:quest:coast')],[('📜 پرونده قاره','eldoria:overview')]]))
    if d.startswith('eldoria:quest:'):
        key=d.rsplit(':',1)[1]
        specs={
          'river':('چراغ‌های زیر رود','به آبادی رودآبی برو و با آرمان حرف بزن. سه نشانه نورانی در کناره رود پیدا کن.','eldoria_river','🌊'),
          'mine':('معدن خاموش','به معدن خاکستر برو و سه تکه بلور سرخ از رگه‌های امن جمع کن. سپس دارا را پیدا کن.','eldoria_ashmine','⛏️'),
          'coast':('محموله گمشده','به ساحل شکسته برو و سه نشان جعبه‌های کشتی را پیدا کن. نورا مسیر لاشه کشتی را می‌داند.','eldoria_broken_coast','⚓')}
        if key not in specs: return await q.answer('این مأموریت شناخته نشده است.',show_alert=True)
        title,desc,place,icon=specs[key]
        async with db.pool.acquire() as con:
            state=await get_state(con,uid); qs=state.setdefault('quests',{}); qs.setdefault(key,0); await save_state(con,uid,state)
            here=await con.fetchval('SELECT region_code FROM player_world WHERE telegram_id=$1',uid)
        buttons=[]
        if here==place: buttons.append([(f'{icon} بررسی و جمع‌آوری نشانه ({qs[key]}/3)','eldoria:gather:'+key)])
        else: buttons.append([('🧭 نمایش مسیر مقصد','eldoria:places')])
        buttons.append([('📔 دفترچه عملیات','eldoria:archive'),('⬅️ قاره','eldoria:overview')])
        return await say(q,f'📜 مأموریت فرعی: {title}\n\n{desc}\n\nپیشرفت ثبت‌شده: {qs[key]}/3',kb(buttons))
    if d.startswith('eldoria:gather:'):
        key=d.rsplit(':',1)[1]; targets={'river':'eldoria_river','mine':'eldoria_ashmine','coast':'eldoria_broken_coast'}
        if key not in targets: return await q.answer('هدف نامعتبر است.',show_alert=True)
        async with db.pool.acquire() as con:
            async with con.transaction():
                here=await con.fetchval('SELECT region_code FROM player_world WHERE telegram_id=$1 FOR UPDATE',uid)
                if here!=targets[key]: return await q.answer('برای انجام این کار باید در محل مأموریت باشی.',show_alert=True)
                state=await get_state(con,uid); qs=state.setdefault('quests',{}); count=int(qs.get(key,0))
                if count>=3: return await q.answer('سه نشانه را قبلاً پیدا کرده‌ای.',show_alert=True)
                count+=1; qs[key]=count; await save_state(con,uid,state)
                await con.execute('INSERT INTO eldoria_v28_log(telegram_id,event_code,detail) VALUES($1,$2,$3)',uid,'gather_'+key,f'{count}/3')
        names={'river':'نشان نورانی رود','mine':'بلور سرخ','coast':'نشان محموله'}
        return await say(q,f'🔎 {names[key]} پیدا شد.\nپیشرفت: {count}/3'+('\n\nهر سه نشانه را جمع کردی؛ حالا مأموریت را از دفتر عملیات پیگیری کن.' if count==3 else ''),kb([[('🔄 ادامه جست‌وجو',f'eldoria:quest:{key}')],[('📔 دفتر عملیات','eldoria:archive')],[('🧭 مسیرها','eldoria:places')]]))
    if d == 'eldoria:archive':
        async with db.pool.acquire() as con: state=await get_state(con,uid)
        qs=state.get('quests',{}); lines=[]
        for k,title in [('river','چراغ‌های رودآبی'),('mine','معدن خاموش'),('coast','محموله گمشده')]: lines.append(f'{title}: {int(qs.get(k,0))}/3')
        lines += ['\nپیشرفت عملیات در پایگاه داده ذخیره می‌شود.','این مأموریت‌ها مستقل از فصل اصلی‌اند.']
        path=make_info_card('دفتر عملیات الدوریا',lines,'ELDORIA FIELD JOURNAL')
        await q.answer()
        with open(path,'rb') as photo: await q.message.reply_photo(photo=photo,caption='📔 دفتر عملیات قاره',reply_markup=kb([[('🧭 عملیات فرعی','eldoria:expedition')],[('🏞️ قاره','eldoria:overview')]]))
        return
    return None

# V29: quest turn-ins, persistent guardian encounter, and chapter finale.
async def initialize_v29(pool):
    async with pool.acquire() as c:
        await c.execute('''
        CREATE TABLE IF NOT EXISTS eldoria_v29_boss(
          telegram_id BIGINT PRIMARY KEY REFERENCES players ON DELETE CASCADE,
          hp INT NOT NULL DEFAULT 260, defeated BOOLEAN NOT NULL DEFAULT FALSE,
          updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW());
        CREATE TABLE IF NOT EXISTS eldoria_v29_rewards(
          telegram_id BIGINT NOT NULL REFERENCES players ON DELETE CASCADE,
          reward_code TEXT NOT NULL, claimed_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
          PRIMARY KEY(telegram_id,reward_code));
        ''')

async def handle_v29(q, uid, d, db, say, kb, make_info_card):
    quest_cfg = {
      'river': {'place':'eldoria_river','npc':'eldoria_fisher','npc_name':'آرمان','item':'river_lumen','item_name':'نشان نورانی رود','gold':120,'exp':90,'title':'چراغ‌های زیر رود'},
      'mine': {'place':'eldoria_ashmine','npc':'eldoria_miner','npc_name':'دارا','item':'red_crystal','item_name':'بلور سرخ','gold':180,'exp':130,'title':'معدن خاموش'},
      'coast': {'place':'eldoria_broken_coast','npc':'eldoria_sailor','npc_name':'نورا','item':'cargo_mark','item_name':'نشان محموله','gold':160,'exp':120,'title':'محموله گمشده'}
    }
    if d.startswith('eldoria:turnin:'):
        key=d.rsplit(':',1)[1]; spec=quest_cfg.get(key)
        if not spec: return await q.answer('پرونده مأموریت پیدا نشد.',show_alert=True)
        async with db.pool.acquire() as con:
            async with con.transaction():
                here=await con.fetchval('SELECT region_code FROM player_world WHERE telegram_id=$1 FOR UPDATE',uid)
                if here != spec['place']:
                    return await q.answer(f"برای تحویل نشانه‌ها باید در {spec['title']} باشی.",show_alert=True)
                state=await get_state(con,uid); qs=state.setdefault('quests',{}); done=state.setdefault('turned_in',[])
                if key in done: return await q.answer('این مأموریت قبلاً تحویل داده شده است.',show_alert=True)
                count=int(qs.get(key,0))
                if count<3: return await q.answer(f'هنوز فقط {count}/3 نشانه داری.',show_alert=True)
                await con.execute('UPDATE players SET gold=gold+$2 WHERE telegram_id=$1',uid,spec['gold'])
                await con.execute("INSERT INTO inventory(telegram_id,item_code,item_name,quantity) VALUES($1,$2,$3,1) ON CONFLICT(telegram_id,item_code) DO UPDATE SET quantity=inventory.quantity+1",uid,'eldoria_'+key+'_token','یادگار '+spec['title'])
                await grant_exp(con,uid,spec['exp'])
                done.append(key); state['turned_in']=done; await save_state(con,uid,state)
                await con.execute('INSERT INTO eldoria_v29_rewards(telegram_id,reward_code) VALUES($1,$2) ON CONFLICT DO NOTHING',uid,'quest_'+key)
                await con.execute('INSERT INTO story_journal(telegram_id,chapter,entry) VALUES($1,2,$2)',uid,f"مأموریت {spec['title']} را به {spec['npc_name']} تحویل دادی و پاداش گرفتی.")
        return await say(q,f"✅ مأموریت «{spec['title']}» کامل شد!\n\n💰 {spec['gold']} طلا\n✨ {spec['exp']} تجربه\n🎁 یادگار اختصاصی قاره دریافت کردی.\n\nسه نشانه از راز الدوریا کنار هم قرار گرفته‌اند.",kb([[('🗿 آزمون نگهبان','eldoria:trial')],[('📔 دفتر عملیات','eldoria:archive')],[('🏞️ قاره','eldoria:overview')]]))
    if d=='eldoria:trial':
        async with db.pool.acquire() as con:
            state=await get_state(con,uid); done=set(state.get('turned_in',[]))
            p=await con.fetchrow('SELECT level,hp,max_hp,str_stat,agi,int_stat FROM players WHERE telegram_id=$1',uid)
            row=await con.fetchrow('SELECT hp,defeated FROM eldoria_v29_boss WHERE telegram_id=$1',uid)
            if not row: await con.execute('INSERT INTO eldoria_v29_boss(telegram_id) VALUES($1) ON CONFLICT DO NOTHING',uid); row=await con.fetchrow('SELECT hp,defeated FROM eldoria_v29_boss WHERE telegram_id=$1',uid)
        if len(done)<3: return await q.answer('برای باز شدن آزمون نگهبان، هر سه مأموریت فرعی را تحویل بده.',show_alert=True)
        if p['level']<8: return await q.answer('نگهبان می‌گوید: هنوز برای آزمون آماده نیستی. حداقل سطح ۸ لازم است.',show_alert=True)
        if row['defeated']:
            return await say(q,'🏆 نگهبان بلورین شکست خورده و گذرگاه پل آسمانی برایت گشوده شده است.',kb([[('🌉 سفر به پل آسمانی','eldoria:place:eldoria_skybridge')],[('🏞️ قاره','eldoria:overview')]]))
        return await say(q,f"🗿 آزمون نگهبان بلورین\n\nسلامتی نگهبان: {row['hp']}/260\nسلامتی تو: {p['hp']}/{p['max_hp']}\n\nنگهبان: «سه نشانه را بازگرداندی؛ حالا ثابت کن از آن‌ها برای چه استفاده می‌کنی.»",kb([[('⚔️ حمله حساب‌شده','eldoria:boss:attack'),('🛡️ دفاع و بازیابی','eldoria:boss:guard')],[('📔 دفترچه','story:journal')]]))
    if d.startswith('eldoria:boss:'):
        action=d.rsplit(':',1)[1]
        if action not in ('attack','guard'): return await q.answer('حرکت نامعتبر است.',show_alert=True)
        async with db.pool.acquire() as con:
            async with con.transaction():
                state=await get_state(con,uid)
                if len(set(state.get('turned_in',[])))<3: return await q.answer('هنوز همه نشانه‌ها را تحویل نداده‌ای.',show_alert=True)
                p=await con.fetchrow('SELECT hp,max_hp,str_stat,agi,int_stat FROM players WHERE telegram_id=$1 FOR UPDATE',uid)
                boss=await con.fetchrow('SELECT hp,defeated FROM eldoria_v29_boss WHERE telegram_id=$1 FOR UPDATE',uid)
                if not boss: await con.execute('INSERT INTO eldoria_v29_boss(telegram_id) VALUES($1) ON CONFLICT DO NOTHING',uid); boss=await con.fetchrow('SELECT hp,defeated FROM eldoria_v29_boss WHERE telegram_id=$1 FOR UPDATE',uid)
                if boss['defeated']: return await q.answer('آزمون قبلاً پیروز شده است.',show_alert=True)
                if p['hp']<=0: return await q.answer('سلامتی‌ات کافی نیست؛ ابتدا استراحت کن.',show_alert=True)
                if action=='attack':
                    damage=max(8,int(p['str_stat']*2+p['agi']+p['int_stat']*.7))
                    bhp=max(0,boss['hp']-damage); await con.execute('UPDATE eldoria_v29_boss SET hp=$2,defeated=$3,updated_at=NOW() WHERE telegram_id=$1',uid,bhp,bhp==0)
                    if bhp==0:
                        await con.execute('UPDATE players SET gold=gold+500,hp=LEAST(max_hp,hp+25) WHERE telegram_id=$1',uid)
                        await grant_exp(con,uid,350)
                        await con.execute('INSERT INTO eldoria_v29_rewards(telegram_id,reward_code) VALUES($1,\'guardian_victory\') ON CONFLICT DO NOTHING',uid)
                        await con.execute("INSERT INTO story_journal(telegram_id,chapter,entry) VALUES($1,2,'نگهبان بلورین را شکست دادی؛ پل آسمانی گشوده شد.')",uid)
                        return await say(q,'🏆 نگهبان بلورین شکست خورد!\n۵۰۰ طلا، ۳۵۰ تجربه و بازیابی ۲۵ سلامتی دریافت کردی.\nپل آسمانی اکنون باز است.',kb([[('🌉 سفر به پل آسمانی','eldoria:place:eldoria_skybridge')],[('📔 دفترچه','story:journal')]]))
                    retaliation=18
                    newhp=max(0,p['hp']-retaliation); await con.execute('UPDATE players SET hp=$2 WHERE telegram_id=$1',uid,newhp)
                    result=f'⚔️ {damage} آسیب وارد کردی.\nنگهبان {retaliation} آسیب پاسخ داد.\nسلامتی نگهبان: {bhp}/260\nسلامتی تو: {newhp}/{p["max_hp"]}'
                else:
                    heal=min(12,p['max_hp']-p['hp']); retaliation=8
                    newhp=max(0,p['hp']+heal-retaliation); await con.execute('UPDATE players SET hp=$2 WHERE telegram_id=$1',uid,newhp)
                    result=f'🛡️ دفاع کردی و {heal} سلامتی بازیابی شد؛ ضربه نگهبان {retaliation} بود.\nسلامتی نگهبان: {boss["hp"]}/260\nسلامتی تو: {newhp}/{p["max_hp"]}'
        return await say(q,result,kb([[('⚔️ حمله','eldoria:boss:attack'),('🛡️ دفاع','eldoria:boss:guard')],[('📔 دفترچه','story:journal')]]))
    return None

# Preserve V28 handler while exposing V29 initialization and callbacks.
_handle_v28_original = handle
async def handle(q, uid, d, db, say, kb, make_info_card):
    result = await handle_v29(q, uid, d, db, say, kb, make_info_card)
    if result is not None: return result
    return await _handle_v28_original(q, uid, d, db, say, kb, make_info_card)
