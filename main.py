import telebot
from telebot import types
import threading
import time
from datetime import datetime, timedelta
import pytz
import pickle
import os
import re

# Конфигурация бота
TOKEN = '7307622759:AAEMHB6SqT79lHs9GgNcJXivC96yOWf8TKs'
bot = telebot.TeleBot(TOKEN)  # Исправлено: TeleBot вместо Telebot

# Хранение данных
reminders_file = 'reminders.dat'
reminders = {}  # {user_id: {reminder_id: (reminder_time, reminder_text)}}
unconfirmed_reminders = {}  # {user_id: {reminder_id: (reminder_text, msg_id, last_sent)}}

# Загрузка напоминаний
if os.path.exists(reminders_file):
    with open(reminders_file, 'rb') as f:
        reminders = pickle.load(f)

def save_reminders():
    with open(reminders_file, 'wb') as f:
        pickle.dump(reminders, f)

# Функция для парсинга времени
def parse_time(time_str, user_tz='Europe/Moscow'):
    now = datetime.now(pytz.utc)
    local_tz = pytz.timezone(user_tz)
    
    try:
        # Пробуем разные форматы времени
        if re.match(r'^\d{1,2}:\d{2}$', time_str):  # Формат HH:MM
            time_part = datetime.strptime(time_str, '%H:%M').time()
            dt = datetime.combine(now.date(), time_part)
            dt = local_tz.localize(dt)
            if dt < now:
                dt += timedelta(days=1)
            return dt.astimezone(pytz.utc)
        
        elif re.match(r'^\d{1,2}:\d{2} \d{1,2}\.\d{2}\.\d{4}$', time_str):  # Формат HH:MM DD.MM.YYYY
            dt = datetime.strptime(time_str, '%H:%M %d.%m.%Y')
            dt = local_tz.localize(dt)
            return dt.astimezone(pytz.utc)
        
        elif re.match(r'^\d{1,2}\.\d{2}\.\d{4} \d{1,2}:\d{2}$', time_str):  # Формат DD.MM.YYYY HH:MM
            dt = datetime.strptime(time_str, '%d.%m.%Y %H:%M')
            dt = local_tz.localize(dt)
            return dt.astimezone(pytz.utc)
        
        else:
            raise ValueError("Неверный формат времени")
    except Exception as e:
        raise ValueError(f"Ошибка парсинга времени: {str(e)}")

# Функция проверки напоминаний
def check_reminders():
    while True:
        now = datetime.now(pytz.utc)
        
        # Проверяем активные напоминания
        for user_id, user_reminders in list(reminders.items()):
            for reminder_id, (reminder_time, reminder_text) in list(user_reminders.items()):
                if now >= reminder_time:
                    try:
                        # Создаем клавиатуру с кнопкой
                        markup = types.InlineKeyboardMarkup()
                        markup.add(types.InlineKeyboardButton("Прочитано", callback_data=f"read_{reminder_id}"))
                        
                        # Отправляем напоминание
                        msg = bot.send_message(user_id, f"🔔 Напоминание:\n{reminder_text}", reply_markup=markup)
                        
                        # Добавляем в неподтвержденные
                        if user_id not in unconfirmed_reminders:
                            unconfirmed_reminders[user_id] = {}
                        unconfirmed_reminders[user_id][reminder_id] = (reminder_text, msg.message_id, now)
                        
                        # Удаляем из активных
                        del reminders[user_id][reminder_id]
                        if not reminders[user_id]:
                            del reminders[user_id]
                        save_reminders()
                        
                    except Exception as e:
                        print(f"Ошибка отправки напоминания: {e}")
                        del reminders[user_id][reminder_id]
                        if not reminders[user_id]:
                            del reminders[user_id]
                        save_reminders()
        
        # Проверяем неподтвержденные напоминания
        for user_id, user_unconfirmed in list(unconfirmed_reminders.items()):
            for reminder_id, (reminder_text, msg_id, last_sent) in list(user_unconfirmed.items()):
                if now - last_sent >= timedelta(minutes=5):
                    try:
                        markup = types.InlineKeyboardMarkup()
                        markup.add(types.InlineKeyboardButton("Прочитано", callback_data=f"read_{reminder_id}"))
                        
                        msg = bot.send_message(user_id, f"🔔 Напоминание (повтор):\n{reminder_text}", reply_markup=markup)
                        
                        unconfirmed_reminders[user_id][reminder_id] = (reminder_text, msg.message_id, now)
                    except Exception as e:
                        print(f"Ошибка повторной отправки: {e}")
                        del unconfirmed_reminders[user_id][reminder_id]
                        if not unconfirmed_reminders[user_id]:
                            del unconfirmed_reminders[user_id]
        
        time.sleep(10)

