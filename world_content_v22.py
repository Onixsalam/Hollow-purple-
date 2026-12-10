"""V22 Eldoria continent expansion: authored locations, routes, quests and persistent choices."""

ELDORIA = [
    ('eldoria_doria','دهکده دوریا','روستای آغازین؛ چاه خاموش و میدان سنگی در مرکز آن است.','آرام',1,'village',0,0),
    ('eldoria_whisper','جنگل نجواها','جنگلی مه‌آلود با سه درخت خشک، ردپاهای قدیمی و حوضچه‌ی نورانی.','خطرناک',2,'forest',1,0),
    ('eldoria_watch','برج دیده‌بان شمالی','برجی نیمه‌ویران که نگهبانان مسیرهای شمالی از آن مراقبت می‌کنند.','خطرناک',3,'ruins',2,0),
    ('eldoria_crystal','تونل کریستالی','شبکه‌ای از غارهای بلورین؛ صدای موجودات کوچک از شکاف‌ها شنیده می‌شود.','خطرناک',4,'cave',2,1),
    ('eldoria_moon','بیشه مهتاب','بیشه‌ای شب‌تاب با گیاهان دارویی و چشمه‌ای که خاطره‌ها را بازمی‌تاباند.','آرام',4,'grove',3,1),
    ('eldoria_sunken','ویرانه غرق‌شده','بقایای شهری قدیمی زیر آب‌های کم‌عمق؛ دروازه‌هایش با سه نشان باز می‌شوند.','مرگبار',6,'ruins',4,2),
    ('eldoria_guardian','تالار نگهبان','تالاری با پیکره‌ی بلورین که آزمون ورود به راه‌های دورتر را نگه می‌دارد.','مرگبار',7,'sanctum',4,3),
]

NPCS = [
    ('eldoria_elder','سامیار، پیرِ چاه','eldoria_doria','elder'),
    ('eldoria_ranger','رها، دیده‌بان جنگل','eldoria_whisper','ranger'),
    ('eldoria_smith','وِهان، آهنگر دوره‌گرد','eldoria_watch','blacksmith'),
    ('eldoria_herbalist','میرا، گیاه‌شناس','eldoria_moon','alchemist'),
    ('eldoria_keeper','نگهبان بلورین','eldoria_guardian','guardian'),
]

async def initialize_v22(pool):
    async with pool.acquire() as c:
        await c.execute('''
        CREATE TABLE IF NOT EXISTS eldoria_progress(
          telegram_id BIGINT PRIMARY KEY REFERENCES players ON DELETE CASCADE,
          chapter INT NOT NULL DEFAULT 0,
          flags JSONB NOT NULL DEFAULT '{}'::jsonb,
          updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW());
        CREATE TABLE IF NOT EXISTS eldoria_quest_log(
          telegram_id BIGINT NOT NULL REFERENCES players ON DELETE CASCADE,
          quest_code TEXT NOT NULL, progress INT NOT NULL DEFAULT 0,
          completed BOOLEAN NOT NULL DEFAULT FALSE,
          claimed BOOLEAN NOT NULL DEFAULT FALSE,
          updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
          PRIMARY KEY(telegram_id,quest_code));
        CREATE TABLE IF NOT EXISTS eldoria_discoveries(
          telegram_id BIGINT NOT NULL REFERENCES players ON DELETE CASCADE,
          place_code TEXT NOT NULL, discovered_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
          PRIMARY KEY(telegram_id,place_code));
        ''')
        for code,name,desc,danger,level,terrain,x,y in ELDORIA:
            await c.execute('''INSERT INTO world_regions(code,continent,name,description,danger,min_level)
              VALUES($1,'الدوریا',$2,$3,$4,$5) ON CONFLICT(code) DO UPDATE SET
              name=EXCLUDED.name,description=EXCLUDED.description,danger=EXCLUDED.danger,min_level=EXCLUDED.min_level''',code,name,desc,danger,level)
            await c.execute('''INSERT INTO world_nodes(code,region_code,x,y,terrain,danger,generated,seed)
              VALUES($1,$1,$2,$3,$4,$5,FALSE,0) ON CONFLICT(code) DO NOTHING''',code,x,y,terrain,level)
        # Bidirectional authored routes; progression gates are enforced by the existing travel handler.
        routes=[('eldoria_doria','eldoria_whisper',6,1),('eldoria_doria','eldoria_watch',9,2),
                ('eldoria_whisper','eldoria_crystal',8,3),('eldoria_whisper','eldoria_moon',7,3),
                ('eldoria_watch','eldoria_sunken',12,5),('eldoria_crystal','eldoria_guardian',10,6),
                ('eldoria_moon','eldoria_sunken',11,5),('eldoria_sunken','eldoria_guardian',14,7)]
        for a,b,mins,lvl in routes:
            await c.execute('INSERT INTO world_routes(from_code,to_code,travel_minutes,min_level) VALUES($1,$2,$3,$4) ON CONFLICT DO NOTHING',a,b,mins,lvl)
            await c.execute('INSERT INTO world_routes(from_code,to_code,travel_minutes,min_level) VALUES($1,$2,$3,$4) ON CONFLICT DO NOTHING',b,a,mins,lvl)
        # Connect the legacy starting village to the authored Eldoria network.
        for a,b,mins,lvl in [('doria_village','eldoria_whisper',6,1),('doria_village','eldoria_watch',9,2),('doria_village','eldoria_doria',2,1)]:
            await c.execute('INSERT INTO world_routes(from_code,to_code,travel_minutes,min_level) VALUES($1,$2,$3,$4) ON CONFLICT DO NOTHING',a,b,mins,lvl)
            await c.execute('INSERT INTO world_routes(from_code,to_code,travel_minutes,min_level) VALUES($1,$2,$3,$4) ON CONFLICT DO NOTHING',b,a,mins,lvl)
        for code,name,region,role in NPCS:
            await c.execute('''INSERT INTO npc_agents(npc_code,display_name,home_region,current_region,role)
              VALUES($1,$2,$3,$3,$4) ON CONFLICT(npc_code) DO NOTHING''',code,name,region,role)
        await c.execute("UPDATE player_travel SET node_code='eldoria_doria' WHERE node_code='doria_village' AND travel_to IS NULL")

async def get_progress(c, uid):
    row=await c.fetchrow('SELECT chapter,flags FROM eldoria_progress WHERE telegram_id=$1',uid)
    if not row:
        await c.execute('INSERT INTO eldoria_progress(telegram_id) VALUES($1) ON CONFLICT DO NOTHING',uid)
        return 0, {}
    return row['chapter'], dict(row['flags'] or {})

async def set_flag(c, uid, key, value=True):
    await c.execute('''INSERT INTO eldoria_progress(telegram_id,flags) VALUES($1,jsonb_build_object($2,$3::boolean))
      ON CONFLICT(telegram_id) DO UPDATE SET flags=eldoria_progress.flags || jsonb_build_object($2,$3::boolean),updated_at=NOW()''',uid,key,value)
