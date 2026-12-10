"""Shared, transaction-safe player progression helpers for INFINITE WORLD V14."""

async def grant_exp(conn, telegram_id: int, amount: int):
    if amount < 0:
        raise ValueError('EXP cannot be negative')
    row = await conn.fetchrow('SELECT level,exp,next_exp,skill_points FROM players WHERE telegram_id=$1 FOR UPDATE', telegram_id)
    if not row:
        raise ValueError('player not found')
    level, exp, next_exp = int(row['level']), int(row['exp']) + amount, max(1, int(row['next_exp']))
    gained = 0
    while exp >= next_exp:
        exp -= next_exp
        level += 1
        gained += 1
        next_exp = 100 + (level - 1) * 50
    if gained:
        await conn.execute('''UPDATE players SET level=$2,exp=$3,next_exp=$4,
            skill_points=skill_points+$5, max_hp=max_hp+$5*10, hp=LEAST(max_hp+$5*10,hp+$5*10),
            max_mp=max_mp+$5*5, mp=LEAST(max_mp+$5*5,mp+$5*5)
            WHERE telegram_id=$1''', telegram_id, level, exp, next_exp, gained)
        # One free attribute point per level is stored separately for explicit allocation.
        await conn.execute('''INSERT INTO player_progression(telegram_id,unspent_attribute_points)
            VALUES($1,$2) ON CONFLICT(telegram_id) DO UPDATE SET
            unspent_attribute_points=player_progression.unspent_attribute_points+EXCLUDED.unspent_attribute_points''', telegram_id, gained * 3)
    else:
        await conn.execute('UPDATE players SET exp=$2,next_exp=$3 WHERE telegram_id=$1', telegram_id, exp, next_exp)
    return {'level': level, 'exp': exp, 'next_exp': next_exp, 'levels_gained': gained}
