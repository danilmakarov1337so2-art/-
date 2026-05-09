import telebot
from telebot import types
import sqlite3
from datetime import datetime, timedelta
import os

# -------------------- НАСТРОЙКИ --------------------
TOKEN = '8709809352:AAGnQFRUXmnHla4L2nLfa136jFWBiefAMs8'                     # Токен от @BotFather
ADMIN_IDS = [6671974729]           # ID администраторов
CHANNEL_USERNAME = '@kverty_vpn'           # Обязательный канал (бот должен быть админом)
SUPPORT_USERNAME = '@d3v_kverty'         # Поддержка
DB_NAME = 'kverty_vpn.db'

# Цены в Telegram Stars (XTR)
PRICE_1_MONTH = 150
PRICE_3_MONTHS = 400
REFERRAL_BONUS_DAYS = 3

# Список доступных VPN-ключей (замените на свои или генерируйте динамически)
VPN_KEYS_POOL = [
    'KV-USA-001-AbC123',
    'KV-GER-002-dEf456',
    'KV-NL-003-gHi789',
    # можно добавить больше
]

bot = telebot.TeleBot(TOKEN)
user_states = {}  # для временного хранения шага покупки

# -------------------- БАЗА ДАННЫХ --------------------
def init_db():
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute('''CREATE TABLE IF NOT EXISTS users (
        user_id INTEGER PRIMARY KEY,
        referrer_id INTEGER,
        subscription_end TEXT,
        vpn_key TEXT,
        joined_at TEXT
    )''')
    cur.execute('''CREATE TABLE IF NOT EXISTS payments (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        user_id INTEGER,
        amount_stars INTEGER,
        plan TEXT,
        promo_code TEXT,
        date TEXT
    )''')
    cur.execute('''CREATE TABLE IF NOT EXISTS used_keys (
        key TEXT PRIMARY KEY,
        assigned_to INTEGER,
        assigned_at TEXT
    )''')
    cur.execute('''CREATE TABLE IF NOT EXISTS promocodes (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        code TEXT UNIQUE,
        discount_percent INTEGER,
        max_uses INTEGER,
        current_uses INTEGER DEFAULT 0,
        is_active INTEGER DEFAULT 1,
        created_by INTEGER,
        created_at TEXT
    )''')
    conn.commit()
    conn.close()

def get_user(user_id):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute('SELECT * FROM users WHERE user_id = ?', (user_id,))
    row = cur.fetchone()
    conn.close()
    return row

def create_user(user_id, referrer_id=None):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    now = datetime.now().isoformat()
    cur.execute('INSERT OR IGNORE INTO users (user_id, referrer_id, joined_at) VALUES (?, ?, ?)',
                (user_id, referrer_id, now))
    conn.commit()
    conn.close()

def add_subscription(user_id, days, vpn_key):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    user = get_user(user_id)
    now = datetime.now()
    if user[2] and user[2] != 'None':
        end_date = datetime.fromisoformat(user[2])
        if end_date > now:
            new_end = end_date + timedelta(days=days)
        else:
            new_end = now + timedelta(days=days)
    else:
        new_end = now + timedelta(days=days)

    cur.execute('UPDATE users SET subscription_end = ?, vpn_key = ? WHERE user_id = ?',
                (new_end.isoformat(), vpn_key, user_id))
    cur.execute('INSERT OR REPLACE INTO used_keys (key, assigned_to, assigned_at) VALUES (?, ?, ?)',
                (vpn_key, user_id, now.isoformat()))
    conn.commit()
    conn.close()
    return new_end

def get_available_key():
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    for key in VPN_KEYS_POOL:
        cur.execute('SELECT * FROM used_keys WHERE key = ?', (key,))
        if not cur.fetchone():
            conn.close()
            return key
    conn.close()
    return None

def get_referral_count(user_id):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute('SELECT COUNT(*) FROM users WHERE referrer_id = ?', (user_id,))
    count = cur.fetchone()[0]
    conn.close()
    return count

