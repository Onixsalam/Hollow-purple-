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
            ALTER TABLE companions ADD COLUMN IF NOT EXISTS hp INT NOT NULL DEFAULT 30;
            ALTER TABLE companions ADD COLUMN IF NOT EXISTS max_hp INT NOT NULL DEFAULT 30;
            CREATE TABLE IF NOT EXISTS duel_turns(
              duel_id BIGINT PRIMARY KEY REFERENCES pvp_duels(id) ON DELETE CASCADE,
              turn_owner BIGINT NOT NULL, challenger_hp INT NOT NULL, target_hp INT NOT NULL,
              challenger_max_hp INT NOT NULL, target_max_hp INT NOT NULL, turn_no INT NOT NULL DEFAULT 1,
              updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW());
            ALTER TABLE duel_turns ADD COLUMN IF NOT EXISTS challenger_mp INT NOT NULL DEFAULT 50;
            ALTER TABLE duel_turns ADD COLUMN IF NOT EXISTS target_mp INT NOT NULL DEFAULT 50;
            ALTER TABLE duel_turns ADD COLUMN IF NOT EXISTS challenger_max_mp INT NOT NULL DEFAULT 50;
            ALTER TABLE duel_turns ADD COLUMN IF NOT EXISTS target_max_mp INT NOT NULL DEFAULT 50;
            ALTER TABLE duel_turns ADD COLUMN IF NOT EXISTS challenger_guard BOOLEAN NOT NULL DEFAULT FALSE;
            ALTER TABLE duel_turns ADD COLUMN IF NOT EXISTS target_guard BOOLEAN NOT NULL DEFAULT FALSE;
            CREATE TABLE IF NOT EXISTS npc_dialogue_log(
              id BIGSERIAL PRIMARY KEY, telegram_id BIGINT REFERENCES players ON DELETE CASCADE,
              npc_code TEXT NOT NULL, topic TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW());

            ALTER TABLE players ADD COLUMN IF NOT EXISTS skill_points INT NOT NULL DEFAULT 3;

            CREATE TABLE IF NOT EXISTS player_talents (telegram_id BIGINT PRIMARY KEY REFERENCES players(telegram_id) ON DELETE CASCADE, talent_name TEXT NOT NULL, rarity TEXT NOT NULL DEFAULT 'Rare', description TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW());

            CREATE TABLE IF NOT EXISTS player_skills (telegram_id BIGINT NOT NULL REFERENCES players(telegram_id) ON DELETE CASCADE, skill_code TEXT NOT NULL, skill_name TEXT NOT NULL, skill_type TEXT NOT NULL, description TEXT NOT NULL, learned_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), PRIMARY KEY(telegram_id, skill_code));

            CREATE TABLE IF NOT EXISTS player_awakening (telegram_id BIGINT PRIMARY KEY REFERENCES players(telegram_id) ON DELETE CASCADE, stage INT NOT NULL DEFAULT 0, awakened_at TIMESTAMPTZ);

            -- Tracks the exact latest story/combat message a player may reply to.
            CREATE TABLE IF NOT EXISTS story_reply_state (
              telegram_id BIGINT PRIMARY KEY REFERENCES players(telegram_id) ON DELETE CASCADE,
              prompt_message_id BIGINT NOT NULL,
              prompt_kind TEXT NOT NULL CHECK(prompt_kind IN ('story','combat')),
              prompt_key TEXT NOT NULL DEFAULT '',
              updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );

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
            CREATE TABLE IF NOT EXISTS world_boss_event(
              id SMALLINT PRIMARY KEY CHECK(id=1), boss_name TEXT NOT NULL,
              max_hp BIGINT NOT NULL, hp BIGINT NOT NULL,
              status TEXT NOT NULL DEFAULT 'active' CHECK(status IN ('active','defeated')),
              started_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), defeated_at TIMESTAMPTZ);
            CREATE TABLE IF NOT EXISTS world_boss_participants(
              event_id SMALLINT NOT NULL REFERENCES world_boss_event(id) ON DELETE CASCADE,
              telegram_id BIGINT NOT NULL REFERENCES players(telegram_id) ON DELETE CASCADE,
              total_damage BIGINT NOT NULL DEFAULT 0,
              attacked_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
              PRIMARY KEY(event_id,telegram_id));
            INSERT INTO world_boss_event(id,boss_name,max_hp,hp,status)
              VALUES(1,'نگهبان شکاف',50000,50000,'active') ON CONFLICT(id) DO NOTHING;
            CREATE TABLE IF NOT EXISTS guild_alliances (
              id BIGSERIAL PRIMARY KEY,
              guild_a BIGINT NOT NULL REFERENCES guilds(id) ON DELETE CASCADE,
              guild_b BIGINT NOT NULL REFERENCES guilds(id) ON DELETE CASCADE,
              invited_guild BIGINT REFERENCES guilds(id) ON DELETE CASCADE,
              status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','active','rejected','ended')),
              created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
              CHECK(guild_a <> guild_b), UNIQUE(guild_a,guild_b)
            );
            ALTER TABLE guild_alliances ADD COLUMN IF NOT EXISTS invited_guild BIGINT REFERENCES guilds(id) ON DELETE CASCADE;
            CREATE TABLE IF NOT EXISTS world_territories (
              territory_code TEXT PRIMARY KEY, territory_name TEXT NOT NULL,
              owner_guild_id BIGINT REFERENCES guilds(id) ON DELETE SET NULL,
              level INT NOT NULL DEFAULT 1 CHECK(level > 0), treasury BIGINT NOT NULL DEFAULT 0,
              updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            CREATE TABLE IF NOT EXISTS npc_market_listings (
              id BIGSERIAL PRIMARY KEY, item_code TEXT NOT NULL, item_name TEXT NOT NULL,
              quantity INT NOT NULL CHECK(quantity > 0), unit_price BIGINT NOT NULL CHECK(unit_price >= 0),
              active BOOLEAN NOT NULL DEFAULT TRUE, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            CREATE TABLE IF NOT EXISTS npc_market_trades (
              id BIGSERIAL PRIMARY KEY, telegram_id BIGINT NOT NULL REFERENCES players(telegram_id) ON DELETE CASCADE,
              listing_id BIGINT REFERENCES npc_market_listings(id) ON DELETE SET NULL,
              item_code TEXT NOT NULL, quantity INT NOT NULL CHECK(quantity > 0), total_price BIGINT NOT NULL CHECK(total_price >= 0),
              created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            CREATE TABLE IF NOT EXISTS world_events (
              id BIGSERIAL PRIMARY KEY, event_code TEXT NOT NULL, title TEXT NOT NULL,
              description TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'scheduled' CHECK(status IN ('scheduled','active','ended','cancelled')),
              starts_at TIMESTAMPTZ, ends_at TIMESTAMPTZ, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            CREATE TABLE IF NOT EXISTS territory_actions (
              id BIGSERIAL PRIMARY KEY, territory_code TEXT NOT NULL REFERENCES world_territories(territory_code) ON DELETE CASCADE,
              guild_id BIGINT NOT NULL REFERENCES guilds(id) ON DELETE CASCADE,
              action TEXT NOT NULL, actor_id BIGINT REFERENCES players(telegram_id) ON DELETE SET NULL,
              created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
            );
            CREATE TABLE IF NOT EXISTS player_dynamic_quests (
              telegram_id BIGINT NOT NULL REFERENCES players(telegram_id) ON DELETE CASCADE,
              quest_code TEXT NOT NULL, quest_name TEXT NOT NULL, description TEXT NOT NULL,
              objective TEXT NOT NULL, goal INT NOT NULL CHECK(goal > 0), progress INT NOT NULL DEFAULT 0,
              reward_gold INT NOT NULL DEFAULT 0, reward_exp INT NOT NULL DEFAULT 0,
              status TEXT NOT NULL DEFAULT 'offered' CHECK(status IN ('offered','active','completed','claimed','expired')),
              offer_date DATE NOT NULL DEFAULT CURRENT_DATE, accepted_at TIMESTAMPTZ, completed_at TIMESTAMPTZ,
              PRIMARY KEY(telegram_id,quest_code,offer_date)
            );
            CREATE TABLE IF NOT EXISTS npc_chat_history(
              id BIGSERIAL PRIMARY KEY, telegram_id BIGINT NOT NULL REFERENCES players ON DELETE CASCADE,
              npc_code TEXT NOT NULL, speaker TEXT NOT NULL, message TEXT NOT NULL, created_at TIMESTAMPTZ DEFAULT NOW());
            CREATE INDEX IF NOT EXISTS idx_npc_chat_user ON npc_chat_history(telegram_id,npc_code,id DESC);
            CREATE TABLE IF NOT EXISTS npc_group_settings(
              chat_id BIGINT PRIMARY KEY, enabled BOOLEAN NOT NULL DEFAULT FALSE,
              interval_minutes INT NOT NULL DEFAULT 10 CHECK(interval_minutes BETWEEN 1 AND 40),
              next_post_at TIMESTAMPTZ DEFAULT NOW());
            CREATE TABLE IF NOT EXISTS npc_group_log(
              id BIGSERIAL PRIMARY KEY, chat_id BIGINT NOT NULL, message TEXT NOT NULL, created_at TIMESTAMPTZ DEFAULT NOW());
            CREATE TABLE IF NOT EXISTS npc_market_stock(
              item_code TEXT PRIMARY KEY, item_name TEXT NOT NULL, stock INT NOT NULL CHECK(stock>=0),
              base_price INT NOT NULL CHECK(base_price>0), updated_at TIMESTAMPTZ DEFAULT NOW());
            INSERT INTO npc_market_stock(item_code,item_name,stock,base_price) VALUES
              ('herb','گیاه دارویی',200,8),('ore','سنگ معدن',150,15),('potion','معجون کوچک',80,35),('wood','چوب',180,6)
              ON CONFLICT(item_code) DO NOTHING;
            CREATE TABLE IF NOT EXISTS guild_territory_battles(
              id BIGSERIAL PRIMARY KEY, territory_code TEXT NOT NULL, attacker_guild BIGINT NOT NULL REFERENCES guilds ON DELETE CASCADE,
              defender_guild BIGINT REFERENCES guilds ON DELETE SET NULL, attacker_score INT NOT NULL DEFAULT 0,
              defender_score INT NOT NULL DEFAULT 0, status TEXT NOT NULL DEFAULT 'active', ends_at TIMESTAMPTZ NOT NULL,
              created_at TIMESTAMPTZ DEFAULT NOW());
            INSERT INTO world_territories(territory_code,territory_name) VALUES
              ('doria_frontier','مرزهای دوریا'),('ember_forge','دژ آهن‌فام'),('frost_harbor','بندر یخ‌بندان'),
              ('verdant_grove','بیشه سبزینه'),('dusk_ruins','ویرانه‌های شفق'),('sky_isles','جزایر آسمان'),
              ('hollow_depths','ژرفای خاموش'),('dragon_crown','تاج اژدها') ON CONFLICT(territory_code) DO NOTHING;
            CREATE INDEX IF NOT EXISTS idx_players_level ON players(level DESC, exp DESC);
            CREATE INDEX IF NOT EXISTS idx_player_quests_status ON player_dynamic_quests(telegram_id,status,offer_date);
            CREATE INDEX IF NOT EXISTS idx_regions_continent ON world_regions(continent,min_level);
            ALTER TABLE guild_wars ADD COLUMN IF NOT EXISTS challenger_score INT NOT NULL DEFAULT 0;
            ALTER TABLE guild_wars ADD COLUMN IF NOT EXISTS target_score INT NOT NULL DEFAULT 0;
            ALTER TABLE guild_wars ADD COLUMN IF NOT EXISTS ends_at TIMESTAMPTZ;
            CREATE TABLE IF NOT EXISTS guild_war_actions(
              war_id BIGINT NOT NULL REFERENCES guild_wars(id) ON DELETE CASCADE,
              telegram_id BIGINT NOT NULL REFERENCES players(telegram_id) ON DELETE CASCADE,
              last_action TIMESTAMPTZ NOT NULL DEFAULT NOW(),
              PRIMARY KEY(war_id,telegram_id));
            CREATE TABLE IF NOT EXISTS territory_battle_actions(
              battle_id BIGINT NOT NULL REFERENCES guild_territory_battles(id) ON DELETE CASCADE,
              telegram_id BIGINT NOT NULL REFERENCES players(telegram_id) ON DELETE CASCADE,
              last_action TIMESTAMPTZ NOT NULL DEFAULT NOW(),
              PRIMARY KEY(battle_id,telegram_id));
            CREATE TABLE IF NOT EXISTS npc_economy_log(
              id BIGSERIAL PRIMARY KEY, seller_npc TEXT NOT NULL, buyer_npc TEXT NOT NULL,
              item_code TEXT NOT NULL, quantity INT NOT NULL, unit_price INT NOT NULL,
              created_at TIMESTAMPTZ NOT NULL DEFAULT NOW());
            CREATE TABLE IF NOT EXISTS npc_supplier_stock(
              npc_code TEXT NOT NULL, item_code TEXT NOT NULL REFERENCES npc_market_stock(item_code),
              stock INT NOT NULL DEFAULT 0 CHECK(stock>=0), PRIMARY KEY(npc_code,item_code));
            INSERT INTO npc_supplier_stock(npc_code,item_code,stock) VALUES
              ('farmer','herb',120),('miner','ore',90),('woodcutter','wood',150),('alchemist','potion',45)
              ON CONFLICT(npc_code,item_code) DO NOTHING;
            CREATE INDEX IF NOT EXISTS idx_guild_wars_active ON guild_wars(status,ends_at);
            CREATE INDEX IF NOT EXISTS idx_territory_battles_active ON guild_territory_battles(status,ends_at);
            CREATE INDEX IF NOT EXISTS idx_guild_members_user ON guild_members(telegram_id,guild_id);
            CREATE TABLE IF NOT EXISTS player_progression(telegram_id BIGINT PRIMARY KEY REFERENCES players(telegram_id) ON DELETE CASCADE, unspent_attribute_points INT NOT NULL DEFAULT 0 CHECK(unspent_attribute_points>=0));
            CREATE TABLE IF NOT EXISTS dungeon_parties(id BIGSERIAL PRIMARY KEY, leader_id BIGINT NOT NULL REFERENCES players(telegram_id) ON DELETE CASCADE, rank TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'forming' CHECK(status IN ('forming','started','finished','cancelled')), created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), started_at TIMESTAMPTZ, finished_at TIMESTAMPTZ);
            CREATE TABLE IF NOT EXISTS dungeon_party_members(party_id BIGINT NOT NULL REFERENCES dungeon_parties(id) ON DELETE CASCADE, telegram_id BIGINT NOT NULL REFERENCES players(telegram_id) ON DELETE CASCADE, joined_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), result TEXT, reward_gold INT NOT NULL DEFAULT 0, reward_exp INT NOT NULL DEFAULT 0, PRIMARY KEY(party_id,telegram_id));
            CREATE UNIQUE INDEX IF NOT EXISTS idx_one_forming_party_per_player ON dungeon_party_members(telegram_id) WHERE result IS NULL;
            ALTER TABLE dungeon_parties ADD COLUMN IF NOT EXISTS enemy_name TEXT NOT NULL DEFAULT 'نگهبان سیاه‌چال';
            ALTER TABLE dungeon_parties ADD COLUMN IF NOT EXISTS enemy_hp INT NOT NULL DEFAULT 0;
            ALTER TABLE dungeon_parties ADD COLUMN IF NOT EXISTS enemy_max_hp INT NOT NULL DEFAULT 0;
            ALTER TABLE dungeon_parties ADD COLUMN IF NOT EXISTS round_no INT NOT NULL DEFAULT 0;
            ALTER TABLE dungeon_parties ADD COLUMN IF NOT EXISTS turn_index INT NOT NULL DEFAULT 0;
            ALTER TABLE dungeon_parties ADD COLUMN IF NOT EXISTS battle_log TEXT NOT NULL DEFAULT '';
            ALTER TABLE dungeon_party_members ADD COLUMN IF NOT EXISTS current_hp INT NOT NULL DEFAULT 100;
            ALTER TABLE dungeon_party_members ADD COLUMN IF NOT EXISTS max_hp INT NOT NULL DEFAULT 100;
            ALTER TABLE dungeon_party_members ADD COLUMN IF NOT EXISTS guard_until_round INT NOT NULL DEFAULT 0;
            ALTER TABLE dungeon_party_members ADD COLUMN IF NOT EXISTS acted_round INT NOT NULL DEFAULT 0;
            CREATE TABLE IF NOT EXISTS npc_world_memory(
              id BIGSERIAL PRIMARY KEY, npc_a TEXT NOT NULL, npc_b TEXT NOT NULL, topic TEXT NOT NULL DEFAULT '',
              dialogue TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW());
            CREATE TABLE IF NOT EXISTS npc_daily_state(
              npc_code TEXT PRIMARY KEY, mood TEXT NOT NULL DEFAULT 'آرام', energy INT NOT NULL DEFAULT 100,
              activity TEXT NOT NULL DEFAULT 'کار روزانه', updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW());
            INSERT INTO npc_daily_state(npc_code) VALUES('farmer'),('librarian'),('merchant'),('guard'),('blacksmith'),('ranger'),('miner'),('woodcutter'),('alchemist') ON CONFLICT DO NOTHING;
            CREATE INDEX IF NOT EXISTS idx_party_active ON dungeon_parties(status,id);
            CREATE INDEX IF NOT EXISTS idx_npc_world_memory ON npc_world_memory(created_at DESC);
            CREATE TABLE IF NOT EXISTS companion_actions(id BIGSERIAL PRIMARY KEY, companion_id BIGINT NOT NULL REFERENCES companions(id) ON DELETE CASCADE, telegram_id BIGINT NOT NULL REFERENCES players(telegram_id) ON DELETE CASCADE, action TEXT NOT NULL, details TEXT NOT NULL DEFAULT '', created_at TIMESTAMPTZ NOT NULL DEFAULT NOW());
            CREATE INDEX IF NOT EXISTS idx_companions_owner ON companions(telegram_id,active,id);
            CREATE TABLE IF NOT EXISTS player_progression(
              telegram_id BIGINT PRIMARY KEY REFERENCES players(telegram_id) ON DELETE CASCADE,
              unspent_attribute_points INT NOT NULL DEFAULT 0 CHECK(unspent_attribute_points>=0));
            CREATE TABLE IF NOT EXISTS dungeon_parties(
              id BIGSERIAL PRIMARY KEY, leader_id BIGINT NOT NULL REFERENCES players(telegram_id) ON DELETE CASCADE,
              rank TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'forming' CHECK(status IN ('forming','started','finished','cancelled')),
              created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), started_at TIMESTAMPTZ, finished_at TIMESTAMPTZ);
            CREATE TABLE IF NOT EXISTS dungeon_party_members(
              party_id BIGINT NOT NULL REFERENCES dungeon_parties(id) ON DELETE CASCADE,
              telegram_id BIGINT NOT NULL REFERENCES players(telegram_id) ON DELETE CASCADE,
              joined_at TIMESTAMPTZ NOT NULL DEFAULT NOW(), result TEXT, reward_gold INT NOT NULL DEFAULT 0,
              reward_exp INT NOT NULL DEFAULT 0, PRIMARY KEY(party_id,telegram_id));
            CREATE UNIQUE INDEX IF NOT EXISTS idx_one_forming_party_per_player
              ON dungeon_party_members(telegram_id) WHERE result IS NULL;
            ALTER TABLE dungeon_parties ADD COLUMN IF NOT EXISTS enemy_name TEXT NOT NULL DEFAULT 'نگهبان سیاه‌چال';
            ALTER TABLE dungeon_parties ADD COLUMN IF NOT EXISTS enemy_hp INT NOT NULL DEFAULT 0;
            ALTER TABLE dungeon_parties ADD COLUMN IF NOT EXISTS enemy_max_hp INT NOT NULL DEFAULT 0;
            ALTER TABLE dungeon_parties ADD COLUMN IF NOT EXISTS round_no INT NOT NULL DEFAULT 0;
            ALTER TABLE dungeon_parties ADD COLUMN IF NOT EXISTS turn_index INT NOT NULL DEFAULT 0;
            ALTER TABLE dungeon_parties ADD COLUMN IF NOT EXISTS battle_log TEXT NOT NULL DEFAULT '';
            ALTER TABLE dungeon_party_members ADD COLUMN IF NOT EXISTS current_hp INT NOT NULL DEFAULT 100;
            ALTER TABLE dungeon_party_members ADD COLUMN IF NOT EXISTS max_hp INT NOT NULL DEFAULT 100;
            ALTER TABLE dungeon_party_members ADD COLUMN IF NOT EXISTS guard_until_round INT NOT NULL DEFAULT 0;
            ALTER TABLE dungeon_party_members ADD COLUMN IF NOT EXISTS acted_round INT NOT NULL DEFAULT 0;
            CREATE TABLE IF NOT EXISTS npc_world_memory(
              id BIGSERIAL PRIMARY KEY, npc_a TEXT NOT NULL, npc_b TEXT NOT NULL, topic TEXT NOT NULL DEFAULT '',
              dialogue TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW());
            CREATE TABLE IF NOT EXISTS npc_daily_state(
              npc_code TEXT PRIMARY KEY, mood TEXT NOT NULL DEFAULT 'آرام', energy INT NOT NULL DEFAULT 100,
              activity TEXT NOT NULL DEFAULT 'کار روزانه', updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW());
            INSERT INTO npc_daily_state(npc_code) VALUES('farmer'),('librarian'),('merchant'),('guard'),('blacksmith'),('ranger'),('miner'),('woodcutter'),('alchemist') ON CONFLICT DO NOTHING;
            CREATE INDEX IF NOT EXISTS idx_party_active ON dungeon_parties(status,id);
            CREATE INDEX IF NOT EXISTS idx_npc_world_memory ON npc_world_memory(created_at DESC);
            CREATE TABLE IF NOT EXISTS companion_actions(
              id BIGSERIAL PRIMARY KEY, companion_id BIGINT NOT NULL REFERENCES companions(id) ON DELETE CASCADE,
              telegram_id BIGINT NOT NULL REFERENCES players(telegram_id) ON DELETE CASCADE,
              action TEXT NOT NULL, details TEXT NOT NULL DEFAULT '', created_at TIMESTAMPTZ NOT NULL DEFAULT NOW());
            CREATE INDEX IF NOT EXISTS idx_companions_owner ON companions(telegram_id,active,id);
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
            v9_regions = [
             ('ember_ridge','آتش‌فام','تیغه اخگر','کوهستانی آتشفشانی با مسیرهای دشوار.','C',12),
             ('frost_harbor_v9','یخ‌بندان','بندر سپید شمالی','بندر یخ‌زده و مسیر تجاری شمال.','C',15),
             ('verdant_reach_v9','سبزینه','گستره سبز دوردست','دشت و جنگل پر از منابع طبیعی.','D',7),
             ('dusk_border_v9','شفق','مرز شفق دوردست','مرزی مه‌آلود در نور غروب.','B',22),
             ('sky_isles_v9','آسمان','جزایر آسمانی شرقی','جزایر شناور میان ابرها.','A',30),
             ('hollow_deep_v9','ژرفا','ژرفای خاموش','غارهای عمیق با راهروهای ناشناخته.','A',35),
             ('dragon_spine_v9','اژدها','ستون اژدهای کهن','کوهستانی باستانی و بسیار خطرناک.','S',45),
             ('origin_gate_v9','اژدها','دروازه نخستین','دروازه‌ای افسانه‌ای در مرز قاره اژدها.','EX',60)]
            for r in v9_regions: await c.execute('INSERT INTO world_regions VALUES($1,$2,$3,$4,$5,$6) ON CONFLICT DO NOTHING',*r)
            await c.execute("UPDATE world_regions SET continent='دوریا' WHERE continent IN ('الدوریا','الدوریا')")
            await c.execute("UPDATE world_regions SET continent='آتش‌فام' WHERE continent='آتش‌فام'")
            await c.execute("UPDATE world_regions SET continent='یخ‌بندان' WHERE continent='یخ‌بندان'")
            await c.execute("UPDATE world_regions SET continent='سبزینه' WHERE continent='سبزینه'")
            await c.execute("UPDATE world_regions SET continent='شفق' WHERE continent='شفق'")
            await c.execute("UPDATE world_regions SET continent='آسمان' WHERE continent='آسمان'")
            await c.execute("UPDATE world_regions SET continent='ژرفا' WHERE continent='ژرفا'")
            await c.execute("UPDATE world_regions SET continent='اژدها' WHERE continent IN ('اژدها','آغاز')")
            qs=[('first_steps','گام‌های نخست','سه بار در جهان اکتشاف کن.',3,60,40),('forest_patrol','گشت جنگل','دو موجود را در نبرد شکست بده.',2,100,80),('deep_explorer','جهان‌گرد','سه منطقه متفاوت کشف کن.',3,150,100)]
            for q in qs: await c.execute('INSERT INTO quests VALUES($1,$2,$3,$4,$5,$6) ON CONFLICT DO NOTHING',*q)
            await c.execute("""
            CREATE TABLE IF NOT EXISTS story_progress(
              telegram_id BIGINT PRIMARY KEY REFERENCES players(telegram_id) ON DELETE CASCADE,
              chapter INT NOT NULL DEFAULT 0, stage INT NOT NULL DEFAULT 0,
              flags JSONB NOT NULL DEFAULT '{}'::jsonb, updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW());
            CREATE TABLE IF NOT EXISTS story_decisions(
              id BIGSERIAL PRIMARY KEY, telegram_id BIGINT NOT NULL REFERENCES players(telegram_id) ON DELETE CASCADE,
              chapter INT NOT NULL DEFAULT 1, decision_key TEXT NOT NULL, choice TEXT NOT NULL,
              consequence TEXT NOT NULL DEFAULT '', created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
              UNIQUE(telegram_id, chapter, decision_key));
            CREATE INDEX IF NOT EXISTS idx_story_decisions_user ON story_decisions(telegram_id, chapter);
            CREATE TABLE IF NOT EXISTS story_encounters(
              telegram_id BIGINT PRIMARY KEY REFERENCES players(telegram_id) ON DELETE CASCADE,
              creature_code TEXT NOT NULL, creature_name TEXT NOT NULL, hp INT NOT NULL,
              max_hp INT NOT NULL, region_code TEXT NOT NULL, weakened BOOLEAN NOT NULL DEFAULT FALSE,
              created_at TIMESTAMPTZ NOT NULL DEFAULT NOW());
            CREATE TABLE IF NOT EXISTS story_npc_relationships(
              telegram_id BIGINT NOT NULL REFERENCES players(telegram_id) ON DELETE CASCADE,
              npc_code TEXT NOT NULL, affinity INT NOT NULL DEFAULT 0, last_topic TEXT NOT NULL DEFAULT '',
              PRIMARY KEY(telegram_id,npc_code));
            CREATE TABLE IF NOT EXISTS story_journal(
              id BIGSERIAL PRIMARY KEY, telegram_id BIGINT NOT NULL REFERENCES players(telegram_id) ON DELETE CASCADE,
              chapter INT NOT NULL, entry TEXT NOT NULL, created_at TIMESTAMPTZ NOT NULL DEFAULT NOW());
            CREATE INDEX IF NOT EXISTS idx_story_journal_user ON story_journal(telegram_id,id DESC);
            """)
    async def ensure_player(self, uid, username, first):
        async with self.pool.acquire() as c:
            await c.execute('INSERT INTO players(telegram_id,username,first_name) VALUES($1,$2,$3) ON CONFLICT(telegram_id) DO UPDATE SET username=$2,first_name=$3,updated_at=NOW()',uid,username,first)
    async def player(self,uid):
        async with self.pool.acquire() as c:
            r=await c.fetchrow('SELECT * FROM players WHERE telegram_id=$1',uid); return dict(r) if r else None
    async def create_character(self,uid,name,race,cls,talent_name,talent_rarity,talent_description):
        """Create exactly one character per account; row lock serializes competing callbacks."""
        async with self.pool.acquire() as c:
            async with c.transaction():
                player = await c.fetchrow('SELECT character_name FROM players WHERE telegram_id=$1 FOR UPDATE',uid)
                if not player:
                    return False
                if player['character_name']:
                    return False
                result = await c.execute("UPDATE players SET character_name=$2,race=$3,class_name=$4,updated_at=NOW() WHERE telegram_id=$1 AND character_name IS NULL",uid,name,race,cls)
                if result != 'UPDATE 1':
                    return False
                await c.execute("INSERT INTO player_world(telegram_id) VALUES($1) ON CONFLICT DO NOTHING",uid)
                await c.execute("INSERT INTO discoveries VALUES($1,'doria_village',NOW()) ON CONFLICT DO NOTHING",uid)
                for code,n in [('starter_gear','لباس مبتدی'),('herb','گیاه دارویی')]:
                    await c.execute('INSERT INTO inventory(telegram_id,item_code,item_name,quantity) VALUES($1,$2,$3,1) ON CONFLICT(telegram_id,item_code) DO NOTHING',uid,code,n)
                # Talent is committed atomically with the character and starter inventory.
                await c.execute('INSERT INTO player_talents(telegram_id,talent_name,rarity,description) VALUES($1,$2,$3,$4) ON CONFLICT(telegram_id) DO NOTHING',uid,talent_name,talent_rarity,talent_description)
                return True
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
                discovered = await c.fetchval('''INSERT INTO discoveries VALUES($1,$2,NOW())
                    ON CONFLICT DO NOTHING RETURNING TRUE''',uid,code)
                if discovered:
                    rows = await c.fetch('''SELECT quest_code,goal,progress,reward_gold,reward_exp,offer_date
                        FROM player_dynamic_quests WHERE telegram_id=$1 AND objective='discover'
                        AND status='active' AND offer_date=CURRENT_DATE FOR UPDATE''',uid)
                    for quest in rows:
                        new_progress = min(quest['goal'], quest['progress'] + 1)
                        completed = new_progress >= quest['goal']
                        await c.execute('''UPDATE player_dynamic_quests SET progress=$4,
                            status=$5,completed_at=CASE WHEN $5='completed' THEN NOW() ELSE completed_at END
                            WHERE telegram_id=$1 AND quest_code=$2 AND offer_date=$3''',
                            uid,quest['quest_code'],quest['offer_date'],new_progress,
                            'completed' if completed else 'active')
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
