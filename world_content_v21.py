"""V21: phase-specific world-boss abilities and defensive player choices."""
import random
from world_content_v20 import *
from world_content_v20 import initialize_v20

PHASES = {
    0: {
        'name': 'بیداری',
        'moves': [
            ('چنگال شکافنده', 'physical', 0.85, 'باس با چنگالی سریع حمله کرد.'),
            ('غرش لرزاننده', 'stun', 0.65, 'غرش باس تعادل تو را به‌هم زد.'),
        ],
    },
    1: {
        'name': 'خشم',
        'moves': [
            ('موج آتش', 'fire', 1.15, 'موج آتش از میدان نبرد عبور کرد.'),
            ('باران سنگ سیاه', 'physical', 1.25, 'سنگ‌های سیاه از آسمان فرو ریختند.'),
        ],
    },
    2: {
        'name': 'آخرین ایستادگی',
        'moves': [
            ('مکیدن روح', 'drain', 1.35, 'باس بخشی از نیروی حیاتی تو را مکید.'),
            ('شکاف آخرالزمان', 'chaos', 1.55, 'شکافی ویرانگر در میدان نبرد گشوده شد.'),
        ],
    },
}

async def initialize_v21(pool):
    await initialize_v20(pool)
    async with pool.acquire() as c:
        await c.execute('''
          ALTER TABLE world_event_v18 ADD COLUMN IF NOT EXISTS boss_attack_count BIGINT NOT NULL DEFAULT 0;
          ALTER TABLE world_event_v18 ADD COLUMN IF NOT EXISTS boss_last_ability TEXT;
        ''')

async def event_attack(pool, uid, event_id, stance='attack'):
    if stance not in ('attack', 'guard'):
        return 'حالت معتبر نیست. از /eventattack ID یا /eventattack ID guard استفاده کن.'
    async with pool.acquire() as c:
      async with c.transaction():
        p = await c.fetchrow('SELECT * FROM players WHERE telegram_id=$1 FOR UPDATE', uid)
        if not p:
            return 'ابتدا شخصیت بساز.'
        e = await c.fetchrow("SELECT * FROM world_event_v18 WHERE id=$1 AND status='active' AND ends_at>NOW() FOR UPDATE", event_id)
        if not e:
            return 'این رویداد یا باس فعال نیست.'
        if not e['boss_name'] or e['boss_hp'] <= 0:
            return 'این رویداد باس رزمی فعال ندارد.'
        prev = await c.fetchrow('SELECT last_attack FROM world_event_participants_v18 WHERE event_id=$1 AND telegram_id=$2 FOR UPDATE', event_id, uid)
        now = await c.fetchval('SELECT NOW()')
        if prev and prev['last_attack'] and prev['last_attack'] > now - __import__('datetime').timedelta(seconds=30):
            return 'برای حرکت بعدی ۳۰ ثانیه صبر کن.'

        phase = min(2, max(0, int(e['boss_phase'])))
        boss_moves = PHASES[phase]['moves']
        ability_name, ability_kind, multiplier, ability_text = random.choice(boss_moves)
        power = max(5, p['str_stat']*3 + p['agi'] + p['int_stat']*2 + p['level']*2 + random.randint(0, 15))
        player_damage = max(5, int(power * (0.72 if stance == 'guard' else 1.0)))
        new_boss_hp = max(0, int(e['boss_hp']) - player_damage)
        new_phase = phase
        if new_boss_hp > 0 and e['boss_max_hp']:
            ratio = new_boss_hp / e['boss_max_hp']
            new_phase = 2 if ratio <= .30 else (1 if ratio <= .65 else 0)

        player_hp = int(p['hp'])
        player_mp = int(p['mp'])
        boss_damage = max(1, int((p['level']*2 + p['vit']*2 + 18) * multiplier) - p['vit']//3)
        if stance == 'guard':
            boss_damage = max(1, int(boss_damage * .42))
        if ability_kind == 'fire':
            player_mp = max(0, player_mp - max(2, p['level']//2))
        elif ability_kind == 'stun':
            # Stagger costs a little extra health but does not skip the player's next turn.
            boss_damage += max(1, p['level']//2)
        elif ability_kind == 'drain':
            player_mp = max(0, player_mp - max(3, p['level']))
            boss_damage += max(1, p['level'])
        elif ability_kind == 'chaos':
            boss_damage += random.randint(1, max(2, p['level']))
        player_hp = max(1, player_hp - boss_damage)
        await c.execute('UPDATE players SET hp=$2,mp=$3,updated_at=NOW() WHERE telegram_id=$1', uid, player_hp, player_mp)

        await c.execute('''INSERT INTO world_event_participants_v18(event_id,telegram_id,score,damage,last_attack)
          VALUES($1,$2,$3,$3,NOW()) ON CONFLICT(event_id,telegram_id) DO UPDATE
          SET score=world_event_participants_v18.score+EXCLUDED.score,
              damage=world_event_participants_v18.damage+EXCLUDED.damage,last_attack=NOW()''',
          event_id, uid, max(1, player_damage//10))

        if new_boss_hp <= 0:
            await c.execute("UPDATE world_event_v18 SET boss_hp=0,boss_phase=3,boss_attack_count=boss_attack_count+1,boss_last_ability=$2,status='ended',resolved_at=NOW(),boss_defeated_at=NOW(),total_score=total_score+$3 WHERE id=$1", event_id, ability_name, player_damage)
            return (f"🏆 {e['boss_name']} شکست خورد!\nضربه نهایی تو: {player_damage}\n"
                    f"❤️ جان تو: {player_hp} | 💧 مانا: {player_mp}\n"
                    "جایزه مشارکت را با /eventclaim دریافت کن.")

        phase_text = f"مرحله {PHASES[new_phase]['name']}"
        await c.execute('''UPDATE world_event_v18 SET boss_hp=$2,boss_phase=$3,
          boss_attack_count=boss_attack_count+1,boss_last_ability=$4,total_score=total_score+$5 WHERE id=$1''',
          event_id, new_boss_hp, new_phase, ability_name, player_damage)
        transition = '' if new_phase == phase else f"\n🔥 باس وارد مرحله تازه شد: {phase_text}!"
        stance_text = 'دفاع کردی و آسیب کمتری خوردی.' if stance == 'guard' else 'حمله مستقیم انجام دادی.'
        return (f"⚔️ {e['boss_name']}\n{stance_text}\nآسیب تو به باس: {player_damage}\n"
                f"❤️ HP باس: {new_boss_hp:,}/{e['boss_max_hp']:,}\n"
                f"👑 توانایی باس: {ability_name}\n{ability_text}\n"
                f"💥 آسیب دریافتی: {boss_damage}\n❤️ جان تو: {player_hp} | 💧 مانا: {player_mp}"
                f"\n🌋 {phase_text}{transition}")
