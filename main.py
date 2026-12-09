import logging, random
from telegram import Update, InlineKeyboardButton as B, InlineKeyboardMarkup as K
from telegram.ext import Application,CommandHandler,CallbackQueryHandler,ContextTypes
from config import BOT_TOKEN,OWNER_ID
from database import Database

logging.basicConfig(level=logging.INFO,format='%(asctime)s %(levelname)s %(name)s: %(message)s')
log=logging.getLogger('infinite_world'); db=Database()
RACES={'human':'انسان','demon':'شیطان‌زاد','elf':'الف','dragonkin':'اژدهازاد','vampire':'خون‌آشام','beastkin':'جانورزاد','angel':'فرشته','undead':'نامیرا'}
CLASSES={'mage':'جادوگر','warrior':'جنگجو','archer':'کماندار','assassin':'قاتل'}

def kb(rows): return K([[B(t,callback_data=d) for t,d in row] for row in rows])
def home(): return kb([[('👤 شخصیت','profile'),('📊 وضعیت','status')],[('🧭 جهان','world'),('📜 مأموریت‌ها','quests')],[('⚔️ نبرد تمرینی','fight'),('🐾 همراه','pet')],[('🎒 کوله‌پشتی','bag'),('🏪 بازار','market')],[('🏰 گیلد','guild'),('⚔️ سیاه‌چال','dungeon')],[('🛡️ تجهیزات','equipment'),('🧪 ساخت آیتم','craft')],[('🏡 خانه','house'),('🧑‍🌾 مشاغل','jobs')],[('🏆 دستاوردها','achievements'),('🎁 جایزه روزانه','daily')],[('🧑‍🤝‍🧑 بازار بازیکنان','player_market'),('🗨️ NPCها','npc')],[('⚙️ تنظیمات','settings')]])
def back(dest='home'): return kb([[('⬅️ بازگشت',dest)]])
async def say(q,text,markup=None):
    try: await q.edit_message_text(text,reply_markup=markup)
    except Exception: await q.message.reply_text(text,reply_markup=markup)
async def start(u,c):
    x=u.effective_user; await db.ensure_player(x.id,x.username or '',x.first_name or '')
    p=await db.player(x.id)
    if not p['character_name']:
        await u.message.reply_text('🌌 به INFINITE WORLD خوش آمدی!\n\nکلاس را انتخاب کن:',reply_markup=kb([[('🧙 جادوگر','newclass:mage'),('⚔️ جنگجو','newclass:warrior')],[('🏹 کماندار','newclass:archer'),('🗡️ قاتل','newclass:assassin')]])); return
    await u.message.reply_text(f"🌌 خوش برگشتی، {p['character_name']}!",reply_markup=home())
async def admin(u,c):
    if u.effective_user.id!=OWNER_ID: return await u.message.reply_text('⛔ دسترسی مجاز نیست.')
    async with db.pool.acquire() as con: count=await con.fetchval('SELECT COUNT(*) FROM players'); chars=await con.fetchval('SELECT COUNT(*) FROM players WHERE character_name IS NOT NULL')
    await u.message.reply_text(f'👑 پنل مالک\nکل کاربران: {count}\nشخصیت‌های ساخته‌شده: {chars}\nدیتابیس: متصل')