def check_promo(code):
    """Возвращает скидку в процентах или None"""
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute('SELECT discount_percent, max_uses, current_uses, is_active FROM promocodes WHERE code = ?', (code,))
    row = cur.fetchone()
    conn.close()
    if not row or not row[3]:
        return None
    if row[1] != 0 and row[2] >= row[1]:  # лимит использований исчерпан
        return None
    return row[0]

def use_promo(code):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute('UPDATE promocodes SET current_uses = current_uses + 1 WHERE code = ?', (code,))
    conn.commit()
    conn.close()

def add_promocode(code, discount, max_uses, creator_id):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute('INSERT INTO promocodes (code, discount_percent, max_uses, created_by, created_at) VALUES (?, ?, ?, ?, ?)',
                (code, discount, max_uses, creator_id, datetime.now().isoformat()))
    conn.commit()
    conn.close()

# -------------------- ПРОВЕРКА ПОДПИСКИ --------------------
def check_channel_sub(user_id):
    try:
        member = bot.get_chat_member(CHANNEL_USERNAME, user_id)
        return member.status in ['member', 'administrator', 'creator']
    except:
        return False

def require_channel(func):
    def wrapper(message):
        if check_channel_sub(message.from_user.id):
            return func(message)
        else:
            markup = types.InlineKeyboardMarkup()
            markup.add(types.InlineKeyboardButton("📢 Подписаться", url=f"https://t.me/{CHANNEL_USERNAME[1:]}"))
            markup.add(types.InlineKeyboardButton("🔄 Проверить", callback_data="check_sub"))
            bot.send_message(message.chat.id,
                            f"🔔 Для доступа к KVERTY VPN подпишись на наш канал:\n{CHANNEL_USERNAME}",
                            reply_markup=markup)
    return wrapper

# -------------------- КЛАВИАТУРЫ --------------------
def main_menu():
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.row("💎 Купить подписку", "👤 Профиль")
    markup.row("💬 Поддержка", "ℹ️ О сервисе")
    return markup

def admin_menu():
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True)
    markup.row("📊 Статистика", "🔑 Выдать ключ")
    markup.row("🏷 Создать промокод", "📨 Рассылка")
    markup.row("⏪ Выйти из админки")
    return markup

# -------------------- ОБРАБОТЧИКИ --------------------
@bot.message_handler(commands=['start'])
def start(message):
    user_id = message.from_user.id
    # Реферальная система
    referrer_id = None
    if len(message.text.split()) > 1:
        ref_part = message.text.split()[1]
        if ref_part.startswith('ref'):
            try:
                referrer_id = int(ref_part[3:])
            except:
                pass

    create_user(user_id, referrer_id)

    # Бонус рефереру
    if referrer_id and referrer_id != user_id:
        ref_user = get_user(referrer_id)
        if ref_user:
            key = get_available_key()
            if key:
                add_subscription(referrer_id, REFERRAL_BONUS_DAYS, key)
                try:
                    bot.send_message(referrer_id,
                                    f"🎉 Новый пользователь по вашей ссылке!\nВам начислено {REFERRAL_BONUS_DAYS} дн. + ключ: `{key}`",
                                    parse_mode='Markdown')
                except:
                    pass

    welcome = (
        "🛡 *KVERTY VPN* — быстрый и безопасный доступ\n\n"
        "• Оплата Telegram Stars (⭐️)\n"
        "• Мгновенная выдача ключа\n"
        "• Приглашай друзей – получай дни\n"
        "• Служба поддержки: @manager_kverty\n\n"
        "Выберите действие:"
    )
    bot.send_message(message.chat.id, welcome, parse_mode='Markdown', reply_markup=main_menu())

@bot.message_handler(func=lambda m: m.text == "💎 Купить подписку")
@require_channel
def buy_start(message):
    markup = types.InlineKeyboardMarkup()
    markup.row(types.InlineKeyboardButton("1 месяц — 150 ⭐️", callback_data="plan_1m"),
               types.InlineKeyboardButton("3 месяца — 400 ⭐️", callback_data="plan_3m"))
    bot.send_message(message.chat.id, "🛒 Выберите тариф:", reply_markup=markup)

