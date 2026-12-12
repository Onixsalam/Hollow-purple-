import logging, random, datetime, asyncio
from pathlib import Path
from telegram import Update, InputMediaPhoto, InlineKeyboardButton as B, InlineKeyboardMarkup as K
from telegram.ext import Application,CommandHandler,CallbackQueryHandler,ContextTypes,MessageHandler,filters
from config import BOT_TOKEN,OWNER_ID
from database import Database
from world_systems_v9 import CONTINENTS, daily_offers, format_card
from ai_world import NPCS, npc_reply, gemini_text
from ai_living_world import CONTINENTS, initialize as initialize_living_world, generate_continent, continent_status, discover_location, player_locations, npc_chat, npc_list_for_player
from card_renderer import make_character_card, make_info_card
from pet_renderer import make_pet_training_card
from map_renderer import make_world_map
from progression_v14 import grant_exp
from world_engine_v16 import initialize_v16, npc_autonomy_worker
from world_engine_v17 import initialize_v17, travel as world_travel, where as world_where
from world_content_v18 import initialize_v18
from world_content_v20 import hunt as world_hunt, bestiary as world_bestiary, daily_contract, accept_contract, craft as world_craft, prices as world_prices, event_worker, active_events, claim_contract, join_event, event_status, claim_event, record_explore, record_trade
from world_content_v21 import initialize_v21, event_attack as world_event_attack
from world_content_v22 import initialize_v22, get_progress as eldoria_progress, set_flag as eldoria_set_flag, ELDORIA
from eldoria_v28 import initialize_v28, initialize_v29, handle as handle_eldoria_v28, NEW_PLACES

logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(name)s: %(message)s')
log=logging.getLogger('infinite_world'); db=Database()
RACES={'human':'انسان','demon':'شیطان‌زاد','elf':'الف','dragonkin':'اژدهازاد','vampire':'خون‌آشام','beastkin':'جانورزاد','angel':'فرشته','undead':'نامیرا','dwarf':'کوتوله','spirit':'روح'}
CLASSES={'mage':'جادوگر','warrior':'جنگجو','archer':'کماندار','assassin':'قاتل','healer':'درمانگر','summoner':'احضارگر'}

def kb(rows): return K([[B(t,callback_data=d) for t,d in row] for row in rows])
def home(): return kb([[('👤 پرونده شخصیت','profile'),('📊 وضعیت و آمار','status')],[('📖 داستان و دفترچه','story'),('🌍 ورود به جهان','world')],[('🗨️ گفتگو با NPC','npc'),('🐾 همراهان','pet')],[('🎒 کوله‌پشتی','bag'),('🛡️ تجهیزات','equipment')],[('⚔️ نبرد','fight'),('🌀 سیاه‌چال','dungeon')],[('✨ استعداد و مهارت','talent'),('🌟 بیداری','awakening')],[('🏰 گیلد','guild'),('🏪 بازار','market')],[('📜 مأموریت‌ها','quests'),('🗺️ اطلس جهان','world:atlas')],[('🏡 خانه','house'),('🧑‍🌾 مشاغل','jobs')],[('🏆 دستاوردها','achievements'),('🎁 جایزه روزانه','daily')],[('🧑‍🤝‍🧑 بازار بازیکنان','player_market')],[('⚙️ تنظیمات','settings')]])
def back(dest='home'): return kb([[('⬅️ بازگشت',dest)]])
def duel_actions(duel_id):
    return kb([[('⚔️ حمله عادی',f'duel:attack:{duel_id}'),('✨ مهارت‌ها',f'duel:skills:{duel_id}')],[('🛡️ دفاع',f'duel:guard:{duel_id}'),('📊 وضعیت',f'duel:status:{duel_id}')]])
async def say(q,text,markup=None):
    """Edit the current panel; never spam a new message from inline navigation."""
    try:
        if markup and any((getattr(btn,'callback_data','') or '').startswith('story:encounter:') for row in markup.inline_keyboard for btn in row):
            async with db.pool.acquire() as con:
                await con.execute("INSERT INTO story_reply_state(telegram_id,prompt_message_id,prompt_kind,prompt_key) VALUES($1,$2,'combat','active_encounter') ON CONFLICT(telegram_id) DO UPDATE SET prompt_message_id=$2,prompt_kind='combat',prompt_key='active_encounter',updated_at=NOW()",q.from_user.id,q.message.message_id)
    except Exception as exc: log.warning('Could not save combat reply target: %s',exc)
    try: await q.answer()
    except Exception: pass
    try:
        if getattr(q.message,'photo',None): await q.edit_message_caption(caption=text,reply_markup=markup)
        else: await q.edit_message_text(text,reply_markup=markup)
    except Exception as exc:
        if 'Message is not modified' not in str(exc): log.warning('Panel edit failed: %s',exc)

async def show_photo(q,path,caption,markup=None):
    """Only replace media on a photo panel; for text panels keep the same message."""
    try: await q.answer()
    except Exception: pass
    if not getattr(q.message,'photo',None): return await say(q,caption,markup)
    try:
        with open(path,'rb') as photo: await q.edit_message_media(media=InputMediaPhoto(media=photo,caption=caption),reply_markup=markup)
    except Exception as exc:
        if 'Message is not modified' not in str(exc): log.warning('Photo panel edit failed: %s',exc)
async def start(u,c):
    x=u.effective_user; await db.ensure_player(x.id,x.username or '',x.first_name or '')
    p=await db.player(x.id)
    if not p['character_name']:
        await u.message.reply_text('🌌 به INFINITE WORLD خوش آمدی!\n\nکلاس را انتخاب کن:',reply_markup=kb([[('🧙 جادوگر','newclass:mage'),('⚔️ جنگجو','newclass:warrior')],[('🏹 کماندار','newclass:archer'),('🗡️ قاتل','newclass:assassin')],[('💚 درمانگر','newclass:healer'),('🔮 احضارگر','newclass:summoner')]])); return
    root=make_info_card('INFINITE WORLD',['جهان زنده منتظر توست.','داستان، نبرد، جادو، همراهان و اکتشاف در یک پنل.'],'THE WORLD BEYOND LIMITS')
    with open(root,'rb') as photo: await u.message.reply_photo(photo=photo,caption=f"🌌 خوش برگشتی، {p['character_name']}!",reply_markup=home())

async def resetplayer_command(update, context):
    if update.effective_user.id != OWNER_ID:
        return await update.message.reply_text('⛔ فقط مالک ربات اجازه ریست بازیکن را دارد.')
    if not context.args or not context.args[0].isdigit():
        return await update.message.reply_text('روش استفاده: /resetplayer USER_ID\nنمونه: /resetplayer 123456789')
    target=int(context.args[0])
    exists=await db.pool.fetchval('SELECT 1 FROM players WHERE telegram_id=$1',target)
    if not exists: return await update.message.reply_text('بازیکنی با این شناسه پیدا نشد.')
    return await update.message.reply_text(f'⚠️ ریست کامل پیشرفت بازیکن {target}؟\nشخصیت، آیتم‌ها، همراهان، مأموریت‌ها و پیشرفت او پاک می‌شود. این کار قابل بازگشت نیست.',reply_markup=kb([[('✅ تأیید ریست','ownerreset:confirm:'+str(target)),('لغو','ownerreset:cancel')]]))

async def admin(u,c):
    if u.effective_user.id!=OWNER_ID: return await u.message.reply_text('⛔ دسترسی مجاز نیست.')
    async with db.pool.acquire() as con: count=await con.fetchval('SELECT COUNT(*) FROM players'); chars=await con.fetchval('SELECT COUNT(*) FROM players WHERE character_name IS NOT NULL')
    await u.message.reply_text(f'👑 پنل مالک\nکل کاربران: {count}\nشخصیت‌های ساخته‌شده: {chars}\nدیتابیس: متصل')
async def story_log_once(con,uid,entry,chapter=1):
    # Idempotent journal writes; chapter 1 is stored as chapter 1 (not 0).
    found=await con.fetchval('SELECT 1 FROM story_journal WHERE telegram_id=$1 AND chapter=$2 AND entry=$3 LIMIT 1',uid,chapter,entry)
    if not found: await con.execute('INSERT INTO story_journal(telegram_id,chapter,entry) VALUES($1,$2,$3)',uid,chapter,entry)