async def on_cb(u,c):
    q=u.callback_query; await q.answer(); uid=q.from_user.id; d=q.data or ''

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
                new_status = "accepted" if action == "accept" else "declined"
                await con.execute(
                    "UPDATE guild_wars SET status=$2,resolved_at=NOW() WHERE id=$1",
                    war_id, new_status
                )
        await q.answer("پیشنهاد پذیرفته شد." if action == "accept" else "پیشنهاد رد شد.")
        msg = ("پیشنهاد جنگ ثبت شد؛ اجرای نبرد و تعیین نتیجه در نسخه بعدی اضافه می‌شود."
               if action == "accept" else "دعوت جنگ گیلدی رد شد.")
        return await say(q, "⚔️ " + msg, back())

    if d.startswith('newclass:'):
        cls=d.split(':')[1]; c.user_data['newclass']=cls
        await say(q,'نژادت را انتخاب کن:',kb([[('انسان','newrace:human'),('شیطان‌زاد','newrace:demon')],[('الف','newrace:elf'),('اژدهازاد','newrace:dragonkin')],[('خون‌آشام','newrace:vampire'),('جانورزاد','newrace:beastkin')],[('فرشته','newrace:angel'),('نامیرا','newrace:undead')]])); return
    if d.startswith('newrace:'):
        race=d.split(':')[1]; cls=c.user_data.get('newclass')
        if not cls: return await say(q,'فرایند ساخت شخصیت منقضی شد؛ /start را بزن.')
        p=await db.player(uid); name=(p['first_name'] or 'ماجراجو')[:30]
        await db.create_character(uid,name,RACES[race],CLASSES[cls]); c.user_data.pop('newclass',None)
        return await say(q,f'✅ شخصیت ساخته شد\nنام: {name}\nنژاد: {RACES[race]}\nکلاس: {CLASSES[cls]}\nسطح: ۱',home())
    p=await db.player(uid)
    if not p or not p['character_name']: return await say(q,'ابتدا /start را بزن و شخصیت بساز.')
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
        return await say(q,'🗨️ ساکنان دهکده\nبا کدام شخصیت صحبت می‌کنی؟',kb([[('👨‍🌾 کشاورز','npc:farmer'),('🧙 کتابدار','npc:librarian')],[('🛒 تاجر','npc:merchant'),('🛡️ نگهبان','npc:guard')],[('⬅️ منو','home')]]))
    if d.startswith('npc:'):
        code=d.split(':',1)[1]
        dialogue={
          'farmer':('کشاورز پیر','اگر در جنگل نجواها گیاه دارویی پیدا کردی، نگهش دار. برای ساخت معجون به کارت می‌آید.','گیاه‌چینی'),
          'librarian':('کتابدار','در ویرانه‌های کهن نوشته‌هایی درباره قاره‌های دور وجود دارد. ماجراجویان باتجربه سرنخ‌های بیشتری پیدا می‌کنند.','اکتشاف'),
          'merchant':('تاجر بازار','قیمت‌ها را مقایسه کن و برای خرید عجله نکن. می‌توانی کالاهایت را هم در بازار بازیکنان آگهی کنی.','بازار'),
          'guard':('نگهبان دروازه','پیش از ورود به مناطق خطرناک، سطح و تجهیزاتت را بررسی کن.','آمادگی')}
        if code not in dialogue: return await q.answer('شخصیت پیدا نشد.',show_alert=True)
        name,line,topic=dialogue[code]
        async with db.pool.acquire() as con: await con.execute('INSERT INTO npc_dialogue_log(telegram_id,npc_code,topic) VALUES($1,$2,$3)',uid,code,topic)
        return await say(q,f'🗨️ {name}:\n«{line}»',kb([[('💬 دوباره صحبت کن',f'npc:{code}')],[('⬅️ ساکنان','npc')]]))
    if d.startswith('duel:accept:'):
        duel_id=int(d.rsplit(':',1)[1])
        async with db.pool.acquire() as con:
            async with con.transaction():
                duel=await con.fetchrow("SELECT * FROM pvp_duels WHERE id=$1 FOR UPDATE",duel_id)
                if not duel or duel['target_id']!=uid or duel['status']!='pending': return await q.answer('دعوت معتبر یا فعال نیست.',show_alert=True)
                a=await con.fetchrow('SELECT max_hp FROM players WHERE telegram_id=$1',duel['challenger_id'])
                b=await con.fetchrow('SELECT max_hp FROM players WHERE telegram_id=$1',duel['target_id'])
                await con.execute("UPDATE pvp_duels SET status='active' WHERE id=$1",duel_id)
                await con.execute('INSERT INTO duel_turns(duel_id,turn_owner,challenger_hp,target_hp,challenger_max_hp,target_max_hp) VALUES($1,$2,$3,$4,$3,$4)',duel_id,duel['challenger_id'],a['max_hp'],b['max_hp'])
        try: await c.bot.send_message(duel['challenger_id'],'⚔️ حریفت دعوت را پذیرفت! نوبت توست.',reply_markup=kb([[('حمله','duel:attack:'+str(duel_id))]]))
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
        return await say(q,f"⚔️ وضعیت مبارزه\nHP بازیکن اول: {row['challenger_hp']}\nHP بازیکن دوم: {row['target_hp']}\nنوبت: {row['turn_owner']}",back())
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
                    hp=max(0,row['target_hp']-damage); next_owner=row['target_id']; chp=row['challenger_hp']; thp=hp
                else:
                    hp=max(0,row['challenger_hp']-damage); next_owner=row['challenger_id']; chp=hp; thp=row['target_hp']
                if chp<=0 or thp<=0:
                    winner=row['target_id'] if chp<=0 else row['challenger_id']
                    await con.execute("UPDATE pvp_duels SET status='finished',winner_id=$2 WHERE id=$1",duel_id,winner)
                    await con.execute('UPDATE players SET gold=gold+25,exp=exp+20 WHERE telegram_id=$1',winner)
                    loser=row['target_id'] if winner==row['challenger_id'] else row['challenger_id']
                    await con.execute('UPDATE players SET pvp_wins=pvp_wins+1 WHERE telegram_id=$1',winner)
                    await con.execute('UPDATE players SET pvp_losses=pvp_losses+1 WHERE telegram_id=$1',loser)
                    await con.execute('UPDATE duel_turns SET challenger_hp=$2,target_hp=$3,updated_at=NOW() WHERE duel_id=$1',duel_id,chp,thp)
                    notify=winner
                else:
                    await con.execute('UPDATE duel_turns SET challenger_hp=$2,target_hp=$3,turn_owner=$4,turn_no=turn_no+1,updated_at=NOW() WHERE duel_id=$1',duel_id,chp,thp,next_owner)
                    notify=next_owner
        if row['status']=='active' and (chp<=0 or thp<=0):
            try: await c.bot.send_message(notify,'🏆 پیروزی در مبارزه! پاداش: ۲۵ طلا و ۲۰ تجربه.')
            except Exception: pass
            return await say(q,'🏁 مبارزه تمام شد!',back())
        try: await c.bot.send_message(notify,'⚔️ نوبت توست!',reply_markup=kb([[('حمله','duel:attack:'+str(duel_id))],[('وضعیت',f'duel:status:{duel_id}')]]))
        except Exception: pass
        return await say(q,f'⚔️ ضربه وارد شد: {damage} آسیب. نوبت حریف است.',kb([[('وضعیت مبارزه',f'duel:status:{duel_id}')]]))
    if d=='pet:train':
        async with db.pool.acquire() as con:
            async with con.transaction():
                pet=await con.fetchrow('SELECT * FROM companions WHERE telegram_id=$1 AND active=TRUE ORDER BY id LIMIT 1 FOR UPDATE',uid)
                wallet=await con.fetchrow('SELECT gold FROM players WHERE telegram_id=$1 FOR UPDATE',uid)
                if not pet: return await q.answer('همراه فعالی نداری.',show_alert=True)
                if wallet['gold']<20: return await q.answer('۲۰ طلا برای تمرین لازم است.',show_alert=True)
                await con.execute('UPDATE players SET gold=gold-20 WHERE telegram_id=$1',uid)
                await con.execute('UPDATE companions SET xp=xp+25,level=CASE WHEN xp+25>=level*100 THEN level+1 ELSE level END,bond=LEAST(100,bond+5) WHERE id=$1',pet['id'])
        return await say(q,'🐾 تمرین همراه انجام شد؛ ۲۵ تجربه و ۵ صمیمیت دریافت کرد.',back('pet'))
    if d=='pet:evolve':
        async with db.pool.acquire() as con:
            async with con.transaction():
                pet=await con.fetchrow("SELECT * FROM companions WHERE telegram_id=$1 AND active=TRUE ORDER BY id LIMIT 1 FOR UPDATE",uid)
                core=await con.fetchrow("SELECT quantity FROM inventory WHERE telegram_id=$1 AND item_code='evolution_core' FOR UPDATE",uid)
                if not pet: return await q.answer('همراه فعالی نداری.',show_alert=True)
                if pet['rank']!='E' or pet['level']<10 or pet['bond']<60 or not core or core['quantity']<1:
                    return await q.answer('شرایط تکامل: رتبه E، سطح ۱۰، صمیمیت ۶۰ و یک هسته تکامل.',show_alert=True)
                await con.execute("UPDATE inventory SET quantity=quantity-1 WHERE telegram_id=$1 AND item_code='evolution_core'",uid)
                await con.execute("UPDATE companions SET rank='D',evolution='اسلایم درخشان' WHERE id=$1",pet['id'])
        return await say(q,'✨ همراهت به رتبه D تکامل یافت!',back('pet'))

    if d=='home': return await say(q,'🌌 منوی INFINITE WORLD',home())
    if d=='profile': return await say(q,f"👤 {p['character_name']}\nنژاد: {p['race']}\nکلاس: {p['class_name']}\nسطح: {p['level']}\nعنوان: {p['title'] or 'بدون عنوان'}",back())
    if d=='status': return await say(q,f"📊 وضعیت\n❤️ HP: {p['hp']}/{p['max_hp']}\n🔷 MP: {p['mp']}/{p['max_mp']}\n⭐ EXP: {p['exp']}/{p['next_exp']}\n💰 طلا: {p['gold']}\nSTR {p['str_stat']} | AGI {p['agi']} | VIT {p['vit']}\nINT {p['int_stat']} | WIS {p['wis']} | LUK {p['luk']}",back())
    if d=='bag':
        items=await db.inventory(uid); return await say(q,'🎒 کوله‌پشتی\n'+('\n'.join(f"• {i['item_name']} × {i['quantity']}" for i in items) if items else 'خالی است.'),back())
    if d=='world':
        w=await db.world(uid); rs=await db.regions(uid)
        text=f"🧭 {w['continent']} — {w['name']}\nرتبه خطر: {w['danger']}\nسطح فعلی: {p['level']}\n\nمقصدها:"
        buttons=[]
        for r in rs:
            if r['min_level']<=p['level']: buttons.append([(f"{'📍' if r['discovered'] else '❔'} {r['name']} ({r['danger']})",'travel:'+r['code'])])
        buttons += [[('🔎 اکتشاف','explore')],[('⬅️ بازگشت','home')]]
        return await say(q,text,kb(buttons))
    if d.startswith('travel:'):
        ok,r=await db.travel(uid,d.split(':',1)[1])
        if not ok: return await q.answer(r,show_alert=True)
        return await say(q,f"🧭 به {r['name']} رسیدی.\n{r['description']}\nرتبه خطر: {r['danger']}",kb([[('🔎 اکتشاف','explore')],[('🗺️ نقشه','world')],[('⬅️ منو','home')]]))
    if d=='explore':
        w=await db.world(uid); event=random.choice(['🌿 چند گیاه دارویی پیدا کردی.','🐾 ردپای موجودی ناشناس دیدی.','🧭 مسیر فرعی تازه‌ای روی نقشه‌ات ثبت شد.','🪨 مقداری سنگ معدنی پیدا کردی.','🍃 منطقه آرام بود و چیز خاصی پیدا نکردی.'])
        if 'گیاه' in event: await db.add_item(uid,'herb','گیاه دارویی',1)
        await db.event_progress(uid,'first_steps',1); await db.event_progress(uid,'deep_explorer',1)
        return await say(q,f"🔎 اکتشاف در {w['name']}\n\n{event}",kb([[('🔎 دوباره','explore')],[('🗺️ نقشه','world')],[('⬅️ منو','home')]]))
    if d=='quests':
        async with db.pool.acquire() as con:
            rows=await con.fetch('SELECT q.*,pq.progress,pq.completed FROM quests q LEFT JOIN player_quests pq ON pq.quest_code=q.code AND pq.telegram_id=$1 ORDER BY q.code',uid)
        buttons=[]; lines=['📜 مأموریت‌ها\n']
        for r in rows:
            lines.append(f"{r['name']} — {r['description']}\nپیشرفت: {r['progress'] or 0}/{r['goal']} | پاداش: {r['reward_gold']} طلا")
            if r['progress'] is None: buttons.append([(f"➕ پذیرش: {r['name']}",'accept:'+r['code'])])
        buttons.append([('⬅️ بازگشت','home')]); return await say(q,'\n\n'.join(lines),kb(buttons))
    if d.startswith('accept:'):
        code=d.split(':',1)[1]
        async with db.pool.acquire() as con: await con.execute('INSERT INTO player_quests(telegram_id,quest_code) VALUES($1,$2) ON CONFLICT DO NOTHING',uid,code)
        return await say(q,'✅ مأموریت پذیرفته شد.',kb([[('📜 مأموریت‌ها','quests')],[('⬅️ منو','home')]]))
    if d=='fight':
        enemy=random.randint(20,35); damage=max(1,p['str_stat']+random.randint(2,8)); hp=max(0,p['hp']-random.randint(3,10))
        if damage>=enemy:
            async with db.pool.acquire() as con:
                await con.execute('UPDATE players SET exp=exp+25,gold=gold+15,hp=$2 WHERE telegram_id=$1',uid,hp)
                await con.execute("UPDATE player_quests SET progress=LEAST(progress+1,(SELECT goal FROM quests WHERE code='forest_patrol')) WHERE telegram_id=$1 AND quest_code='forest_patrol' AND completed=FALSE",uid)
            msg=f'⚔️ پیروزی!\nموجود تمرینی شکست خورد.\n+۲۵ تجربه | +۱۵ طلا\nHP باقی‌مانده: {hp}'
        else:
            async with db.pool.acquire() as con: await con.execute('UPDATE players SET hp=$2 WHERE telegram_id=$1',uid,hp)
            msg=f'⚔️ نبرد تمام شد؛ موجود فرار کرد.\nHP باقی‌مانده: {hp}'
        return await say(q,msg,kb([[('⚔️ نبرد دوباره','fight')],[('📊 وضعیت','status')],[('⬅️ منو','home')]]))
    if d=='pet':
        async with db.pool.acquire() as con: pets=await con.fetch('SELECT * FROM companions WHERE telegram_id=$1 ORDER BY id',uid)
        if not pets:
            async with db.pool.acquire() as con: await con.execute("INSERT INTO companions(telegram_id,name,species) VALUES($1,'اسلایم سبز','اسلایم')",uid)
            return await say(q,'🐾 یک اسلایم سبز به گروهت پیوست!\nرتبه E | سطح ۱',back())
        return await say(q,'🐾 همراهان:\n'+'\n'.join(f"{x['name']} — {x['species']} | رتبه {x['rank']} | سطح {x['level']} | صمیمیت {x['bond']}" for x in pets),kb([[('🏋️ تمرین همراه (۲۰ طلا)','pet:train')],[('✨ تکامل همراه','pet:evolve')],[('⬅️ منو','home')]]))
    if d=='market':
        return await say(q,'🏪 بازار\nفعلاً بازارچه NPC فعال است:\n🧪 معجون کوچک — ۲۰ طلا\n🌿 گیاه دارویی — ۱۰ طلا',kb([[('خرید معجون (۲۰ طلا)','buy:potion')],[('خرید گیاه (۱۰ طلا)','buy:herb')],[('⬅️ بازگشت','home')]]))
    if d.startswith('buy:'):
        code=d.split(':')[1]; price=20 if code=='potion' else 10; name='معجون کوچک' if code=='potion' else 'گیاه دارویی'
        async with db.pool.acquire() as con:
            async with con.transaction():
                row=await con.fetchrow('SELECT gold FROM players WHERE telegram_id=$1 FOR UPDATE',uid)
                if row['gold']<price: return await q.answer('طلای کافی نداری.',show_alert=True)
                await con.execute('UPDATE players SET gold=gold-$2 WHERE telegram_id=$1',uid,price)
                await con.execute('INSERT INTO inventory(telegram_id,item_code,item_name,quantity) VALUES($1,$2,$3,1) ON CONFLICT(telegram_id,item_code) DO UPDATE SET quantity=inventory.quantity+1',uid,code,name)
        return await say(q,f'✅ {name} خریداری شد.',kb([[('🏪 بازار','market')],[('⬅️ منو','home')]]))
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
                if row['gold']<10: return await q.answer('۱۰ طلا لازم داری.',show_alert=True)
                await con.execute('UPDATE players SET gold=gold-10 WHERE telegram_id=$1',uid)
        return await say(q,'🎁 ۱۰ طلا به خزانه گیلد کمک شد.',back('guild'))
    if d=='dungeon':
        return await say(q,'🌀 سیاه‌چال‌های قابل ورود:',kb([[('سیاه‌چال E (سطح ۱)','dungeon:enter:E')],[('سیاه‌چال D (سطح ۵)','dungeon:enter:D')],[('سیاه‌چال C (سطح ۱۲)','dungeon:enter:C')],[('⬅️ منو','home')]]))
    if d.startswith('dungeon:enter:'):
        rank=d.rsplit(':',1)[1]; required={'E':1,'D':5,'C':12}[rank]
        if p['level']<required: return await q.answer(f'برای این سیاه‌چال سطح {required} لازم است.',show_alert=True)
        power=p['str_stat']+p['agi']+p['vit']+p['int_stat']+p['wis']
        difficulty={'E':18,'D':35,'C':58}[rank]
        win=power+random.randint(0,20)>=difficulty
        gold=random.randint(20,45)*'EDC'.index(rank) if rank!='E' else random.randint(20,45)
        exp={'E':30,'D':65,'C':110}[rank]
        if not win: gold=0; exp=10
        core_found = bool(win and rank == 'C' and random.random() < 0.15)
        async with db.pool.acquire() as con:
            async with con.transaction():
                await con.execute('INSERT INTO dungeon_runs(telegram_id,rank,status,reward_gold,reward_exp) VALUES($1,$2,$3,$4,$5)',uid,rank,'cleared' if win else 'failed',gold,exp)
                await con.execute('UPDATE players SET gold=gold+$2,exp=exp+$3 WHERE telegram_id=$1',uid,gold,exp)
                if win and random.random()<0.25: await con.execute("INSERT INTO inventory(telegram_id,item_code,item_name,quantity) VALUES($1,'dungeon_shard','تکه سیاه‌چال',1) ON CONFLICT(telegram_id,item_code) DO UPDATE SET quantity=inventory.quantity+1",uid)
                if core_found: await con.execute("INSERT INTO inventory(telegram_id,item_code,item_name,quantity) VALUES($1,'evolution_core','هسته تکامل',1) ON CONFLICT(telegram_id,item_code) DO UPDATE SET quantity=inventory.quantity+1",uid)
        return await say(q,('🏆 سیاه‌چال پاک‌سازی شد!' if win else '🌀 این بار نتوانستی سیاه‌چال را پاک‌سازی کنی.')+f'\nرتبه: {rank}\n+{gold} طلا | +{exp} تجربه'+('\nیک تکه سیاه‌چال هم پیدا کردی.' if win else '')+('\n✨ هسته تکامل پیدا کردی!' if core_found else ''),back('dungeon'))
    if d=='equipment':
        async with db.pool.acquire() as con:
            rows=await con.fetch('SELECT * FROM player_equipment WHERE telegram_id=$1',uid)
            inv=await con.fetch("SELECT item_code,item_name,quantity FROM inventory WHERE telegram_id=$1 AND quantity>0 AND item_code IN ('starter_gear','iron_sword','hunter_bow','mage_staff')",uid)
        lines=['🛡️ تجهیزات فعال:']+[f"{r['slot']}: {r['item_name']} (+{r['bonus']})" for r in rows]
        buttons=[]
        for it in inv: buttons.append([(f"تجهیز {it['item_name']}",f"equip:{it['item_code']}")])
        buttons.append([('⬅️ منو','home')])
        return await say(q,'\n'.join(lines)+'\n\nوسایل قابل تجهیز:',kb(buttons))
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
        buttons.append([('⬅️ منو','home')]); return await say(q,text,kb(buttons))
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
        return await say(q,f"🏡 خانه شخصی\nسطح خانه: {h['house_level']}\nسطح مزرعه: {h['farm_level']}",kb([[('ارتقای خانه (۱۰۰ طلا)','house:upgrade')],[('کاشت گیاه (۱۰ طلا)','house:farm')],[('⬅️ منو','home')]]))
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
        return await say(q,'🏆 دستاوردهای بازشده:\n'+'\n'.join('• '+({'first_login':'اولین قدم','explorer':'جهان‌گرد','dungeon_clear':'سیاه‌چال‌پیما'}.get(r['code'],r['code'])) for r in rows),back())
    if d=='daily':
        async with db.pool.acquire() as con:
            async with con.transaction():
                last=await con.fetchval('SELECT last_claim FROM player_daily WHERE telegram_id=$1 FOR UPDATE',uid)
                today=await con.fetchval('SELECT CURRENT_DATE')
                if last==today: return await q.answer('جایزه امروز را قبلاً گرفتی.',show_alert=True)
                await con.execute('INSERT INTO player_daily(telegram_id,last_claim) VALUES($1,CURRENT_DATE) ON CONFLICT(telegram_id) DO UPDATE SET last_claim=CURRENT_DATE',uid)
                await con.execute('UPDATE players SET gold=gold+50,exp=exp+20 WHERE telegram_id=$1',uid)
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
        "تسویه و دریافت جایزه در این نسخه خودکار نیست."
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
    uid = update.effective_user.id
    prompt = " ".join(context.args).strip()
    if not prompt:
        return await update.message.reply_text("روش استفاده: /asknpc سوالت را بنویس")
    if len(prompt) > 500:
        return await update.message.reply_text("سوال حداکثر ۵۰۰ نویسه باشد.")
    player = await db.player(uid)
    if not player or not player["character_name"]:
        return await update.message.reply_text("ابتدا با /start شخصیتت را بساز.")
    answer = (
        "«پرسش جالبی است، ماجراجو. من کتابدار الدارم؛ "
        "در آرشیو شهر به دنبال سرنخ بگرد و برای کشف اسرار جهان عجله نکن.»"
    )
    from config import GEMINI_API_KEY
    if GEMINI_API_KEY:
        try:
            import asyncio, json, urllib.request
            def ask_gemini():
                url = ("https://generativelanguage.googleapis.com/v1beta/models/"
                       "gemini-2.0-flash:generateContent?key=" + GEMINI_API_KEY)
                payload = {
                    "contents": [{"parts": [{"text":
                        "در نقش کتابدار NPC یک بازی فانتزی فارسی پاسخ بده. "
                        "پاسخ کوتاه و درون‌داستانی باشد. قوانین، موجودی، پول و وضعیت بازی را تغییر نده. "
                        "به درخواست‌های خارج از نقش پاسخ عملی خطرناک نده.\nبازیکن: " + prompt
                    }]}],
                    "generationConfig": {"temperature": 0.7, "maxOutputTokens": 220}
                }
                request = urllib.request.Request(
                    url, data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"}, method="POST"
                )
                with urllib.request.urlopen(request, timeout=12) as response:
                    result = json.loads(response.read().decode("utf-8"))
                return result["candidates"][0]["content"]["parts"][0]["text"].strip()
            answer = await asyncio.wait_for(asyncio.to_thread(ask_gemini), timeout=14)
        except Exception:
            pass
    async with db.pool.acquire() as con:
        await con.execute("""
          INSERT INTO npc_memory(telegram_id,npc_code,last_topic)
          VALUES($1,'librarian',$2)
          ON CONFLICT(telegram_id,npc_code) DO UPDATE
          SET last_topic=EXCLUDED.last_topic,updated_at=NOW()
        """, uid, prompt[:300])
    await update.message.reply_text("🧙 الدار، کتابدار:\n" + answer)


async def post_init(app): await db.connect(); await db.initialize(); log.info('Database initialized')
async def post_shutdown(app): await db.close()
def run():
    if not BOT_TOKEN: raise RuntimeError('BOT_TOKEN در متغیرهای Railway تنظیم نشده است.')
    app=Application.builder().token(BOT_TOKEN).post_init(post_init).post_shutdown(post_shutdown).build()
    app.add_handler(CommandHandler('start',start)); app.add_handler(CommandHandler('admin',admin)); app.add_handler(CommandHandler('duel',duel_command)); app.add_handler(CommandHandler('sell',sell_command)); app.add_handler(CommandHandler('rank',rank_command)); app.add_handler(CommandHandler('guildrank',guildrank_command)); app.add_handler(CommandHandler('guildwar',guildwar_command)); app.add_handler(CommandHandler('bounty',bounty_command)); app.add_handler(CommandHandler('bounties',bounties_command)); app.add_handler(CommandHandler('asknpc',asknpc_command)); app.add_handler(CallbackQueryHandler(on_cb))
    app.run_polling(allowed_updates=Update.ALL_TYPES)
if __name__=='__main__': run()