@bot.message_handler(func=lambda m: m.text == "👤 Профиль")
def profile(message):
    user = get_user(message.from_user.id)
    if not user:
        bot.send_message(message.chat.id, "Сначала нажмите /start")
        return

    sub_end = user[2] if user[2] else None
    key = user[3] if user[3] else None
    ref_cnt = get_referral_count(message.from_user.id)

    if sub_end:
        try:
            end_date = datetime.fromisoformat(sub_end)
            now = datetime.now()
            if end_date > now:
                remaining = (end_date - now).days
                status = f"✅ Активна (осталось {remaining} дн.)"
            else:
                status = "❌ Истекла"
        except:
            status = "❌ Ошибка"
    else:
        status = "❌ Нет подписки"

    key_text = f"`{key}`" if key else "❌ Не выдан"
    ref_link = f"https://t.me/{bot.get_me().username}?start=ref{message.from_user.id}"

    text = (
        "👤 *Профиль KVERTY VPN*\n\n"
        f"Статус: {status}\n"
        f"Ключ: {key_text}\n"
        f"Друзей приглашено: {ref_cnt}\n\n"
        f"🔗 Ваша реферальная ссылка:\n`{ref_link}`"
    )
    bot.send_message(message.chat.id, text, parse_mode='Markdown')

@bot.message_handler(func=lambda m: m.text == "💬 Поддержка")
def support(message):
    bot.send_message(message.chat.id,
                    f"📞 Свяжитесь с @manager_kverty для помощи.",
                    disable_web_page_preview=True)

@bot.message_handler(func=lambda m: m.text == "ℹ️ О сервисе")
def about(message):
    text = (
        "🌐 *KVERTY VPN*\n\n"
        "Быстрые серверы, высокая анонимность.\n"
        "Оплата только Telegram Stars.\n\n"
        "По всем вопросам: @manager_kverty"
    )
    bot.send_message(message.chat.id, text, parse_mode='Markdown')

# -------------------- ВЫБОР ТАРИФА И ПРОМОКОД --------------------
@bot.callback_query_handler(func=lambda call: call.data.startswith('plan_'))
def on_plan_select(call):
    bot.answer_callback_query(call.id)
    plan = call.data.split('_')[1]  # '1m' или '3m'
    user_states[call.from_user.id] = {'plan': plan, 'promo': None}
    
    markup = types.InlineKeyboardMarkup()
    markup.add(types.InlineKeyboardButton("🏷 Ввести промокод", callback_data="enter_promo"))
    markup.add(types.InlineKeyboardButton("➡ Пропустить", callback_data="skip_promo"))
    
    month_word = "1 месяц" if plan == '1m' else "3 месяца"
    bot.send_message(call.message.chat.id,
                    f"🎟 Вы выбрали тариф *{month_word}*.\n\n"
                    "Если у вас есть промокод, нажмите «Ввести промокод», иначе — «Пропустить».",
                    parse_mode='Markdown',
                    reply_markup=markup)

@bot.callback_query_handler(func=lambda call: call.data == 'enter_promo')
def ask_promo(call):
    bot.answer_callback_query(call.id)
    msg = bot.send_message(call.message.chat.id, "Введите промокод:")
    bot.register_next_step_handler(msg, process_promo_code)

def process_promo_code(message):
    user_id = message.from_user.id
    code = message.text.strip().upper()
    if user_id not in user_states:
        bot.send_message(message.chat.id, "Сессия истекла, начните заново.")
        return

    discount = check_promo(code)
    if discount is None:
        bot.send_message(message.chat.id, "❌ Недействительный или использованный промокод.")
        # возвращаем к выбору
        buy_start(message)
        return

    user_states[user_id]['promo'] = code
    user_states[user_id]['discount'] = discount
    bot.send_message(message.chat.id, f"✅ Промокод применён! Скидка {discount}%.")
    proceed_to_payment(message.chat.id, user_id)

