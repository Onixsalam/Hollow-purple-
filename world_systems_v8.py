"""INFINITE WORLD V8 domain helpers. Database writes must be performed transactionally by the caller."""

ALLIANCE_STATUSES = {"pending", "active", "rejected", "ended"}
EVENT_STATUSES = {"scheduled", "active", "ended", "cancelled"}

def validate_alliance(guild_a_id, guild_b_id, requester_id, guild_a_leader_id, target_accepted=False):
    if guild_a_id == guild_b_id:
        return False, "یک گیلد نمی‌تواند با خودش متحد شود."
    if requester_id != guild_a_leader_id:
        return False, "فقط رهبر گیلد می‌تواند پیشنهاد اتحاد بدهد."
    if not target_accepted:
        return False, "اتحاد تا تأیید رهبر گیلد مقابل فعال نمی‌شود."
    return True, "اتحاد آماده ثبت است."

def validate_territory_claim(requester_id, leader_id, member_count, required_members=3, current_owner=None):
    if requester_id != leader_id:
        return False, "فقط رهبر گیلد می‌تواند درخواست قلمرو بدهد."
    if member_count < required_members:
        return False, f"حداقل {required_members} عضو برای درخواست لازم است."
    if current_owner is not None:
        return False, "این قلمرو در حال حاضر مالک دارد."
    return True, "شرایط اولیه درخواست قلمرو برقرار است؛ نتیجه نهایی باید با رویداد/نبرد تعیین شود."

def calculate_npc_trade(quantity, unit_price):
    if not isinstance(quantity, int) or not isinstance(unit_price, int) or quantity <= 0 or unit_price < 0:
        raise ValueError("تعداد باید عدد صحیح مثبت و قیمت عدد صحیح نامنفی باشد.")
    return quantity * unit_price

def event_active(status, starts_at, ends_at, now):
    return status == "active" and starts_at is not None and ends_at is not None and starts_at <= now < ends_at