async def on_cb(u,c):
    q=u.callback_query; uid=q.from_user.id; d=q.data or ''

    if d.startswith('ownerreset:'):
        if uid != OWNER_ID: return await q.answer('فقط مالک اجازه دارد.',show_alert=True)
        if d=='ownerreset:cancel': return await say(q,'عملیات ریست لغو شد.',back('home'))
        if d.startswith('ownerreset:confirm:'):
            try: target=int(d.rsplit(':',1)[1])
            except ValueError: return await q.answer('شناسه نامعتبر است.',show_alert=True)
            async with db.pool.acquire() as con:
                async with con.transaction():
                    old=await con.fetchrow('SELECT telegram_id FROM players WHERE telegram_id=$1 FOR UPDATE',target)
                    if not old: return await q.answer('بازیکن پیدا نشد.',show_alert=True)
                    # Preserve Telegram identity. Transfer leadership BEFORE removing memberships.
                    # Guild hand-off: normalize all roles, then assign exactly one leader.
                    led=await con.fetch("SELECT id FROM guilds WHERE leader_id=$1 FOR UPDATE",target)
                    for g in led:
                        successor=await con.fetchrow("SELECT telegram_id FROM guild_members WHERE guild_id=$1 AND telegram_id<>$2 ORDER BY joined_at,telegram_id LIMIT 1",g['id'],target)
                        if successor:
                            await con.execute("UPDATE guild_members SET role='member' WHERE guild_id=$1",g['id'])
                            await con.execute("UPDATE guilds SET leader_id=$2 WHERE id=$1",g['id'],successor['telegram_id'])
                            await con.execute("UPDATE guild_members SET role='leader' WHERE guild_id=$1 AND telegram_id=$2",g['id'],successor['telegram_id'])
                        else:
                            await con.execute("DELETE FROM guilds WHERE id=$1",g['id'])
                    # Dungeon party hand-off also happens before deleting the player's membership.
                    parties=await con.fetch("SELECT id FROM dungeon_parties WHERE leader_id=$1 FOR UPDATE",target)
                    for party in parties:
                        successor=await con.fetchval("SELECT telegram_id FROM dungeon_party_members WHERE party_id=$1 AND telegram_id<>$2 ORDER BY joined_at,telegram_id LIMIT 1",party['id'],target)
                        if successor:
                            await con.execute("UPDATE dungeon_parties SET leader_id=$2 WHERE id=$1",party['id'],successor)
                        else:
                            await con.execute("DELETE FROM dungeon_parties WHERE id=$1",party['id'])
                    # Remove non-telegram_id ownership references explicitly.
                    await con.execute("DELETE FROM market_listings WHERE seller_id=$1",target)
                    await con.execute("DELETE FROM pvp_duels WHERE challenger_id=$1 OR target_id=$1 OR winner_id=$1",target)
                    await con.execute("DELETE FROM player_bounties WHERE creator_id=$1 OR target_id=$1",target)
                    # Remove the player from parties/guilds after leadership has been transferred.
                    await con.execute("DELETE FROM dungeon_party_members WHERE telegram_id=$1",target)
                    await con.execute("DELETE FROM guild_members WHERE telegram_id=$1",target)
                    # Discover player-scoped tables and delete child tables before their FK parents.
                    rows=await con.fetch("""
                        SELECT DISTINCT c.table_schema,c.table_name
                        FROM information_schema.columns c
                        JOIN information_schema.tables t ON t.table_schema=c.table_schema AND t.table_name=c.table_name
                        WHERE c.table_schema=current_schema() AND c.column_name='telegram_id'
                          AND c.table_name <> 'players' AND t.table_type='BASE TABLE'
                    """)
                    table_names={r['table_name'] for r in rows}
                    edges=await con.fetch("""
                        SELECT child.relname AS child,parent.relname AS parent
                        FROM pg_constraint fk
                        JOIN pg_class child ON child.oid=fk.conrelid
                        JOIN pg_namespace cn ON cn.oid=child.relnamespace
                        JOIN pg_class parent ON parent.oid=fk.confrelid
                        JOIN pg_namespace pn ON pn.oid=parent.relnamespace
                        WHERE fk.contype='f' AND cn.nspname=current_schema() AND pn.nspname=current_schema()
                    """)
                    # Topological ordering: referencing child tables are deleted before FK parents.
                    adjacency={t:set() for t in table_names}; indegree={t:0 for t in table_names}
                    for edge in edges:
                        child,parent=edge['child'],edge['parent']
                        if child in table_names and parent in table_names and child!=parent and parent not in adjacency[child]:
                            adjacency[child].add(parent); indegree[parent]+=1
                    ordered=[]; ready=sorted(t for t in table_names if indegree[t]==0)
                    while ready:
                        table=ready.pop(0); ordered.append(table)
                        for parent in sorted(adjacency[table]):
                            indegree[parent]-=1
                            if indegree[parent]==0: ready.append(parent); ready.sort()
                    ordered.extend(sorted(table_names-set(ordered)))
                    for table in ordered:
                        if table in {'guild_members','dungeon_party_members'}: continue
                        await con.execute(f'DELETE FROM \"{table}\" WHERE telegram_id=$1',target)
                    # Reset player-owned counters and progression without deleting the Telegram account.
                    await con.execute("UPDATE players SET character_name=NULL,race=NULL,class_name=NULL,level=1,exp=0,next_exp=100,hp=100,max_hp=100,mp=50,max_mp=50,str_stat=5,agi=5,vit=5,int_stat=5,wis=5,luk=5,gold=50,skill_points=3,pvp_wins=0,pvp_losses=0,is_dead=FALSE,death_count=0,title=NULL,updated_at=NOW() WHERE telegram_id=$1",target)
                    await con.execute("INSERT INTO player_progression(telegram_id,unspent_attribute_points) VALUES($1,0) ON CONFLICT(telegram_id) DO UPDATE SET unspent_attribute_points=0",target)
                    await con.execute("INSERT INTO player_world(telegram_id,region_code) VALUES($1,'doria_village') ON CONFLICT(telegram_id) DO UPDATE SET region_code='doria_village',updated_at=NOW()",target)
                    await con.execute("INSERT INTO audit_log(actor_id,action,details) VALUES($1,'reset_player',jsonb_build_object('target',$2::text))",uid,target)
            return await say(q,f'✅ پیشرفت بازیکن {target} ریست شد. حساب تلگرامی او حفظ شد و می‌تواند دوباره شخصیت بسازد.',back('home'))
    if d.startswith('gwar:'):
        _, action, raw_id = d.split(':', 2)
        war_id = int(raw_id)
        async with db.pool.acquire() as con:
            async with con.transaction():
                war = await con.fetchrow("SELECT * FROM guild_wars WHERE id=$1 FOR UPDATE", war_id)
                if not war or war["status"] != "pending":
                    return await q.answer("این دعوت دیگر فعال نیست.", show_alert=True)
                is_leader = await con.fetchval("""
                  SELECT 1 FROM guild_members
                  WHERE telegram_id=$1 AND guild_id=$2 AND role='leader'
                """, uid, war["target_guild"])
                if not is_leader:
                    return await q.answer("فقط رهبر گیلد مقصد می‌تواند پاسخ بدهد.", show_alert=True)
                new_status = "active" if action == "accept" else "declined"
                await con.execute(
                    "UPDATE guild_wars SET status=$2,resolved_at=CASE WHEN $2='declined' THEN NOW() ELSE NULL END, ends_at=CASE WHEN $2='active' THEN NOW()+INTERVAL '30 minutes' ELSE NULL END WHERE id=$1",
                    war_id, new_status
                )
        await q.answer("جنگ آغاز شد." if action == "accept" else "دعوت رد شد.")
        msg = (f"جنگ گیلدی شماره {war_id} آغاز شد و ۳۰ دقیقه فرصت دارید. اعضا با /guildwar attack {war_id} یا defend/support {war_id} نقش تاکتیکی می‌گیرند."
               if action == "accept" else "دعوت جنگ گیلدی رد شد.")
        return await say(q, "⚔️ " + msg, back())

    if d.startswith('newclass:'):
        cls=d.split(':',1)[1]
        if cls not in CLASSES: return await q.answer('کلاس نامعتبر است.',show_alert=True)
        c.user_data['newclass']=cls
        await say(q,'نژادت را انتخاب کن:',kb([[('انسان','newrace:human'),('شیطان‌زاد','newrace:demon')],[('الف','newrace:elf'),('اژدهازاد','newrace:dragonkin')],[('خون‌آشام','newrace:vampire'),('جانورزاد','newrace:beastkin')],[('فرشته','newrace:angel'),('نامیرا','newrace:undead')],[('⛏️ کوتوله','newrace:dwarf'),('🌫️ روح','newrace:spirit')]])); return
    if d.startswith('newrace:'):
        race=d.split(':',1)[1]; cls=c.user_data.get('newclass')
        if not cls or cls not in CLASSES: return await say(q,'فرایند ساخت شخصیت منقضی شد؛ /start را بزن.')
        if race not in RACES: return await q.answer('نژاد نامعتبر است.',show_alert=True)
        p=await db.player(uid)
        if not p: return await q.answer('پروفایل بازیکن پیدا نشد؛ دوباره /start را بزن.',show_alert=True)
        if p.get('character_name'):
            c.user_data.pop('newclass',None)
            return await say(q,'شخصیتت قبلاً ساخته شده است؛ برای جلوگیری از بازنویسی ناخواسته، ساخت دوباره متوقف شد.',home())
        name=(p['first_name'] or 'ماجراجو')[:30]
        talents={
          'جادوگر':('VOID SPARK','Rare','توان جادویی: افزایش آسیب جادویی در تمرین.'),
          'جنگجو':('IRON HEART','Rare','استقامت رزمی: افزایش آسیب ضربات نزدیک‌برد.'),
          'کماندار':('EAGLE SIGHT','Rare','دید دقیق: افزایش کارایی حملات دوربرد.'),
          'قاتل':('SHADOW TRACE','Rare','رد سایه: افزایش کارایی ضربات سریع.'),
          'درمانگر':('LIFE WEAVER','Rare','بافت زندگی: مهارت‌های پشتیبانی درمان بیشتری انجام می‌دهند.'),
          'احضارگر':('PACT CALLER','Rare','پیوند احضار: نیروی قراردادها در مهارت‌های احضار تقویت می‌شود.')
        }
        tname,trarity,tdesc=talents[CLASSES[cls]]
        created=await db.create_character(uid,name,RACES[race],CLASSES[cls],tname,trarity,tdesc)
        if not created:
            c.user_data.pop('newclass',None)
            return await say(q,'شخصیت قبلاً ساخته شده یا پروفایل پیدا نشد؛ ساخت دوباره متوقف شد.',home())
        c.user_data.pop('newclass',None)
        return await say(q,f'✅ شخصیت ساخته شد\nنام: {name}\nنژاد: {RACES[race]}\nکلاس: {CLASSES[cls]}\nاستعداد ذاتی: {tname}\nسطح: ۱',home())
    p=await db.player(uid)
    if not p or not p['character_name']: return await say(q,'ابتدا /start را بزن و شخصیت بساز.')

    # V5 progression: talents, learnable class skills, active skill use and awakening.
    if d == 'talent':
        talent_data = {
            'جادوگر': ('VOID SPARK', 'Rare', 'در نبرد تمرینی، آسیب جادویی پایه +۳.'),
            'جنگجو': ('IRON HEART', 'Rare', 'در نبرد تمرینی، آسیب پایه +۳.'),
            'کماندار': ('EAGLE SIGHT', 'Rare', 'در نبرد تمرینی، آسیب پایه +۳.'),
            'قاتل': ('SHADOW TRACE', 'Rare', 'در نبرد تمرینی، آسیب پایه +۳.'),
            'درمانگر': ('LIFE WEAVER', 'Rare', 'مهارت‌های درمانی ۵ واحد درمان بیشتر انجام می‌دهند.'),
            'احضارگر': ('PACT CALLER', 'Rare', 'مهارت‌های احضار ۳ واحد آسیب بیشتر وارد می‌کنند.')
        }
        talent_entry = talent_data.get(p['class_name'])
        if not talent_entry:
            return await say(q, 'کلاس شخصیتت معتبر نیست؛ برای بررسی اطلاعات با مالک ربات تماس بگیر.', back())
        name, rarity, desc = talent_entry
        async with db.pool.acquire() as con:
            await con.execute("""INSERT INTO player_talents(telegram_id,talent_name,rarity,description)
              VALUES($1,$2,$3,$4)
              ON CONFLICT(telegram_id) DO UPDATE SET talent_name=EXCLUDED.talent_name,rarity=EXCLUDED.rarity,description=EXCLUDED.description
              WHERE player_talents.talent_name IS DISTINCT FROM EXCLUDED.talent_name""", uid, name, rarity, desc)
            row = await con.fetchrow('SELECT talent_name,rarity,description FROM player_talents WHERE telegram_id=$1', uid)
        return await say(q, f"✨ استعداد ذاتی\nنام: {row['talent_name']}\nدرجه: {row['rarity']}\nاثر فعال: {row['description']}\n\nاستعداد ذاتی با کلاس فعلی هماهنگ است.", back())

    if d == 'skills':
        catalog = {
            'جادوگر': [('arcane_bolt','گلوله آرکانی','۸ مانا','ضربه جادویی قوی'),('mana_guard','سپر مانا','۸ مانا','بازیابی ۱۸ HP')],
            'جنگجو': [('heavy_strike','ضربه سنگین','۵ مانا','ضربه نزدیک‌برد قوی'),('guard_stance','حالت دفاعی','۵ مانا','بازیابی ۱۵ HP')],
            'کماندار': [('precise_shot','تیر دقیق','۶ مانا','ضربه دوربرد دقیق'),('quick_step','گام سریع','۴ مانا','ضربه سریع و بازیابی ۸ HP')],
            'قاتل': [('shadow_cut','برش سایه','۶ مانا','ضربه سریع'),('vanish','محو شدن','۵ مانا','ضربه و بازیابی ۱۰ HP')],
            'درمانگر': [('life_mend','ترمیم زندگی','۷ مانا','بازیابی ۲۵ HP'),('purifying_light','نور پالاینده','۹ مانا','بازیابی ۳۵ HP')],
            'احضارگر': [('spirit_bolt','گلوله روح','۷ مانا','ضربه احضاری'),('pact_guard','نگهبان پیمان','۸ مانا','بازیابی ۲۰ HP')]
        }
        entries = catalog.get(p['class_name'], catalog['جادوگر'])
        async with db.pool.acquire() as con:
            learned = await con.fetch('SELECT skill_code,skill_name,skill_type FROM player_skills WHERE telegram_id=$1 ORDER BY learned_at', uid)
            points = await con.fetchval('SELECT skill_points FROM players WHERE telegram_id=$1', uid)
        known = {x['skill_code'] for x in learned}
        buttons=[]
        lines=[f"📖 مهارت‌های کلاس {p['class_name']}\nامتیاز قابل خرج: {points}\nمهارت‌های یادگرفته‌شده: {len(known)}\n"]
        for code, name, cost, desc in entries:
            lines.append(f"• {name} — {cost}\n  {desc} {'✅ یادگرفته‌شده' if code in known else '🔒 نیازمند ۱ امتیاز'}")
            if code not in known:
                buttons.append([(f'یادگیری: {name}', f'skill:learn:{code}')])
            else:
                buttons.append([(f'استفاده: {name}', f'skill:use:{code}')])
        buttons += [[('⚔️ تمرین','fight')],[('⬅️ منو','home')]]
        return await say(q, '\n'.join(lines), kb(buttons))

    if d.startswith('skill:learn:'):
        if p.get('is_dead'):
            return await q.answer('شخصیتت از پا افتاده؛ ابتدا باید احیا شوی.',show_alert=True)
        code=d.split(':',2)[2]
        catalog = {
            'جادوگر': {'arcane_bolt':('گلوله آرکانی','magic','ضربه جادویی قوی'), 'mana_guard':('سپر مانا','support','بازیابی ۱۸ HP')},
            'جنگجو': {'heavy_strike':('ضربه سنگین','attack','ضربه نزدیک‌برد قوی'), 'guard_stance':('حالت دفاعی','support','بازیابی ۱۵ HP')},
            'کماندار': {'precise_shot':('تیر دقیق','attack','ضربه دوربرد دقیق'), 'quick_step':('گام سریع','support','ضربه سریع و بازیابی ۸ HP')},
            'قاتل': {'shadow_cut':('برش سایه','attack','ضربه سریع'), 'vanish':('محو شدن','support','ضربه و بازیابی ۱۰ HP')},
            'درمانگر': {'life_mend':('ترمیم زندگی','support','بازیابی ۲۵ HP'), 'purifying_light':('نور پالاینده','support','بازیابی ۳۵ HP')},
            'احضارگر': {'spirit_bolt':('گلوله روح','magic','ضربه احضاری'), 'pact_guard':('نگهبان پیمان','support','بازیابی ۲۰ HP')}
        }
        skill=catalog.get(p['class_name'],{}).get(code)
        if not skill: return await q.answer('این مهارت برای کلاس تو نیست.', show_alert=True)
        async with db.pool.acquire() as con:
            async with con.transaction():
                exists=await con.fetchval('SELECT 1 FROM player_skills WHERE telegram_id=$1 AND skill_code=$2',uid,code)
                if exists: return await q.answer('این مهارت را قبلاً یاد گرفته‌ای.',show_alert=True)
                points=await con.fetchval('SELECT skill_points FROM players WHERE telegram_id=$1 FOR UPDATE',uid)
                if points < 1: return await q.answer('امتیاز مهارت کافی نداری.',show_alert=True)
                await con.execute('UPDATE players SET skill_points=skill_points-1 WHERE telegram_id=$1',uid)
                await con.execute('INSERT INTO player_skills(telegram_id,skill_code,skill_name,skill_type,description) VALUES($1,$2,$3,$4,$5)',uid,code,*skill)
        return await say(q,f'✅ مهارت «{skill[0]}» یاد گرفته شد.\nحالا می‌توانی از صفحه مهارت‌ها یا هنگام تمرین از آن استفاده کنی.',back('skills'))

    if d.startswith('skill:use:'):
        if p.get('is_dead'):
            return await q.answer('شخصیتت از پا افتاده؛ ابتدا باید احیا شوی.',show_alert=True)
        code=d.split(':',2)[2]
        class_skills={
            'جادوگر':{'arcane_bolt','mana_guard'}, 'جنگجو':{'heavy_strike','guard_stance'},
            'کماندار':{'precise_shot','quick_step'}, 'قاتل':{'shadow_cut','vanish'},
            'درمانگر':{'life_mend','purifying_light'}, 'احضارگر':{'spirit_bolt','pact_guard'}
        }
        if code not in class_skills.get(p['class_name'],set()):
            return await q.answer('این مهارت با کلاس فعلی شخصیتت سازگار نیست.',show_alert=True)
        costs={'arcane_bolt':8,'mana_guard':8,'heavy_strike':5,'guard_stance':5,'precise_shot':6,'quick_step':4,'shadow_cut':6,'vanish':5,'life_mend':7,'purifying_light':9,'spirit_bolt':7,'pact_guard':8}
        heal={'mana_guard':18,'guard_stance':15,'quick_step':8,'vanish':10,'life_mend':25,'purifying_light':35,'pact_guard':20}
        base={'arcane_bolt':18,'heavy_strike':17,'precise_shot':16,'quick_step':13,'shadow_cut':19,'vanish':15,'mana_guard':0,'guard_stance':0,'life_mend':0,'purifying_light':0,'spirit_bolt':18,'pact_guard':0}
        async with db.pool.acquire() as con:
            async with con.transaction():
                known=await con.fetchval('SELECT 1 FROM player_skills WHERE telegram_id=$1 AND skill_code=$2',uid,code)
                if not known: return await q.answer('ابتدا این مهارت را یاد بگیر.',show_alert=True)
                cur=await con.fetchrow('SELECT hp,max_hp,mp FROM players WHERE telegram_id=$1 FOR UPDATE',uid)
                cost=costs[code]
                if cur['mp']<cost: return await q.answer(f'برای این مهارت {cost} مانا لازم است.',show_alert=True)
                newhp=min(cur['max_hp'],cur['hp']+heal.get(code,0)+(5 if p['class_name']=='درمانگر' and code in ('life_mend','purifying_light') else 0))
                newmp=cur['mp']-cost
                damage=0
                if base[code]:
                    stat=p['int_stat'] if code in ('arcane_bolt','spirit_bolt') else (p['agi'] if code in ('precise_shot','quick_step','shadow_cut','vanish') else p['str_stat'])
                    pact_bonus = 3 if p['class_name']=='احضارگر' and code=='spirit_bolt' else 0
                    damage=base[code]+stat+3+pact_bonus
                    awake=await con.fetchval('SELECT stage FROM player_awakening WHERE telegram_id=$1',uid) or 0
                    if awake: damage=int(damage*1.2)
                    enemy_hp=random.randint(20,35)
                    won=damage>=enemy_hp
                    if won:
                        await con.execute('UPDATE players SET hp=$2,mp=$3,gold=gold+12 WHERE telegram_id=$1',uid,newhp,newmp)
                        await grant_exp(con,uid,20)
                    else:
                        newhp=max(1,newhp-random.randint(2,7))
                        await con.execute('UPDATE players SET hp=$2,mp=$3 WHERE telegram_id=$1',uid,newhp,newmp)
                        await grant_exp(con,uid,8)
                else:
                    won=None
                    await con.execute('UPDATE players SET hp=$2,mp=$3 WHERE telegram_id=$1',uid,newhp,newmp)
        if won is True: result=f'🏆 مهارت با {damage} آسیب موفق شد؛ موجود تمرینی شکست خورد.\n+۱۲ طلا | +۲۰ تجربه'
        elif won is False: result=f'⚔️ مهارت {damage} آسیب وارد کرد، اما موجود تمرینی باقی ماند.\n+۸ تجربه'
        else: result=f'🛡️ مهارت پشتیبانی اجرا شد.\nHP اکنون: {newhp}/{cur["max_hp"]}'
        return await say(q, f'{result}\nمانای باقی‌مانده: {newmp}', kb([[('📖 مهارت‌ها','skills')],[('⚔️ تمرین','fight')],[('⬅️ منو','home')]]))

    if d == 'awakening':
        async with db.pool.acquire() as con:
            row=await con.fetchrow('SELECT level,gold FROM players WHERE telegram_id=$1',uid)
            cores=await con.fetchval("SELECT quantity FROM inventory WHERE telegram_id=$1 AND item_code='awakening_core'",uid) or 0
            aw=await con.fetchval('SELECT stage FROM player_awakening WHERE telegram_id=$1',uid) or 0
        if aw:
            return await say(q,f'🌟 بیداری فعال است\nمرحله: {aw}\nاثر: ۲۰٪ افزایش آسیب مهارت‌های تهاجمی در تمرین.',back())
        ready=row['level']>=10 and row['gold']>=100 and cores>=3
        text=f"🌟 بیداری نخست\nسطح: {row['level']}/10 {'✅' if row['level']>=10 else '❌'}\nطلا: {row['gold']}/100 {'✅' if row['gold']>=100 else '❌'}\nهسته بیداری: {cores}/3 {'✅' if cores>=3 else '❌'}"
        buttons=[[('🌟 فعال‌سازی بیداری','awakening:activate')]] if ready else []
        buttons.append([('⬅️ منو','home')])
        return await say(q,text,kb(buttons))

    if d == 'awakening:activate':
        async with db.pool.acquire() as con:
            async with con.transaction():
                row=await con.fetchrow('SELECT level,gold FROM players WHERE telegram_id=$1 FOR UPDATE',uid)
                core=await con.fetchrow("SELECT quantity FROM inventory WHERE telegram_id=$1 AND item_code='awakening_core' FOR UPDATE",uid)
                if row['level']<10 or row['gold']<100 or not core or core['quantity']<3:
                    return await q.answer('شرایط بیداری کامل نیست.',show_alert=True)
                await con.execute('UPDATE players SET gold=gold-100 WHERE telegram_id=$1',uid)
                await con.execute("UPDATE inventory SET quantity=quantity-3 WHERE telegram_id=$1 AND item_code='awakening_core'",uid)
                await con.execute('INSERT INTO player_awakening(telegram_id,stage,awakened_at) VALUES($1,1,NOW()) ON CONFLICT(telegram_id) DO UPDATE SET stage=1,awakened_at=NOW()',uid)
        return await say(q,'🌟 بیداری نخست فعال شد!\nاز این پس مهارت‌های تهاجمی در تمرین ۲۰٪ آسیب بیشتری دارند.',back())
    if d=='player_market':
        async with db.pool.acquire() as con:
            rows=await con.fetch("SELECT id,item_name,quantity,price,seller_id FROM market_listings WHERE status='active' AND seller_id<>$1 ORDER BY created_at DESC LIMIT 10",uid)
        buttons=[]; lines=['🧑‍🤝‍🧑 بازار بازیکنان','برای فروش آیتم از دستور /sell استفاده کن.','']
        for row in rows:
            seller=await db.player(row['seller_id'])
            lines.append(f"#{row['id']} | {row['item_name']} × {row['quantity']} | هر واحد {row['price']} طلا | فروشنده: {(seller or {}).get('character_name') or 'بازیکن'}")
            buttons.append([(f"خرید آگهی #{row['id']}",f"playerbuy:{row['id']}")])
        buttons.append([('🔄 تازه‌سازی','player_market'),('⬅️ منو','home')])
        return await say(q,'\n'.join(lines) if rows else '🏪 هنوز آگهی فعالی وجود ندارد.\nبرای فروش از /sell کد_آیتم تعداد قیمت استفاده کن.',kb(buttons))
    if d.startswith('playerbuy:'):
        listing_id=int(d.split(':',1)[1])
        async with db.pool.acquire() as con:
            async with con.transaction():
                row=await con.fetchrow("SELECT * FROM market_listings WHERE id=$1 AND status='active' FOR UPDATE",listing_id)
                if not row: return await q.answer('این آگهی دیگر فعال نیست.',show_alert=True)
                if row['seller_id']==uid: return await q.answer('نمی‌توانی آگهی خودت را بخری.',show_alert=True)
                buyer=await con.fetchrow('SELECT gold FROM players WHERE telegram_id=$1 FOR UPDATE',uid)
                total=row['price']*row['quantity']
                if buyer['gold']<total: return await q.answer(f'برای خرید {total} طلا لازم داری.',show_alert=True)
                await con.execute('UPDATE players SET gold=gold-$2 WHERE telegram_id=$1',uid,total)
                await con.execute('UPDATE players SET gold=gold+$2 WHERE telegram_id=$1',row['seller_id'],total)
                await con.execute("INSERT INTO inventory(telegram_id,item_code,item_name,quantity) VALUES($1,$2,$3,$4) ON CONFLICT(telegram_id,item_code) DO UPDATE SET quantity=inventory.quantity+EXCLUDED.quantity",uid,row['item_code'],row['item_name'],row['quantity'])
                await con.execute("UPDATE market_listings SET status='sold' WHERE id=$1",listing_id)
        return await say(q,f"✅ خرید انجام شد: {row['item_name']} × {row['quantity']}\nپرداخت: {total} طلا",back('player_market'))
    if d=='npc':
        c.user_data.pop('talking_npc',None)
        async with db.pool.acquire() as con:
            npc_rows=await con.fetch('SELECT npc_code,affinity FROM story_npc_relationships WHERE telegram_id=$1 ORDER BY affinity DESC LIMIT 10',uid)
        affinity={r['npc_code']:r['affinity'] for r in npc_rows}
        labels=[('elder','👴 پیرمرد مرموز'),('eldoria_elder','🧓 سامیار، پیر چاه'),('eldoria_ranger','🏹 رها، دیده‌بان'),('eldoria_smith','⚒️ وهان، آهنگر'),('eldoria_herbalist','🌿 میرا، گیاه‌شناس'),('eldoria_keeper','🗿 نگهبان بلورین'),('farmer','👨‍🌾 کشاورز'),('librarian','🧙 کتابدار'),('merchant','🛒 تاجر'),('guard','🛡️ نگهبان'),('ranger','🏹 محیط‌بان'),('blacksmith','⚒️ آهنگر'),('miner','⛏️ معدن‌کار'),('woodcutter','🪓 چوب‌بر'),('alchemist','⚗️ کیمیاگر')]
        lines=['هر ساکن شغل، خلق‌وخو و رابطه جداگانه‌ای با تو دارد. یکی را انتخاب کن؛ سپس پیام معمولی بفرست.']+[f'{name} | رابطه: {affinity.get(code,0)}' for code,name in labels]
        path=make_info_card('ساکنان جهان',lines,'LIVING WORLD / NPC ARCHIVE')
        buttons=[[(labels[i][1],'npc:'+labels[i][0]),(labels[i+1][1],'npc:'+labels[i+1][0])] for i in range(0,len(labels),2)]
        buttons += [[('📖 داستان و دفترچه','story')],[('⬅️ منو','home')]]
        await q.answer()
        with open(path,'rb') as photo: await q.message.reply_photo(photo=photo,caption='🗨️ با انتخاب هر ساکن، گفت‌وگوی آزاد آغاز می‌شود.',reply_markup=kb(buttons))
        return
    if d.startswith('npc:'):
        code=d.split(':',1)[1]
        if code not in NPCS: return await q.answer('این NPC در جهان شناخته نشده است.',show_alert=True)
        c.user_data['talking_npc']=code
        async with db.pool.acquire() as con:
            world=await con.fetchval('SELECT r.name FROM player_world w JOIN world_regions r ON r.code=w.region_code WHERE w.telegram_id=$1',uid) or 'نامشخص'
            rel=await con.fetchval('SELECT affinity FROM story_npc_relationships WHERE telegram_id=$1 AND npc_code=$2',uid,code) or 0
            hist=await con.fetch('SELECT speaker,message FROM npc_chat_history WHERE telegram_id=$1 AND npc_code=$2 ORDER BY id DESC LIMIT 3',uid,code)
        lines=[f"نام: {NPCS[code][0]}",f'ناحیه فعلی: {world}',f'رابطه: {rel}',NPCS[code][1],'پیام بعدی‌ات مستقیماً وارد گفتگو می‌شود. برای پایان /endtalk را بزن.']
        if hist: lines.append('آخرین حرف ثبت‌شده: '+str(hist[0]['message'])[:90])
        path=make_info_card(NPCS[code][0],lines,'NPC / PERSONAL ENCOUNTER')
        await q.answer()
        with open(path,'rb') as photo: await q.message.reply_photo(photo=photo,caption='💬 گفت‌وگو آغاز شد؛ حالا پیام خودت را بنویس.',reply_markup=kb([[('📖 دفترچه داستان','story')],[('👥 تغییر NPC','npc')],[('⏹ پایان گفتگو','endtalk')]]))
        return
    if d=='graphic_card':
        async with db.pool.acquire() as con:
            wr=await con.fetchrow("SELECT r.name FROM player_world w JOIN world_regions r ON r.code=w.region_code WHERE w.telegram_id=$1",uid)
            pet=await con.fetchrow('SELECT name,rank,level FROM companions WHERE telegram_id=$1 AND active=TRUE ORDER BY id DESC LIMIT 1',uid)
        path=make_character_card(p,dict(wr) if wr else None,dict(pet) if pet else None)
        with open(path,'rb') as photo: await q.message.reply_photo(photo=photo,caption='🌌 INFINITE WORLD — کارت گرافیکی شخصیت')
        return await q.answer('کارت ساخته شد.')
    if d=='npcmarket':
        async with db.pool.acquire() as con: rows=await con.fetch('SELECT item_code,item_name,stock,base_price FROM npc_market_stock ORDER BY item_code')
        lines=['🛒 بازار NPC — قیمت با کم‌شدن موجودی افزایش می‌یابد.']
        for r in rows: lines.append(f"{r['item_code']} — {r['item_name']} | موجودی {r['stock']} | قیمت پایه {r['base_price']} طلا")
        lines.append('خرید: /npcbuy item_code تعداد')
        return await say(q,'\n'.join(lines),back('npc'))
    if d.startswith('duel:accept:'):
        duel_id=int(d.rsplit(':',1)[1])
        async with db.pool.acquire() as con:
            async with con.transaction():
                duel=await con.fetchrow("SELECT * FROM pvp_duels WHERE id=$1 FOR UPDATE",duel_id)
                if not duel or duel['target_id']!=uid or duel['status']!='pending': return await q.answer('دعوت معتبر یا فعال نیست.',show_alert=True)
                a=await con.fetchrow('SELECT max_hp,max_mp FROM players WHERE telegram_id=$1',duel['challenger_id'])
                b=await con.fetchrow('SELECT max_hp,max_mp FROM players WHERE telegram_id=$1',duel['target_id'])
                await con.execute("UPDATE pvp_duels SET status='active' WHERE id=$1",duel_id)
                await con.execute('''INSERT INTO duel_turns(duel_id,turn_owner,challenger_hp,target_hp,challenger_max_hp,target_max_hp,challenger_mp,target_mp,challenger_max_mp,target_max_mp) VALUES($1,$2,$3,$4,$3,$4,$5,$6,$5,$6)''',duel_id,duel['challenger_id'],a['max_hp'],b['max_hp'],a['max_mp'],b['max_mp'])
        try: await c.bot.send_message(duel['challenger_id'],'⚔️ حریفت دعوت را پذیرفت! نوبت توست.',reply_markup=duel_actions(duel_id))
        except Exception: pass
        return await say(q,'⚔️ مبارزه آغاز شد. نوبت حریف است.',kb([[('وضعیت مبارزه',f'duel:status:{duel_id}')]]))
    if d.startswith('duel:decline:'):
        duel_id=int(d.rsplit(':',1)[1])
        async with db.pool.acquire() as con:
            await con.execute("UPDATE pvp_duels SET status='declined' WHERE id=$1 AND target_id=$2 AND status='pending'",duel_id,uid)
        return await say(q,'دعوت مبارزه رد شد.',back())
    if d.startswith('duel:status:'):
        duel_id=int(d.rsplit(':',1)[1])
        async with db.pool.acquire() as con:
            row=await con.fetchrow('SELECT d.*,t.* FROM pvp_duels d JOIN duel_turns t ON t.duel_id=d.id WHERE d.id=$1 AND (d.challenger_id=$2 OR d.target_id=$2)',duel_id,uid)
        if not row: return await q.answer('مبارزه پیدا نشد.',show_alert=True)
        return await say(q,f"⚔️ وضعیت مبارزه\nHP بازیکن اول: {row['challenger_hp']} | MP: {row['challenger_mp']}\nHP بازیکن دوم: {row['target_hp']} | MP: {row['target_mp']}\nنوبت: {row['turn_owner']}",duel_actions(duel_id) if row['turn_owner']==uid else back())
    if d.startswith('duel:skills:'):
        duel_id=int(d.rsplit(':',1)[1])
        async with db.pool.acquire() as con:
            duel=await con.fetchrow("SELECT d.status,t.turn_owner FROM pvp_duels d JOIN duel_turns t ON t.duel_id=d.id WHERE d.id=$1 AND (d.challenger_id=$2 OR d.target_id=$2)",duel_id,uid)
            if not duel or duel['status']!='active': return await q.answer('مبارزه فعال نیست.',show_alert=True)
            if duel['turn_owner']!=uid: return await q.answer('الان نوبت تو نیست.',show_alert=True)
            skills=await con.fetch('SELECT skill_code,skill_name FROM player_skills WHERE telegram_id=$1 ORDER BY learned_at',uid)
        buttons=[[(f'✨ {r["skill_name"]}',f'duel:skill:{duel_id}:{r["skill_code"]}')] for r in skills]
        buttons.append([('⬅️ بازگشت',f'duel:status:{duel_id}')])
        return await say(q,'✨ مهارت‌های یادگرفته‌شده؛ یک مهارت را برای این نوبت انتخاب کن:',kb(buttons))

    if d.startswith('duel:guard:'):
        duel_id=int(d.rsplit(':',1)[1]); notify=None
        async with db.pool.acquire() as con:
            async with con.transaction():
                row=await con.fetchrow("SELECT d.*,t.* FROM pvp_duels d JOIN duel_turns t ON t.duel_id=d.id WHERE d.id=$1 FOR UPDATE OF d,t",duel_id)
                if not row or row['status']!='active': return await q.answer('مبارزه فعال نیست.',show_alert=True)
                if row['turn_owner']!=uid: return await q.answer('الان نوبت تو نیست.',show_alert=True)
                if uid==row['challenger_id']:
                    await con.execute('UPDATE duel_turns SET challenger_guard=TRUE,turn_owner=$2,turn_no=turn_no+1 WHERE duel_id=$1',duel_id,row['target_id']); notify=row['target_id']
                else:
                    await con.execute('UPDATE duel_turns SET target_guard=TRUE,turn_owner=$2,turn_no=turn_no+1 WHERE duel_id=$1',duel_id,row['challenger_id']); notify=row['challenger_id']
        try: await c.bot.send_message(notify,'🛡️ حریف دفاع گرفته؛ آسیب حمله بعدی به او کمتر می‌شود.',reply_markup=duel_actions(duel_id))
        except Exception: pass
        return await say(q,'🛡️ دفاع فعال شد؛ نوبت حریف است.',back())

    if d.startswith('duel:skill:'):
        parts=d.split(':',3)
        if len(parts)!=4: return await q.answer('درخواست مهارت نامعتبر است.',show_alert=True)
        duel_id=int(parts[2]); code=parts[3]; notify=None; outcome=''
        defs={'arcane_bolt':(8,21,'attack','int_stat'),'mana_guard':(8,0,'heal','none'),'heavy_strike':(5,20,'attack','str_stat'),'guard_stance':(5,0,'heal','none'),'precise_shot':(6,19,'attack','agi'),'quick_step':(4,13,'attack_heal','agi'),'shadow_cut':(6,22,'attack','agi'),'vanish':(5,16,'attack_heal','agi')}
        if code not in defs: return await q.answer('مهارت ناشناخته است.',show_alert=True)
        cost,power,kind,statkey=defs[code]
        async with db.pool.acquire() as con:
            async with con.transaction():
                row=await con.fetchrow("SELECT d.*,t.* FROM pvp_duels d JOIN duel_turns t ON t.duel_id=d.id WHERE d.id=$1 FOR UPDATE OF d,t",duel_id)
                if not row or row['status']!='active': return await q.answer('مبارزه فعال نیست.',show_alert=True)
                if row['turn_owner']!=uid: return await q.answer('الان نوبت تو نیست.',show_alert=True)
                if not await con.fetchval('SELECT 1 FROM player_skills WHERE telegram_id=$1 AND skill_code=$2',uid,code): return await q.answer('این مهارت را یاد نگرفته‌ای.',show_alert=True)
                actor=await con.fetchrow('SELECT str_stat,agi,int_stat FROM players WHERE telegram_id=$1',uid)
                if uid==row['challenger_id']:
                    mymp=row['challenger_mp']; myhp=row['challenger_hp']; enemyhp=row['target_hp']; enemyguard=row['target_guard']; mymax=row['challenger_max_hp']; nextowner=row['target_id']; chmp=row['challenger_mp']; tmp=row['target_mp']; chguard=row['challenger_guard']; tguard=row['target_guard']
                else:
                    mymp=row['target_mp']; myhp=row['target_hp']; enemyhp=row['challenger_hp']; enemyguard=row['challenger_guard']; mymax=row['target_max_hp']; nextowner=row['challenger_id']; chmp=row['challenger_mp']; tmp=row['target_mp']; chguard=row['challenger_guard']; tguard=row['target_guard']
                if mymp<cost: return await q.answer(f'مانای کافی نداری؛ نیاز: {cost}.',show_alert=True)
                mymp-=cost; damage=0
                if kind in ('attack','attack_heal'):
                    damage=max(1,power+actor[statkey]+random.randint(0,4))
                    awake=await con.fetchval('SELECT stage FROM player_awakening WHERE telegram_id=$1',uid) or 0
                    if awake: damage=int(damage*1.2)
                    talent=await con.fetchval('SELECT talent_name FROM player_talents WHERE telegram_id=$1',uid)
                    expected={'VOID SPARK':'arcane_bolt','IRON HEART':'heavy_strike','EAGLE SIGHT':'precise_shot','SHADOW TRACE':'shadow_cut'}
                    if any(talent==t and code==sk for t,sk in expected.items()): damage+=2
                    if enemyguard: damage=max(1,int(damage*0.6))
                    enemyhp=max(0,enemyhp-damage)
                    if kind=='attack_heal': myhp=min(mymax,myhp+8)
                    if uid==row['challenger_id']: tguard=False
                    else: chguard=False
                else:
                    myhp=min(mymax,myhp+(18 if code=='mana_guard' else 15))
                if uid==row['challenger_id']: chp=myhp; thp=enemyhp; chmp=mymp; tguard=False if kind in ('attack','attack_heal') else tguard
                else: chp=enemyhp; thp=myhp; tmp=mymp; chguard=False if kind in ('attack','attack_heal') else chguard
                if chp<=0 or thp<=0:
                    winner=row['target_id'] if chp<=0 else row['challenger_id']; loser=row['challenger_id'] if winner==row['target_id'] else row['target_id']
                    await con.execute("UPDATE pvp_duels SET status='finished',winner_id=$2 WHERE id=$1",duel_id,winner)
                    await con.execute('UPDATE players SET gold=gold+25,pvp_wins=pvp_wins+1 WHERE telegram_id=$1',winner)
                    await grant_exp(con,winner,20)
                    await con.execute('UPDATE players SET pvp_losses=pvp_losses+1 WHERE telegram_id=$1',loser)
                    bounty_rows=await con.fetch("UPDATE player_bounties SET status='claimed' WHERE target_id=$1 AND status='open' RETURNING reward",loser)
                    bounty_total=sum(int(x['reward']) for x in bounty_rows)
                    if bounty_total:
                        await con.execute('UPDATE players SET gold=gold+$2 WHERE telegram_id=$1',winner,bounty_total)
                    notify=winner
                else: await con.execute('UPDATE duel_turns SET turn_owner=$2,turn_no=turn_no+1 WHERE duel_id=$1',duel_id,nextowner); notify=nextowner
                await con.execute('UPDATE duel_turns SET challenger_hp=$2,target_hp=$3,challenger_mp=$4,target_mp=$5,challenger_guard=$6,target_guard=$7,updated_at=NOW() WHERE duel_id=$1',duel_id,chp,thp,chmp,tmp,chguard,tguard)
                outcome=f'{damage} آسیب وارد شد.' if damage else f'HP تو به {myhp} رسید.'
        if chp<=0 or thp<=0:
            try: await c.bot.send_message(notify,'🏆 پیروزی در مبارزه! +۲۵ طلا و +۲۰ تجربه.')
            except Exception: pass
            return await say(q,'🏁 مبارزه تمام شد.',back())
        try: await c.bot.send_message(notify,f'⚔️ نوبت توست؛ {outcome}',reply_markup=duel_actions(duel_id))
        except Exception: pass
        return await say(q,f'✅ مهارت اجرا شد؛ {outcome}\nمانای باقی‌مانده: {mymp}',back())

    if d.startswith('duel:attack:'):
        duel_id=int(d.rsplit(':',1)[1]); notify=None
        async with db.pool.acquire() as con:
            async with con.transaction():
                row=await con.fetchrow("SELECT d.*,t.* FROM pvp_duels d JOIN duel_turns t ON t.duel_id=d.id WHERE d.id=$1 FOR UPDATE OF d,t",duel_id)
                if not row or row['status']!='active': return await q.answer('مبارزه فعال نیست.',show_alert=True)
                if row['turn_owner']!=uid: return await q.answer('الان نوبت تو نیست.',show_alert=True)
                from random import randint
                damage=randint(8,16)
                if uid==row['challenger_id']:
                    if row['target_guard']: damage=max(1,int(damage*0.6))
                    hp=max(0,row['target_hp']-damage); next_owner=row['target_id']; chp=row['challenger_hp']; thp=hp
                    await con.execute('UPDATE duel_turns SET target_guard=FALSE WHERE duel_id=$1',duel_id)
                else:
                    if row['challenger_guard']: damage=max(1,int(damage*0.6))
                    hp=max(0,row['challenger_hp']-damage); next_owner=row['challenger_id']; chp=hp; thp=row['target_hp']
                    await con.execute('UPDATE duel_turns SET challenger_guard=FALSE WHERE duel_id=$1',duel_id)
                if chp<=0 or thp<=0:
                    winner=row['target_id'] if chp<=0 else row['challenger_id']
                    await con.execute("UPDATE pvp_duels SET status='finished',winner_id=$2 WHERE id=$1",duel_id,winner)
                    await con.execute('UPDATE players SET gold=gold+25 WHERE telegram_id=$1',winner)
                    await grant_exp(con,winner,20)
                    loser=row['target_id'] if winner==row['challenger_id'] else row['challenger_id']
                    await con.execute('UPDATE players SET pvp_wins=pvp_wins+1 WHERE telegram_id=$1',winner)
                    await con.execute('UPDATE players SET pvp_losses=pvp_losses+1 WHERE telegram_id=$1',loser)
                    bounty_rows=await con.fetch("UPDATE player_bounties SET status='claimed' WHERE target_id=$1 AND status='open' RETURNING reward",loser)
                    bounty_total=sum(int(x['reward']) for x in bounty_rows)
                    if bounty_total:
                        await con.execute('UPDATE players SET gold=gold+$2 WHERE telegram_id=$1',winner,bounty_total)
                    await con.execute('UPDATE duel_turns SET challenger_hp=$2,target_hp=$3,updated_at=NOW() WHERE duel_id=$1',duel_id,chp,thp)
                    notify=winner
                else:
                    await con.execute('UPDATE duel_turns SET challenger_hp=$2,target_hp=$3,turn_owner=$4,turn_no=turn_no+1,updated_at=NOW() WHERE duel_id=$1',duel_id,chp,thp,next_owner)
                    notify=next_owner
        if row['status']=='active' and (chp<=0 or thp<=0):
            try: await c.bot.send_message(notify,'🏆 پیروزی در مبارزه! پاداش: ۲۵ طلا و ۲۰ تجربه.')
            except Exception: pass
            return await say(q,'🏁 مبارزه تمام شد!',back())
        try: await c.bot.send_message(notify,'⚔️ نوبت توست!',reply_markup=duel_actions(duel_id))
        except Exception: pass
        return await say(q,f'⚔️ ضربه وارد شد: {damage} آسیب. نوبت حریف است.',kb([[('وضعیت مبارزه',f'duel:status:{duel_id}')]]))
    if d=='fight:basic':
        enemy=random.randint(20,35)
        damage=max(1,p['str_stat']+random.randint(2,8))
        hp=max(1,p['hp']-random.randint(2,7))
        win=damage>=enemy
        async with db.pool.acquire() as con:
            async with con.transaction():
                await con.execute('UPDATE players SET hp=$2 WHERE telegram_id=$1',uid,hp)
                if win:
                    await con.execute('UPDATE players SET gold=gold+15 WHERE telegram_id=$1',uid)
                    await grant_exp(con,uid,25)
                else:
                    await grant_exp(con,uid,8)
        result='🏆 پیروزی با حمله عادی! +۲۵ تجربه | +۱۵ طلا' if win else '⚔️ موجود تمرینی باقی ماند. +۸ تجربه'
        return await say(q,f'{result}\nHP باقی‌مانده: {hp}',kb([[('⚔️ انتخاب حرکت','fight')],[('⬅️ منو','home')]]))

    if d=='pet:train':
        async with db.pool.acquire() as con:
            async with con.transaction():
                pet=await con.fetchrow('SELECT * FROM companions WHERE telegram_id=$1 AND active=TRUE ORDER BY id LIMIT 1 FOR UPDATE',uid)
                wallet=await con.fetchrow('SELECT gold FROM players WHERE telegram_id=$1 FOR UPDATE',uid)
                if not pet: return await q.answer('همراه فعالی نداری.',show_alert=True)
                if not wallet or wallet['gold']<20: return await q.answer('۲۰ طلا برای تمرین لازم است.',show_alert=True)
                await con.execute('UPDATE players SET gold=gold-20 WHERE telegram_id=$1',uid)
                new_xp=int(pet['xp'])+25
                new_level=int(pet['level'])
                while new_xp >= new_level*100:
                    new_xp -= new_level*100
                    new_level += 1
                await con.execute('UPDATE companions SET xp=$2,level=$3,bond=LEAST(100,bond+5),max_hp=GREATEST(max_hp,30+$3*5),hp=LEAST(GREATEST(max_hp,30+$3*5),hp+12) WHERE id=$1',pet['id'],new_xp,new_level)
                updated=await con.fetchrow('SELECT * FROM companions WHERE id=$1',pet['id'])
                remaining_gold=wallet['gold']-20
        # Choose artwork from the actual companion species, never from the
        # account owner or a hard-coded default. Unknown species get a card
        # rendered from their own species/name/stats instead of a wrong animal.
        asset_dir = Path(__file__).resolve().parent / 'assets'
        species_text = str(updated['species']).lower()
        if any(k in species_text for k in ('گرگ نجوا','whisper_wolf','گرگ')):
            image_path = asset_dir / 'whisper_wolf_training.png'
        elif any(k in species_text for k in ('سوسک ویرانه','ruin_beetle','سوسک')):
            image_path = asset_dir / 'ruin_beetle_training.png'
        elif any(k in species_text for k in ('اسلایم سبز','mist_slime','اسلایم')):
            image_path = asset_dir / 'slime_training_hogen.png'
        else:
            image_path = Path(make_pet_training_card(dict(updated), gold=remaining_gold))
        caption=(f"🏋️ تمرین همراه با موفقیت انجام شد!\n"
                 f"🐾 {updated['name']} — {updated['species']}\n"
                 f"⭐ سطح: {updated['level']} | رتبه: {updated['rank']}\n"
                 f"✨ تجربه: {updated['xp']} | صمیمیت: {updated['bond']}/100\n"
                 f"💰 هزینه: ۲۰ طلا | موجودی: {remaining_gold} طلا")
        training_panel = kb([
            [('🔄 تمرین دوباره (۲۰ طلا)', 'pet:train')],
            [('🐾 همراهان', 'pet')],
            [('⬅️ منو', 'home')]
        ])
        await q.answer('تمرین انجام شد!')
        with open(image_path, 'rb') as photo:
            media = InputMediaPhoto(media=photo, caption=caption)
            await q.message.edit_media(media=media, reply_markup=training_panel)
        return
    if d=='pet:evolve':
        async with db.pool.acquire() as con:
            async with con.transaction():
                pet=await con.fetchrow("SELECT * FROM companions WHERE telegram_id=$1 AND active=TRUE ORDER BY id LIMIT 1 FOR UPDATE",uid)
                core=await con.fetchrow("SELECT quantity FROM inventory WHERE telegram_id=$1 AND item_code='evolution_core' FOR UPDATE",uid)
                if not pet: return await q.answer('همراه فعالی نداری.',show_alert=True)
                path=[('E','D',10,60,1,'همراه درخشان'),('D','C',20,80,2,'همراه بلورین'),('C','B',30,85,3,'همراه کهن'),('B','A',40,90,4,'همراه اسطوره‌ای'),('A','S',50,95,5,'همراه افسانه‌ای'),('S','SS',60,98,6,'همراه سلطنتی'),('SS','EX',70,100,8,'همراه فراجهانی')]
                step=next((x for x in path if x[0]==pet['rank']),None)
                if not step: return await q.answer('این همراه به بالاترین رتبه رسیده است.',show_alert=True)
                old,newrank,level_req,bond_req,cost,evo_name=step
                if pet['level']<level_req or pet['bond']<bond_req or not core or core['quantity']<cost:
                    return await q.answer(f'شرایط تکامل {newrank}: سطح {level_req}، صمیمیت {bond_req} و {cost} هسته تکامل.',show_alert=True)
                await con.execute("UPDATE inventory SET quantity=quantity-$2 WHERE telegram_id=$1 AND item_code='evolution_core'",uid,cost)
                await con.execute('UPDATE companions SET rank=$2,evolution=$3 WHERE id=$1',pet['id'],newrank,evo_name)
                await con.execute("INSERT INTO companion_actions(companion_id,telegram_id,action,details) VALUES($1,$2,'evolved',$3)",pet['id'],uid,f'{old}->{newrank}')
                result=f'✨ همراهت از رتبه {old} به {newrank} تکامل یافت: {evo_name}!'
        return await say(q,result,back('pet'))

    if d=='endtalk': return await endtalk_callback(u,c)
    handled = await handle_eldoria_v28(q, uid, d, db, say, kb, make_info_card)
    if handled is not None: return handled
    if d=='home': return await say(q,'🌌 منوی INFINITE WORLD',home())
    if d=='profile':
        async with db.pool.acquire() as con:
            wr=await con.fetchrow("SELECT r.name FROM player_world w JOIN world_regions r ON r.code=w.region_code WHERE w.telegram_id=$1",uid)
            pet=await con.fetchrow('SELECT name,rank,level FROM companions WHERE telegram_id=$1 AND active=TRUE ORDER BY id DESC LIMIT 1',uid)
        path=make_character_card(p,dict(wr) if wr else None,dict(pet) if pet else None)
        with open(path,'rb') as photo: await q.message.reply_photo(photo=photo,caption='👤 پرونده ماجراجو',reply_markup=back())
        return await q.answer()
    if d=='status':
        rows=[f"سلامتی: {p['hp']}/{p['max_hp']}",f"مانا: {p['mp']}/{p['max_mp']}",f"تجربه: {p['exp']}/{p['next_exp']}",f"طلا: {p['gold']}",f"قدرت: {p['str_stat']} | چابکی: {p['agi']} | استقامت: {p['vit']}",f"هوش: {p['int_stat']} | خرد: {p['wis']} | شانس: {p['luk']}"]
        path=make_info_card('وضعیت و توانایی‌ها',rows,'PLAYER STATUS')
        with open(path,'rb') as photo: await q.message.reply_photo(photo=photo,caption='📊 وضعیت ثبت‌شده شخصیت',reply_markup=back())
        return await q.answer()
    if d=='bag':
        items=await db.inventory(uid); lines=[f"{i['item_name']} × {i['quantity']}" for i in items] or ['کوله‌پشتی خالی است.','با جست‌وجو، مأموریت و نبرد آیتم به دست بیاور.']
        have={i['item_code']:int(i['quantity']) for i in items}; buttons=[]
        if have.get('potion',0): buttons.append([('❤️ مصرف معجون سلامتی','item:use:potion')])
        if have.get('mana_potion',0): buttons.append([('🔷 مصرف معجون مانا','item:use:mana_potion')])
        buttons += [[('🏪 بازار','market')],[('⬅️ بازگشت','home')]]
        path=make_info_card('کوله‌پشتی',lines,'INVENTORY / PERSONAL STORAGE')
        await show_photo(q,path,caption='🎒 دارایی‌های همراهت',markup=kb(buttons))
        return
    if d=='eldoria:overview':
        async with db.pool.acquire() as con:
            chapter,flags=await eldoria_progress(con,uid)
            current=await con.fetchrow("SELECT w.name,w.code FROM player_travel t JOIN world_nodes n ON n.code=t.node_code JOIN world_regions w ON w.code=n.region_code WHERE t.telegram_id=$1",uid)
            found=await con.fetchval('SELECT COUNT(*) FROM eldoria_discoveries WHERE telegram_id=$1',uid) or 0
        rows=[f"موقعیت: {current['name'] if current else 'دهکده دوریا'}",f'فصل‌های ثبت‌شده: {chapter+1}',f'مکان‌های کشف‌شده: {found}/۱۳', 'الدوریا فقط نقطه شروع نیست؛ سرنخ‌ها، رابطه‌ها و انتخاب‌ها مسیرهای تازه‌ای باز می‌کنند.', 'نخستین رشته ماجرا: چاه خاموش ← جنگل نجواها ← تونل کریستالی ← تالار نگهبان']
        path=make_info_card('الدوریا — سرزمین نخستین پیمان',rows,'ELDORIA / CONTINENT I')
        buttons=[[('📜 فصل اول: زنگ زیر چاه','story')],[('🧭 مکان‌های قاره','eldoria:places')],[('🧑‍🤝‍🧑 ساکنان الدوریا','eldoria:npcs')],[('🧭 عملیات و مأموریت‌های فرعی','eldoria:expedition')],[('🗿 آزمون نگهبان بلورین','eldoria:trial')],[('📔 دفترچه و سرنخ‌ها','story:journal')],[('⬅️ جهان','world')]]
        with open(path,'rb') as photo: await q.message.reply_photo(photo=photo,caption='قاره اول — مسیرها را کشف کن، با ساکنان آشنا شو و راز مُهر را دنبال کن.',reply_markup=kb(buttons))
        return await q.answer()
    if d=='eldoria:places':
        async with db.pool.acquire() as con:
            cur=await con.fetchrow('SELECT region_code AS code FROM player_world WHERE telegram_id=$1',uid)
            routes=await con.fetch("SELECT DISTINCT r.to_code,w.name,w.description,w.min_level,r.travel_minutes FROM world_routes r JOIN world_regions w ON w.code=r.to_code WHERE r.from_code=$1 ORDER BY w.min_level,w.name",cur['code'] if cur else 'eldoria_doria')
            known={x['place_code'] for x in await con.fetch('SELECT place_code FROM eldoria_discoveries WHERE telegram_id=$1',uid)}
        buttons=[]
        lines=['مقصدهای متصل به موقعیت فعلی؛ مقصدهای کشف‌نشده با نشان ◇ مشخص‌اند.']
        for r in routes:
            tag='✓' if r['to_code'] in known else '◇'
            buttons.append([(f"{tag} {r['name']} | سطح {r['min_level']} | {r['travel_minutes']} دقیقه",'eldoria:place:'+r['to_code'])])
            lines.append(f"{tag} {r['name']} — خطر: {r['min_level']} | زمان مسیر: {r['travel_minutes']} دقیقه")
        buttons += [[('🧭 عملیات فرعی','eldoria:expedition')],[('⬅️ قاره الدوریا','eldoria:overview')]]
        path=make_info_card('نقشه مسیرهای الدوریا',lines,'ELDORIA / ROUTE NETWORK')
        await q.answer()
        with open(path,'rb') as photo: await q.message.reply_photo(photo=photo,caption='🧭 مقصدها از موقعیت فعلی نمایش داده می‌شوند. برای سفر، مقصد را انتخاب کن.',reply_markup=kb(buttons))
        return
    if d.startswith('eldoria:place:'):
        code=d.split(':',2)[2]
        row=next((x for x in (ELDORIA+NEW_PLACES) if x[0]==code),None)
        if not row: return await q.answer('این مکان در نقشه الدوریا ثبت نشده.',show_alert=True)
        ok,result=await db.travel(uid,code)
        if not ok: return await q.answer(result,show_alert=True)
        async with db.pool.acquire() as con:
            await con.execute('INSERT INTO eldoria_discoveries(telegram_id,place_code) VALUES($1,$2) ON CONFLICT DO NOTHING',uid,code)
            await con.execute('INSERT INTO story_journal(telegram_id,chapter,entry) VALUES($1,1,$2)',uid,'مسیر سفر به '+row[1]+' را آغاز کردی.')
        scene_by_place={'eldoria_whisper':'roots','eldoria_moon':'spring','eldoria_sunken':'ruins','eldoria_guardian':'guardian','eldoria_crystal':'guardian'}
        actions=[]
        if code in scene_by_place: actions.append([('👁️ بررسی رویداد این مکان','eldoria:scene:'+scene_by_place[code])])
        if code=='eldoria_whisper': actions.append([('🗣️ صحبت با رها','npc:eldoria_ranger')])
        if code=='eldoria_moon': actions.append([('🗣️ صحبت با میرا','npc:eldoria_herbalist')])
        if code=='eldoria_watch': actions.append([('🗣️ صحبت با وهان','npc:eldoria_smith')])
        if code=='eldoria_guardian': actions.append([('🗣️ روبه‌رو شدن با نگهبان','npc:eldoria_keeper')])
        if code=='eldoria_river': actions.append([('🌊 مأموریت چراغ‌های رودآبی','eldoria:quest:river')])
        if code=='eldoria_ashmine': actions.append([('⛏️ مأموریت معدن خاموش','eldoria:quest:mine')])
        if code=='eldoria_broken_coast': actions.append([('⚓ مأموریت محموله گمشده','eldoria:quest:coast')])
        if code in ('eldoria_river','eldoria_ashmine','eldoria_broken_coast'): actions.append([('🔎 بررسی عملیات این مکان','eldoria:quest:'+({'eldoria_river':'river','eldoria_ashmine':'mine','eldoria_broken_coast':'coast'}[code]))])
        actions += [[('🧭 مکان‌های قاره','eldoria:places')],[('📔 دفترچه','story:journal')],[('🏞️ قاره الدوریا','eldoria:overview')]]
        path=make_info_card(row[1],[row[2],f'سطح پیشنهادی: {row[4]}',f'درجه خطر: {row[3]}',f'وضعیت سفر: {result}'],'ELDORIA / DISCOVERED LOCATION')
        await q.answer()
        with open(path,'rb') as photo: await q.message.reply_photo(photo=photo,caption='🧭 '+row[1]+' — مکان ثبت‌شده در اطلس الدوریا',reply_markup=kb(actions))
        return
    if d=='eldoria:npcs':
        buttons=[[('سامیار — پیر چاه','npc:eldoria_elder')],[('رها — دیده‌بان جنگل','npc:eldoria_ranger')],[('وهان — آهنگر دوره‌گرد','npc:eldoria_smith')],[('میرا — گیاه‌شناس','npc:eldoria_herbalist')],[('نگهبان بلورین','npc:eldoria_keeper')],[('آرمان — ماهیگیر رودآبی','npc:eldoria_fisher')],[('دارا — معدن‌کار','npc:eldoria_miner')],[('سورن — فرمانده دژ','npc:eldoria_captain')],[('نورا — دریانورد','npc:eldoria_sailor')],[('اِلما — نگهبان بایگانی','npc:eldoria_archivist')],[('⬅️ قاره','eldoria:overview')]]
        return await say(q,'🧑‍🤝‍🧑 ساکنان شناخته‌شده الدوریا\nبعضی از آن‌ها فقط در منطقه خودشان پیدا می‌شوند؛ برای دیدارشان باید به محل زندگی‌شان سفر کنی.',kb(buttons))
    if d.startswith('eldoria:scene:'):
        scene=d.split(':',2)[2]
        scenes={'roots':('ریشه‌های سه‌گانه','زیر درخت میانی جعبه‌ای با نشان سه شاخه می‌یابی. خاک تازه است؛ کسی پیش از تو اینجا بوده.'),'spring':('چشمه خاطره','آب چشمه تصویر پیرمردی را نشان می‌دهد که مُهر را به سه نگهبان سپرده است.'),'ruins':('دروازه ویرانه','سه جای خالی روی دروازه می‌بینی: حافظه، پیوند و اراده.'),'guardian':('آزمون نگهبان','نگهبان بلورین می‌گوید: «قدرتت را نشان نده؛ نشان بده چه چیزی را حاضر نیستی قربانی کنی.»')}
        if scene not in scenes: return await q.answer('صحنه پیدا نشد.',show_alert=True)
        title,body=scenes[scene]
        async with db.pool.acquire() as con:
            await eldoria_set_flag(con,uid,scene+'_seen')
            await con.execute('INSERT INTO story_journal(telegram_id,chapter,entry) VALUES($1,1,$2)',uid,title+' — '+body)
        path=make_info_card(title,[body,'این رویداد در دفترچه ماجرا ثبت می‌شود.'],'ELDORIA STORY EVENT')
        with open(path,'rb') as photo: await q.message.reply_photo(photo=photo,caption=body,reply_markup=kb([[('📔 دفترچه','story:journal')],[('🏞️ قاره الدوریا','eldoria:overview')]]))
        return await q.answer()
    if d=='world:atlas':
        await send_world_map(q.message,uid)
        return await q.answer('اطلس جهان ارسال شد.')
    if d=='world':
        w=await db.world(uid); rs=await db.regions(uid)
        async with db.pool.acquire() as con:
            st=await con.fetchrow('SELECT chapter,stage FROM story_progress WHERE telegram_id=$1',uid)
        chapter=(st['chapter'] if st else 0); stage=(st['stage'] if st else 0)
        buttons=[[('📖 ادامه ماجرا','story')],[('🏞️ قاره الدوریا — مناطق و داستان','eldoria:overview')],[('🧭 مسیرهای شناخته‌شده','world:routes')],[('🗺️ اطلس هشت قاره','world:atlas')],[('🗣️ ساکنان این ناحیه','npc')],[('⬅️ منو','home')]]
        path=make_info_card('جهان زنده — '+w['name'],[f"قاره: {w['continent']}",f"ناحیه: {w['name']} | خطر: {w['danger']}",f"سطح تو: {p['level']}",f"فصل داستان: {chapter+1} | مرحله: {stage}",'مسیرها، شخصیت‌ها و رویدادها با پیشرفتت باز می‌شوند.'],'INFINITE WORLD / FIELD JOURNAL')
        with open(path,'rb') as photo: await q.message.reply_photo(photo=photo,caption='🌍 این جهان فقط فهرست مقصدها نیست؛ هر مسیر، نشانه و ساکن می‌تواند بخشی از ماجرا باشد.',reply_markup=kb(buttons))
        return await q.answer()
    if d=='world:routes':
        w=await db.world(uid); rs=await db.regions(uid); buttons=[]
        for r in rs:
            if r['min_level']<=p['level']:
                buttons.append([(f"🧭 {r['name']} — خطر {r['danger']}",'travel:'+r['code'])])
        buttons += [[('📖 دنبال‌کردن سرنخ داستان','story')],[('⬅️ بازگشت','world')]]
        return await say(q,f"در {w['name']} ایستاده‌ای. از میان مسیرهای شناخته‌شده می‌توانی راهی را انتخاب کنی؛ اما بعضی گذرگاه‌ها فقط با سرنخ NPCها یا رویدادهای محیطی آشکار می‌شوند.",kb(buttons))
    if d.startswith('travel:'):
        ok,r=await db.travel(uid,d.split(':',1)[1])
        if not ok: return await q.answer(r,show_alert=True)
        async with db.pool.acquire() as con:
            await con.execute('INSERT INTO discoveries(telegram_id,region_code) VALUES($1,$2) ON CONFLICT DO NOTHING',uid,r['code'])
            await con.execute("INSERT INTO story_journal(telegram_id,chapter,entry) SELECT $1,COALESCE(chapter,0),$2 FROM story_progress WHERE telegram_id=$1",uid,'ورود به '+r['name'])
        text=f"به {r['name']} رسیدی.\n{r['description']}\nخطر منطقه: {r['danger']}\n\nهوا، ردپاها و صداهای اطراف را بررسی کن؛ ممکن است چیزی توجهت را جلب کند."
        return await say(q,text,kb([[('👁️ بررسی محیط','world:inspect')],[('🧭 جست‌وجوی مسیر فرعی','world:search')],[('🗣️ صحبت با ساکنان','npc')],[('📖 دفترچه داستان','story')],[('🗺️ نقشه','world')]]))
    if d in ('world:inspect','world:search','explore'):
        w=await db.world(uid)
        if d=='world:inspect':
            scenes=[('صدای برخورد فلز از پشت دیوار سنگی می‌آید.','ردّی از کارگاه متروکه پیدا کردی.'),('روی خاک نم‌خورده ردپاهایی باریک و تازه دیده می‌شود.','ردپاها به بوته‌زار می‌رسند.'),('باد از شکافی میان صخره‌ها عبور می‌کند و بوی گوگرد می‌آورد.','شکافی پنهان در صخره‌ها پیدا شد.'),('روی تنه درخت علامتی قدیمی حک شده است.','نماد متعلق به نگهبانان مسیرهای قدیمی است.')]
            a,b=random.choice(scenes)
            async with db.pool.acquire() as con: await con.execute('INSERT INTO story_journal(telegram_id,chapter,entry) VALUES($1,COALESCE((SELECT chapter FROM story_progress WHERE telegram_id=$1),0),$2)',uid,b)
            return await say(q,f"👁️ بررسی محیط — {w['name']}\n\n{a}\n\n{b}",kb([[('🔎 دنبال‌کردن نشانه','world:search')],[('📖 دفترچه','story')],[('⬅️ جهان','world')]]))
        if d=='world:search':
            async with db.pool.acquire() as con:
                enc=await con.fetchrow('SELECT * FROM story_encounters WHERE telegram_id=$1',uid)
                if enc: return await say(q,f"⚔️ هنوز درگیر {enc['creature_name']} هستی.\n❤️ سلامت دشمن: {enc['hp']}/{enc['max_hp']}\n\nحرکت بعدی را انتخاب کن.",kb([[('⚔️ حمله عادی','story:encounter:attack'),('✨ مهارت ویژه','story:encounter:skill')],[('🛡️ دفاع','story:encounter:guard'),('💨 جاخالی','story:encounter:dodge')],[('🐾 حمله همراه','story:encounter:pet'),('🌌 قدرت خلأ','story:encounter:void')],[('🤝 حمله دو جانبه','story:encounter:dual'),('🛡️ دفاع همراه','story:encounter:cover')],[('🔎 بررسی دشمن','story:encounter:inspect')],[('🏃 عقب‌نشینی','story:encounter:run')]]))
                species=random.choice([('mist_slime','اسلایم مه‌آلود',24),('whisper_wolf','گرگ نجوا',32),('ruin_beetle','سوسک ویرانه',38)])
                await con.execute('INSERT INTO story_encounters(telegram_id,creature_code,creature_name,hp,max_hp,region_code) VALUES($1,$2,$3,$4,$4,$5)',uid,species[0],species[1],species[2],w['code'])
            return await say(q,f"🌫️ صدای خش‌خش از میان پوشش گیاهی بلند می‌شود.\nیک {species[1]} ظاهر شده!\n\n👹 سلامت دشمن: {species[2]}/{species[2]}\n❤️ سلامت تو: {p['hp']}/{p['max_hp']}\n\nموجود راهت را سد می‌کند و حرکاتت را زیر نظر دارد. انتخاب حرکت با توست.",kb([[('⚔️ حمله عادی','story:encounter:attack'),('✨ مهارت ویژه','story:encounter:skill')],[('🛡️ دفاع','story:encounter:guard'),('💨 جاخالی','story:encounter:dodge')],[('🐾 حمله همراه','story:encounter:pet'),('🌌 قدرت خلأ','story:encounter:void')],[('🤝 حمله دو جانبه','story:encounter:dual'),('🛡️ دفاع همراه','story:encounter:cover')],[('🔎 بررسی دشمن','story:encounter:inspect')],[('🏃 عقب‌نشینی','story:encounter:run')]]))
        return await say(q,'برای ماجراجویی، محیط را بررسی کن یا مسیر فرعی را جست‌وجو کن.',back('world'))
    if d.startswith('story:encounter:') and d.split(':')[2] != 'tame':
        action=d.split(':')[2]
        if await db.pool.fetchval('SELECT is_dead FROM players WHERE telegram_id=$1',uid):
            return await q.answer('شخصیتت از پا افتاده؛ ابتدا باید احیا شوی.',show_alert=True)
        async with db.pool.acquire() as con:
            async with con.transaction():
                e=await con.fetchrow('SELECT * FROM story_encounters WHERE telegram_id=$1 FOR UPDATE',uid)
                if not e: return await q.answer('موجودی در کمین نیست.',show_alert=True)
                if action=='run':
                    await con.execute('DELETE FROM story_encounters WHERE telegram_id=$1',uid)
                    return await say(q,'🏃 از محدوده درگیری خارج شدی. صدای موجود کم‌کم در میان درختان محو می‌شود.',back('world'))
                if action=='inspect':
                    weakness={'mist_slime':'حرارت و ضربه‌های پی‌درپی ساختار ژله‌ای آن را ناپایدار می‌کند.','whisper_wolf':'پس از یورش سریع، برای لحظه‌ای تعادلش را از دست می‌دهد.','ruin_beetle':'زره جلویی سخت است؛ پهلوهایش هنگام چرخش آسیب‌پذیرترند.'}.get(e['creature_code'],'الگوی حرکتی آن هنوز ناشناخته است.')
                    return await say(q,f"🔎 بررسی دشمن: {e['creature_name']}\nرتبه: E | ❤️ سلامت: {e['hp']}/{e['max_hp']}\n\n{weakness}\n\nحرکت بعدی را با توجه به رفتارش انتخاب کن.",kb([[('⚔️ حمله','story:encounter:attack'),('✨ مهارت','story:encounter:skill')],[('🛡️ دفاع','story:encounter:guard'),('💨 جاخالی','story:encounter:dodge')],[('🐾 تلاش برای پیوند','story:encounter:tame')],[('🏃 عقب‌نشینی','story:encounter:run')]]))
                if action not in ('attack','skill','guard','dodge','pet','void','dual','cover'):
                    return await q.answer('حرکت نامعتبر است.',show_alert=True)
                current_hp=int(p['hp']); max_hp=int(p['max_hp']); mp=int(p['mp'])
                base=max(4,int(p['str_stat'])+int(p['int_stat'])//2+random.randint(1,5))
                player_text=''; dmg=0; defended=False; dodged=False
                pet_note=''
                if action=='void':
                    talent=await con.fetchval('SELECT talent_name FROM player_talents WHERE telegram_id=$1',uid)
                    if talent not in ('VOID SOVEREIGN','VOID SPARK'):
                        return await q.answer('قدرت خلأ فقط برای دارنده استعداد خلأ فعال است.',show_alert=True)
                    if mp<12: return await q.answer('برای قدرت خلأ به ۱۲ مانا نیاز داری.',show_alert=True)
                    dmg=base+int(p['int_stat'])*2+random.randint(10,16); mp-=12
                    player_text='🌌 شکاف تاریکی باز می‌شود؛ انرژی خلأ به شکل موجی فشرده به دشمن برخورد می‌کند.'
                    await con.execute('UPDATE players SET mp=$2 WHERE telegram_id=$1',uid,mp)
                elif action=='pet':
                    pet=await con.fetchrow('SELECT * FROM companions WHERE telegram_id=$1 AND active=TRUE ORDER BY id LIMIT 1 FOR UPDATE',uid)
                    if not pet: return await q.answer('همراه فعالی نداری. از /petlist و /petactive استفاده کن.',show_alert=True)
                    if int(pet['hp'])<=0: return await q.answer('همراه خسته است؛ با تمرین همراه کمیابی‌اش را بازیابی کن.',show_alert=True)
                    dmg=max(3,int(pet['level'])*3+int(pet['bond'])//10+random.randint(2,6))
                    pet_loss=random.randint(2,5)
                    pet_hp=max(0,int(pet['hp'])-pet_loss)
                    await con.execute('UPDATE companions SET hp=$2,max_hp=GREATEST(max_hp,30+level*5) WHERE id=$1',pet['id'],pet_hp)
                    player_text=f"🐾 {pet['name']} به فرمانت حمله می‌کند و {dmg} آسیب وارد می‌کند."
                    pet_note=f'\n🩹 آسیب همراه: {pet_loss} | سلامت همراه: {pet_hp}/{pet["max_hp"]}'
                elif action in ('dual','cover'):
                    pet=await con.fetchrow('SELECT * FROM companions WHERE telegram_id=$1 AND active=TRUE ORDER BY id LIMIT 1 FOR UPDATE',uid)
                    if not pet: return await q.answer('برای این حرکت باید همراه فعالی داشته باشی.',show_alert=True)
                    if int(pet['hp'])<=0: return await q.answer('همراهت بیهوش است و فعلاً نمی‌تواند همکاری کند.',show_alert=True)
                    if action=='dual':
                        pet_dmg=max(3,int(pet['level'])*3+int(pet['bond'])//10+random.randint(2,6))
                        dmg=base+pet_dmg
                        player_text=f'⚔️ تو حمله می‌کنی و {pet["name"]} هم‌زمان از پهلو یورش می‌برد؛ آسیب همراه: {pet_dmg}.'
                        pet_loss=random.randint(1,3)
                        await con.execute('UPDATE companions SET hp=GREATEST(0,hp-$2) WHERE id=$1',pet['id'],pet_loss)
                        pet_note=f'\n🐾 همراه در حمله دوطرفه شرکت کرد؛ سلامت او: {max(0,int(pet["hp"])-pet_loss)}/{pet["max_hp"]}'
                    else:
                        dmg=base
                        defended=True
                        pet_loss=random.randint(2,5)
                        pet_hp=max(0,int(pet['hp'])-pet_loss)
                        await con.execute('UPDATE companions SET hp=$2 WHERE id=$1',pet['id'],pet_hp)
                        player_text=f'⚔️ تو حمله می‌کنی و {pet["name"]} جلوی ضدحمله را می‌گیرد.'
                        pet_note=f'\n🛡️ همراه به‌جای تو ضربه را دریافت کرد؛ سلامت همراه: {pet_hp}/{pet["max_hp"]}'
                elif action=='attack':
                    dmg=base
                    player_text=random.choice(['با یک ضربه حساب‌شده به پهلوی دشمن می‌زنی.','قدم کوتاهی به جلو برمی‌داری و حمله‌ات را روی شکاف زره متمرکز می‌کنی.','ضربه‌ات به هدف می‌رسد و موجود چند قدم عقب می‌رود.'])
                elif action=='skill':
                    if mp<8: return await q.answer('مانای کافی نداری؛ برای مهارت به ۸ مانا نیاز است.',show_alert=True)
                    dmg=max(base+5,int(base*1.55)+random.randint(0,3)); mp-=8
                    await con.execute('UPDATE players SET mp=$2 WHERE telegram_id=$1',uid,mp)
                    player_text='✨ انرژی در دستانت جمع می‌شود و مهارتت با موجی از نیرو به دشمن برخورد می‌کند.'
                elif action=='guard':
                    defended=True; player_text='🛡️ حالت دفاعی می‌گیری و ضربه بعدی را با ساعد و سلاح مهار می‌کنی.'
                elif action=='dodge':
                    dodged=True; player_text='💨 وزن بدنت را جابه‌جا می‌کنی و آماده‌ای در آخرین لحظه از مسیر حمله کنار بروی.'
                ehp=max(0,int(e['hp'])-dmg)
                if ehp==0:
                    await con.execute('DELETE FROM story_encounters WHERE telegram_id=$1',uid)
                    await con.execute('UPDATE players SET gold=gold+8 WHERE telegram_id=$1',uid)
                    await grant_exp(con,uid,18)
                    return await say(q,f"⚔️ نبرد به پایان رسید\n\n{player_text}\n💥 آسیب واردشده: {dmg}\n\n👹 {e['creature_name']} دیگر توان ادامه ندارد و روی زمین می‌افتد.\n🏆 پاداش: ۱۸ تجربه و ۸ طلا\n❤️ سلامت تو: {current_hp}/{max_hp}",kb([[('🔎 جست‌وجوی دوباره','world:search')],[('🌍 بازگشت به جهان','world')]]))
                enemy_attack=random.randint(4,8)
                if dodged:
                    chance=min(85,45+int(p['agi'])*3)
                    if random.randint(1,100)<=chance:
                        enemy_attack=0; enemy_text='👹 موجود با تمام نیرو حمله می‌کند، اما تو به‌موقع از مسیرش کنار می‌روی.'
                    else:
                        enemy_attack=max(1,enemy_attack//2); enemy_text='👹 حمله را کامل جاخالی نمی‌دهی؛ لبه ضربه به تو برخورد می‌کند.'
                elif defended:
                    enemy_attack=max(1,enemy_attack//3); enemy_text='👹 ضربه دشمن به گاردت برخورد می‌کند و بخش زیادی از نیرویش خنثی می‌شود.'
                else:
                    enemy_text=random.choice(['👹 دشمن از فرصت استفاده می‌کند و با حرکتی ناگهانی ضدحمله می‌زند.','👹 موجود غرش کوتاهی می‌کند و به سمتت یورش می‌آورد.','👹 پنجه یا زره دشمن از کنار دفاعت عبور می‌کند و به تو می‌رسد.'])
                enemy_attack=max(0,enemy_attack-int(p['vit'])//5)
                nhp=max(0,current_hp-enemy_attack)
                if nhp<=0:
                    await con.execute('UPDATE players SET hp=0,is_dead=TRUE,death_count=death_count+1 WHERE telegram_id=$1',uid)
                    await con.execute('DELETE FROM story_encounters WHERE telegram_id=$1',uid)
                    return await say(q,f'☠️ از پا افتادی و نبرد را باختی.\n{player_text}\n{enemy_text}\n🩸 آسیب دریافتی: {enemy_attack}\n\n❤️ سلامت: 0/{max_hp}\nبرای احیا به درمانگاه شهر یا کمک یک بازیکن نیاز داری.',kb([[('✨ احیا با ۱۰۰ طلا','story:revive')],[('📖 دفترچه داستان','story')],[('🌍 بازگشت به جهان','world')]]))
                await con.execute('UPDATE players SET hp=$2 WHERE telegram_id=$1',uid,nhp)
                weakened=ehp<=max(8,int(e['max_hp'])//3)
                await con.execute('UPDATE story_encounters SET hp=$2,weakened=$3 WHERE telegram_id=$1',uid,ehp,weakened)
                reaction=random.choice(['موجود با تردید عقب می‌کشد، اما هنوز آماده حمله است.','چنگال‌هایش را روی خاک می‌کشد و دوباره حالت تهاجمی می‌گیرد.','چشم‌هایش برای لحظه‌ای روی حرکات تو قفل می‌شود.'])
        buttons=[[('⚔️ حمله عادی','story:encounter:attack'),('✨ مهارت ویژه','story:encounter:skill')],[('🛡️ دفاع','story:encounter:guard'),('💨 جاخالی','story:encounter:dodge')],[('🐾 حمله همراه','story:encounter:pet'),('🌌 قدرت خلأ','story:encounter:void')],[('🤝 حمله دو جانبه','story:encounter:dual'),('🛡️ دفاع همراه','story:encounter:cover')],[('🔎 بررسی دشمن','story:encounter:inspect')]]
        if weakened: buttons.append([('🐾 تلاش برای پیوند','story:encounter:tame')])
        buttons.append([('🏃 عقب‌نشینی','story:encounter:run')])
        status='🟢 دشمن ضعیف شده؛ اکنون فرصت تلاش برای پیوند داری.' if weakened else '⚠️ هنوز برای پیوند به اندازه کافی ضعیف نشده است.'
        return await say(q,f"⚔️ نبرد — {e['creature_name']}\n━━━━━━━━━━━━━━━━\n{player_text}\n"+(f'💥 آسیب تو: {dmg}\n' if dmg else '')+f"\n{enemy_text}\n🩸 آسیب دریافتی: {enemy_attack}\n\n👹 سلامت دشمن: {ehp}/{e['max_hp']}\n❤️ سلامت تو: {nhp}/{max_hp}\n🔷 مانا: {mp}/{p['max_mp']}\n\n{reaction}{pet_note}\n{status}",kb(buttons))
    if d=='story:encounter:tame':
        async with db.pool.acquire() as con:
            async with con.transaction():
                e=await con.fetchrow('SELECT * FROM story_encounters WHERE telegram_id=$1 FOR UPDATE',uid)
                if not e or not e['weakened']: return await q.answer('اول باید موجود را به اندازه کافی تضعیف کنی.',show_alert=True)
                count=await con.fetchval('SELECT COUNT(*) FROM companions WHERE telegram_id=$1',uid)
                if count>=5: return await q.answer('ظرفیت همراهانت پر است.',show_alert=True)
                chance=min(85,45+p['luk']*2)
                if random.randint(1,100)>chance:
                    await con.execute('UPDATE story_encounters SET hp=GREATEST(1,hp-3) WHERE telegram_id=$1',uid)
                    return await say(q,'پیوند برقرار نشد؛ موجود عقب کشید اما هنوز در نزدیکی توست. می‌توانی دوباره تلاش کنی یا نبرد را ادامه دهی.',kb([[('🐾 تلاش دوباره','story:encounter:tame')],[('⚔️ ادامه نبرد','story:encounter:attack')]]))
                name=e['creature_name']; active=count==0
                pet=await con.fetchrow("INSERT INTO companions(telegram_id,name,species,rank,level,bond,active) VALUES($1,$2,$2,'E',1,20,$3) RETURNING id",uid,name,active)
                await con.execute("INSERT INTO companion_actions(companion_id,telegram_id,action,details) VALUES($1,$2,'tamed',$3)",pet['id'],uid,e['region_code'])
                await con.execute('DELETE FROM story_encounters WHERE telegram_id=$1',uid)
        return await say(q,f"🐾 پیوند برقرار شد! {name} به همراهانت پیوست.\nاین همراه را در طبیعت پیدا کردی و با تلاش خودت به دست آوردی.",kb([[('🐾 پرونده همراه','pet')],[('🌍 ادامه جهان','world')]]))
    if d=='story:revive':
        async with db.pool.acquire() as con:
            async with con.transaction():
                row=await con.fetchrow('SELECT gold,max_hp,is_dead FROM players WHERE telegram_id=$1 FOR UPDATE',uid)
                if not row or not row['is_dead']: return await q.answer('نیازی به احیا نداری.',show_alert=True)
                cost= min(100,int(row['gold']))
                if cost<100: return await q.answer('برای احیا ۱۰۰ طلا لازم داری.',show_alert=True)
                hp=max(1,int(row['max_hp'])//3)
                await con.execute('UPDATE players SET gold=gold-100,hp=$2,is_dead=FALSE WHERE telegram_id=$1',uid,hp)
        return await say(q,f'✨ درمانگر تو را احیا کرد. سلامت: {hp}/{row["max_hp"]} | هزینه: ۱۰۰ طلا',kb([[('🌍 بازگشت به جهان','world')]]))
    if d=='story':
        async with db.pool.acquire() as con:
            await con.execute('INSERT INTO story_progress(telegram_id,chapter,stage) VALUES($1,0,0) ON CONFLICT DO NOTHING',uid)
            st=await con.fetchrow('SELECT chapter,stage FROM story_progress WHERE telegram_id=$1',uid)
            entries=await con.fetch('SELECT entry FROM story_journal WHERE telegram_id=$1 ORDER BY id DESC LIMIT 5',uid)
            origin=await con.fetchrow('SELECT character_name,race,class_name FROM players WHERE telegram_id=$1',uid)
            talent=await con.fetchval('SELECT talent_name FROM player_talents WHERE telegram_id=$1',uid)
            decisions=await con.fetch('SELECT decision_key,choice FROM story_decisions WHERE telegram_id=$1 AND chapter=1 ORDER BY id',uid)
            active_pet=await con.fetchrow('SELECT name,species FROM companions WHERE telegram_id=$1 AND active=TRUE ORDER BY id LIMIT 1',uid)
            await con.execute("INSERT INTO story_reply_state(telegram_id,prompt_message_id,prompt_kind,prompt_key) VALUES($1,$2,'story','free_choice') ON CONFLICT(telegram_id) DO UPDATE SET prompt_message_id=$2,prompt_kind='story',prompt_key='free_choice',updated_at=NOW()",uid,q.message.message_id)
        cname=(origin['character_name'] if origin and origin['character_name'] else 'ماجراجو')
        race=(origin['race'] if origin and origin['race'] else 'unknown')
        cls=(origin['class_name'] if origin and origin['class_name'] else 'unknown')
        race_fa=RACES.get(race,race); cls_fa=CLASSES.get(cls,cls)
        race_key=next((k for k,v in RACES.items() if v==race),race)
        class_key=next((k for k,v in CLASSES.items() if v==cls),cls)
        title='فصل اول: شکاف نخستین — مسیر شخصی '+cname
        if st['stage']==0:
            race_openings={
              'human':f'🌆 آژیرهای شهر مرزی هم‌زمان خاموش می‌شوند. {cname}، در میان مردمی که سایه‌هایشان از بدنشان جدا شده، تنها کسی است که می‌تواند حرکت سایه‌ها را ببیند.',
              'demon':f'🔥 در دشت خاکستر، مُهرهای زنجیرشده یکی‌یکی می‌شکنند. {cname} صدایی را می‌شنود که نام خاندان‌های فراموش‌شده را زمزمه می‌کند.',
              'elf':f'🌳 جنگل کهن ناگهان همه صداهایش را از دست می‌دهد. {cname} تنها کسی است که می‌تواند زمزمه درختان خاموش را در ریشه‌ها دنبال کند.',
              'dragonkin':f'🐉 از دهانه آتشفشان خاموش، نوری از زیر سنگ‌ها می‌تابد. با نزدیک‌شدن {cname}، سنگ‌ها به ضربان قلبی باستانی پاسخ می‌دهند.',
              'vampire':f'🌙 در شهری بی‌پنجره، ناقوس نیمه‌شب در روشنایی روز به صدا درمی‌آید. {cname} رد بویی را دنبال می‌کند که دیگران قادر به حس‌کردنش نیستند.',
              'beastkin':f'🐾 جانوران دشت ناگهان در یک جهت فرار می‌کنند. {cname} از روی ردپاها می‌فهمد چیزی زیر زمین حرکت می‌کند.',
              'angel':f'☀️ یکی از برج‌های سپید سقوط می‌کند، اما هیچ صدایی شنیده نمی‌شود. {cname} پیامی را میان پرتوهای شکسته نور می‌بیند.',
              'undead':f'⚰️ ناقوس گورستانی متروک نام {cname} را از میان سنگ‌ها صدا می‌زند؛ با این تفاوت که هیچ‌کس آن نام را روی هیچ قبری ننوشته است.',
              'dwarf':f'⛏️ معدن باستانی زیر پایت فرو می‌ریزد. {cname} میان گردوغبار و زنگ‌های اضطراری، راهی به تالاری می‌یابد که در نقشه‌ها وجود ندارد.',
              'spirit':f'🌫️ {cname} در شهری بیدار می‌شود که مردم از کنار او عبور می‌کنند؛ سایه‌ای بی‌صاحب روی دیوار، نشانی از هویت گمشده‌اش دارد.'}
            class_events={
              'mage':'نقش‌های جادویی در هوا پدیدار می‌شوند و مسیرهایی را نشان می‌دهند که با چشم عادی دیده نمی‌شوند.',
              'warrior':'ردّ سپرهای شکسته و جای پای یک صف نظامی، به میدان نبردی بی‌جنازه می‌رسد.',
              'archer':'پرهای سیاه روی زمین، مسیر باد را برخلاف جهت طبیعی‌اش دنبال می‌کنند.',
              'assassin':'سه قفل باز شده‌اند، اما هیچ دری شکسته نیست؛ کسی پیش از تو از اینجا عبور کرده است.',
              'healer':'درمانگاه موقت پر از بیمارانی است که زخم‌هایشان با داروی معمولی بسته نمی‌شود؛ یکی از آن‌ها هنوز می‌تواند حرف بزند.',
              'summoner':'دایره‌ای از قراردادهای نیمه‌سوخته روی زمین مانده است؛ یکی از نام‌های محوشده به نیروی تو پاسخ می‌دهد.'}
            opening=race_openings.get(race_key,f'🌌 در مرز دو قلمرو، شکافی بی‌صدا باز می‌شود و {cname} نخستین شاهد آن است.')
            class_event=class_events.get(class_key,'نشانه‌ای ناشناخته در مسیرت ظاهر می‌شود.')
            lines=[opening,class_event,
                   (f'✨ استعداد «{talent}» واکنش نشان می‌دهد؛ نشانه‌ای روی زمین با نیروی تو هم‌نوا می‌شود.' if talent else '✨ نیروی درونی‌ات هنوز نامی ندارد، اما به شکاف واکنش نشان می‌دهد.'),
                   (f'🐾 همراهت {active_pet["name"]} ({active_pet["species"]}) کنار تو موضع می‌گیرد.' if active_pet else '🐾 در گل‌ولای، ردّ موجودی ناشناس دیده می‌شود؛ هنوز همراهی نداری.'),
                   'سه راه پیش روی توست: دنبال‌کردن نشانه، کمک به بازماندگان، یا نزدیک‌شدن به شکاف. هیچ‌کس نمی‌تواند نتیجه انتخابت را از پیش بداند.']
        else:
            lines=[f'📍 پیشرفت شخصی {cname}: فصل {st["chapter"]+1}، مرحله {st["stage"]}.',f'نژاد: {race_fa} | کلاس: {cls_fa} | استعداد: {talent or "هنوز ثبت نشده"}.']
            if active_pet: lines.append(f'همراه فعال: {active_pet["name"]} — {active_pet["species"]}.')
        if decisions: lines.append('🧭 تصمیم‌های ثبت‌شده: '+ '، '.join(f"{x['decision_key']}={x['choice']}" for x in decisions[-3:]))
        lines += ['']+[f"یادداشت: {x['entry']}" for x in entries]
        buttons=[[('🧭 دنبال‌کردن نشانه','story:choice:truth')],[('🛟 کمک به بازماندگان','story:choice:protect')],[('🌌 نزدیک‌شدن به شکاف','story:choice:power')],[('📔 دفترچه ماجرا','story:journal')],[('⬅️ منو','home')]]
        return await say(q,title+'\n\n'+'\n'.join(lines),kb(buttons))
    if d.startswith('story:choice:'):
        choice=d.split(':',2)[2]
        choices={'protect':('کمک به بازماندگان','به‌جای نزدیک‌شدن به شکاف، راه خروج گروهی از بازماندگان را باز می‌کنی. چند نفر چهره‌ات را به خاطر می‌سپارند.','بازماندگان نجات‌یافته می‌توانند بعداً پناه، اطلاعات یا کمک فراهم کنند.'),
                 'truth':('دنبال‌کردن نشانه','نقش‌های روی زمین را بررسی می‌کنی و ردّ انرژی را تا دیواره‌ای ترک‌خورده دنبال می‌کنی.','یک سرنخ اکتشافی در دفترچه ثبت می‌شود و مسیرهای مخفی بعدی می‌توانند آشکار شوند.'),
                 'power':('نزدیک‌شدن به شکاف','به شکاف نزدیک می‌شوی؛ فشار ناشناخته‌ای پاسخ می‌دهد و موجودات اطراف محتاط می‌شوند.','نگهبانان و موجودات منطقه در برخوردهای بعدی نسبت به تو محتاط‌تر خواهند بود.')}
        if choice not in choices: return await q.answer('این انتخاب معتبر نیست.',show_alert=True)
        label,body,effect=choices[choice]
        async with db.pool.acquire() as con:
            async with con.transaction():
                await con.execute("INSERT INTO story_decisions(telegram_id,chapter,decision_key,choice,consequence) VALUES($1,1,'opening_intent',$2,$3) ON CONFLICT(telegram_id,chapter,decision_key) DO NOTHING",uid,choice,effect)
                saved=await con.fetchval("SELECT choice FROM story_decisions WHERE telegram_id=$1 AND chapter=1 AND decision_key='opening_intent'",uid)
                if saved!=choice: return await q.answer('این تصمیم قبلاً ثبت شده و قابل تغییر نیست.',show_alert=True)
                await con.execute('UPDATE story_progress SET stage=GREATEST(stage,1),chapter=GREATEST(chapter,1),updated_at=NOW() WHERE telegram_id=$1',uid)
                await story_log_once(con,uid,'نیت آغازین را انتخاب کردی: '+label+' — '+body)
        return await say(q,'🧭 انتخابت ثبت شد: '+label+'\n\n'+body+'\n\n'+effect+'\n\nاکنون می‌توانی تصمیم بعدی را با ریپلای آزاد به همین پیام بنویسی.',kb([[('📖 ادامه داستان شخصی','story')],[('🌍 ورود به جهان','world')]]))
    if d=='story:journal':
        async with db.pool.acquire() as con: rows=await con.fetch('SELECT chapter,entry,created_at FROM story_journal WHERE telegram_id=$1 ORDER BY id DESC LIMIT 20',uid)
        return await say(q,'📔 دفترچه ماجرا\n'+('\n'.join('• '+r['entry'] for r in rows) if rows else 'هنوز چیزی ثبت نشده است.'),back('story'))
    if d in ('story:elder','story:seal'):
        async with db.pool.acquire() as con:
            await con.execute('INSERT INTO story_progress(telegram_id,chapter,stage) VALUES($1,0,0) ON CONFLICT DO NOTHING',uid)
            st=await con.fetchrow('SELECT stage FROM story_progress WHERE telegram_id=$1 FOR UPDATE',uid)
            if d=='story:elder':
                await con.execute('UPDATE story_progress SET stage=GREATEST(stage,1),updated_at=NOW() WHERE telegram_id=$1',uid)
                await con.execute("INSERT INTO story_npc_relationships(telegram_id,npc_code,affinity,last_topic) VALUES($1,'elder',2,'مهر شکسته') ON CONFLICT(telegram_id,npc_code) DO UPDATE SET affinity=story_npc_relationships.affinity+2,last_topic='مهر شکسته'",uid)
                await story_log_once(con,uid,'پیرمرد از مُهر شکسته و صدای زیرزمین گفت.')
                msg='پیرمرد نگاهش را از مُهر برمی‌دارد: «بالاخره رسیدی… نه، صبر کن. شاید اشتباه گرفته‌ام. دیشب از چاه صدای زنگ آمد. نگهبان‌ها می‌گویند راه زیرزمینی سال‌هاست بسته است. اگر دنبال پاسخ هستی، اول باید نشان مُهر را پیدا کنی.»\n\nمی‌توانی درباره چاه، نگهبان‌ها یا مُهر سؤال کنی؛ پاسخ‌ها با پیشرفت داستان باز می‌شوند.'
            else:
                await con.execute('UPDATE story_progress SET stage=GREATEST(stage,2),updated_at=NOW() WHERE telegram_id=$1',uid)
                await story_log_once(con,uid,'مُهر شکسته را بررسی کردی؛ نقش سه شاخه روی آن دیده می‌شود.')
                msg='روی مُهر سه شاخه حک شده؛ یکی به جنگل نجواها، دیگری به چاه روستا و سومی به ویرانه‌های قدیمی اشاره دارد. پشت آن نوشته‌ای کم‌رنگ دیده می‌شود: «وقتی سه صدا یکی شوند، راه باز می‌شود.»'
        return await say(q,msg,kb([[('🗣️ پرسیدن درباره چاه','story:askwell')],[('🗣️ پرسیدن درباره جنگل','story:askforest')],[('🧭 رفتن به جنگل نجواها','story:forest')],[('📖 دفترچه','story:journal')],[('⬅️ داستان','story')]]))
    if d in ('story:askwell','story:askforest'):
        msg='پیرمرد آهسته می‌گوید: «چاه فقط یک چاه نیست. صدای آب از پایین نمی‌آید؛ انگار چیزی آن‌طرف سنگ‌ها نفس می‌کشد.»' if d.endswith('askwell') else 'پیرمرد می‌گوید: «در جنگل نجواها سه درخت خشک کنار هم هستند. زیر ریشه درخت میانی چیزی دفن شده؛ اما شب‌ها آنجا تنها نرو.»'
        async with db.pool.acquire() as con:
            await con.execute("INSERT INTO story_journal(telegram_id,chapter,entry) VALUES($1,0,$2)",uid,'سرنخ تازه از پیرمرد: '+('چاه' if d.endswith('askwell') else 'سه درخت خشک'))
        return await say(q,msg,kb([[('📖 ادامه داستان','story')],[('🌍 جهان','world')]]))
    if d=='story:forest':
        async with db.pool.acquire() as con:
            row=await con.fetchrow("SELECT code,name,description,danger,min_level FROM world_regions WHERE name ILIKE '%جنگل%' OR code ILIKE '%forest%' ORDER BY min_level LIMIT 1")
        if not row: return await say(q,'مسیر جنگل در نقشه فعلی ثبت نشده؛ از اطلس و مسیرهای شناخته‌شده استفاده کن.',back('world'))
        ok,r=await db.travel(uid,row['code'])
        if not ok: return await q.answer(r,show_alert=True)
        async with db.pool.acquire() as con: await story_log_once(con,uid,'به جنگل نجواها رسیدی و رد سه درخت خشک را دنبال می‌کنی.')
        return await say(q,'🌲 جنگل نجواها\nسه درخت خشک در میان مه دیده می‌شوند. خاک زیر درخت میانی تازه به‌هم خورده است. از دور صدای موجودی کوچک می‌آید.',kb([[('🪵 بررسی ریشه درخت میانی','story:roots')],[('🐾 دنبال‌کردن صدا','world:search')],[('🗣️ پرس‌وجو از محیط‌بان','npc:ranger')],[('📖 دفترچه','story:journal')]]))
    if d=='story:roots':
        async with db.pool.acquire() as con:
            async with con.transaction():
                st=await con.fetchrow('SELECT stage FROM story_progress WHERE telegram_id=$1 FOR UPDATE',uid)
                if not st or st['stage'] < 2:
                    return await q.answer('هنوز سرنخ مُهر را از پیرمرد نگرفته‌ای.',show_alert=True)
                owned=await con.fetchval("SELECT quantity FROM inventory WHERE telegram_id=$1 AND item_code='seal_fragment'",uid) or 0
                if owned:
                    return await say(q,'جعبه سنگی خالی است؛ تکه مُهر را قبلاً برداشته‌ای. صدای زنگ هنوز از زیرزمین می‌آید.',kb([[('🕳️ بررسی چاه روستا','story:well')],[('📖 دفترچه','story:journal')],[('🌍 جهان','world')]]))
                await con.execute("INSERT INTO inventory(telegram_id,item_code,item_name,quantity) VALUES($1,'seal_fragment','تکه مُهر سه‌شاخه',1) ON CONFLICT(telegram_id,item_code) DO UPDATE SET quantity=inventory.quantity+1",uid)
                await con.execute('UPDATE story_progress SET stage=GREATEST(stage,3),updated_at=NOW() WHERE telegram_id=$1',uid)
                await story_log_once(con,uid,'تکه نخست مُهر سه‌شاخه را زیر ریشه درخت پیدا کردی.')
        return await say(q,'زیر ریشه‌ها جعبه‌ای سنگی پیدا می‌کنی. داخل آن تکه‌ای از همان مُهر سه‌شاخه است. وقتی آن را لمس می‌کنی، صدای زنگی از زیر زمین پاسخ می‌دهد.\n\n[تکه مُهر سه‌شاخه به کوله‌پشتی اضافه شد.]',kb([[('🕳️ بررسی چاه روستا','story:well')],[('📖 دفترچه','story:journal')],[('🎒 کوله‌پشتی','bag')]]))
    if d=='story:well':
        async with db.pool.acquire() as con:
            stage=await con.fetchval('SELECT stage FROM story_progress WHERE telegram_id=$1',uid) or 0
            frag=await con.fetchval("SELECT quantity FROM inventory WHERE telegram_id=$1 AND item_code='seal_fragment'",uid) or 0
        if stage<3 or frag<1:
            return await say(q,'سنگ‌های دهانه چاه با همان نقش سه‌شاخه قفل شده‌اند. اول باید تکه مُهر را از جنگل پیدا کنی.',kb([[('🌲 جنگل نجواها','story:forest')],[('📖 داستان','story')]]))
        return await say(q,'🕳️ چاه خاموش\nتکه مُهر را کنار شکاف سنگی می‌گذاری. از عمق چاه سه ضربه پاسخ می‌آید؛ سپس دریچه‌ای پنهان باز می‌شود. پشت آن پله‌هایی به تونل کریستالی می‌رسند. صدای موجودی بزرگ در تاریکی می‌پیچد.',kb([[('🔦 ورود به تونل کریستالی','story:tunnel')],[('🗣️ پرسیدن از پیرمرد','npc:elder')],[('📔 دفترچه','story:journal')]]))
    if d=='story:tunnel':
        async with db.pool.acquire() as con:
            stage=await con.fetchval('SELECT stage FROM story_progress WHERE telegram_id=$1 FOR UPDATE',uid) or 0
            if stage<4:
                await con.execute('UPDATE story_progress SET stage=4,updated_at=NOW() WHERE telegram_id=$1',uid)
                await story_log_once(con,uid,'ورودی تونل کریستالی را با تکه مُهر گشودی؛ صدای نگهبان در ژرفا شنیده می‌شود.')
        return await say(q,'💎 تونل زیرزمینی کریستال\nنور آبی از دیواره‌ها می‌تابد. روی زمین ردّ پنجه و تکه‌های پوسته دیده می‌شود. راه مستقیم به تالار نگهبان می‌رسد؛ مسیر باریک سمت راست هم به لانه موجودات کوچک می‌رود. اینجا دیگر مسیر امن روستا نیست.',kb([[('🐾 بررسی ردّ پنجه‌ها','story:tracks')],[('⚔️ رفتن به تالار نگهبان','story:guardian')],[('↩️ بازگشت به چاه','story:well')],[('📔 دفترچه','story:journal')]]))
    if d=='story:tracks':
        async with db.pool.acquire() as con:
            stage=await con.fetchval('SELECT stage FROM story_progress WHERE telegram_id=$1',uid) or 0
            if stage<4: return await q.answer('اول باید تونل کریستالی را باز کنی.',show_alert=True)
            await story_log_once(con,uid,'در تونل کریستالی ردّ یک اسلایم کوچک را دنبال کردی؛ موجود از تو نمی‌ترسد اما هنوز اعتماد ندارد.')
        return await say(q,'ردّ پنجه‌ها به حفره‌ای گرم می‌رسد. یک اسلایم سبز کوچک پشت بلور پنهان شده؛ زخمی نیست و حالت دفاعی دارد. اگر با عجله نزدیک شوی فرار می‌کند. ابتدا آرام نزدیک شو یا خوراکی مناسب پیدا کن.',kb([[('🌿 نزدیک‌شدن آرام','story:slime_approach')],[('🎒 بررسی کوله‌پشتی','bag')],[('⬅️ تونل','story:tunnel')]]))
    if d=='story:slime_approach':
        async with db.pool.acquire() as con:
            stage=await con.fetchval('SELECT stage FROM story_progress WHERE telegram_id=$1',uid) or 0
            if stage<4: return await q.answer('برای رسیدن به این حفره، اول تونل را باز کن.',show_alert=True)
            bond=await con.fetchval("SELECT 1 FROM companions WHERE telegram_id=$1 AND species='اسلایم سبز' LIMIT 1",uid)
            if bond:
                return await say(q,'اسلایم سبز همراه توست و از دیدنت آرام می‌شود.',kb([[('🐾 همراهان','pet')],[('💎 تونل','story:tunnel')]]))
            await story_log_once(con,uid,'اسلایم سبز را در حفره تونل دیدی؛ برای جلب اعتمادش باید خوراک ژله‌ای پیدا کنی.')
        return await say(q,'اسلایم سبز سرش را از پشت بلور بیرون می‌آورد. چند لحظه نگاهت می‌کند و دوباره عقب می‌رود. از خودش دفاع نمی‌کند؛ فقط به چیزی شبیه خوراک ژله‌ای واکنش نشان می‌دهد. شاید کشاورز یا کیمیاگر بداند چه چیزی دوست دارد.',kb([[('🗣️ پرسیدن از کشاورز','npc:farmer')],[('🧪 پرسیدن از کیمیاگر','npc:alchemist')],[('💎 بازگشت به تونل','story:tunnel')]]))
    if d=='story:gel':
        async with db.pool.acquire() as con:
            async with con.transaction():
                qty=await con.fetchval("SELECT quantity FROM inventory WHERE telegram_id=$1 AND item_code='crystal_gel' FOR UPDATE",uid) or 0
                if qty:
                    return await say(q,'مقداری ژله کریستالی در کوله‌پشتی داری؛ آن را به اسلایم بده.',kb([[('🍃 خوراندن ژله به اسلایم','story:slime_feed')],[('🎒 کوله‌پشتی','bag')]]))
                await con.execute("INSERT INTO inventory(telegram_id,item_code,item_name,quantity) VALUES($1,'crystal_gel','ژله کریستالی',1) ON CONFLICT(telegram_id,item_code) DO UPDATE SET quantity=inventory.quantity+1",uid)
                await story_log_once(con,uid,'از دیواره نمناک تونل یک تکه ژله کریستالی جدا کردی؛ شاید خوراک اسلایم باشد.')
        return await say(q,'از دیواره نمناک، ژله‌ای شفاف و آبی‌رنگ جدا می‌کنی. اسلایم سبز با دیدن آن از پشت بلور بیرون می‌آید؛ حالا می‌توانی آن را امتحان کنی.',kb([[('🍃 خوراندن ژله به اسلایم','story:slime_feed')],[('🎒 کوله‌پشتی','bag')]]))
    if d=='story:slime_feed':
        async with db.pool.acquire() as con:
            async with con.transaction():
                qty=await con.fetchval("SELECT quantity FROM inventory WHERE telegram_id=$1 AND item_code='crystal_gel' FOR UPDATE",uid) or 0
                existing=await con.fetchval("SELECT id FROM companions WHERE telegram_id=$1 AND species='اسلایم سبز' LIMIT 1",uid)
                if existing: return await say(q,'اسلایم سبز از قبل در گروه همراهانت است.',kb([[('🐾 همراهان','pet')],[('💎 تونل','story:tunnel')]]))
                if qty<1: return await q.answer('اول ژله کریستالی پیدا کن.',show_alert=True)
                count=await con.fetchval('SELECT COUNT(*) FROM companions WHERE telegram_id=$1',uid)
                if count>=5: return await q.answer('ظرفیت همراهانت پر است.',show_alert=True)
                await con.execute("UPDATE inventory SET quantity=quantity-1 WHERE telegram_id=$1 AND item_code='crystal_gel'",uid)
                pet=await con.fetchrow("INSERT INTO companions(telegram_id,name,species,rank,level,bond,active) VALUES($1,'اسلایم','اسلایم سبز','E',1,35,$2) RETURNING id",uid,count==0)
                await con.execute("INSERT INTO companion_actions(companion_id,telegram_id,action,details) VALUES($1,$2,'befriended','Crystal Underground')",pet['id'],uid)
                await story_log_once(con,uid,'اسلایم سبز ژله کریستالی را پذیرفت و با تو پیوند بست؛ نخستین همراهت را در جهان پیدا کردی.')
        return await say(q,'اسلایم ژله را بو می‌کند، آرام جلو می‌آید و روی دستت می‌نشیند. پیوند برقرار شد؛ نه با خرید و نه با احضار، بلکه با اعتمادسازی در جهان. 🐾',kb([[('🐾 کارت همراه','pet')],[('💎 ادامه تونل','story:tunnel')],[('📔 دفترچه داستان','story:journal')]]))
    if d=='story:guardian':
        async with db.pool.acquire() as con:
            stage=await con.fetchval('SELECT stage FROM story_progress WHERE telegram_id=$1',uid) or 0
            if stage<4: return await q.answer('هنوز راه تونل را باز نکرده‌ای.',show_alert=True)
            await story_log_once(con,uid,'به تالار نگهبان رسیدی؛ نگهبان کریستالی از تو خواست دلیل ورودت را ثابت کنی.')
        return await say(q,'🗿 تالار نگهبان\nپیکره‌ای از سنگ و بلور راه را می‌بندد. صدایش در دیوارها می‌پیچد: «تکه مُهر را داری، اما هنوز معنای سه شاخه را نمی‌دانی. پیش از عبور باید ثابت کنی که فقط برای غارت نیامده‌ای.»',kb([[('🗣️ پاسخ‌دادن درباره هدفم','story:guardian_answer')],[('🔍 بررسی کتیبه‌ها','story:inscription')],[('↩️ عقب‌نشینی','story:tunnel')]]))
    if d=='story:inscription':
        async with db.pool.acquire() as con:
            await story_log_once(con,uid,'کتیبه می‌گوید سه شاخه مُهر نماد حافظه، پیوند و اراده‌اند.')
        return await say(q,'روی کتیبه نوشته شده: «حافظه راه را نشان می‌دهد؛ پیوند نگهش می‌دارد؛ اراده در را می‌گشاید.» نگهبان دیگر دشمن به نظر نمی‌رسد؛ منتظر پاسخ توست.',kb([[('🗣️ پاسخ‌دادن','story:guardian_answer')],[('📔 دفترچه','story:journal')]]))
    if d=='story:guardian_answer':
        async with db.pool.acquire() as con:
            stage=await con.fetchval('SELECT stage FROM story_progress WHERE telegram_id=$1',uid) or 0
            if stage<4: return await q.answer('هنوز به تالار نگهبان نرسیده‌ای.',show_alert=True)
            seen=await con.fetchval("SELECT 1 FROM story_journal WHERE telegram_id=$1 AND entry=$2 LIMIT 1",uid,'کتیبه می‌گوید سه شاخه مُهر نماد حافظه، پیوند و اراده‌اند.')
            if not seen:
                return await say(q,'نگهبان منتظر پاسخ توست، اما هنوز نوشته روی کتیبه را نخوانده‌ای. شاید بررسی آن کمک کند.',kb([[('🔍 بررسی کتیبه‌ها','story:inscription')],[('↩️ عقب‌نشینی','story:tunnel')]]))
            await con.execute('UPDATE story_progress SET stage=GREATEST(stage,5),chapter=GREATEST(chapter,1),updated_at=NOW() WHERE telegram_id=$1',uid)
            await story_log_once(con,uid,'به نگهبان گفتی برای فهمیدن راز جهان آمده‌ای، نه تصاحب آن. نگهبان راه تالار بیرونی را گشود.')
        return await say(q,'نگهبان چند لحظه خاموش می‌ماند و سپس راه را باز می‌کند: «پس هنوز امیدی هست. این تنها نخستین دروازه بود.» نگاهش روی نشانه‌ای که همراه خود آورده‌ای ثابت می‌ماند. راز شکاف هنوز کامل آشکار نشده است.',kb([[('📖 مرور ماجرا','story')],[('📔 دفترچه','story:journal')],[('🐾 همراهان','pet')],[('🌍 ادامه جهان','world')]]))
    if d=='quests':
        async with db.pool.acquire() as con:
            rows=await con.fetch('SELECT q.*,pq.progress,pq.completed FROM quests q LEFT JOIN player_quests pq ON pq.quest_code=q.code AND pq.telegram_id=$1 ORDER BY q.code',uid)
        buttons=[]; lines=['📜 مأموریت‌ها\n']
        for r in rows:
            lines.append(f"{r['name']} — {r['description']}\nپیشرفت: {r['progress'] or 0}/{r['goal']} | پاداش: {r['reward_gold']} طلا")
            if r['progress'] is None: buttons.append([(f"➕ پذیرش: {r['name']}",'accept:'+r['code'])])
        buttons.append([('⬅️ بازگشت','home')]); path=make_info_card('دفتر مأموریت‌ها',lines[1:] or ['هنوز مأموریتی ثبت نشده است.'],'QUEST LOG')
        with open(path,'rb') as photo: await q.message.reply_photo(photo=photo,caption='📜 پرونده مأموریت‌ها',reply_markup=kb(buttons))
        return await q.answer()
    if d.startswith('accept:'):
        code=d.split(':',1)[1]
        async with db.pool.acquire() as con: await con.execute('INSERT INTO player_quests(telegram_id,quest_code) VALUES($1,$2) ON CONFLICT DO NOTHING',uid,code)
        return await say(q,'✅ مأموریت پذیرفته شد.',kb([[('📜 مأموریت‌ها','quests')],[('⬅️ منو','home')]]))
    if d=='fight':
        async with db.pool.acquire() as con:
            learned=await con.fetch('SELECT skill_code,skill_name FROM player_skills WHERE telegram_id=$1 ORDER BY learned_at',uid)
        if learned:
            buttons=[[(f'⚡ {r["skill_name"]}',f'skill:use:{r["skill_code"]}')] for r in learned]
            buttons.append([('⚔️ حمله عادی','fight:basic')])
            buttons.append([('⬅️ منو','home')])
            return await say(q,'⚔️ انتخاب حرکت\nیک مهارت یا حمله عادی را انتخاب کن:',kb(buttons))
        enemy=random.randint(20,35); damage=max(1,p['str_stat']+random.randint(2,8)); hp=max(0,p['hp']-random.randint(3,10))
        if damage>=enemy:
            async with db.pool.acquire() as con:
                await con.execute('UPDATE players SET gold=gold+15,hp=$2 WHERE telegram_id=$1',uid,hp)
                await grant_exp(con,uid,25)
                await con.execute("UPDATE player_quests SET progress=LEAST(progress+1,(SELECT goal FROM quests WHERE code='forest_patrol')) WHERE telegram_id=$1 AND quest_code='forest_patrol' AND completed=FALSE",uid)
            msg=f'⚔️ پیروزی!\nموجود تمرینی شکست خورد.\n+۲۵ تجربه | +۱۵ طلا\nHP باقی‌مانده: {hp}'
        else:
            async with db.pool.acquire() as con: await con.execute('UPDATE players SET hp=$2 WHERE telegram_id=$1',uid,hp)
            msg=f'⚔️ نبرد تمام شد؛ موجود فرار کرد.\nHP باقی‌مانده: {hp}'
        return await say(q,msg,kb([[('⚔️ نبرد دوباره','fight')],[('📊 وضعیت','status')],[('⬅️ منو','home')]]))
    if d=='pet_manage':
        path=make_info_card('مدیریت همراهان',['همراه جدید را فقط با پیدا کردن و پیوند در جهان به دست می‌آوری.','/petlist — مشاهده همراهان','/petname شناسه نام — تغییر نام','/petactive شناسه — فعال‌سازی همراه'],'COMPANION MANAGEMENT')
        with open(path,'rb') as photo: await q.message.reply_photo(photo=photo,caption='🐾 مدیریت همراهان',reply_markup=back('pet'))
        return await q.answer()
    if d=='pet':
        async with db.pool.acquire() as con: pets=await con.fetch('SELECT * FROM companions WHERE telegram_id=$1 ORDER BY id',uid)
        if not pets:
            path=make_info_card('پیوند همراهان', ['در حال حاضر هیچ موجودی همراه تو نیست.','برای پیدا کردن همراه باید در زیست‌بوم‌های جهان با موجودات روبه‌رو شوی.','پس از رویارویی و تضعیف موجود، امکان تلاش برای اهلی‌سازی فراهم می‌شود.'],'COMPANION BOND')
            with open(path,'rb') as photo: await q.message.reply_photo(photo=photo,caption='🐾 همراه رایگان نیست؛ باید در جهان پیدایش کنی.',reply_markup=kb([[('🧭 بازگشت به جهان','world')],[('⬅️ منو','home')]]))
            return await q.answer()
        lines=[f"{x['name']} — {x['species']} | رتبه {x['rank']} | سطح {x['level']} | صمیمیت {x['bond']}" for x in pets]
        path=make_info_card('همراهان تو',lines,'COMPANION ARCHIVE')
        with open(path,'rb') as photo: await q.message.reply_photo(photo=photo,caption='🐾 پرونده همراهان',reply_markup=kb([[('🏋️ تمرین همراه (۲۰ طلا)','pet:train')],[('✨ تکامل همراه','pet:evolve')],[('📋 مدیریت همراهان','pet_manage')],[('⬅️ منو','home')]]))
        return await q.answer()
    if d=='market':
        return await say(q,'🏪 بازار دهکده\n❤️ معجون سلامتی — ۲۰ طلا (بازیابی ۳۵ HP)\n🔷 معجون مانا — ۲۵ طلا (بازیابی ۳۰ MP)\n🌿 گیاه دارویی — ۱۰ طلا',kb([[('❤️ معجون سلامتی — ۲۰ طلا','buy:potion')],[('🔷 معجون مانا — ۲۵ طلا','buy:mana_potion')],[('🌿 گیاه دارویی — ۱۰ طلا','buy:herb')],[('🎒 کوله‌پشتی','bag')],[('⬅️ بازگشت','home')]]))
    if d.startswith('buy:'):
        code=d.split(':',1)[1]; catalog={'potion':(20,'معجون سلامتی'),'mana_potion':(25,'معجون مانا'),'herb':(10,'گیاه دارویی')}
        if code not in catalog: return await q.answer('این کالا موجود نیست.',show_alert=True)
        price,name=catalog[code]
        async with db.pool.acquire() as con:
            async with con.transaction():
                row=await con.fetchrow('SELECT gold FROM players WHERE telegram_id=$1 FOR UPDATE',uid)
                if row['gold']<price: return await q.answer('طلای کافی نداری.',show_alert=True)
                await con.execute('UPDATE players SET gold=gold-$2 WHERE telegram_id=$1',uid,price)
                await con.execute('INSERT INTO inventory(telegram_id,item_code,item_name,quantity) VALUES($1,$2,$3,1) ON CONFLICT(telegram_id,item_code) DO UPDATE SET quantity=inventory.quantity+1',uid,code,name)
        return await say(q,f'✅ {name} خریداری شد و به کوله‌پشتی رفت.',kb([[('🎒 کوله‌پشتی','bag')],[('🏪 بازار','market')],[('⬅️ منو','home')]]))
    if d.startswith('item:use:'):
        code=d.split(':',2)[2]; specs={'potion':('معجون سلامتی',35,'hp'),'mana_potion':('معجون مانا',30,'mp')}
        if code not in specs: return await q.answer('این وسیله قابل استفاده نیست.',show_alert=True)
        name,amount,kind=specs[code]; col='hp' if kind=='hp' else 'mp'; maxcol='max_hp' if kind=='hp' else 'max_mp'
        async with db.pool.acquire() as con:
            async with con.transaction():
                item=await con.fetchrow('SELECT quantity FROM inventory WHERE telegram_id=$1 AND item_code=$2 FOR UPDATE',uid,code)
                if not item or item['quantity']<1: return await q.answer('از این معجون در کوله‌پشتی نداری.',show_alert=True)
                before=await con.fetchrow(f'SELECT {col},{maxcol} FROM players WHERE telegram_id=$1 FOR UPDATE',uid)
                if before[col]>=before[maxcol]: return await q.answer('این نوار همین حالا کامل است.',show_alert=True)
                after=min(before[maxcol],before[col]+amount); restored=after-before[col]
                await con.execute(f'UPDATE players SET {col}=$2 WHERE telegram_id=$1',uid,after)
                await con.execute('UPDATE inventory SET quantity=quantity-1 WHERE telegram_id=$1 AND item_code=$2',uid,code)
        label='سلامتی' if kind=='hp' else 'مانا'
        return await say(q,f'🧪 {name} مصرف شد.\n{label}: {before[col]} → {after} (+{restored})',kb([[('🎒 کوله‌پشتی','bag')],[('⚔️ ادامه ماجراجویی','world')]]))
    if d=='guild':
        async with db.pool.acquire() as con:
            mine=await con.fetchrow("SELECT g.id,g.name,gm.role FROM guild_members gm JOIN guilds g ON g.id=gm.guild_id WHERE gm.telegram_id=$1",uid)
            if mine:
                members=await con.fetchval('SELECT COUNT(*) FROM guild_members WHERE guild_id=$1',mine['id'])
                return await say(q,f"🏰 گیلد: {mine['name']}\nنقش: {mine['role']}\nاعضا: {members}",kb([[('🎁 کمک مالی ۱۰ طلا','guild:donate')],[('⬅️ منو','home')]]))
            rows=await con.fetch("SELECT id,name,(SELECT COUNT(*) FROM guild_members m WHERE m.guild_id=g.id) members FROM guilds g ORDER BY id DESC LIMIT 8")
        buttons=[[('➕ ساخت گیلد (۱۰۰ طلا)','guild:create')]]
        for g in rows: buttons.append([(f"عضویت {g['name']} ({g['members']})",f"guild:join:{g['id']}")])
        buttons.append([('⬅️ منو','home')])
        return await say(q,'🏰 گیلدها\nبرای ساخت گیلد ۱۰۰ طلا لازم است؛ یا به یکی از گیلدهای آزاد بپیوند.',kb(buttons))
    if d=='guild:create':
        async with db.pool.acquire() as con:
            async with con.transaction():
                p0=await con.fetchrow('SELECT gold,character_name FROM players WHERE telegram_id=$1 FOR UPDATE',uid)
                existing=await con.fetchval('SELECT 1 FROM guild_members WHERE telegram_id=$1',uid)
                if existing: return await say(q,'از قبل عضو یک گیلد هستی.',back('guild'))
                if p0['gold']<100: return await q.answer('۱۰۰ طلا لازم داری.',show_alert=True)
                name=(p0['character_name'] or 'ماجراجو')[:20]+f"-{uid%10000}"
                gid=await con.fetchval('INSERT INTO guilds(name,leader_id) VALUES($1,$2) RETURNING id',name,uid)
                await con.execute("INSERT INTO guild_members(guild_id,telegram_id,role) VALUES($1,$2,'leader')",gid,uid)
                await con.execute('UPDATE players SET gold=gold-100 WHERE telegram_id=$1',uid)
        return await say(q,f'🏰 گیلد «{name}» ساخته شد!',back('guild'))
    if d.startswith('guild:join:'):
        gid=int(d.rsplit(':',1)[1])
        async with db.pool.acquire() as con:
            async with con.transaction():
                if await con.fetchval('SELECT 1 FROM guild_members WHERE telegram_id=$1',uid): return await q.answer('ابتدا از گیلد فعلی خارج شو.',show_alert=True)
                exists=await con.fetchval('SELECT 1 FROM guilds WHERE id=$1',gid)
                if not exists: return await q.answer('این گیلد وجود ندارد.',show_alert=True)
                await con.execute("INSERT INTO guild_members(guild_id,telegram_id) VALUES($1,$2)",gid,uid)
        return await say(q,'✅ به گیلد پیوستی.',back('guild'))
    if d=='guild:donate':
        async with db.pool.acquire() as con:
            async with con.transaction():
                row=await con.fetchrow('SELECT gold FROM players WHERE telegram_id=$1 FOR UPDATE',uid)
                membership=await con.fetchrow('SELECT guild_id FROM guild_members WHERE telegram_id=$1',uid)
                if not membership:
                    return await q.answer('برای کمک مالی باید عضو گیلد باشی.',show_alert=True)
                if not row or row['gold']<10:
                    return await q.answer('۱۰ طلا لازم داری.',show_alert=True)
                await con.execute('UPDATE players SET gold=gold-10 WHERE telegram_id=$1',uid)
                await con.execute('UPDATE guilds SET treasury=treasury+10 WHERE id=$1',membership['guild_id'])
                await con.execute("INSERT INTO audit_log(actor_id,action,details) VALUES($1,'guild_donation',jsonb_build_object('guild_id',$2,'amount',10))",uid,membership['guild_id'])
        return await say(q,'🎁 ۱۰ طلا از موجودی تو کم و به خزانه گیلد اضافه شد.',back('guild'))
    if d=='dungeon':
        return await say(q,'🌀 سیاه‌چال‌های شخصی؛ هر ورود یک اجرای مستقل است. رتبه‌های بالاتر پاداش و خطر بیشتری دارند.',kb([[('E — سطح ۱','dungeon:enter:E'),('D — سطح ۵','dungeon:enter:D')],[('C — سطح ۱۲','dungeon:enter:C')],[('B — سطح ۲۰','dungeon:enter:B')],[('A — سطح ۳۰','dungeon:enter:A')],[('S — سطح ۴۵','dungeon:enter:S')],[('SS — سطح ۵۵','dungeon:enter:SS'),('EX — سطح ۶۰','dungeon:enter:EX')],[('🌍 باس جهان','worldboss')],[('📜 سابقه سیاه‌چال','dungeon:history')],[('👥 گروه سیاه‌چال','dungeon:partyhelp')],[('⬅️ منو','home')]]))
    if d=='dungeon:partyhelp': return await say(q,'👥 سیاه‌چال گروهی\nساخت: /partycreate رتبه\nپیوستن: /partyjoin شناسه\nشروع توسط رهبر: /partystart شناسه\n۲ تا ۴ بازیکن لازم است. رتبه‌ها: E D C B A S SS EX',back('dungeon'))
    if d=='dungeon:history':
        async with db.pool.acquire() as con:
            rows=await con.fetch('SELECT rank,status,reward_gold,reward_exp,created_at FROM dungeon_runs WHERE telegram_id=$1 ORDER BY id DESC LIMIT 8',uid)
        if not rows: return await say(q,'هنوز وارد سیاه‌چالی نشده‌ای.',back('dungeon'))
        text='📜 آخرین اجراهای سیاه‌چال\n'+'\n'.join(f"{r['rank']} | {'پاک‌سازی' if r['status']=='cleared' else 'شکست'} | {r['reward_gold']} طلا | {r['reward_exp']} تجربه" for r in rows)
        return await say(q,text,back('dungeon'))
    if d.startswith('dungeon:enter:'):
        rank=d.rsplit(':',1)[1]
        required={'E':1,'D':5,'C':12,'B':20,'A':30,'S':45,'SS':55,'EX':60}
        difficulty={'E':18,'D':35,'C':58,'B':88,'A':125,'S':175,'SS':240,'EX':330}
        exp_reward={'E':30,'D':65,'C':110,'B':190,'A':300,'S':480,'SS':700,'EX':1000}
        if rank not in required: return await q.answer('رتبه سیاه‌چال معتبر نیست.',show_alert=True)
        if p['level']<required[rank]: return await q.answer(f'برای این سیاه‌چال سطح {required[rank]} لازم است.',show_alert=True)
        power=p['str_stat']+p['agi']+p['vit']+p['int_stat']+p['wis']
        # Companion contributes a modest support bonus, without replacing player stats.
        async with db.pool.acquire() as con:
            companion=await con.fetchrow('SELECT rank,level,bond FROM companions WHERE telegram_id=$1 AND active=TRUE ORDER BY id LIMIT 1',uid)
        companion_bonus=(companion['level']//3 + companion['bond']//25 + {'E':0,'D':2,'C':5,'B':8,'A':12,'S':16,'SS':22,'EX':30}.get(companion['rank'],10)) if companion else 0
        roll=random.randint(0,20)
        win=power+companion_bonus+roll>=difficulty[rank]
        gold_ranges={'E':(20,45),'D':(45,80),'C':(80,130),'B':(130,210),'A':(210,330),'S':(330,500),'SS':(500,750),'EX':(750,1100)}
        gold=random.randint(*gold_ranges[rank]) if win else 0
        exp=exp_reward[rank] if win else max(10,exp_reward[rank]//8)
        shard_found=bool(win and random.random()<({'E':.15,'D':.2,'C':.25,'B':.35,'A':.45,'S':.6,'SS':.7,'EX':.8}[rank]))
        evolution_found=bool(win and rank in ('C','B','A','S','SS','EX') and random.random()<.18)
        awakening_found=bool(win and rank in ('B','A','S','SS','EX') and random.random()<.12)
        async with db.pool.acquire() as con:
            async with con.transaction():
                await con.execute('INSERT INTO dungeon_runs(telegram_id,rank,status,reward_gold,reward_exp) VALUES($1,$2,$3,$4,$5)',uid,rank,'cleared' if win else 'failed',gold,exp)
                await con.execute('UPDATE players SET gold=gold+$2 WHERE telegram_id=$1',uid,gold)
                await grant_exp(con,uid,exp)
                if shard_found: await con.execute("INSERT INTO inventory(telegram_id,item_code,item_name,quantity) VALUES($1,'dungeon_shard','تکه سیاه‌چال',1) ON CONFLICT(telegram_id,item_code) DO UPDATE SET quantity=inventory.quantity+1",uid)
                if evolution_found: await con.execute("INSERT INTO inventory(telegram_id,item_code,item_name,quantity) VALUES($1,'evolution_core','هسته تکامل',1) ON CONFLICT(telegram_id,item_code) DO UPDATE SET quantity=inventory.quantity+1",uid)
                if awakening_found: await con.execute("INSERT INTO inventory(telegram_id,item_code,item_name,quantity) VALUES($1,'awakening_core','هسته بیداری',1) ON CONFLICT(telegram_id,item_code) DO UPDATE SET quantity=inventory.quantity+1",uid)
        result=('🏆 سیاه‌چال پاک‌سازی شد!' if win else '🌀 این بار نتوانستی سیاه‌چال را پاک‌سازی کنی.')+f'\nرتبه: {rank} | قدرت همراه: +{companion_bonus}\n+{gold} طلا | +{exp} تجربه'+('\n🧩 تکه سیاه‌چال پیدا کردی.' if shard_found else '')+('\n✨ هسته تکامل پیدا کردی!' if evolution_found else '')+('\n🌟 هسته بیداری پیدا کردی!' if awakening_found else '')
        return await say(q,result,back('dungeon'))
    if d=='worldboss':
        async with db.pool.acquire() as con:
            async with con.transaction():
                boss=await con.fetchrow('SELECT * FROM world_boss_event WHERE id=1 FOR UPDATE')
                if not boss:
                    await con.execute("INSERT INTO world_boss_event(id,boss_name,max_hp,hp,status) VALUES(1,'نگهبان شکاف',50000,50000,'active') ON CONFLICT DO NOTHING")
                    boss=await con.fetchrow('SELECT * FROM world_boss_event WHERE id=1 FOR UPDATE')
                if boss['status']=='defeated' and boss['defeated_at'] and (datetime.datetime.now(datetime.timezone.utc)-boss['defeated_at']).total_seconds()>21600:
                    await con.execute('DELETE FROM world_boss_participants WHERE event_id=1')
                    await con.execute("UPDATE world_boss_event SET hp=max_hp,status='active',started_at=NOW(),defeated_at=NULL WHERE id=1")
                    boss=await con.fetchrow('SELECT * FROM world_boss_event WHERE id=1')
        buttons=[[('⚔️ حمله به باس جهان','worldboss:attack')]] if boss['status']=='active' else []
        buttons += [[('🔄 تازه‌سازی','worldboss')],[('⬅️ سیاه‌چال‌ها','dungeon')]]
        return await say(q,f"🌍 رویداد جهانی: {boss['boss_name']}\nHP مشترک: {boss['hp']:,}/{boss['max_hp']:,}\nوضعیت: {'فعال' if boss['status']=='active' else 'شکست‌خورده'}\nهر بازیکن می‌تواند در هر ۳۰ ثانیه یک حمله ثبت کند.\nپاداش مشارکت پس از شکست باس پرداخت می‌شود.",kb(buttons))
    if d=='worldboss:attack':
        damage=max(1,p['str_stat']+p['agi']+p['int_stat']+random.randint(5,15))
        async with db.pool.acquire() as con:
            async with con.transaction():
                boss=await con.fetchrow('SELECT * FROM world_boss_event WHERE id=1 FOR UPDATE')
                if not boss or boss['status']!='active': return await q.answer('رویداد فعالی وجود ندارد.',show_alert=True)
                last=await con.fetchval('SELECT attacked_at FROM world_boss_participants WHERE event_id=$1 AND telegram_id=$2 FOR UPDATE',boss['id'],uid)
                if last and (datetime.datetime.now(datetime.timezone.utc)-last).total_seconds()<30:
                    return await q.answer('برای حمله بعدی باید ۳۰ ثانیه صبر کنی.',show_alert=True)
                new_hp=max(0,boss['hp']-damage)
                await con.execute("UPDATE world_boss_event SET hp=$1,status=$2,defeated_at=CASE WHEN $2='defeated' THEN NOW() ELSE defeated_at END WHERE id=1",new_hp,'defeated' if new_hp==0 else 'active')
                await con.execute("INSERT INTO world_boss_participants(event_id,telegram_id,total_damage,attacked_at) VALUES($1,$2,$3,NOW()) ON CONFLICT(event_id,telegram_id) DO UPDATE SET total_damage=world_boss_participants.total_damage+EXCLUDED.total_damage,attacked_at=NOW()",boss['id'],uid,damage)
                defeated=new_hp==0
                if defeated:
                    participants=await con.fetch('SELECT telegram_id FROM world_boss_participants WHERE event_id=$1',boss['id'])
                    for participant in participants:
                        await con.execute('UPDATE players SET gold=gold+150 WHERE telegram_id=$1',participant['telegram_id'])
                        await grant_exp(con,participant['telegram_id'],180)
                    await con.execute("INSERT INTO inventory(telegram_id,item_code,item_name,quantity) SELECT telegram_id,'world_core','هسته نگهبان جهان',1 FROM world_boss_participants WHERE event_id=$1 ON CONFLICT(telegram_id,item_code) DO UPDATE SET quantity=inventory.quantity+1",boss['id'])
        return await say(q,f'⚔️ {damage} آسیب به باس جهان وارد کردی.\nHP باقی‌مانده: {new_hp:,}'+('\n🏆 باس شکست خورد! به همه مشارکت‌کنندگان ۱۵۰ طلا، ۱۸۰ تجربه و یک هسته نگهبان جهان داده شد.' if defeated else ''),kb([[('🌍 وضعیت باس','worldboss')],[('⬅️ سیاه‌چال‌ها','dungeon')]]))
    if d=='equipment':
        async with db.pool.acquire() as con:
            rows=await con.fetch('SELECT * FROM player_equipment WHERE telegram_id=$1',uid)
            inv=await con.fetch("SELECT item_code,item_name,quantity FROM inventory WHERE telegram_id=$1 AND quantity>0 AND item_code IN ('starter_gear','iron_sword','hunter_bow','mage_staff')",uid)
        lines=['🛡️ تجهیزات فعال:']+[f"{r['slot']}: {r['item_name']} (+{r['bonus']})" for r in rows]
        buttons=[]
        for it in inv: buttons.append([(f"تجهیز {it['item_name']}",f"equip:{it['item_code']}")])
        buttons.append([('⬅️ منو','home')])
        path=make_info_card('تجهیزات ماجراجو',lines+['وسایل قابل تجهیز:'],'EQUIPMENT / LOADOUT')
        await q.answer()
        with open(path,'rb') as photo: await q.message.reply_photo(photo=photo,caption='🛡️ تجهیزات و جایگاه‌های فعال',reply_markup=kb(buttons))
        return
    if d.startswith('equip:'):
        code=d.split(':',1)[1]; gear={'starter_gear':('armor','لباس مبتدی',2),'iron_sword':('weapon','شمشیر آهنی',4),'hunter_bow':('weapon','کمان شکارچی',4),'mage_staff':('weapon','عصای جادو',4)}
        if code not in gear: return await q.answer('وسیله نامعتبر است.',show_alert=True)
        slot,name,bonus=gear[code]
        async with db.pool.acquire() as con:
            has=await con.fetchval('SELECT quantity FROM inventory WHERE telegram_id=$1 AND item_code=$2',uid,code)
            if not has: return await q.answer('این وسیله را نداری.',show_alert=True)
            await con.execute('INSERT INTO player_equipment(telegram_id,slot,item_code,item_name,bonus) VALUES($1,$2,$3,$4,$5) ON CONFLICT(telegram_id,slot) DO UPDATE SET item_code=$3,item_name=$4,bonus=$5',uid,slot,code,name,bonus)
        return await say(q,f'✅ {name} تجهیز شد.',back('equipment'))
    if d=='craft':
        return await say(q,'🧪 دستورهای ساخت\nمعجون کوچک: ۲ گیاه دارویی + ۵ طلا\nشمشیر آهنی: ۳ سنگ معدن + ۲۰ طلا',kb([[('ساخت معجون','craft:potion')],[('ساخت شمشیر آهنی','craft:sword')],[('⬅️ منو','home')]]))
    if d.startswith('craft:'):
        code=d.split(':',1)[1]; recipe={'potion':('herb','گیاه دارویی',2,5,'potion','معجون کوچک'),'sword':('ore','سنگ معدن',3,20,'iron_sword','شمشیر آهنی')}
        if code not in recipe: return await q.answer('دستور نامعتبر است.',show_alert=True)
        need,item,qty,cost,outcode,outname=recipe[code]
        async with db.pool.acquire() as con:
            async with con.transaction():
                have=await con.fetchrow('SELECT quantity FROM inventory WHERE telegram_id=$1 AND item_code=$2 FOR UPDATE',uid,need)
                wallet=await con.fetchrow('SELECT gold FROM players WHERE telegram_id=$1 FOR UPDATE',uid)
                if not have or have['quantity']<qty or wallet['gold']<cost: return await q.answer(f'{qty} عدد {item} و {cost} طلا لازم داری.',show_alert=True)
                await con.execute('UPDATE inventory SET quantity=quantity-$3 WHERE telegram_id=$1 AND item_code=$2',uid,need,qty)
                await con.execute('UPDATE players SET gold=gold-$2 WHERE telegram_id=$1',uid,cost)
                await con.execute('INSERT INTO inventory(telegram_id,item_code,item_name,quantity) VALUES($1,$2,$3,1) ON CONFLICT(telegram_id,item_code) DO UPDATE SET quantity=inventory.quantity+1',uid,outcode,outname)
        return await say(q,f'✅ {outname} ساخته شد.',back('craft'))
    if d=='jobs':
        jobs=[('gatherer','گیاه‌چین'),('miner','معدن‌کار'),('hunter','شکارچی')]
        buttons=[[('شروع کار: '+n,'job:'+code)] for code,n in jobs]
        async with db.pool.acquire() as con: rows=await con.fetch('SELECT job_name,level,xp FROM player_jobs WHERE telegram_id=$1',uid)
        text='🧑‍🌾 مشاغل\n'+('\n'.join(f"{r['job_name']} — سطح {r['level']} | XP {r['xp']}" for r in rows) if rows else 'هنوز شغلی انتخاب نکردی.')
        buttons.append([('⬅️ منو','home')]); path=make_info_card('دفتر مشاغل',text.split('\n')[1:],'PROFESSION / WORK RECORD')
        await q.answer()
        with open(path,'rb') as photo: await q.message.reply_photo(photo=photo,caption='🧑‍🌾 شغل‌ها و فعالیت‌های تو',reply_markup=kb(buttons))
        return
    if d.startswith('job:'):
        code=d.split(':',1)[1]; names={'gatherer':'گیاه‌چین','miner':'معدن‌کار','hunter':'شکارچی'}
        if code not in names: return await q.answer('شغل نامعتبر است.',show_alert=True)
        async with db.pool.acquire() as con:
            async with con.transaction():
                await con.execute('INSERT INTO player_jobs(telegram_id,job_code,job_name) VALUES($1,$2,$3) ON CONFLICT(telegram_id,job_code) DO UPDATE SET xp=player_jobs.xp+5,level=CASE WHEN player_jobs.xp+5>=100 THEN player_jobs.level+1 ELSE player_jobs.level END',uid,code,names[code])
                if code=='gatherer': await con.execute("INSERT INTO inventory(telegram_id,item_code,item_name,quantity) VALUES($1,'herb','گیاه دارویی',2) ON CONFLICT(telegram_id,item_code) DO UPDATE SET quantity=inventory.quantity+2",uid)
                elif code=='miner': await con.execute("INSERT INTO inventory(telegram_id,item_code,item_name,quantity) VALUES($1,'ore','سنگ معدن',2) ON CONFLICT(telegram_id,item_code) DO UPDATE SET quantity=inventory.quantity+2",uid)
                else: await con.execute('UPDATE players SET gold=gold+12 WHERE telegram_id=$1',uid)
        return await say(q,f'🧑‍🌾 فعالیت شغلی «{names[code]}» انجام شد و مهارتت پیشرفت کرد.',back('jobs'))
    if d=='house':
        async with db.pool.acquire() as con:
            h=await con.fetchrow('SELECT * FROM player_houses WHERE telegram_id=$1',uid)
            if not h: await con.execute('INSERT INTO player_houses(telegram_id) VALUES($1)',uid); h={'house_level':1,'farm_level':0}
        path=make_info_card('خانه و مزرعه',[f"سطح خانه: {h['house_level']}",f"سطح مزرعه: {h['farm_level']}",'خانه محل استراحت و توسعه دارایی‌های شخصی توست.'],'HOMESTEAD / FARM')
        await q.answer()
        with open(path,'rb') as photo: await q.message.reply_photo(photo=photo,caption='🏡 املاک و مزرعه شخصی',reply_markup=kb([[('ارتقای خانه (۱۰۰ طلا)','house:upgrade')],[('کاشت گیاه (۱۰ طلا)','house:farm')],[('⬅️ منو','home')]]))
        return
    if d=='house:upgrade':
        async with db.pool.acquire() as con:
            async with con.transaction():
                row=await con.fetchrow('SELECT gold FROM players WHERE telegram_id=$1 FOR UPDATE',uid)
                if row['gold']<100: return await q.answer('۱۰۰ طلا لازم داری.',show_alert=True)
                await con.execute('UPDATE players SET gold=gold-100 WHERE telegram_id=$1',uid)
                await con.execute('INSERT INTO player_houses(telegram_id) VALUES($1) ON CONFLICT(telegram_id) DO UPDATE SET house_level=player_houses.house_level+1,updated_at=NOW()',uid)
        return await say(q,'🏡 خانه‌ات ارتقا یافت.',back('house'))
    if d=='house:farm':
        async with db.pool.acquire() as con:
            async with con.transaction():
                row=await con.fetchrow('SELECT gold FROM players WHERE telegram_id=$1 FOR UPDATE',uid)
                if row['gold']<10: return await q.answer('۱۰ طلا لازم داری.',show_alert=True)
                await con.execute('UPDATE players SET gold=gold-10 WHERE telegram_id=$1',uid)
                await con.execute('INSERT INTO inventory(telegram_id,item_code,item_name,quantity) VALUES($1,\'herb\',\'گیاه دارویی\',3) ON CONFLICT(telegram_id,item_code) DO UPDATE SET quantity=inventory.quantity+3',uid)
        return await say(q,'🌱 محصول مزرعه آماده برداشت شد: ۳ گیاه دارویی.',back('house'))
    if d=='achievements':
        async with db.pool.acquire() as con:
            await con.execute("INSERT INTO player_achievements(telegram_id,code) SELECT $1,'first_login' WHERE NOT EXISTS(SELECT 1 FROM player_achievements WHERE telegram_id=$1 AND code='first_login')",uid)
            rows=await con.fetch('SELECT code,unlocked_at FROM player_achievements WHERE telegram_id=$1 ORDER BY unlocked_at',uid)
        lines=['• '+({'first_login':'اولین قدم','explorer':'جهان‌گرد','dungeon_clear':'سیاه‌چال‌پیما'}.get(r['code'],r['code'])) for r in rows] or ['هنوز دستاوردی باز نشده است.','با پیشرفت در داستان، اکتشاف و نبرد دستاوردهای تازه می‌گیری.']
        path=make_info_card('تالار دستاوردها',lines,'ACHIEVEMENTS / RECORDS')
        await q.answer()
        with open(path,'rb') as photo: await q.message.reply_photo(photo=photo,caption='🏆 افتخارات ثبت‌شده',reply_markup=back())
        return
    if d=='daily':
        async with db.pool.acquire() as con:
            async with con.transaction():
                last=await con.fetchval('SELECT last_claim FROM player_daily WHERE telegram_id=$1 FOR UPDATE',uid)
                today=await con.fetchval('SELECT CURRENT_DATE')
                if last==today: return await q.answer('جایزه امروز را قبلاً گرفتی.',show_alert=True)
                await con.execute('INSERT INTO player_daily(telegram_id,last_claim) VALUES($1,CURRENT_DATE) ON CONFLICT(telegram_id) DO UPDATE SET last_claim=CURRENT_DATE',uid)
                await con.execute('UPDATE players SET gold=gold+50 WHERE telegram_id=$1',uid)
                await grant_exp(con,uid,20)
        return await say(q,'🎁 جایزه روزانه دریافت شد: ۵۰ طلا و ۲۰ تجربه.',back())
    if d=='settings': return await say(q,f'⚙️ تنظیمات\nشناسه: {uid}\nزبان: فارسی',back())
    if d=='settings': return await say(q,f'⚙️ تنظیمات\nشناسه: {uid}\nزبان: فارسی',back())
    return await say(q,'این بخش در نسخه فعلی فعال نیست.',back())

async def duel_command(update, context):
    uid=update.effective_user.id
    if not context.args or not context.args[0].isdigit():
        return await update.message.reply_text('روش استفاده: /duel شناسه_تلگرام_بازیکن')
    target=int(context.args[0])
    if target==uid: return await update.message.reply_text('نمی‌توانی خودت را به مبارزه دعوت کنی.')
    a=await db.player(uid); b=await db.player(target)
    if not a or not a['character_name'] or not b or not b['character_name']:
        return await update.message.reply_text('هر دو بازیکن باید قبلاً در بازی شخصیت ساخته باشند.')
    async with db.pool.acquire() as con:
        duel=await con.fetchrow("INSERT INTO pvp_duels(challenger_id,target_id,status) VALUES($1,$2,'pending') RETURNING id",uid,target)
    try:
        await context.bot.send_message(target,
            f"⚔️ {a['character_name']} تو را به مبارزه دوستانه دعوت کرده است.",
            reply_markup=kb([[('قبول مبارزه',f'duel:accept:{duel["id"]}')],[('رد دعوت',f'duel:decline:{duel["id"]}')]]))
    except Exception:
        async with db.pool.acquire() as con: await con.execute("UPDATE pvp_duels SET status='cancelled' WHERE id=$1",duel['id'])
        return await update.message.reply_text('ارسال دعوت ممکن نشد؛ بازیکن باید ابتدا ربات را باز کرده باشد.')
    await update.message.reply_text('دعوت مبارزه ارسال شد. تا پاسخ بازیکن منتظر بمان.')

async def sell_command(update, context):
    uid=update.effective_user.id
    if len(context.args)!=3 or not context.args[1].isdigit() or not context.args[2].isdigit():
        return await update.message.reply_text('روش استفاده: /sell کد_آیتم تعداد قیمت_هر_واحد\nمثال: /sell herb 2 15')
    code=context.args[0].lower(); qty=int(context.args[1]); price=int(context.args[2])
    if qty<1 or qty>1000 or price<1 or price>10000000: return await update.message.reply_text('تعداد یا قیمت خارج از محدوده است.')
    async with db.pool.acquire() as con:
        async with con.transaction():
            item=await con.fetchrow('SELECT item_name,quantity FROM inventory WHERE telegram_id=$1 AND item_code=$2 FOR UPDATE',uid,code)
            if not item or item['quantity']<qty: return await update.message.reply_text('این تعداد از آیتم را در کوله‌پشتی نداری.')
            await con.execute('UPDATE inventory SET quantity=quantity-$3 WHERE telegram_id=$1 AND item_code=$2',uid,code,qty)
            await con.execute("INSERT INTO market_listings(seller_id,item_code,item_name,quantity,price,status) VALUES($1,$2,$3,$4,$5,'active')",uid,code,item['item_name'],qty,price)
    await update.message.reply_text(f'✅ آگهی ثبت شد: {item["item_name"]} × {qty} | قیمت هر واحد: {price} طلا')


async def rank_command(update, context):
    uid = update.effective_user.id
    async with db.pool.acquire() as con:
        rows = await con.fetch("""
          SELECT character_name,level,exp,pvp_wins
          FROM players WHERE character_name IS NOT NULL
          ORDER BY level DESC,exp DESC,pvp_wins DESC LIMIT 10
        """)
        mine = await con.fetchrow("""
          SELECT pos FROM (
            SELECT telegram_id,ROW_NUMBER() OVER(ORDER BY level DESC,exp DESC,pvp_wins DESC) AS pos
            FROM players WHERE character_name IS NOT NULL
          ) ranked WHERE telegram_id=$1
        """, uid)
    lines = ["🏆 رتبه‌بندی بازیکنان"]
    for i, row in enumerate(rows, 1):
        lines.append(f"{i}. {row['character_name']} | سطح {row['level']} | برد PvP: {row['pvp_wins']}")
    lines.append(f"\nرتبه تو: {mine['pos'] if mine else 'ثبت نشده'}")
    await update.message.reply_text("\n".join(lines))

async def guildrank_command(update, context):
    async with db.pool.acquire() as con:
        rows = await con.fetch("""
          SELECT g.id,g.name,g.rating,g.treasury,COUNT(m.telegram_id) AS members
          FROM guilds g LEFT JOIN guild_members m ON m.guild_id=g.id
          GROUP BY g.id ORDER BY g.rating DESC,g.treasury DESC LIMIT 10
        """)
    if not rows:
        return await update.message.reply_text("🏰 هنوز گیلدی ساخته نشده است.")
    lines = ["🏰 رتبه‌بندی گیلدها"]
    for i, row in enumerate(rows, 1):
        lines.append(f"{i}. {row['name']} | امتیاز {row['rating']} | اعضا {row['members']} | خزانه {row['treasury']} طلا")
    await update.message.reply_text("\n".join(lines))

async def guildwar_command(update, context):
    uid = update.effective_user.id
    if not context.args or not context.args[0].isdigit():
        return await update.message.reply_text("روش استفاده: /guildwar شناسه_گیلد_حریف")
    target_gid = int(context.args[0])
    async with db.pool.acquire() as con:
        mine = await con.fetchrow("""
          SELECT g.id,g.name FROM guilds g
          JOIN guild_members m ON m.guild_id=g.id
          WHERE m.telegram_id=$1 AND m.role='leader'
        """, uid)
        target = await con.fetchrow("SELECT id,name FROM guilds WHERE id=$1", target_gid)
        if not mine:
            return await update.message.reply_text("فقط رهبر گیلد می‌تواند پیشنهاد جنگ بدهد.")
        if not target or target_gid == mine["id"]:
            return await update.message.reply_text("شناسه گیلد مقصد معتبر نیست.")
        exists = await con.fetchval("""
          SELECT id FROM guild_wars WHERE status='pending'
          AND ((challenger_guild=$1 AND target_guild=$2) OR (challenger_guild=$2 AND target_guild=$1))
        """, mine["id"], target_gid)
        if exists:
            return await update.message.reply_text("برای این دو گیلد دعوت در انتظار وجود دارد.")
        war = await con.fetchrow("""
          INSERT INTO guild_wars(challenger_guild,target_guild)
          VALUES($1,$2) RETURNING id
        """, mine["id"], target_gid)
        leaders = await con.fetch("""
          SELECT telegram_id FROM guild_members
          WHERE guild_id=$1 AND role='leader'
        """, target_gid)
    markup = kb([[("پذیرش", f"gwar:accept:{war['id']}")],
                 [("رد", f"gwar:decline:{war['id']}")]])
    sent = False
    for leader in leaders:
        try:
            await context.bot.send_message(
                leader["telegram_id"],
                f"⚔️ گیلد «{mine['name']}» به گیلد «{target['name']}» پیشنهاد جنگ داده است.",
                reply_markup=markup
            )
            sent = True
        except Exception:
            pass
    await update.message.reply_text(
        "دعوت جنگ گیلدی ثبت و ارسال شد." if sent
        else "دعوت ثبت شد؛ اما پیام ارسال نشد. رهبر مقصد باید قبلاً ربات را باز کرده باشد."
    )

async def bounty_command(update, context):
    uid = update.effective_user.id
    if len(context.args) != 2 or not all(x.isdigit() for x in context.args):
        return await update.message.reply_text("روش استفاده: /bounty شناسه_بازیکن مبلغ")
    target, reward = map(int, context.args)
    if target == uid or not 10 <= reward <= 1_000_000_000:
        return await update.message.reply_text("هدف یا مبلغ معتبر نیست.")
    async with db.pool.acquire() as con:
        async with con.transaction():
            creator = await con.fetchrow("SELECT gold FROM players WHERE telegram_id=$1 FOR UPDATE", uid)
            target_name = await con.fetchval("SELECT character_name FROM players WHERE telegram_id=$1", target)
            if not creator or not target_name:
                return await update.message.reply_text("بازیکن هدف باید در بازی شخصیت ساخته باشد.")
            if creator["gold"] < reward:
                return await update.message.reply_text("طلای کافی نداری.")
            await con.execute("UPDATE players SET gold=gold-$2 WHERE telegram_id=$1", uid, reward)
            await con.execute("""
              INSERT INTO player_bounties(creator_id,target_id,reward,status)
              VALUES($1,$2,$3,'open')
            """, uid, target, reward)
    await update.message.reply_text(
        f"🎯 جایزه برای «{target_name}» ثبت شد.\n"
        f"{reward} طلا از موجودی تو کسر و در وضعیت امانی قرار گرفت.\n"
        "اگر هدف در دوئل PvP شکست بخورد، جایزه به برنده پرداخت می‌شود."
    )

async def bounties_command(update, context):
    async with db.pool.acquire() as con:
        rows = await con.fetch("""
          SELECT b.id,p.character_name,b.reward
          FROM player_bounties b
          JOIN players p ON p.telegram_id=b.target_id
          WHERE b.status='open' ORDER BY b.created_at DESC LIMIT 15
        """)
    if not rows:
        return await update.message.reply_text("🎯 جایزه فعالی ثبت نشده است.")
    lines = ["🎯 جایزه‌های فعال"]
    for row in rows:
        lines.append(f"#{row['id']} | {row['character_name']} | {row['reward']} طلا")
    await update.message.reply_text("\n".join(lines))

async def asknpc_command(update, context):
    if not context.args: return await update.message.reply_text('روش: /asknpc سوالت را بنویس')
    context.args.insert(0,'librarian')
    await talknpc_command(update,context)

async def petcapture_command(update, context):
    await update.message.reply_text('🐾 همراه را نمی‌توان با پرداخت طلا خرید یا فوراً احضار کرد. باید در جهان با یک موجود روبه‌رو شوی، آن را در نبرد تضعیف کنی و سپس برای پیوند تلاش کنی. از منوی جهان مسیر فرعی را جست‌وجو کن.')

async def petname_command(update, context):
    args=context.args
    if len(args)<2 or not args[0].isdigit(): return await update.message.reply_text('روش: /petname شناسه نام_جدید')
    pid=int(args[0]); name=' '.join(args[1:])[:30]
    async with db.pool.acquire() as con: result=await con.execute('UPDATE companions SET name=$3 WHERE id=$1 AND telegram_id=$2',pid,update.effective_user.id,name)
    await update.message.reply_text('✅ نام همراه تغییر کرد.' if result.endswith('1') else 'همراهی با این شناسه پیدا نشد.')

async def petactive_command(update, context):
    if not context.args or not context.args[0].isdigit(): return await update.message.reply_text('روش: /petactive شناسه')
    uid=update.effective_user.id; pid=int(context.args[0])
    async with db.pool.acquire() as con:
        async with con.transaction():
            pet=await con.fetchrow('SELECT id FROM companions WHERE id=$1 AND telegram_id=$2 FOR UPDATE',pid,uid)
            if not pet: return await update.message.reply_text('این همراه متعلق به تو نیست.')
            await con.execute('UPDATE companions SET active=FALSE WHERE telegram_id=$1',uid)
            await con.execute('UPDATE companions SET active=TRUE WHERE id=$1',pid)
    await update.message.reply_text('✅ همراه فعال تغییر کرد.')

async def petlist_command(update, context):
    async with db.pool.acquire() as con: rows=await con.fetch('SELECT id,name,species,rank,level,xp,bond,active FROM companions WHERE telegram_id=$1 ORDER BY id',update.effective_user.id)
    if not rows: return await update.message.reply_text('هنوز همراهی نداری. /petcapture')
    lines=['🐾 همراهان تو:']
    for r in rows: lines.append(f"#{r['id']} {r['name']} ({r['species']}) | {r['rank']} سطح {r['level']} | XP {r['xp']} | صمیمیت {r['bond']} | {'فعال' if r['active'] else 'ذخیره'}")
    await update.message.reply_text('\n'.join(lines)+'\n/petname ID نام | /petactive ID | /petcapture')

async def partycreate_command(update, context):
    uid=update.effective_user.id; rank=context.args[0].upper() if context.args else 'E'
    if rank not in {'E','D','C','B','A','S','SS','EX'}: return await update.message.reply_text('رتبه مجاز: E D C B A S SS EX')
    async with db.pool.acquire() as con:
        async with con.transaction():
            if await con.fetchval('SELECT 1 FROM dungeon_party_members WHERE telegram_id=$1 AND result IS NULL',uid): return await update.message.reply_text('در یک گروه دیگر عضو هستی.')
            party=await con.fetchrow("INSERT INTO dungeon_parties(leader_id,rank) VALUES($1,$2) RETURNING id",uid,rank)
            await con.execute('INSERT INTO dungeon_party_members(party_id,telegram_id) VALUES($1,$2)',party['id'],uid)
    await update.message.reply_text(f"گروه #{party['id']} ساخته شد؛ رتبه {rank}. پیوستن: /partyjoin {party['id']} | شروع: /partystart {party['id']}")

async def partyjoin_command(update, context):
    if not context.args or not context.args[0].isdigit(): return await update.message.reply_text('روش: /partyjoin شناسه')
    uid=update.effective_user.id; pid=int(context.args[0])
    async with db.pool.acquire() as con:
        async with con.transaction():
            party=await con.fetchrow("SELECT * FROM dungeon_parties WHERE id=$1 AND status='forming' FOR UPDATE",pid)
            if not party: return await update.message.reply_text('گروه فعال برای عضویت پیدا نشد.')
            if await con.fetchval('SELECT 1 FROM dungeon_party_members WHERE telegram_id=$1 AND result IS NULL',uid): return await update.message.reply_text('در یک گروه دیگر عضو هستی.')
            count=await con.fetchval('SELECT COUNT(*) FROM dungeon_party_members WHERE party_id=$1',pid)
            if count>=4: return await update.message.reply_text('ظرفیت گروه ۴ نفر است.')
            minimum={'E':1,'D':5,'C':12,'B':20,'A':30,'S':45,'SS':55,'EX':60}[party['rank']]
            level=await con.fetchval('SELECT level FROM players WHERE telegram_id=$1',uid)
            if level is None or level<minimum: return await update.message.reply_text(f'حداقل سطح لازم: {minimum}')
            await con.execute('INSERT INTO dungeon_party_members(party_id,telegram_id) VALUES($1,$2)',pid,uid)
    await update.message.reply_text(f'به گروه #{pid} پیوستی.')

async def partystart_command(update, context):
    if not context.args or not context.args[0].isdigit(): return await update.message.reply_text('روش: /partystart شناسه')
    uid=update.effective_user.id; pid=int(context.args[0]); rank_min={'E':1,'D':5,'C':12,'B':20,'A':30,'S':45,'SS':55,'EX':60}
    enemy_hp_by_rank={'E':180,'D':300,'C':520,'B':850,'A':1300,'S':1900,'SS':2700,'EX':3800}
    async with db.pool.acquire() as con:
        async with con.transaction():
            party=await con.fetchrow("SELECT * FROM dungeon_parties WHERE id=$1 AND status='forming' FOR UPDATE",pid)
            if not party or party['leader_id']!=uid: return await update.message.reply_text('فقط رهبر گروه می‌تواند شروع کند.')
            members=await con.fetch('SELECT m.telegram_id,p.character_name,p.level,p.hp,p.max_hp,p.str_stat,p.agi,p.vit,p.int_stat FROM dungeon_party_members m JOIN players p USING(telegram_id) WHERE m.party_id=$1 ORDER BY m.joined_at FOR UPDATE OF p',pid)
            if not 2<=len(members)<=4: return await update.message.reply_text('برای شروع ۲ تا ۴ بازیکن لازم است.')
            minimum=rank_min[party['rank']]
            if any(x['level']<minimum for x in members): return await update.message.reply_text(f'همه اعضا باید حداقل سطح {minimum} داشته باشند.')
            enemy_hp=enemy_hp_by_rank[party['rank']]
            await con.execute("UPDATE dungeon_parties SET status='started',started_at=NOW(),enemy_name=$2,enemy_hp=$3,enemy_max_hp=$3,round_no=1,turn_index=0,room_no=1,room_count=5,dungeon_seed=$4,battle_log='نبرد چنداتاقی آغاز شد.' WHERE id=$1",pid,'نگهبان '+party['rank'],enemy_hp,random.randint(100000,999999))
            await con.execute("INSERT INTO dungeon_room_log(party_id,room_no,room_type,enemy_name) VALUES($1,1,'combat',$2) ON CONFLICT DO NOTHING",pid,'نگهبان '+party['rank'])
            for m in members:
                hp=max(1,int(m['max_hp']))
                await con.execute('UPDATE dungeon_party_members SET current_hp=$3,max_hp=$3,acted_round=0,guard_until_round=0 WHERE party_id=$1 AND telegram_id=$2',pid,m['telegram_id'],hp)
    await update.message.reply_text(f'''🌀 سیاه‌چال گروهی #{pid} آغاز شد!\nدشمن: نگهبان {party["rank"]} | HP: {enemy_hp}\nهر عضو در هر دور یک اقدام دارد:\n/partyattack {pid} — حمله\n/partyguard {pid} — دفاع\n/partyheal {pid} — درمان گروهی\n/partystatus {pid} — وضعیت نبرد''')

async def party_status_command(update, context):
    if not context.args or not context.args[0].isdigit(): return await update.message.reply_text('روش: /partystatus شناسه')
    pid=int(context.args[0]); uid=update.effective_user.id
    async with db.pool.acquire() as con:
        party=await con.fetchrow('SELECT * FROM dungeon_parties WHERE id=$1',pid)
        if not party: return await update.message.reply_text('گروه پیدا نشد.')
        member=await con.fetchval('SELECT 1 FROM dungeon_party_members WHERE party_id=$1 AND telegram_id=$2',pid,uid)
        if not member: return await update.message.reply_text('فقط اعضای گروه وضعیت نبرد را می‌بینند.')
        rows=await con.fetch('SELECT m.telegram_id,m.current_hp,m.max_hp,m.acted_round,p.character_name FROM dungeon_party_members m JOIN players p USING(telegram_id) WHERE m.party_id=$1 ORDER BY m.joined_at',pid)
    lines=[f'🌀 گروه #{pid} | وضعیت: {party["status"]}',f'{party["enemy_name"]}: {party["enemy_hp"]}/{party["enemy_max_hp"]} HP',f'دور: {party["round_no"]}']
    lines += [f'{r["character_name"]}: {r["current_hp"]}/{r["max_hp"]} HP | {"اقدام کرده" if r["acted_round"]==party["round_no"] else "منتظر اقدام"}' for r in rows]
    await update.message.reply_text('\n'.join(lines))

async def party_action(update, context, action):
    if not context.args or not context.args[0].isdigit(): return await update.message.reply_text(f'روش: /party{action} شناسه')
    pid=int(context.args[0]); uid=update.effective_user.id; message=''
    golds={'E':30,'D':60,'C':110,'B':180,'A':280,'S':420,'SS':650,'EX':1000}; exps={'E':25,'D':45,'C':75,'B':110,'A':160,'S':220,'SS':300,'EX':420}
    async with db.pool.acquire() as con:
        async with con.transaction():
            party=await con.fetchrow("SELECT * FROM dungeon_parties WHERE id=$1 AND status='started' FOR UPDATE",pid)
            if not party: return await update.message.reply_text('این نبرد فعال نیست.')
            me=await con.fetchrow('SELECT m.*,p.level,p.str_stat,p.agi,p.int_stat,p.vit,p.wis,p.character_name FROM dungeon_party_members m JOIN players p USING(telegram_id) WHERE m.party_id=$1 AND m.telegram_id=$2 FOR UPDATE OF m,p',pid,uid)
            if not me: return await update.message.reply_text('تو عضو این گروه نیستی.')
            rnd=party['round_no']
            if me['current_hp']<=0: return await update.message.reply_text('شخصیتت از نبرد خارج شده است.')
            if me['acted_round']==rnd: return await update.message.reply_text('این دور اقدام کرده‌ای؛ منتظر دور بعد باش.')
            enemy_hp=party['enemy_hp']; logs=[]
            if action=='attack':
                damage=max(8,me['str_stat']*2+me['agi']+me['level']+random.randint(0,12))
                enemy_hp=max(0,enemy_hp-damage); logs.append(f'⚔️ {me["character_name"]} به دشمن {damage} آسیب زد.')
            elif action=='guard':
                await con.execute('UPDATE dungeon_party_members SET guard_until_round=$3 WHERE party_id=$1 AND telegram_id=$2',pid,uid,rnd+1)
                logs.append(f'🛡️ {me["character_name"]} دفاع گرفت.')
            elif action=='heal':
                cost=15
                player=await con.fetchrow('SELECT mp,max_mp FROM players WHERE telegram_id=$1 FOR UPDATE',uid)
                if player['mp']<cost: return await update.message.reply_text('مانای کافی نداری؛ درمان ۱۵ MP نیاز دارد.')
                await con.execute('UPDATE players SET mp=mp-$2 WHERE telegram_id=$1',uid,cost)
                targets=await con.fetch('SELECT telegram_id,current_hp,max_hp FROM dungeon_party_members WHERE party_id=$1 AND current_hp>0 ORDER BY current_hp::float/max_hp LIMIT 2 FOR UPDATE',pid)
                for t in targets:
                    heal=max(12,me['int_stat']*2+me['wis'] if 'wis' in me else me['int_stat']*3)
                    await con.execute('UPDATE dungeon_party_members SET current_hp=LEAST(max_hp,current_hp+$3) WHERE party_id=$1 AND telegram_id=$2',pid,t['telegram_id'],heal)
                logs.append('✨ درمان گروهی انجام شد؛ ۱۵ مانا مصرف شد.')
            await con.execute('UPDATE dungeon_parties SET enemy_hp=$2 WHERE id=$1',pid,enemy_hp)
            await con.execute('UPDATE dungeon_party_members SET acted_round=$3 WHERE party_id=$1 AND telegram_id=$2',pid,uid,rnd)
            alive=await con.fetch('SELECT * FROM dungeon_party_members WHERE party_id=$1 AND current_hp>0 ORDER BY joined_at FOR UPDATE',pid)
            all_members=await con.fetch('SELECT * FROM dungeon_party_members WHERE party_id=$1 ORDER BY joined_at',pid)
            if enemy_hp<=0:
                room=int(party['room_no']); total=int(party['room_count'])
                await con.execute('UPDATE dungeon_room_log SET cleared=TRUE WHERE party_id=$1 AND room_no=$2',pid,room)
                if room < total:
                    nr=room+1; kinds=['combat','elite','trap','treasure','boss']; kind=kinds[nr-1]
                    names={'combat':'نگهبان راهرو','elite':'شکارچی نخبه','trap':'نگهبان تله','treasure':'محافظ گنج','boss':'سالار سیاه‌چال'}
                    next_name=names[kind]+' '+party['rank']; next_hp=int((party['enemy_max_hp'] or 100)*(1+nr*.42))
                    await con.execute("UPDATE dungeon_parties SET room_no=$2,enemy_name=$3,enemy_hp=$4,enemy_max_hp=$4,round_no=1,battle_log=RIGHT(battle_log||$5,4000) WHERE id=$1",pid,nr,next_name,next_hp,f'\n🚪 اتاق {nr}/{total}: {next_name}')
                    await con.execute('INSERT INTO dungeon_room_log(party_id,room_no,room_type,enemy_name) VALUES($1,$2,$3,$4) ON CONFLICT DO NOTHING',pid,nr,kind,next_name)
                    await con.execute('UPDATE dungeon_party_members SET acted_round=0,guard_until_round=0 WHERE party_id=$1 AND current_hp>0',pid)
                    message=f'🚪 اتاق {room} پاک‌سازی شد؛ وارد اتاق {nr}/{total} شدید: {next_name}. /partystatus {pid}'
                else:
                    await con.execute("UPDATE dungeon_parties SET status='finished',finished_at=NOW(),battle_log=battle_log||$2 WHERE id=$1",pid,'\nسالار نهایی شکست خورد؛ سیاه‌چال پاک‌سازی شد.')
                    for m in all_members:
                        if m['current_hp']>0:
                            g=golds[party['rank']]*total; e=exps[party['rank']]*total
                            await con.execute('UPDATE players SET gold=gold+$2 WHERE telegram_id=$1',m['telegram_id'],g); await grant_exp(con,m['telegram_id'],e)
                            await con.execute("UPDATE dungeon_party_members SET result='cleared',reward_gold=$3,reward_exp=$4 WHERE party_id=$1 AND telegram_id=$2",pid,m['telegram_id'],g,e)
                            await con.execute("INSERT INTO dungeon_runs(telegram_id,rank,floor,status,reward_gold,reward_exp) VALUES($1,$2,$3,'cleared',$4,$5)",m['telegram_id'],party['rank'],total,g,e)
                        else: await con.execute("UPDATE dungeon_party_members SET result='failed' WHERE party_id=$1 AND telegram_id=$2",pid,m['telegram_id'])
                    message='🏆 هر پنج اتاق و سالار نهایی شکست خوردند؛ پاداش کامل پرداخت شد.'
            elif not alive:
                await con.execute("UPDATE dungeon_parties SET status='finished',finished_at=NOW() WHERE id=$1",pid)
                for m in all_members:
                    await con.execute("UPDATE dungeon_party_members SET result='failed' WHERE party_id=$1 AND telegram_id=$2",pid,m['telegram_id'])
                message='💀 تمام اعضای گروه شکست خوردند؛ سیاه‌چال پایان یافت.'
            else:
                # Enemy counterattack after all living members have acted this round.
                pending=await con.fetchval('SELECT COUNT(*) FROM dungeon_party_members WHERE party_id=$1 AND current_hp>0 AND acted_round<$2',pid,rnd)
                if pending==0:
                    target=random.choice(alive); raw=max(8,party['round_no']*3+random.randint(5,14))
                    reduced=raw//2 if target['guard_until_round']>=rnd else raw
                    await con.execute('UPDATE dungeon_party_members SET current_hp=GREATEST(0,current_hp-$3),guard_until_round=0 WHERE party_id=$1 AND telegram_id=$2',pid,target['telegram_id'],reduced)
                    logs.append(f'👹 دشمن به یکی از اعضا {reduced} آسیب زد.')
                    survivors=await con.fetchval('SELECT COUNT(*) FROM dungeon_party_members WHERE party_id=$1 AND current_hp>0',pid)
                    if survivors==0:
                        await con.execute("UPDATE dungeon_parties SET status='finished',finished_at=NOW() WHERE id=$1",pid)
                        await con.execute("UPDATE dungeon_party_members SET result='failed' WHERE party_id=$1 AND result IS NULL",pid)
                        logs.append('💀 تمام اعضای گروه شکست خوردند؛ نبرد پایان یافت.')
                    else:
                        await con.execute('UPDATE dungeon_parties SET round_no=round_no+1 WHERE id=$1',pid)
                await con.execute('UPDATE dungeon_parties SET battle_log=RIGHT(battle_log||$2,4000) WHERE id=$1',pid,'\n'+' '.join(logs))
                message='\n'.join(logs)+f'\nHP دشمن: {enemy_hp}/{party["enemy_max_hp"]}\nبرای وضعیت: /partystatus {pid}'
    await update.message.reply_text(message)

async def partyattack_command(update,context): await party_action(update,context,'attack')
async def partyguard_command(update,context): await party_action(update,context,'guard')
async def partyheal_command(update,context): await party_action(update,context,'heal')

async def allocate_command(update, context):
    if len(context.args)!=2 or context.args[0] not in {'str','agi','vit','int_stat','wis','luk'} or not context.args[1].isdigit():
        return await update.message.reply_text('روش: /allocate str 2 | ویژگی‌ها: str agi vit int_stat wis luk')
    uid=update.effective_user.id; col=context.args[0]; amount=int(context.args[1])
    if not 1<=amount<=20: return await update.message.reply_text('در هر بار بین ۱ تا ۲۰ امتیاز خرج کن.')
    async with db.pool.acquire() as con:
        async with con.transaction():
            points=await con.fetchval('SELECT unspent_attribute_points FROM player_progression WHERE telegram_id=$1 FOR UPDATE',uid)
            if points is None or points<amount: return await update.message.reply_text(f'امتیاز ویژگی کافی نداری. موجودی: {points or 0}')
            await con.execute('UPDATE player_progression SET unspent_attribute_points=unspent_attribute_points-$2 WHERE telegram_id=$1',uid,amount)
            await con.execute(f'UPDATE players SET {col}={col}+$2 WHERE telegram_id=$1',uid,amount)
    await update.message.reply_text(f'✅ {amount} امتیاز به {col} اضافه شد.')

async def send_world_map(target, uid):
    # Use the exact approved Cosmic Realm map artwork, not a regenerated atlas.
    image_path=Path(__file__).parent/'assets'/'infinite_world_cosmic_map.png'
    async with db.pool.acquire() as con:
        pos=await con.fetchrow("SELECT r.name,r.continent FROM player_world w JOIN world_regions r ON r.code=w.region_code WHERE w.telegram_id=$1",uid)
    caption='🗺️ نقشه اصلی جهان INFINITE WORLD\n'
    if pos:
        caption+=f"📍 موقعیت ثبت‌شده تو: {pos['name']} — {pos['continent']}\n"
    caption+='نقشه تصویری جهان؛ برای سفر و انتخاب مقصد از بخش مسیرهای شناخته‌شده استفاده کن.'
    with open(image_path,'rb') as photo:
        await target.reply_photo(photo=photo,caption=caption)

async def map_command(update, context):
    player = await db.player(update.effective_user.id)
    if not player or not player['character_name']:
        return await update.message.reply_text('ابتدا /start را بزن و شخصیت بساز.')
    await send_world_map(update.message, update.effective_user.id)

async def quests_command(update, context):
    uid = update.effective_user.id
    p = await db.player(uid)
    if not p or not p['character_name']:
        return await update.message.reply_text('ابتدا /start را بزن و شخصیت بساز.')
    offers = daily_offers(uid)
    async with db.pool.acquire() as con:
        for q in offers:
            await con.execute("""INSERT INTO player_dynamic_quests
                (telegram_id,quest_code,quest_name,description,objective,goal,reward_gold,reward_exp,offer_date)
                VALUES($1,$2,$3,$4,$5,$6,$7,$8,CURRENT_DATE)
                ON CONFLICT(telegram_id,quest_code,offer_date) DO NOTHING""",
                uid,q[0],q[1],q[2],q[3],q[4],q[5],q[6])
        rows = await con.fetch("""SELECT quest_code,quest_name,description,goal,progress,
            reward_gold,reward_exp,status FROM player_dynamic_quests
            WHERE telegram_id=$1 AND offer_date=CURRENT_DATE ORDER BY quest_code""",uid)
    lines = ['📜 مأموریت‌های روزانه', '']
    for q in rows:
        status = {'offered':'پیشنهادی — پذیرش با /questaccept کد', 'active':'در حال انجام',
                  'completed':'تکمیل شد — دریافت با /questclaim کد', 'claimed':'جایزه دریافت شده',
                  'expired':'منقضی'}[q['status']]
        lines.append(f"▪️ {q['quest_name']} ({q['quest_code']})\n{q['description']}\nپیشرفت: {q['progress']}/{q['goal']} | پاداش: {q['reward_gold']} طلا + {q['reward_exp']} تجربه\nوضعیت: {status}")
    await update.message.reply_text('\n\n'.join(lines))

async def quest_accept_command(update, context):
    uid = update.effective_user.id
    if not context.args:
        return await update.message.reply_text('روش استفاده: /questaccept scout_1')
    code = context.args[0][:40]
    async with db.pool.acquire() as con:
        result = await con.execute("UPDATE player_dynamic_quests SET status='active',accepted_at=NOW() WHERE telegram_id=$1 AND quest_code=$2 AND offer_date=CURRENT_DATE AND status='offered'",uid,code)
    if result.endswith(' 1'):
        await update.message.reply_text('✅ مأموریت پذیرفته شد. به منطقه‌ای برو که قبلاً کشف نکرده‌ای.')
    else:
        await update.message.reply_text('این مأموریت برای امروز موجود نیست یا قبلاً پذیرفته شده است. /quests')

async def quest_claim_command(update, context):
    uid = update.effective_user.id
    if not context.args:
        return await update.message.reply_text('روش استفاده: /questclaim scout_1')
    code = context.args[0][:40]
    async with db.pool.acquire() as con:
        async with con.transaction():
            q = await con.fetchrow("SELECT * FROM player_dynamic_quests WHERE telegram_id=$1 AND quest_code=$2 AND offer_date=CURRENT_DATE AND status='completed' FOR UPDATE",uid,code)
            if not q:
                return await update.message.reply_text('مأموریت تکمیل‌شده‌ای با این کد برای امروز پیدا نشد.')
            await con.execute("UPDATE player_dynamic_quests SET status='claimed' WHERE telegram_id=$1 AND quest_code=$2 AND offer_date=$3",uid,code,q['offer_date'])
            await con.execute('UPDATE players SET gold=gold+$2,updated_at=NOW() WHERE telegram_id=$1',uid,q['reward_gold'])
            await grant_exp(con,uid,q['reward_exp'])
    await update.message.reply_text(f"🎁 جایزه دریافت شد: {q['reward_gold']} طلا و {q['reward_exp']} تجربه")

async def card_command(update, context):
    uid=update.effective_user.id; p=await db.player(uid)
    if not p or not p['character_name']: return await update.message.reply_text('ابتدا /start را بزن و شخصیت بساز.')
    async with db.pool.acquire() as con:
        wr=await con.fetchrow("SELECT r.name FROM player_world w JOIN world_regions r ON r.code=w.region_code WHERE w.telegram_id=$1",uid)
        pet=await con.fetchrow('SELECT name,rank,level FROM companions WHERE telegram_id=$1 AND active=TRUE ORDER BY id DESC LIMIT 1',uid)
    path=make_character_card(dict(p),dict(wr) if wr else None,dict(pet) if pet else None)
    with open(path,'rb') as photo: await update.message.reply_photo(photo=photo,caption='🌌 INFINITE WORLD — کارت گرافیکی شخصیت')

async def talknpc_command(update, context):
    if len(context.args)<2: return await update.message.reply_text('روش: /talknpc farmer سلام!\nNPCها: farmer, librarian, merchant, guard, blacksmith, ranger')
    code=context.args[0].lower(); message=' '.join(context.args[1:])[:700]
    if code not in NPCS: return await update.message.reply_text('کد NPC نامعتبر است.')
    uid=update.effective_user.id; p=await db.player(uid)
    if not p or not p['character_name']: return await update.message.reply_text('ابتدا /start را بزن.')
    async with db.pool.acquire() as con:
        world=await con.fetchval('SELECT r.name FROM player_world w JOIN world_regions r ON r.code=w.region_code WHERE w.telegram_id=$1',uid) or 'نامشخص'
        hist=await con.fetch("SELECT speaker,message FROM npc_chat_history WHERE telegram_id=$1 AND npc_code=$2 ORDER BY id DESC LIMIT 6",uid,code)
    reply=await npc_reply(code,p['character_name'],world,list(reversed(hist)),message)
    if not reply: return await update.message.reply_text('⚠️ Gemini پاسخ نداد یا کلید API تنظیم نیست. GEMINI_API_KEY و GEMINI_MODEL را بررسی کن.')
    context.user_data['talking_npc']=code
    async with db.pool.acquire() as con:
        await con.execute('INSERT INTO npc_chat_history(telegram_id,npc_code,speaker,message) VALUES($1,$2,$3,$4),($1,$2,$5,$6)',uid,code,'player',message,'npc',reply)
        await con.execute('INSERT INTO npc_dialogue_log(telegram_id,npc_code,topic) VALUES($1,$2,$3)',uid,code,'AI chat')
        await con.execute("INSERT INTO story_npc_relationships(telegram_id,npc_code,affinity,last_topic) VALUES($1,$2,1,$3) ON CONFLICT(telegram_id,npc_code) DO UPDATE SET affinity=story_npc_relationships.affinity+1,last_topic=$3",uid,code,message[:100])
    await update.message.reply_text(f'🗨️ {NPCS[code][0]}:\n{reply}',reply_markup=kb([[('ادامه گفتگو','npc:'+code)],[('⏹ پایان گفتگو','endtalk')]]))

async def npc_buy_command(update, context):
    if len(context.args)!=2: return await update.message.reply_text('روش: /npcbuy herb 3')
    code=context.args[0].lower()
    try: qty=int(context.args[1])
    except ValueError: return await update.message.reply_text('تعداد باید عدد باشد.')
    if qty<1 or qty>100: return await update.message.reply_text('تعداد باید بین ۱ تا ۱۰۰ باشد.')
    uid=update.effective_user.id
    async with db.pool.acquire() as con:
        async with con.transaction():
            stock=await con.fetchrow('SELECT * FROM npc_market_stock WHERE item_code=$1 FOR UPDATE',code)
            if not stock: return await update.message.reply_text('کالا پیدا نشد.')
            price=max(1,int(stock['base_price']*(1+max(0,100-stock['stock'])/200))); total=price*qty
            player=await con.fetchrow('SELECT gold FROM players WHERE telegram_id=$1 FOR UPDATE',uid)
            if not player: return await update.message.reply_text('ابتدا /start را بزن.')
            if stock['stock']<qty: return await update.message.reply_text('موجودی بازار کافی نیست.')
            if player['gold']<total: return await update.message.reply_text(f'به {total} طلا نیاز داری.')
            await con.execute('UPDATE players SET gold=gold-$2 WHERE telegram_id=$1',uid,total)
            await con.execute('UPDATE npc_market_stock SET stock=stock-$2,updated_at=NOW() WHERE item_code=$1',code,qty)
            await con.execute('INSERT INTO inventory(telegram_id,item_code,item_name,quantity) VALUES($1,$2,$3,$4) ON CONFLICT(telegram_id,item_code) DO UPDATE SET quantity=inventory.quantity+EXCLUDED.quantity',uid,code,stock['item_name'],qty)
            await con.execute("INSERT INTO npc_trade_log(telegram_id,action,item_code,quantity,gold_change) VALUES($1,'buy',$2,$3,$4)",uid,code,qty,-total)
    note=await record_trade(db.pool,uid)
    await update.message.reply_text(f"✅ {stock['item_name']} × {qty} خریداری شد؛ هزینه {total} طلا"+(('\n'+note) if note else ''))

async def alliance_command(update, context):
    args=context.args or []; uid=update.effective_user.id
    if not args or args[0] not in ('invite','accept','decline','list') or (args[0] != 'list' and len(args)!=2):
        return await update.message.reply_text('روش: /alliance invite شناسه_گیلد | /alliance accept شناسه_گیلد_درخواست‌دهنده | /alliance decline شناسه_گیلد_درخواست‌دهنده | /alliance list')
    action=args[0]
    async with db.pool.acquire() as con:
        mine=await con.fetchrow("SELECT g.id,g.leader_id FROM guild_members m JOIN guilds g ON g.id=m.guild_id WHERE m.telegram_id=$1",uid)
        if not mine: return await update.message.reply_text('باید عضو گیلد باشی.')
        if action=='list':
            rows=await con.fetch('SELECT guild_a,guild_b,status FROM guild_alliances WHERE guild_a=$1 OR guild_b=$1 ORDER BY id DESC LIMIT 20',mine['id'])
            return await update.message.reply_text('اتحادها:\n'+'\n'.join(f"{r['guild_a']} ↔ {r['guild_b']} : {r['status']}" for r in rows) if rows else 'اتحادی ثبت نشده.')
        if mine['leader_id']!=uid: return await update.message.reply_text('فقط رهبر گیلد می‌تواند اتحاد را مدیریت کند.')
        try: other_id=int(args[1])
        except ValueError: return await update.message.reply_text('شناسه گیلد باید عدد باشد.')
        if other_id==mine['id']: return await update.message.reply_text('گیلد خودت را نمی‌توانی انتخاب کنی.')
        other=await con.fetchrow('SELECT id,leader_id FROM guilds WHERE id=$1',other_id)
        if not other: return await update.message.reply_text('گیلد مقصد پیدا نشد.')
        if action=='invite':
            a,b=sorted((mine['id'],other_id))
            await con.execute("INSERT INTO guild_alliances(guild_a,guild_b,invited_guild,status) VALUES($1,$2,$3,'pending') ON CONFLICT(guild_a,guild_b) DO UPDATE SET invited_guild=$3,status='pending',created_at=NOW()",a,b,other_id)
            return await update.message.reply_text(f'درخواست اتحاد ثبت شد. رهبر گیلد {other_id} باید دستور /alliance accept {mine["id"]} را اجرا کند.')
        a,b=sorted((mine['id'],other_id))
        # Only the invited guild leader can accept/decline the pending request.
        pending=await con.fetchrow("SELECT id FROM guild_alliances WHERE guild_a=$1 AND guild_b=$2 AND invited_guild=$3 AND status='pending'",a,b,mine['id'])
        if not pending: return await update.message.reply_text('درخواست اتحاد معتبری بین این دو گیلد وجود ندارد.')
        if action=='accept':
            await con.execute("UPDATE guild_alliances SET status='active' WHERE id=$1",pending['id'])
            return await update.message.reply_text('🤝 اتحاد دو گیلد فعال شد.')
        await con.execute("UPDATE guild_alliances SET status='rejected' WHERE id=$1",pending['id'])
        return await update.message.reply_text('درخواست اتحاد رد شد.')

async def territory_command(update, context):
    uid=update.effective_user.id
    args=context.args or []
    async with db.pool.acquire() as con:
        member=await con.fetchrow("SELECT g.id,g.leader_id FROM guild_members m JOIN guilds g ON g.id=m.guild_id WHERE m.telegram_id=$1",uid)
        if not member: return await update.message.reply_text('برای مدیریت قلمرو باید عضو گیلد باشی.')
        if not args or args[0]=='list':
            rows=await con.fetch('SELECT territory_code,territory_name,owner_guild_id,level FROM world_territories ORDER BY territory_code')
            lines=['🗺 قلمروها']+[f"{r['territory_code']} — {r['territory_name']} | مالک: {r['owner_guild_id'] or 'آزاد'}" for r in rows]
            return await update.message.reply_text('\n'.join(lines))
        action=args[0]
        if action=='attack' and len(args)>=2:
            if member['leader_id']!=uid: return await update.message.reply_text('فقط رهبر گیلد می‌تواند نبرد تصرف را آغاز کند.')
            code=args[1][:40]
            async with con.transaction():
                t=await con.fetchrow('SELECT * FROM world_territories WHERE territory_code=$1 FOR UPDATE',code)
                if not t: return await update.message.reply_text('قلمرو پیدا نشد.')
                if t['owner_guild_id']==member['id']: return await update.message.reply_text('این قلمرو متعلق به گیلد خودتان است.')
                count=await con.fetchval('SELECT COUNT(*) FROM guild_members WHERE guild_id=$1',member['id'])
                if count<3: return await update.message.reply_text('حداقل ۳ عضو برای آغاز نبرد لازم است.')
                active=await con.fetchval("SELECT id FROM guild_territory_battles WHERE territory_code=$1 AND status='active' AND ends_at>NOW()",code)
                if active: return await update.message.reply_text(f'برای این قلمرو نبرد فعال وجود دارد: {active}')
                battle=await con.fetchrow("INSERT INTO guild_territory_battles(territory_code,attacker_guild,defender_guild,ends_at) VALUES($1,$2,$3,NOW()+INTERVAL '15 minutes') RETURNING id",code,member['id'],t['owner_guild_id'])
                await con.execute("INSERT INTO territory_actions(territory_code,guild_id,action,actor_id) VALUES($1,$2,'battle_started',$3)",code,member['id'],uid)
            return await update.message.reply_text(f"⚔️ نبرد تصرف {code} آغاز شد. شناسه نبرد: {battle['id']} — مدت: ۱۵ دقیقه. اعضای گیلد با /territory hit {code} شرکت کنند.")
        if action=='hit' and len(args)>=2:
            code=args[1][:40]
            async with con.transaction():
                battle=await con.fetchrow("SELECT * FROM guild_territory_battles WHERE territory_code=$1 AND status='active' AND ends_at>NOW() ORDER BY id DESC LIMIT 1 FOR UPDATE",code)
                if not battle: return await update.message.reply_text('نبرد فعالی برای این قلمرو نیست.')
                if member['id'] not in (battle['attacker_guild'],battle['defender_guild']): return await update.message.reply_text('گیلد شما در این نبرد حضور ندارد.')
                if battle['defender_guild'] is None and member['id']!=battle['attacker_guild']: return await update.message.reply_text('گیلد مدافع وجود ندارد.')
                cooldown=await con.fetchval("SELECT last_action>NOW()-INTERVAL '30 seconds' FROM territory_battle_actions WHERE battle_id=$1 AND telegram_id=$2 FOR UPDATE",battle['id'],uid)
                if cooldown: return await update.message.reply_text('هر عضو هر ۳۰ ثانیه یک اقدام دارد.')
                await con.execute("INSERT INTO territory_battle_actions(battle_id,telegram_id,last_action) VALUES($1,$2,NOW()) ON CONFLICT(battle_id,telegram_id) DO UPDATE SET last_action=NOW()",battle['id'],uid)
                pl=await con.fetchrow('SELECT level,str_stat,agi FROM players WHERE telegram_id=$1',uid)
                mode=args[0]; base=max(5,min(100,10+pl['level']+pl['str_stat']+pl['agi']))
                score=base if mode in ('hit','attack') else (max(4,base//2) if mode=='defend' else max(3,base//3))
                col='attacker_score' if member['id']==battle['attacker_guild'] else 'defender_score'
                await con.execute(f'UPDATE guild_territory_battles SET {col}={col}+$2 WHERE id=$1',battle['id'],score)
            return await update.message.reply_text(f'🛡 اقدام ثبت شد: {score} امتیاز. نتیجه پس از پایان زمان نبرد محاسبه می‌شود.')
        if action=='status' and len(args)>=2:
            row=await con.fetchrow("SELECT * FROM guild_territory_battles WHERE territory_code=$1 ORDER BY id DESC LIMIT 1",args[1][:40])
            if not row: return await update.message.reply_text('برای این قلمرو نبردی ثبت نشده است.')
            return await update.message.reply_text(f"⚔️ نبرد {row['id']} | مهاجم: {row['attacker_score']} | مدافع: {row['defender_score']} | وضعیت: {row['status']} | پایان: {row['ends_at']}")
        return await update.message.reply_text('روش‌ها: /territory list | /territory attack code | /territory hit code | /territory status code')

async def guildwar_action_command(update, context):
    uid=update.effective_user.id; args=context.args or []
    if not args: return await update.message.reply_text('روش: /guildwar ID | /guildwar attack ID | /guildwar defend ID | /guildwar support ID | /guildwar status ID')
    if args[0] in ('hit','attack','defend','support','status'):
        if len(args)<2 or not args[1].isdigit(): return await update.message.reply_text('شناسه جنگ معتبر نیست.')
        wid=int(args[1])
        async with db.pool.acquire() as con:
            if args[0]=='status':
                w=await con.fetchrow('SELECT * FROM guild_wars WHERE id=$1',wid)
                if not w: return await update.message.reply_text('جنگ پیدا نشد.')
                return await update.message.reply_text(f"⚔️ جنگ {wid} | مهاجم: {w['challenger_score']} | مدافع: {w['target_score']} | وضعیت: {w['status']} | پایان: {w['ends_at']}")
            async with con.transaction():
                w=await con.fetchrow("SELECT * FROM guild_wars WHERE id=$1 AND status='active' AND ends_at>NOW() FOR UPDATE",wid)
                if not w: return await update.message.reply_text('جنگ فعال پیدا نشد یا زمان آن تمام شده است.')
                m=await con.fetchrow('SELECT guild_id FROM guild_members WHERE telegram_id=$1',uid)
                if not m or m['guild_id'] not in (w['challenger_guild'],w['target_guild']): return await update.message.reply_text('گیلد شما در این جنگ نیست.')
                recent=await con.fetchval("SELECT last_action>NOW()-INTERVAL '30 seconds' FROM guild_war_actions WHERE war_id=$1 AND telegram_id=$2 FOR UPDATE",wid,uid)
                if recent: return await update.message.reply_text('هر عضو هر ۳۰ ثانیه یک اقدام دارد.')
                await con.execute("INSERT INTO guild_war_actions(war_id,telegram_id,last_action) VALUES($1,$2,NOW()) ON CONFLICT(war_id,telegram_id) DO UPDATE SET last_action=NOW()",wid,uid)
                pl=await con.fetchrow('SELECT level,str_stat,agi FROM players WHERE telegram_id=$1',uid)
                mode=args[0]; base=max(5,min(100,10+pl['level']+pl['str_stat']+pl['agi']))
                score=base if mode in ('hit','attack') else (max(4,base//2) if mode=='defend' else max(3,base//3))
                col='challenger_score' if m['guild_id']==w['challenger_guild'] else 'target_score'
                await con.execute(f'UPDATE guild_wars SET {col}={col}+$2 WHERE id=$1',wid,score)
        return await update.message.reply_text(f'⚔️ اقدام تاکتیکی «{mode}» ثبت شد: {score} امتیاز. حمله امتیاز کامل، دفاع و پشتیبانی امتیاز کمتر دارند.')
    return await guildwar_invite_command(update,context)

async def guildwar_invite_command(update, context):
    # Preserve the original invite behavior.
    args=context.args
    if not args or not args[0].isdigit(): return await update.message.reply_text('روش: /guildwar شناسه_گیلد_حریف')
    uid=update.effective_user.id; target_gid=int(args[0])
    async with db.pool.acquire() as con:
        mine=await con.fetchrow("SELECT g.id,g.name FROM guilds g JOIN guild_members m ON m.guild_id=g.id WHERE m.telegram_id=$1 AND m.role='leader'",uid)
        target=await con.fetchrow('SELECT id,name FROM guilds WHERE id=$1',target_gid)
        if not mine: return await update.message.reply_text('فقط رهبر گیلد می‌تواند دعوت جنگ بدهد.')
        if not target or target_gid==mine['id']: return await update.message.reply_text('گیلد مقصد معتبر نیست.')
        exists=await con.fetchval("SELECT id FROM guild_wars WHERE status IN ('pending','active') AND ((challenger_guild=$1 AND target_guild=$2) OR (challenger_guild=$2 AND target_guild=$1))",mine['id'],target_gid)
        if exists: return await update.message.reply_text('برای این دو گیلد دعوت یا جنگ فعالی وجود دارد.')
        war=await con.fetchrow("INSERT INTO guild_wars(challenger_guild,target_guild) VALUES($1,$2) RETURNING id",mine['id'],target_gid)
        leaders=await con.fetch("SELECT telegram_id FROM guild_members WHERE guild_id=$1 AND role='leader'",target_gid)
    markup=kb([[('پذیرش',f"gwar:accept:{war['id']}")],[('رد',f"gwar:decline:{war['id']}")]])
    sent=False
    for leader in leaders:
        try: await context.bot.send_message(leader['telegram_id'],f"⚔️ گیلد {mine['name']} درخواست جنگ داده است.",reply_markup=markup); sent=True
        except Exception: pass
    await update.message.reply_text('دعوت جنگ ثبت و ارسال شد.' if sent else 'دعوت ثبت شد؛ رهبر مقصد باید ربات را باز کرده باشد.')

async def events_command(update, context):
    async with db.pool.acquire() as con:
        await con.execute("UPDATE world_events SET status='active' WHERE status='scheduled' AND starts_at<=NOW() AND (ends_at IS NULL OR ends_at>NOW())")
        await con.execute("UPDATE world_events SET status='ended' WHERE status='active' AND ends_at<=NOW()")
        rows=await con.fetch("SELECT title,description,status,starts_at,ends_at FROM world_events WHERE status IN ('scheduled','active') ORDER BY starts_at NULLS LAST LIMIT 15")
    if not rows: return await update.message.reply_text('🌍 رویداد فعالی ثبت نشده است.')
    await update.message.reply_text('🌍 رویدادهای جهان\n'+'\n\n'.join(f"{r['title']} — {r['status']}\n{r['description']}\nشروع: {r['starts_at']} | پایان: {r['ends_at']}" for r in rows))

async def eventcreate_command(update, context):
    if update.effective_user.id!=OWNER_ID: return await update.message.reply_text('⛔ فقط مالک بازی.')
    if len(context.args)<4: return await update.message.reply_text('روش: /eventcreate code مدت_دقیقه عنوان | توضیحات\nنمونه: /eventcreate rift 60 شکاف_جهان رویداد ویژه')
    code=context.args[0][:40]
    try: minutes=int(context.args[1])
    except ValueError: return await update.message.reply_text('مدت باید عدد باشد.')
    if not 1<=minutes<=10080: return await update.message.reply_text('مدت باید بین ۱ تا ۱۰۰۸۰ دقیقه باشد.')
    title=context.args[2].replace('_',' ')[:80]; description=' '.join(context.args[3:])[:500]
    async with db.pool.acquire() as con:
        row=await con.fetchrow("INSERT INTO world_events(event_code,title,description,status,starts_at,ends_at) VALUES($1,$2,$3,'active',NOW(),NOW()+($4||' minutes')::interval) RETURNING id",code,title,description,minutes)
    await update.message.reply_text(f'✅ رویداد «{title}» فعال شد. شناسه: {row["id"]}. نمایش با /events')

async def npcstatus_command(update, context):
    async with db.pool.acquire() as con:
        rows=await con.fetch('SELECT npc_code,mood,energy,activity,updated_at FROM npc_daily_state ORDER BY npc_code')
    names={k:v[0] for k,v in NPCS.items()}
    lines=['🏘 وضعیت زنده NPCهای جهان']
    for r in rows:
        lines.append(f"• {names.get(r['npc_code'],r['npc_code'])}: {r['activity']} | حال‌وهوا: {r['mood']} | انرژی: {r['energy']}٪")
    await update.message.reply_text('\n'.join(lines))

async def npcgroup_command(update, context):
    chat=update.effective_chat
    if not chat or chat.type=='private': return await update.message.reply_text('فقط در گروه قابل استفاده است.')
    member=await context.bot.get_chat_member(chat.id,update.effective_user.id)
    if member.status not in ('administrator','creator'): return await update.message.reply_text('فقط مدیر گروه می‌تواند تنظیم کند.')
    if not context.args or context.args[0] not in ('on','off'): return await update.message.reply_text('روش: /npcgroup on 10 یا /npcgroup off')
    enabled=context.args[0]=='on'; interval=10
    if enabled:
        try: interval=int(context.args[1]) if len(context.args)>1 else 10
        except ValueError: interval=0
        if not 1<=interval<=40: return await update.message.reply_text('فاصله باید بین ۱ تا ۴۰ دقیقه باشد.')
    async with db.pool.acquire() as con:
        await con.execute("INSERT INTO npc_group_settings(chat_id,enabled,interval_minutes,next_post_at) VALUES($1,$2,$3,NOW()+($3||' minutes')::interval) ON CONFLICT(chat_id) DO UPDATE SET enabled=EXCLUDED.enabled,interval_minutes=EXCLUDED.interval_minutes,next_post_at=EXCLUDED.next_post_at",chat.id,enabled,interval)
    await update.message.reply_text('گفت‌وگوی دوره‌ای NPC فعال شد.' if enabled else 'گفت‌وگوی دوره‌ای NPC خاموش شد.')

async def npc_group_worker(app):
    while True:
        try:
            async with db.pool.acquire() as con:
                await con.execute("UPDATE world_events SET status='active' WHERE status='scheduled' AND starts_at<=NOW() AND (ends_at IS NULL OR ends_at>NOW())")
                await con.execute("UPDATE world_events SET status='ended' WHERE status='active' AND ends_at<=NOW()")
                # Lightweight autonomous daily routines: NPC mood, energy and activity evolve on the server.
                await con.execute("""UPDATE npc_daily_state SET
                    activity=CASE npc_code WHEN 'farmer' THEN (ARRAY['رسیدگی به مزرعه','برداشت گیاهان','تحویل محصول به بازار'])[1+floor(random()*3)::int]
                    WHEN 'merchant' THEN (ARRAY['بررسی قیمت‌ها','چیدن اجناس بازار','مذاکره با تأمین‌کننده'])[1+floor(random()*3)::int]
                    WHEN 'guard' THEN (ARRAY['گشت در دروازه','بررسی مسیرها','استراحت در برج نگهبانی'])[1+floor(random()*3)::int]
                    WHEN 'blacksmith' THEN (ARRAY['آهنگری','تعمیر تجهیزات','آماده‌سازی سفارش‌ها'])[1+floor(random()*3)::int]
                    WHEN 'librarian' THEN (ARRAY['مطالعه اسناد','مرتب‌سازی کتابخانه','پژوهش درباره قاره‌ها'])[1+floor(random()*3)::int]
                    WHEN 'ranger' THEN (ARRAY['ردیابی موجودات','گشت در جنگل','بررسی ردپاها'])[1+floor(random()*3)::int]
                    ELSE (ARRAY['استخراج منابع','آماده‌سازی معجون','کار روزانه'])[1+floor(random()*3)::int] END,
                    mood=(ARRAY['آرام','کنجکاو','خسته اما امیدوار','پرانرژی','محتاط'])[1+floor(random()*5)::int],
                    energy=LEAST(100,GREATEST(20,energy+10)),updated_at=NOW()
                    WHERE updated_at<NOW()-INTERVAL '20 minutes'""")
                # Resolve expired guild wars; ties keep both guilds' rating unchanged.
                expired=await con.fetch("SELECT * FROM guild_wars WHERE status='active' AND ends_at<=NOW() FOR UPDATE SKIP LOCKED LIMIT 20")
                for w in expired:
                    if w['challenger_score']>w['target_score']:
                        await con.execute('UPDATE guilds SET rating=rating+25,treasury=treasury+100 WHERE id=$1',w['challenger_guild'])
                        await con.execute('UPDATE guilds SET rating=GREATEST(0,rating-15) WHERE id=$1',w['target_guild'])
                        result='challenger_won'
                    elif w['target_score']>w['challenger_score']:
                        await con.execute('UPDATE guilds SET rating=rating+25,treasury=treasury+100 WHERE id=$1',w['target_guild'])
                        await con.execute('UPDATE guilds SET rating=GREATEST(0,rating-15) WHERE id=$1',w['challenger_guild'])
                        result='target_won'
                    else: result='draw'
                    await con.execute('UPDATE guild_wars SET status=$2,resolved_at=NOW() WHERE id=$1',w['id'],result)
                # Resolve territory battles and transfer ownership only to the winning attacker.
                battles=await con.fetch("SELECT * FROM guild_territory_battles WHERE status='active' AND ends_at<=NOW() FOR UPDATE SKIP LOCKED LIMIT 20")
                for b in battles:
                    if b['attacker_score']>b['defender_score']:
                        await con.execute('UPDATE world_territories SET owner_guild_id=$2,updated_at=NOW() WHERE territory_code=$1',b['territory_code'],b['attacker_guild'])
                        await con.execute("INSERT INTO territory_actions(territory_code,guild_id,action) VALUES($1,$2,'captured')",b['territory_code'],b['attacker_guild'])
                        status='attacker_won'
                    elif b['defender_score']>b['attacker_score']: status='defender_won'
                    else: status='draw'
                    await con.execute('UPDATE guild_territory_battles SET status=$2 WHERE id=$1',b['id'],status)
                # Autonomous NPC supply-chain trades: NPC producers sell stock to the town merchant.
                suppliers=await con.fetch('SELECT npc_code,item_code,stock FROM npc_supplier_stock WHERE stock>0 ORDER BY random() LIMIT 4')
                for supplier in suppliers:
                    qty=min(supplier['stock'],1+int(random.random()*3)); price=1
                    await con.execute('UPDATE npc_supplier_stock SET stock=stock-$3 WHERE npc_code=$1 AND item_code=$2',supplier['npc_code'],supplier['item_code'],qty)
                    await con.execute('UPDATE npc_market_stock SET stock=LEAST(500,stock+$2),updated_at=NOW() WHERE item_code=$1',supplier['item_code'],qty)
                    await con.execute("INSERT INTO npc_economy_log(seller_npc,buyer_npc,item_code,quantity,unit_price) VALUES($1,'merchant',$2,$3,$4)",supplier['npc_code'],supplier['item_code'],qty,price)
                await con.execute("UPDATE npc_supplier_stock SET stock=LEAST(250,stock+1+floor(random()*2)::int) WHERE random()<0.25")
                rows=await con.fetch('SELECT chat_id,interval_minutes FROM npc_group_settings WHERE enabled=TRUE AND next_post_at<=NOW() LIMIT 20')
                for r in rows:
                    cast=[('farmer','کشاورز'),('merchant','تاجر'),('guard','نگهبان'),('blacksmith','آهنگر'),('librarian','کتابدار'),('ranger','ردیاب')]
                    a,b=random.sample(cast,2)
                    async with con.transaction():
                        mem=await con.fetchrow('SELECT dialogue FROM npc_world_memory WHERE (npc_a=$1 AND npc_b=$2) OR (npc_a=$2 AND npc_b=$1) ORDER BY id DESC LIMIT 1',a[0],b[0])
                        states=await con.fetch('SELECT npc_code,mood,activity FROM npc_daily_state WHERE npc_code IN ($1,$2)',a[0],b[0])
                        state_text='؛ '.join(f"{x['npc_code']}: {x['mood']}، {x['activity']}" for x in states)
                    prompt=(f'یک مکالمه زنده و طبیعی فارسی بین دو NPC بازی فانتزی بساز؛ هر کدام شخصیت و هدف خودش را داشته باشد، به حرف قبلی پاسخ دهد و موضوع را ادامه دهد.\n{a[1]} و {b[1]}\nوضعیت روز: {state_text}\nگفتگوی قبلی: {(mem["dialogue"] if mem else "امروز تازه همدیگر را دیده‌اند.")}\nحداکثر ۷۰ کلمه. فقط دیالوگ با نام گوینده. هیچ معامله، جایزه یا تغییر وضعیت بازی را ادعا نکن.')
                    line=await gemini_text(prompt)
                    if line:
                        try:
                            await app.bot.send_message(chat_id=r['chat_id'],text='🗨️ '+line)
                        except Exception as send_error:
                            log.warning('NPC group send failed for %s: %s',r['chat_id'],send_error)
                        else:
                            async with con.transaction():
                                await con.execute('INSERT INTO npc_group_log(chat_id,message) VALUES($1,$2)',r['chat_id'],line)
                                await con.execute('INSERT INTO npc_world_memory(npc_a,npc_b,topic,dialogue) VALUES($1,$2,$3,$4)',a[0],b[0],'گفتگوی شهری',line)
                                await con.execute("UPDATE npc_daily_state SET energy=GREATEST(0,energy-2),updated_at=NOW(),activity='گفت‌وگو با ساکنان' WHERE npc_code IN ($1,$2)",a[0],b[0])
                    # Always advance this group's schedule so a blocked group cannot retry every 30 seconds.
                    await con.execute("UPDATE npc_group_settings SET next_post_at=NOW()+($2||' minutes')::interval WHERE chat_id=$1",r['chat_id'],r['interval_minutes'])
        except asyncio.CancelledError: raise
        except Exception: log.exception('NPC group worker failed')
        await asyncio.sleep(30)


async def travel_command(update, context):
    if not context.args: return await update.message.reply_text('روش: /travel کد_منطقه | مقصدهای مجاور: /where')
    await update.message.reply_text(await world_travel(db.pool, update.effective_user.id, context.args[0]))

async def where_command(update, context):
    uid=update.effective_user.id
    result=await world_where(db.pool, uid)
    note=await record_explore(db.pool,uid)
    await update.message.reply_text(result+(('\n'+note) if note else ''))

async def npcsim_command(update, context):
    async with db.pool.acquire() as con:
        rows=await con.fetch("SELECT a.display_name,a.current_region,a.energy,a.mood,a.goal,a.last_action,w.name FROM npc_agents a LEFT JOIN world_regions w ON w.code=a.current_region ORDER BY a.display_name")
    await update.message.reply_text('🤖 وضعیت NPCها\n'+'\n'.join(f"{r['display_name']} | {r['name'] or r['current_region']} | انرژی {r['energy']} | {r['mood']}\nهدف: {r['goal']} — آخرین کار: {r['last_action'] or 'هنوز کاری ثبت نشده'}" for r in rows))

async def hunt_command(update, context):
    action=context.args[0].lower() if context.args else 'attack'
    skill=context.args[1] if len(context.args)>1 and action=='skill' else None
    await update.message.reply_text(await world_hunt(db.pool, update.effective_user.id, action, skill))

async def bestiary_command(update, context):
    await update.message.reply_text(await world_bestiary(db.pool, update.effective_user.id))

async def contract_command(update, context):
    await update.message.reply_text(await daily_contract(db.pool, update.effective_user.id))

async def contract_accept_command(update, context):
    await update.message.reply_text(await accept_contract(db.pool, update.effective_user.id))

async def contract_claim_command(update, context):
    await update.message.reply_text(await claim_contract(db.pool, update.effective_user.id))

async def eventjoin_command(update, context):
    await update.message.reply_text(await join_event(db.pool, update.effective_user.id))

async def eventstatus_command(update, context):
    await update.message.reply_text(await event_status(db.pool, update.effective_user.id))

async def eventclaim_command(update, context):
    await update.message.reply_text(await claim_event(db.pool, update.effective_user.id))

async def eventattack_command(update, context):
    if not context.args or not context.args[0].isdigit():
        return await update.message.reply_text('روش استفاده: /eventattack ID — شناسه را از /worldevents بردار.')
    stance=context.args[1].lower() if len(context.args)>1 else 'attack'
    await update.message.reply_text(await world_event_attack(db.pool, update.effective_user.id, int(context.args[0]), stance))

async def craft_v18_command(update, context):
    if not context.args: return await update.message.reply_text('روش: /craft potion [تعداد] یا /craft iron_sword [تعداد]')
    try: qty=int(context.args[1]) if len(context.args)>1 else 1
    except ValueError: return await update.message.reply_text('تعداد باید عدد باشد.')
    await update.message.reply_text(await world_craft(db.pool, update.effective_user.id, context.args[0], qty))

async def prices_command(update, context):
    await update.message.reply_text(await world_prices(db.pool))

async def worldevents_command(update, context):
    await update.message.reply_text(await active_events(db.pool))


async def livingworld_command(update, context):
    uid=update.effective_user.id
    p=await db.player(uid)
    if not p or not p.get('character_name'):
        return await update.message.reply_text('ابتدا شخصیتت را با /start بساز.')
    if not context.args:
        rows=await continent_status(db.pool)
        lines=['🌌 موتور جهان زنده — محتوای پایدار Gemini','برای ساخت محتوای تازه: /livingworld drakmor','']
        lines += [f"{fa} ({en}) — {count} مکان ساخته‌شده" for code,en,fa,count in rows]
        lines += ['', 'قاره‌ها: drakmor, abyssal, sylvaris, nocturne, celestia, frozen_wastes, the_void']
        lines += ['هر بار یک مکان تازه همراه دو NPC ساخته و در PostgreSQL ذخیره می‌شود.']
        return await update.message.reply_text('\n'.join(lines))
    code=context.args[0].lower().strip()
    if code not in CONTINENTS:
        return await update.message.reply_text('کد قاره معتبر نیست. از /livingworld برای دیدن فهرست استفاده کن.')
    await update.message.reply_text('✨ Gemini در حال طراحی یک مکان تازه، دو NPC و سرنخ داستانی است...')
    result,error=await generate_continent(db.pool,code,p['level'])
    if error: return await update.message.reply_text(error)
    text=(f"🌍 مکان تازه در {result['continent']}\n\n🏞️ {result['name']}\n{result['description']}\n\n⚠️ خطر: {result['danger']} | حداقل سطح: {result['min_level']}\n\n🧩 سرنخ: {result['hook']}\n\n🧑‍🤝‍🧑 ساکنان: "+'، '.join(x['name'] for x in result['npcs'])+f"\n\nشناسه مکان: {result['code']}\nبرای کشف و ثبت مکان: /worlddiscover {result['code']}")
    await update.message.reply_text(text)

async def worlddiscover_command(update, context):
    if not context.args: return await update.message.reply_text('روش: /worlddiscover شناسه_مکان')
    p=await db.player(update.effective_user.id)
    if not p: return await update.message.reply_text('ابتدا /start را بزن.')
    result,error=await discover_location(db.pool,update.effective_user.id,context.args[0],p['level'])
    if error: return await update.message.reply_text(error)
    loc=result['location']; names='، '.join(x['name'] for x in result['npcs']) or 'فعلاً کسی دیده نمی‌شود'
    await update.message.reply_text(f"🧭 مکان کشف شد: {loc['name']}\n{loc['description']}\n\nساکنان: {names}\nبرای دیدن ساکنان کشف‌شده: /worldnpcs")

async def worldnpcs_command(update, context):
    rows=await npc_list_for_player(db.pool,update.effective_user.id)
    if not rows: return await update.message.reply_text('هنوز NPC پویایی کشف نکرده‌ای. ابتدا یک مکان بساز و کشف کن.')
    lines=['🗣️ NPCهای کشف‌شده:']
    lines += [f"• {r['name']} — {r['role']} | {r['location_name']}\n  گفتگو: /worldtalk {r['code']} سلام" for r in rows]
    await update.message.reply_text('\n'.join(lines))

async def worldtalk_command(update, context):
    if len(context.args)<2: return await update.message.reply_text('روش: /worldtalk شناسه_NPC متن پیام')
    p=await db.player(update.effective_user.id)
    if not p: return await update.message.reply_text('ابتدا /start را بزن.')
    code=context.args[0]; message=' '.join(context.args[1:])
    await update.message.reply_text('💬 در حال پاسخ‌گویی...')
    reply,error=await npc_chat(db.pool,update.effective_user.id,code,p['character_name'],message)
    await update.message.reply_text(error or reply)

async def free_text_handler(update, context):
    uid=update.effective_user.id; message=(update.message.text or '').strip()
    if not message or message.startswith('/'):
        return
    replied=update.message.reply_to_message
    if replied and replied.from_user and replied.from_user.is_bot:
        p=await db.player(uid)
        if p and p.get('character_name'):
            async with db.pool.acquire() as con:
                state=await con.fetchrow('SELECT prompt_message_id,prompt_kind,prompt_key FROM story_reply_state WHERE telegram_id=$1',uid)
                if not state or not state['prompt_message_id'] or int(state['prompt_message_id'])!=int(replied.message_id):
                    return await update.message.reply_text('این پیام، درخواست فعال داستان یا نبرد تو نیست. آخرین پیام فعال را ریپلای کن.')
                if p.get('is_dead'):
                    return await update.message.reply_text('☠️ شخصیتت از پا افتاده؛ ابتدا باید احیا شوی.')
                if state['prompt_kind']=='combat':
                    txt=message.casefold()
                    talent=await con.fetchval('SELECT talent_name FROM player_talents WHERE telegram_id=$1',uid)
                    talent_text=str(talent or '').strip().casefold()
                    if (talent_text and talent_text in txt) or 'قدرت ویژه' in txt:
                        action='void' if talent_text in ('void sovereign','void spark','فرمانروای خلأ') else 'skill'
                    elif any(x in txt for x in ('قدرت خلأ','فرمانروای خلأ','void sovereign','void spark')): action='void'
                    elif any(x in txt for x in ('حمله دو جانبه','حمله مشترک','باهم حمله','با هم حمله')): action='dual'
                    elif any(x in txt for x in ('دفاع همراه','همراهم دفاع','از من دفاع')): action='cover'
                    elif any(x in txt for x in ('حمله همراه','فقط همراه')): action='pet'
                    elif any(x in txt for x in ('جاخالی','فرار از ضربه')): action='dodge'
                    elif any(x in txt for x in ('دفاع','گارد')): action='guard'
                    elif any(x in txt for x in ('عقب‌نشینی','فرار')): action='run'
                    else: action='attack'
                    # Reuse the exact validated battle callback path; no extra confirmation button.
                    class _Msg:
                        photo = getattr(replied, 'photo', None)
                        message_id = replied.message_id
                        async def reply_text(self, *a, **k): return await update.message.reply_text(*a, **k)
                    class _Query:
                        data='story:encounter:'+action
                        from_user=update.effective_user
                        message=_Msg()
                        async def answer(self, *a, **k): return None
                        async def edit_message_text(self, text, reply_markup=None, **kwargs): return await replied.edit_text(text, reply_markup=reply_markup, **kwargs)
                        async def edit_message_caption(self, caption, reply_markup=None, **kwargs): return await replied.edit_caption(caption=caption, reply_markup=reply_markup, **kwargs)
                    from types import SimpleNamespace
                    return await on_cb(SimpleNamespace(callback_query=_Query(), effective_user=update.effective_user, effective_chat=update.effective_chat), context)
                if state['prompt_kind']=='story':
                    choice=message[:500]
                    low=choice.casefold()
                    if any(k in low for k in ('کمک','نجات','محافظت','درمان')):
                        consequence='بازماندگان نجات‌یافته در ادامه مسیر می‌توانند اطلاعات و پشتیبانی فراهم کنند.'
                        flag='saved_survivors'
                    elif any(k in low for k in ('حمله','تهدید','زور','شکاف','قدرت')):
                        consequence='نگهبانان منطقه محتاط‌تر می‌شوند و نشانه‌های قدرت در مسیرهای بعدی آشکارتر خواهند شد.'
                        flag='aggressive_approach'
                    elif any(k in low for k in ('دنبال','بررسی','تحقیق','ردپا','نشانه')):
                        consequence='یک سرنخ اکتشافی ثبت شد و در ادامه امکان بازشدن مسیر فرعی وجود دارد.'
                        flag='investigation_clue'
                    else:
                        consequence='تصمیم تو در دفترچه ثبت شد؛ شخصیت‌ها و رویدادهای بعدی می‌توانند بر اساس آن واکنش نشان دهند.'
                        flag='free_choice_'+str(int(update.message.message_id))
                    await con.execute('INSERT INTO story_decisions(telegram_id,chapter,decision_key,choice,consequence) VALUES($1,1,$2,$3,$4) ON CONFLICT(telegram_id,chapter,decision_key) DO UPDATE SET choice=EXCLUDED.choice,consequence=EXCLUDED.consequence',uid,flag,choice,consequence)
                    await con.execute("UPDATE story_progress SET flags=COALESCE(flags,'{}'::jsonb) || jsonb_build_object($2::text,jsonb_build_object('choice',$3::text,'consequence',$4::text)),updated_at=NOW() WHERE telegram_id=$1",uid,flag,choice,consequence)
                    await con.execute('INSERT INTO story_journal(telegram_id,chapter,entry) VALUES($1,1,$2)',uid,'تصمیم: '+choice[:250]+' | پیامد: '+consequence)
                    await con.execute('DELETE FROM story_reply_state WHERE telegram_id=$1',uid)
                    return await update.message.reply_text('📖 تصمیم ثبت شد.\n'+consequence+'\nبرای ادامه، دوباره بخش داستان را باز کن.')
    code=context.user_data.get('talking_npc')
    if not code: return
    p=await db.player(uid)
    if not p or not p.get('character_name'): return
    async with db.pool.acquire() as con:
        world=await con.fetchval('SELECT r.name FROM player_world w JOIN world_regions r ON r.code=w.region_code WHERE w.telegram_id=$1',uid) or 'نامشخص'
        hist=await con.fetch("SELECT speaker,message FROM npc_chat_history WHERE telegram_id=$1 AND npc_code=$2 ORDER BY id DESC LIMIT 8",uid,code)
        rel=await con.fetchval('SELECT affinity FROM story_npc_relationships WHERE telegram_id=$1 AND npc_code=$2',uid,code) or 0
    prompt=f"بازیکن {p['character_name']} در {world} است. NPC={code}. رابطه={rel}. به حرف بازیکن طبیعی، شخصیت‌محور و در چارچوب جهان فانتزی پاسخ بده. اگر درباره چیزی که نمی‌دانی سؤال شد، ادعای قطعی نساز. متن بازیکن: {message}"
    reply=await npc_reply(code,p['character_name'],world,list(reversed(hist)),prompt)
    if not reply: reply='NPC لحظه‌ای سکوت می‌کند و به اطراف نگاه می‌کند.'
    async with db.pool.acquire() as con:
        await con.execute("INSERT INTO npc_chat_history(telegram_id,npc_code,speaker,message) VALUES($1,$2,'player',$3),($1,$2,'npc',$4)",uid,code,message[:500],reply[:1000])
        await con.execute('INSERT INTO story_npc_relationships(telegram_id,npc_code,affinity,last_topic) VALUES($1,$2,1,$3) ON CONFLICT(telegram_id,npc_code) DO UPDATE SET affinity=LEAST(100,story_npc_relationships.affinity+1),last_topic=EXCLUDED.last_topic',uid,code,message[:100])
    await update.message.reply_text(reply)

async def endtalk_callback(update, context):
    q=update.callback_query; context.user_data.pop('talking_npc',None)
    await say(q,'گفتگو پایان یافت. ساکنان جهان ممکن است حرف‌ها و رفتار قبلی تو را به خاطر داشته باشند.',kb([[('🗨️ ساکنان','npc')],[('⬅️ منو','home')]]))

async def endtalk_command(update, context):
    context.user_data.pop('talking_npc', None)
    await update.message.reply_text('گفتگو پایان یافت. برای صحبت دوباره از بخش ساکنان جهان یک NPC انتخاب کن.', reply_markup=kb([[('🗨️ ساکنان جهان','npc')],[('⬅️ منو','home')]]))

async def post_init(app):
    await db.connect(); await db.initialize(); await initialize_v16(db.pool); await initialize_v17(db.pool); await initialize_v18(db.pool); await initialize_v21(db.pool); await initialize_v22(db.pool); await initialize_v28(db.pool); await initialize_v29(db.pool); await initialize_living_world(db.pool); log.info('Database initialized (V21 phase-specific boss abilities)')
    app.bot_data['npc_worker']=asyncio.create_task(npc_group_worker(app))
    app.bot_data['npc_autonomy_worker']=asyncio.create_task(npc_autonomy_worker(app, db))
    app.bot_data['world_content_worker']=asyncio.create_task(event_worker(db.pool))
async def post_shutdown(app):
    task=app.bot_data.get('npc_worker')
    if task: task.cancel()
    task2=app.bot_data.get('npc_autonomy_worker')
    if task2: task2.cancel()
    task3=app.bot_data.get('world_content_worker')
    if task3: task3.cancel()
    await db.close()
def run():
    if not BOT_TOKEN: raise RuntimeError('BOT_TOKEN در متغیرهای Railway تنظیم نشده است.')
    app=Application.builder().token(BOT_TOKEN).post_init(post_init).post_shutdown(post_shutdown).build()
    app.add_handler(CommandHandler('livingworld',livingworld_command)); app.add_handler(CommandHandler('worlddiscover',worlddiscover_command)); app.add_handler(CommandHandler('worldnpcs',worldnpcs_command)); app.add_handler(CommandHandler('worldtalk',worldtalk_command)); app.add_handler(CommandHandler('endtalk',endtalk_command)); app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, free_text_handler)); app.add_handler(CommandHandler('start',start)); app.add_handler(CommandHandler('hunt',hunt_command)); app.add_handler(CommandHandler('bestiary',bestiary_command)); app.add_handler(CommandHandler('contract',contract_command)); app.add_handler(CommandHandler('contract_accept',contract_accept_command)); app.add_handler(CommandHandler('contract_claim',contract_claim_command)); app.add_handler(CommandHandler('eventjoin',eventjoin_command)); app.add_handler(CommandHandler('eventstatus',eventstatus_command)); app.add_handler(CommandHandler('eventclaim',eventclaim_command)); app.add_handler(CommandHandler('eventattack',eventattack_command)); app.add_handler(CommandHandler('craft',craft_v18_command)); app.add_handler(CommandHandler('prices',prices_command)); app.add_handler(CommandHandler('worldevents',worldevents_command)); app.add_handler(CommandHandler('petcapture',petcapture_command)); app.add_handler(CommandHandler('petname',petname_command)); app.add_handler(CommandHandler('petactive',petactive_command)); app.add_handler(CommandHandler('petlist',petlist_command)); app.add_handler(CommandHandler('partycreate',partycreate_command)); app.add_handler(CommandHandler('allocate',allocate_command)); app.add_handler(CommandHandler('partyjoin',partyjoin_command)); app.add_handler(CommandHandler('partystart',partystart_command)); app.add_handler(CommandHandler('partystatus',party_status_command)); app.add_handler(CommandHandler('partyattack',partyattack_command)); app.add_handler(CommandHandler('partyguard',partyguard_command)); app.add_handler(CommandHandler('partyheal',partyheal_command)); app.add_handler(CommandHandler('map',map_command)); app.add_handler(CommandHandler('travel',travel_command)); app.add_handler(CommandHandler('where',where_command)); app.add_handler(CommandHandler('npcs',npcsim_command)); app.add_handler(CommandHandler('quests',quests_command)); app.add_handler(CommandHandler('questaccept',quest_accept_command)); app.add_handler(CommandHandler('questclaim',quest_claim_command)); app.add_handler(CommandHandler('card',card_command)); app.add_handler(CommandHandler('admin',admin)); app.add_handler(CommandHandler('resetplayer',resetplayer_command)); app.add_handler(CommandHandler('duel',duel_command)); app.add_handler(CommandHandler('sell',sell_command)); app.add_handler(CommandHandler('rank',rank_command)); app.add_handler(CommandHandler('guildrank',guildrank_command)); app.add_handler(CommandHandler('guildwar',guildwar_action_command)); app.add_handler(CommandHandler('bounty',bounty_command)); app.add_handler(CommandHandler('bounties',bounties_command)); app.add_handler(CommandHandler('asknpc',asknpc_command)); app.add_handler(CommandHandler('talknpc',talknpc_command)); app.add_handler(CommandHandler('npcbuy',npc_buy_command)); app.add_handler(CommandHandler('alliance',alliance_command)); app.add_handler(CommandHandler('territory',territory_command)); app.add_handler(CommandHandler('npcgroup',npcgroup_command)); app.add_handler(CommandHandler('npcstatus',npcstatus_command)); app.add_handler(CommandHandler('events',events_command)); app.add_handler(CommandHandler('eventcreate',eventcreate_command)); app.add_handler(CallbackQueryHandler(on_cb))
    app.run_polling(allowed_updates=Update.ALL_TYPES)
if __name__=='__main__': run()