@bot.callback_query_handler(func=lambda call: call.data == 'skip_promo')
def skip_promo(call):
    bot.answer_callback_query(call.id)
    proceed_to_payment(call.message.chat.id, call.from_user.id)

def proceed_to_payment(chat_id, user_id):
    if user_id not in user_states:
        bot.send_message(chat_id, "Ошибка, начните заново.")
        return
    data = user_states[user_id]
    plan = data['plan']
    discount = data.get('discount', 0)

    base_price = PRICE_1_MONTH if plan == '1m' else PRICE_3_MONTHS
    final_price = int(base_price * (100 - discount) / 100)
    # минимальная цена 1 звезда
    if final_price < 1:
        final_price = 1

    month_word = "1 месяц" if plan == '1m' else "3 месяца"
    title = f"KVERTY VPN ({month_word})"
    description = f"Подписка на {month_word} скидкой {discount}%" if discount else f"Подписка на {month_word}"
    
    prices = [types.LabeledPrice(label=title, amount=final_price)]
    bot.send_invoice(
        chat_id=chat_id,
        title=title,
        description=description,
        invoice_payload=f"{plan}_{data.get('promo', 'none')}",
        provider_token="",          # для Telegram Stars оставляем пустым
        currency="XTR",
        prices=prices,
        start_parameter="vpn_pay"
    )
    # Очищаем временные данные после создания инвойса
    user_states.pop(user_id, None)

# -------------------- ПЛАТЕЖИ --------------------
@bot.pre_checkout_query_handler(func=lambda query: True)
def checkout(pre_checkout_query):
    # Всегда подтверждаем (можно добавить дополнительные проверки)
    bot.answer_pre_checkout_query(pre_checkout_query.id, ok=True)

@bot.message_handler(content_types=['successful_payment'])
def successful_payment(message):
    payment = message.successful_payment
    payload = payment.invoice_payload  # например "1m_PROMO123"
    parts = payload.split('_')
    plan = parts[0]
    promo_code = parts[1] if len(parts) > 1 and parts[1] != 'none' else None

    days = 30 if plan == '1m' else 90
    key = get_available_key()
    if not key:
        bot.send_message(message.chat.id, "❌ К сожалению, ключи закончились. Обратитесь в поддержку @manager_kverty")
        return

    # Активируем подписку
    add_subscription(message.from_user.id, days, key)
    # Фиксируем промокод
    if promo_code:
        use_promo(promo_code)

    # Запись в лог
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute('INSERT INTO payments (user_id, amount_stars, plan, promo_code, date) VALUES (?, ?, ?, ?, ?)',
                (message.from_user.id, payment.total_amount, plan, promo_code, datetime.now().isoformat()))
    conn.commit()
    conn.close()

    bot.send_message(message.chat.id,
                    f"🎉 Спасибо за покупку!\n"
                    f"🔑 Ваш VPN-ключ: `{key}`\n"
                    f"📅 Подписка активна до {add_subscription_result(message.from_user.id)}",
                    parse_mode='Markdown')

def add_subscription_result(user_id):
    # вспомогательная функция для получения конечной даты после обновления
    user = get_user(user_id)
    return datetime.fromisoformat(user[2]).strftime('%d.%m.%Y') if user[2] else 'неизвестно'

# -------------------- АДМИНКА --------------------
@bot.message_handler(commands=['admin'])
def admin_login(message):
    if message.from_user.id in ADMIN_IDS:
        bot.send_message(message.chat.id, "🔐 Добро пожаловать в админ-панель KVERTY VPN", reply_markup=admin_menu())
    else:
        bot.send_message(message.chat.id, "⛔ Доступ запрещён.")

@bot.message_handler(func=lambda m: m.text == "📊 Статистика" and m.from_user.id in ADMIN_IDS)
def admin_stats(message):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute('SELECT COUNT(*) FROM users')
    users_cnt = cur.fetchone()[0]
    cur.execute('SELECT COUNT(*) FROM payments')
    payments_cnt = cur.fetchone()[0]
    cur.execute('SELECT COUNT(*) FROM used_keys')
    keys_used = cur.fetchone()[0]
    conn.close()
    text = (
        "📊 *Статистика KVERTY VPN*\n\n"
        f"👥 Пользователей: {users_cnt}\n"
        f"💳 Платежей: {payments_cnt}\n"
        f"🔑 Выдано ключей: {keys_used}"
    )
    bot.send_message(message.chat.id, text, parse_mode='Markdown')

