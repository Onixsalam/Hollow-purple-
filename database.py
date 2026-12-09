import asyncpg
from config import DATABASE_URL

class Database:
    def __init__(self): self.pool = None
    async def connect(self):
        if not DATABASE_URL: raise RuntimeError("DATABASE_URL تنظیم نشده است؛ PostgreSQL را به Railway وصل کن.")
        self.pool = await asyncpg.create_pool(DATABASE_URL.replace("postgres://", "postgresql://", 1), min_size=1, max_size=10, command_timeout=30)
    async def close(self):
        if self.pool: await self.pool.close()
    async def initialize(self):
        async with self.pool.acquire() as c:
            await c.execute("""
            CREATE TABLE IF NOT EXISTS players(
              telegram_id BIGINT PRIMARY KEY, username TEXT NOT NULL DEFAULT '', first_name TEXT NOT NULL DEFAULT '',
              character_name TEXT, race TEXT, class_name TEXT, level INT NOT NULL DEFAULT 1, exp INT NOT NULL DEFAULT 0,
              next_exp INT NOT NULL DEFAULT 100, hp INT NOT NULL DEFAULT 100, max_hp INT NOT NULL DEFAULT 100,
              mp INT NOT NULL DEFAULT 50, max_mp INT NOT NULL DEFAULT 50, str_stat INT NOT NULL DEFAULT 5,
              agi INT NOT NULL DEFAULT 5, vit INT NOT NULL DEFAULT 5, int_stat INT NOT NULL DEFAULT 5,
              wis INT NOT NULL DEFAULT 5, luk INT NOT NULL DEFAULT 5, gold BIGINT NOT NULL DEFAULT 50,
              title TEXT, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW());
            ALTER TABLE players ADD COLUMN IF NOT EXISTS wis INT NOT NULL DEFAULT 5;
            ALTER TABLE players ADD COLUMN IF NOT EXISTS luk INT NOT NULL DEFAULT 5;
            CREATE TABLE IF NOT EXISTS inventory(id BIGSERIAL PRIMARY KEY, telegram_id BIGINT NOT NULL REFERENCES players ON DELETE CASCADE,
              item_code TEXT NOT NULL, item_name TEXT NOT NULL, quantity INT NOT NULL DEFAULT 1 CHECK(quantity>=0),
              UNIQUE(telegram_id,item_code));
            CREATE TABLE IF NOT EXISTS world_regions(code TEXT PRIMARY KEY, continent TEXT NOT NULL, name TEXT NOT NULL,
              description TEXT NOT NULL, danger TEXT NOT NULL, min_level INT NOT NULL DEFAULT 1);
            CREATE TABLE IF NOT EXISTS player_world(telegram_id BIGINT PRIMARY KEY REFERENCES players ON DELETE CASCADE,
              region_code TEXT NOT NULL DEFAULT 'doria_village' REFERENCES world_regions(code), updated_at TIMESTAMPTZ DEFAULT NOW());
            CREATE TABLE IF NOT EXISTS discoveries(telegram_id BIGINT REFERENCES players ON DELETE CASCADE, region_code TEXT REFERENCES world_regions(code),
              discovered_at TIMESTAMPTZ DEFAULT NOW(), PRIMARY KEY(telegram_id,region_code));
            CREATE TABLE IF NOT EXISTS quests(code TEXT PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL, goal INT NOT NULL, reward_gold INT NOT NULL, reward_exp INT NOT NULL);
            CREATE TABLE IF NOT EXISTS player_quests(telegram_id BIGINT REFERENCES players ON DELETE CASCADE, quest_code TEXT REFERENCES quests(code),
              progress INT NOT NULL DEFAULT 0, completed BOOLEAN NOT NULL DEFAULT FALSE, PRIMARY KEY(telegram_id,quest_code));
            CREATE TABLE IF NOT EXISTS companions(id BIGSERIAL PRIMARY KEY, telegram_id BIGINT REFERENCES players ON DELETE CASCADE,
              name TEXT NOT NULL, species TEXT NOT NULL, rank TEXT NOT NULL DEFAULT 'E', level INT NOT NULL DEFAULT 1, bond INT NOT NULL DEFAULT 10, active BOOLEAN NOT NULL DEFAULT TRUE);
            CREATE TABLE IF NOT EXISTS guilds(id BIGSERIAL PRIMARY KEY, name TEXT UNIQUE NOT NULL, leader_id BIGINT REFERENCES players, created_at TIMESTAMPTZ DEFAULT NOW());
            CREATE TABLE IF NOT EXISTS guild_members(guild_id BIGINT REFERENCES guilds ON DELETE CASCADE, telegram_id BIGINT REFERENCES players ON DELETE CASCADE,
              role TEXT NOT NULL DEFAULT 'member', joined_at TIMESTAMPTZ DEFAULT NOW(), PRIMARY KEY(guild_id,telegram_id));
            CREATE TABLE IF NOT EXISTS market_listings(id BIGSERIAL PRIMARY KEY, seller_id BIGINT REFERENCES players ON DELETE CASCADE,
              item_code TEXT NOT NULL, item_name TEXT NOT NULL, quantity INT NOT NULL CHECK(quantity>0), price BIGINT NOT NULL CHECK(price>0), created_at TIMESTAMPTZ DEFAULT NOW());
            CREATE TABLE IF NOT EXISTS audit_log(id BIGSERIAL PRIMARY KEY, actor_id BIGINT NOT NULL, action TEXT NOT NULL, details JSONB NOT NULL DEFAULT '{}'::jsonb, created_at TIMESTAMPTZ DEFAULT NOW());
            CREATE TABLE IF NOT EXISTS player_equipment(telegram_id BIGINT REFERENCES players ON DELETE CASCADE, slot TEXT NOT NULL, item_code TEXT NOT NULL, item_name TEXT NOT NULL, bonus INT NOT NULL DEFAULT 0, PRIMARY KEY(telegram_id,slot));
            CREATE TABLE IF NOT EXISTS dungeon_runs(id BIGSERIAL PRIMARY KEY, telegram_id BIGINT REFERENCES players ON DELETE CASCADE, rank TEXT NOT NULL, floor INT NOT NULL DEFAULT 1, status TEXT NOT NULL DEFAULT 'cleared', reward_gold INT NOT NULL DEFAULT 0, reward_exp INT NOT NULL DEFAULT 0, created_at TIMESTAMPTZ DEFAULT NOW());
            CREATE TABLE IF NOT EXISTS pvp_duels(id BIGSERIAL PRIMARY KEY, challenger_id BIGINT REFERENCES players ON DELETE CASCADE, target_id BIGINT REFERENCES players ON DELETE CASCADE, status TEXT NOT NULL DEFAULT 'pending', winner_id BIGINT, created_at TIMESTAMPTZ DEFAULT NOW());
            CREATE TABLE IF NOT EXISTS player_achievements(telegram_id BIGINT REFERENCES players ON DELETE CASCADE, code TEXT NOT NULL, unlocked_at TIMESTAMPTZ DEFAULT NOW(), PRIMARY KEY(telegram_id,code));
            CREATE TABLE IF NOT EXISTS player_jobs(telegram_id BIGINT REFERENCES players ON DELETE CASCADE, job_code TEXT NOT NULL, job_name TEXT NOT NULL, level INT NOT NULL DEFAULT 1, xp INT NOT NULL DEFAULT 0, PRIMARY KEY(telegram_id,job_code));
            CREATE TABLE IF NOT EXISTS player_houses(telegram_id BIGINT PRIMARY KEY REFERENCES players ON DELETE CASCADE, house_level INT NOT NULL DEFAULT 1, storage_bonus INT NOT NULL DEFAULT 10, farm_level INT NOT NULL DEFAULT 0, updated_at TIMESTAMPTZ DEFAULT NOW());
            CREATE TABLE IF NOT EXISTS npc_trade_log(id BIGSERIAL PRIMARY KEY, telegram_id BIGINT REFERENCES players ON DELETE CASCADE, action TEXT NOT NULL, item_code TEXT NOT NULL, quantity INT NOT NULL, gold_change INT NOT NULL, created_at TIMESTAMPTZ DEFAULT NOW());
            CREATE TABLE IF NOT EXISTS player_daily(telegram_id BIGINT PRIMARY KEY REFERENCES players ON DELETE CASCADE, last_claim DATE);
            ALTER TABLE market_listings ADD COLUMN IF NOT EXISTS status TEXT NOT NULL DEFAULT 'active';
            ALTER TABLE companions ADD COLUMN IF NOT EXISTS xp INT NOT NULL DEFAULT 0;
            ALTER TABLE companions ADD COLUMN IF NOT EXISTS evolution TEXT NOT NULL DEFAULT '';
            CREATE TABLE IF NOT EXISTS duel_turns(
              duel_id BIGINT PRIMARY KEY REFERENCES pvp_duels(id) ON DELETE CASCADE,
              turn_owner BIGINT NOT NULL, challenger_hp INT NOT NULL, target_hp INT NOT NULL,
              challenger_max_hp INT NOT NULL, target_max_hp INT NOT NULL, turn_no INT NOT NULL DEFAULT 1,
              updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW());
            CREATE TABLE IF NOT EXISTS npc_dialogue_log(
              id BIGSERIAL PRIMARY KEY, telegram_id BIGINT REFERENCES players ON DELETE CASCADE,
              npc_code TEXT NOT NULL, topic TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW());

            ALTER TABLE players ADD COLUMN IF NOT EXISTS pvp_wins INT NOT NULL DEFAULT 0;
            ALTER TABLE players ADD COLUMN IF NOT EXISTS pvp_losses INT NOT NULL DEFAULT 0;
            ALTER TABLE guilds ADD COLUMN IF NOT EXISTS rating INT NOT NULL DEFAULT 1000;
            ALTER TABLE guilds ADD COLUMN IF NOT EXISTS treasury BIGINT NOT NULL DEFAULT 0;
            CREATE TABLE IF NOT EXISTS guild_wars(
              id BIGSERIAL PRIMARY KEY,
              challenger_guild BIGINT NOT NULL REFERENCES guilds(id) ON DELETE CASCADE,
              target_guild BIGINT NOT NULL REFERENCES guilds(id) ON DELETE CASCADE,
              status TEXT NOT NULL DEFAULT 'pending',
              created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
              resolved_at TIMESTAMPTZ
            );
            CREATE TABLE IF NOT EXISTS npc_memory(
              telegram_id BIGINT NOT NULL REFERENCES players(telegram_id) ON DELETE CASCADE,
              npc_code TEXT NOT NULL,
              last_topic TEXT NOT NULL DEFAULT '',
              updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
              PRIMARY KEY(telegram_id,npc_code)
            );
            CREATE TABLE IF NOT EXISTS player_bounties(
              id BIGSERIAL PRIMARY KEY, creator_id BIGINT REFERENCES players ON DELETE CASCADE,
              target_id BIGINT REFERENCES players ON DELETE CASCADE, reward BIGINT NOT NULL CHECK(reward>0),
              status TEXT NOT NULL DEFAULT 'open', created_at TIMESTAMPTZ NOT NULL DEFAULT NOW());
            """)
            regions=[
             ('doria_village','الدوریا','دهکده مبتدیان','دهکده‌ای امن برای شروع ماجراجویی.','E',1),
             ('whisper_forest','الدوریا','جنگل نجواها','جنگلی پر از ردپای موجودات کوچک.','E',1),
             ('crystal_lake','الدوریا','دریاچه بلورین','ساحلی آرام با منابع معدنی.','D',3),
             ('ancient_ruins','الدوریا','ویرانه‌های کهن','ویرانه‌هایی با نگهبانان باستانی.','D',5),
             ('north_watch','الدوریا','دیده‌بانی شمالی','پایگاه مرزی ماجراجویان.','E',2),
             ('ash_valley','الدوریا','دره خاکستر','دره‌ای سخت و گرم.','C',12),
             ('moon_grove','الدوریا','بیشه مهتاب','بیشه‌ای با گیاهان کمیاب.','C',10),
             ('sunken_temple','الدوریا','معبد مدفون','معبد مهروموم‌شده.','B',20),
             ('ember_capital','آتش‌فام','پایتخت اخگر','شهری ساخته‌شده پیرامون آتش‌فشان خاموش.','D',8),
             ('frost_harbor','یخ‌بندان','بندر سپید','بندری در کرانه دریای یخ‌زده.','C',15),
             ('verdant_reach','سبزینه','گستره سبز','دشت‌ها و جنگل‌های پهناور.','D',7),
             ('dusk_border','شفق','مرز شفق','سرزمینی با نور همیشگی غروب.','B',22),
             ('sky_isles','آسمان','جزایر معلق','جزایری شناور بر فراز ابرها.','A',30),
             ('hollow_deep','ژرفا','ژرفای توخالی','غارستانی ناشناخته در زیر جهان.','A',35),
             ('dragon_spine','اژدها','ستون اژدها','رشته‌کوهی افسانه‌ای.','S',45),
             ('origin_gate','آغاز','دروازه آغاز','منطقه‌ای رازآلود در انتهای نقشه.','EX',60)]
            for r in regions: await c.execute('INSERT INTO world_regions VALUES($1,$2,$3,$4,$5,$6) ON CONFLICT DO NOTHING',*r)
            qs=[('first_steps','گام‌های نخست','سه بار در جهان اکتشاف کن.',3,60,40),('forest_patrol','گشت جنگل','دو موجود را در نبرد شکست بده.',2,100,80),('deep_explorer','جهان‌گرد','سه منطقه متفاوت کشف کن.',3,150,100)]
            for q in qs: await c.execute('INSERT INTO quests VALUES($1,$2,$3,$4,$5,$6) ON CONFLICT DO NOTHING',*q)
    async def ensure_player(self, uid, username, first):
        async with self.pool.acquire() as c:
            await c.execute('INSERT INTO players(telegram_id,username,first_name) VALUES($1,$2,$3) ON CONFLICT(telegram_id) DO UPDATE SET username=$2,first_name=$3,updated_at=NOW()',uid,username,first)
    async def player(self,uid):
        async with self.pool.acquire() as c:
            r=await c.fetchrow('SELECT * FROM players WHERE telegram_id=$1',uid); return dict(r) if r else None
    async def create_character(self,uid,name,race,cls):
        async with self.pool.acquire() as c:
            async with c.transaction():
                await c.execute("UPDATE players SET character_name=$2,race=$3,class_name=$4,updated_at=NOW() WHERE telegram_id=$1",uid,name,race,cls)
                await c.execute("INSERT INTO player_world(telegram_id) VALUES($1) ON CONFLICT DO NOTHING",uid)
                await c.execute("INSERT INTO discoveries VALUES($1,'doria_village',NOW()) ON CONFLICT DO NOTHING",uid)
                for code,n in [('starter_gear','لباس مبتدی'),('herb','گیاه دارویی')]:
                    await c.execute('INSERT INTO inventory(telegram_id,item_code,item_name,quantity) VALUES($1,$2,$3,1) ON CONFLICT(telegram_id,item_code) DO NOTHING',uid,code,n)
    async def inventory(self,uid):
        async with self.pool.acquire() as c: return [dict(x) for x in await c.fetch('SELECT item_code,item_name,quantity FROM inventory WHERE telegram_id=$1 AND quantity>0 ORDER BY item_name',uid)]
    async def world(self,uid):
        async with self.pool.acquire() as c:
            r=await c.fetchrow('SELECT w.region_code,r.*,p.level FROM player_world w JOIN world_regions r ON r.code=w.region_code JOIN players p ON p.telegram_id=w.telegram_id WHERE w.telegram_id=$1',uid); return dict(r) if r else None
    async def regions(self,uid):
        async with self.pool.acquire() as c: return [dict(x) for x in await c.fetch('SELECT r.*, (d.region_code IS NOT NULL) discovered FROM world_regions r LEFT JOIN discoveries d ON d.region_code=r.code AND d.telegram_id=$1 ORDER BY r.min_level,r.name',uid)]
    async def travel(self,uid,code):
        async with self.pool.acquire() as c:
            async with c.transaction():
                p=await c.fetchrow('SELECT level FROM players WHERE telegram_id=$1 FOR UPDATE',uid); r=await c.fetchrow('SELECT * FROM world_regions WHERE code=$1',code)
                if not r: return False,'مقصد پیدا نشد.'
                if p['level']<r['min_level']: return False,f"برای ورود به این منطقه سطح {r['min_level']} لازم است."
                await c.execute('UPDATE player_world SET region_code=$2,updated_at=NOW() WHERE telegram_id=$1',uid,code)
                await c.execute('INSERT INTO discoveries VALUES($1,$2,NOW()) ON CONFLICT DO NOTHING',uid,code)
                return True,dict(r)
    async def add_item(self,uid,code,name,qty=1):
        async with self.pool.acquire() as c: await c.execute('INSERT INTO inventory(telegram_id,item_code,item_name,quantity) VALUES($1,$2,$3,$4) ON CONFLICT(telegram_id,item_code) DO UPDATE SET quantity=inventory.quantity+EXCLUDED.quantity',uid,code,name,qty)
    async def event_progress(self,uid,quest_code,amount=1):
        async with self.pool.acquire() as c:
            async with c.transaction():
                q=await c.fetchrow('SELECT pq.progress,pq.completed,q.goal,q.reward_gold,q.reward_exp FROM player_quests pq JOIN quests q ON q.code=pq.quest_code WHERE pq.telegram_id=$1 AND q.code=$2 FOR UPDATE',uid,quest_code)
                if not q or q['completed']: return None
                progress=min(q['goal'],q['progress']+amount); done=progress>=q['goal']
                await c.execute('UPDATE player_quests SET progress=$3,completed=$4 WHERE telegram_id=$1 AND quest_code=$2',uid,quest_code,progress,done)
                if done:
                    await c.execute('UPDATE players SET gold=gold+$2,exp=exp+$3 WHERE telegram_id=$1',uid,q['reward_gold'],q['reward_exp'])
                return {'progress':progress,'goal':q['goal'],'completed':done,'gold':q['reward_gold'],'exp':q['reward_exp']}