# Запускаем поток проверки
reminder_thread = threading.Thread(target=check_reminders)
reminder_thread.daemon = True
reminder_thread.start()

# Обработчики сообщений
@bot.message_handler(commands=['start'])
def send_welcome(message):
    bot.reply_to(message, "Привет! Я бот для напоминаний. Отправь мне текст и время в формате 'HH:MM' или 'HH:MM DD.MM.YYYY', или перешли сообщение и затем укажи время.")

@bot.message_handler(func=lambda m: True)
def handle_message(message):
    try:
        user_id = message.from_user.id
        text = message.text
        
        # Если это ответ на пересланное сообщение
        if message.reply_to_message and (message.reply_to_message.forward_from or message.reply_to_message.forward_from_chat):
            if not text:
                raise ValueError("Укажи время для напоминания")
            
            reminder_text = message.reply_to_message.text
            reminder_time = parse_time(text.strip())
        else:
            # Пытаемся разобрать время и текст из обычного сообщения
            parts = re.split(r'(\d{1,2}[:\.]\d{2}(?: \d{1,2}\.\d{2}\.\d{4})?)', text, 1)
            if len(parts) < 3:
                raise ValueError("Укажи время и текст напоминания")
            
            time_part = parts[1].replace('.', ':')  # Для формата 12.30
            reminder_text = (parts[0] + parts[2]).strip()
            if not reminder_text:
                raise ValueError("Текст напоминания не может быть пустым")
            
            reminder_time = parse_time(time_part.strip())
        
        # Сохраняем напоминание
        reminder_id = str(int(time.time() * 1000))
        
        if user_id not in reminders:
            reminders[user_id] = {}
        
        reminders[user_id][reminder_id] = (reminder_time, reminder_text)
        save_reminders()
        
        # Отправляем подтверждение
        local_tz = pytz.timezone('Europe/Moscow')
        local_time = reminder_time.astimezone(local_tz)
        bot.reply_to(message, f"✅ Напоминание установлено на {local_time.strftime('%H:%M %d.%m.%Y')}:\n{reminder_text}")
    
    except ValueError as e:
        bot.reply_to(message, f"❌ Ошибка: {str(e)}\n\nПримеры:\n• '12:30 Купить молоко'\n• '15:00 20.12.2023 Встреча с другом'\n• Перешли сообщение и ответь на него временем")

@bot.callback_query_handler(func=lambda call: True)
def handle_callback(call):
    if call.data.startswith('read_'):
        reminder_id = call.data[5:]
        user_id = call.from_user.id
        
        if user_id in unconfirmed_reminders and reminder_id in unconfirmed_reminders[user_id]:
            del unconfirmed_reminders[user_id][reminder_id]
            if not unconfirmed_reminders[user_id]:
                del unconfirmed_reminders[user_id]
            
            try:
                bot.edit_message_reply_markup(
                    chat_id=call.message.chat.id,
                    message_id=call.message.message_id,
                    reply_markup=None
                )
                bot.answer_callback_query(call.id, "Напоминание подтверждено")
            except Exception as e:
                print(f"Ошибка редактирования сообщения: {e}")

# Запуск бота
print("Бот запущен и готов к работе!")
bot.infinity_polling()