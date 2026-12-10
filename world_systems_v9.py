"""V9: deterministic daily quest offers and presentation helpers.
Game rewards and state changes remain server-side in PostgreSQL.
"""
from datetime import date
import hashlib

CONTINENTS = [
    ('doria', 'دوریا', 'قاره آغاز و ماجراجویان'),
    ('ember', 'آتش‌فام', 'قاره آتشفشان‌ها و آهنگران'),
    ('frost', 'یخ‌بندان', 'قاره یخچال‌ها و بندرهای شمالی'),
    ('verdant', 'سبزینه', 'قاره جنگل‌ها و دشت‌های زنده'),
    ('dusk', 'شفق', 'قاره غروب ابدی و ویرانه‌ها'),
    ('sky', 'آسمان', 'قاره جزایر شناور'),
    ('hollow', 'ژرفا', 'قاره غارهای زیرزمینی'),
    ('dragon', 'اژدها', 'قاره قلمروهای اژدهایی'),
]

QUEST_POOL = [
    ('scout_1', 'ردپای جهان', 'یک منطقه تازه را کشف کن.', 'discover', 1, 45, 35),
    ('scout_2', 'پیشاهنگ', 'دو منطقه تازه را کشف کن.', 'discover', 2, 90, 65),
    ('scout_3', 'نقشه‌نگار', 'سه منطقه تازه را کشف کن.', 'discover', 3, 135, 95),
    ('scout_4', 'جهان‌گرد', 'چهار منطقه تازه را کشف کن.', 'discover', 4, 180, 130),
]


def daily_offers(uid: int, today: date | None = None):
    """Stable per-player daily offers; no external AI or random reward authority."""
    today = today or date.today()
    seed = int(hashlib.sha256(f'{uid}:{today.isoformat()}'.encode()).hexdigest()[:8], 16)
    order = sorted(QUEST_POOL, key=lambda q: (seed ^ sum(map(ord, q[0]))) & 0xFFFFFFFF)
    return order[:2]


def format_card(player: dict, world: dict | None, companion: dict | None = None) -> str:
    region = world.get('name', 'نامشخص') if world else 'نامشخص'
    companion_line = (f"🐾 همراه: {companion['name']} | رتبه {companion['rank']} | سطح {companion['level']}"
                      if companion else '🐾 همراه فعال: ندارد')
    return (
        f"👤 {player.get('character_name') or 'ماجراجو'}\n"
        f"🧬 نژاد: {player.get('race') or '—'} | کلاس: {player.get('class_name') or '—'}\n"
        f"⭐ سطح: {player.get('level', 1)} | تجربه: {player.get('exp', 0)}/{player.get('next_exp', 100)}\n"
        f"❤️ HP: {player.get('hp', 0)}/{player.get('max_hp', 0)} | 💧 MP: {player.get('mp', 0)}/{player.get('max_mp', 0)}\n"
        f"💰 طلا: {player.get('gold', 0)}\n"
        f"📍 موقعیت: {region}\n{companion_line}"
    )