@bot.message_handler(func=lambda m: m.text == "🔑 Выдать ключ" and m.from_user.id in ADMIN_IDS)
def admin_give_key_start(message):
    msg = bot.send_message(message.chat.id, "Введите ID пользователя и количество дней через пробел:\nПример: 123456789 30")
    bot.register_next_step_handler(msg, admin_give_key_process)

def admin_give_key_process(message):
    try:
        parts = message.text.split()
        user_id = int(parts[0])
        days = int(parts[1])
        key = get_available_key()
        if not key:
            bot.send_message(message.chat.id, "❌ Нет свободных ключей.")
            return
        add_subscription(user_id, days, key)
        bot.send_message(message.chat.id, f"✅ Ключ `{key}` выдан пользователю {user_id} на {days} дн.", parse_mode='Markdown')
        try:
            bot.send_message(user_id, f"🎁 Администратор выдал вам VPN-ключ: `{key}` на {days} дн.")
        except:
            pass
    except:
        bot.send_message(message.chat.id, "Ошибка. Формат: ID ДНИ")

@bot.message_handler(func=lambda m: m.text == "🏷 Создать промокод" and m.from_user.id in ADMIN_IDS)
def promo_create_start(message):
    msg = bot.send_message(message.chat.id, "Введите данные промокода:\nКОД СКИДКА% МАКС_ИСПОЛЬЗОВАНИЙ\nПример: SALE20 20 50")
    bot.register_next_step_handler(msg, promo_create_process)

def promo_create_process(message):
    try:
        parts = message.text.split()
        code = parts[0].upper()
        discount = int(parts[1])
        max_uses = int(parts[2])
        add_promocode(code, discount, max_uses, message.from_user.id)
        bot.send_message(message.chat.id, f"✅ Промокод `{code}` создан (скидка {discount}%, использований: {max_uses})", parse_mode='Markdown')
    except:
        bot.send_message(message.chat.id, "Ошибка. Формат: КОД % МАКС")

@bot.message_handler(func=lambda m: m.text == "📨 Рассылка" and m.from_user.id in ADMIN_IDS)
def broadcast_start(message):
    msg = bot.send_message(message.chat.id, "Введите сообщение для рассылки:")
    bot.register_next_step_handler(msg, broadcast_send)

def broadcast_send(message):
    conn = sqlite3.connect(DB_NAME)
    cur = conn.cursor()
    cur.execute('SELECT user_id FROM users')
    users = cur.fetchall()
    conn.close()
    success = 0
    for (uid,) in users:
        try:
            bot.send_message(uid, message.text)
            success += 1
        except:
            pass
    bot.send_message(message.chat.id, f"📨 Рассылка завершена: {success}/{len(users)}")

@bot.message_handler(func=lambda m: m.text == "⏪ Выйти из админки" and m.from_user.id in ADMIN_IDS)
def admin_exit(message):
    bot.send_message(message.chat.id, "🔓 Вы вышли из админ-панели", reply_markup=main_menu())

# -------------------- ПРОВЕРКА ПОДПИСКИ НА КАНАЛ --------------------
@bot.callback_query_handler(func=lambda call: call.data == "check_sub")
def check_sub_callback(call):
    if check_channel_sub(call.from_user.id):
        bot.answer_callback_query(call.id, "✅ Подписка подтверждена!")
        bot.delete_message(call.message.chat.id, call.message.message_id)
        bot.send_message(call.message.chat.id, "Теперь вам доступны все функции.", reply_markup=main_menu())
    else:
        bot.answer_callback_query(call.id, "❌ Вы ещё не подписаны.", show_alert=True)

# Старт
if __name__ == '__main__':
    init_db()
    print("KVERTY VPN бот запущен!")
    bot.infinity_polling()