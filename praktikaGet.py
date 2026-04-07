import vk_api
from vk_api.bot_longpoll import VkBotLongPoll, VkBotEventType
from vk_api.keyboard import VkKeyboard, VkKeyboardColor
import psycopg2
import psycopg2.extras
import os
import re
import time
import logging
from datetime import datetime
from functools import wraps

# ========== НАСТРОЙКИ ==========
VK_TOKEN = os.environ.get("VK_TOKEN")
GROUP_ID = int(os.environ.get("GROUP_ID", 0))
ADMIN_IDS = [int(x.strip()) for x in os.environ.get("ADMIN_IDS", "").split(",") if x.strip()]
DATABASE_URL = os.environ.get("DATABASE_URL")

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Состояния пользователей
user_states = {}

# ========== ДЕКОРАТОР ДЛЯ ПОВТОРНЫХ ПОПЫТОК ==========
def retry_on_connection_error(max_retries=3, delay=2):
    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            for attempt in range(max_retries):
                try:
                    return func(*args, **kwargs)
                except (ConnectionResetError, ConnectionError) as e:
                    logger.warning(f"Ошибка соединения (попытка {attempt + 1}/{max_retries}): {e}")
                    if attempt < max_retries - 1:
                        time.sleep(delay)
                    else:
                        raise
            return None
        return wrapper
    return decorator

# ========== РАБОТА С БД ==========
def get_db_connection():
    return psycopg2.connect(DATABASE_URL)

def init_db():
    """Создаёт таблицы, если их нет"""
    conn = get_db_connection()
    cur = conn.cursor()
    
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            vk_id INTEGER PRIMARY KEY,
            full_name VARCHAR(100) NOT NULL,
            training_plan TEXT,
            role VARCHAR(20) DEFAULT 'user',
            registered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    cur.execute("""
        CREATE TABLE IF NOT EXISTS achievements (
            id SERIAL PRIMARY KEY,
            vk_id INTEGER REFERENCES users(vk_id) ON DELETE CASCADE,
            achievement_text VARCHAR(500) NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    cur.execute("CREATE INDEX IF NOT EXISTS idx_achievements_vk_id ON achievements(vk_id)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_achievements_created_at ON achievements(created_at DESC)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_users_role ON users(role)")
    
    conn.commit()
    cur.close()
    conn.close()
    logger.info("База данных инициализирована")

def register_user(vk_id, full_name):
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT vk_id FROM users WHERE vk_id = %s", (vk_id,))
        if not cur.fetchone():
            role = 'admin' if vk_id in ADMIN_IDS else 'user'
            cur.execute(
                "INSERT INTO users (vk_id, full_name, role) VALUES (%s, %s, %s)",
                (vk_id, full_name, role)
            )
            conn.commit()
            cur.close()
            conn.close()
            return True
        cur.close()
        conn.close()
    except Exception as e:
        logger.error(f"Ошибка регистрации: {e}")
        return False
    return False

def get_user(vk_id):
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            "SELECT full_name, training_plan, role FROM users WHERE vk_id = %s",
            (vk_id,)
        )
        row = cur.fetchone()
        cur.close()
        conn.close()
        return row
    except Exception as e:
        logger.error(f"Ошибка получения пользователя: {e}")
        return None

def update_plan(vk_id, new_plan):
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            "UPDATE users SET training_plan = %s WHERE vk_id = %s",
            (new_plan, vk_id)
        )
        conn.commit()
        cur.close()
        conn.close()
        return True
    except Exception as e:
        logger.error(f"Ошибка обновления плана: {e}")
        return False

def get_all_users():
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT vk_id, full_name, training_plan, role FROM users ORDER BY vk_id")
        rows = cur.fetchall()
        cur.close()
        conn.close()
        return rows
    except Exception as e:
        logger.error(f"Ошибка получения списка: {e}")
        return []

def set_user_plan_by_admin(target_vk_id, plan_text):
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            "UPDATE users SET training_plan = %s WHERE vk_id = %s",
            (plan_text, target_vk_id)
        )
        conn.commit()
        cur.close()
        conn.close()
        return True
    except Exception as e:
        logger.error(f"Ошибка: {e}")
        return False

def clear_user_plan(target_vk_id):
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            "UPDATE users SET training_plan = NULL WHERE vk_id = %s",
            (target_vk_id,)
        )
        conn.commit()
        cur.close()
        conn.close()
        return True
    except Exception as e:
        logger.error(f"Ошибка: {e}")
        return False

def add_achievement(vk_id, achievement_text):
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO achievements (vk_id, achievement_text) VALUES (%s, %s)",
            (vk_id, achievement_text)
        )
        conn.commit()
        cur.close()
        conn.close()
        return True
    except Exception as e:
        logger.error(f"Ошибка добавления достижения: {e}")
        return False

def get_achievements(vk_id):
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            "SELECT id, achievement_text, created_at FROM achievements WHERE vk_id = %s ORDER BY created_at DESC",
            (vk_id,)
        )
        rows = cur.fetchall()
        cur.close()
        conn.close()
        return rows
    except Exception as e:
        logger.error(f"Ошибка получения достижений: {e}")
        return []

def delete_achievement(vk_id, achievement_id):
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            "DELETE FROM achievements WHERE id = %s AND vk_id = %s",
            (achievement_id, vk_id)
        )
        conn.commit()
        affected = cur.rowcount
        cur.close()
        conn.close()
        return affected > 0
    except Exception as e:
        logger.error(f"Ошибка удаления: {e}")
        return False

def get_top_users(limit=10):
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("""
            SELECT u.vk_id, u.full_name, COUNT(a.id) as achievements_count
            FROM users u
            LEFT JOIN achievements a ON u.vk_id = a.vk_id
            GROUP BY u.vk_id, u.full_name
            ORDER BY achievements_count DESC
            LIMIT %s
        """, (limit,))
        rows = cur.fetchall()
        cur.close()
        conn.close()
        return rows
    except Exception as e:
        logger.error(f"Ошибка получения топа: {e}")
        return []

def get_bot_statistics():
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute("SELECT COUNT(*) FROM users")
        total_users = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM achievements")
        total_achievements = cur.fetchone()[0]
        cur.execute("SELECT COUNT(*) FROM users WHERE training_plan IS NOT NULL")
        users_with_plan = cur.fetchone()[0]
        cur.close()
        conn.close()
        return {
            'total_users': total_users,
            'total_achievements': total_achievements,
            'users_with_plan': users_with_plan
        }
    except Exception as e:
        logger.error(f"Ошибка получения статистики: {e}")
        return None

# ========== КЛАВИАТУРЫ ==========
def get_main_keyboard(role='user'):
    keyboard = VkKeyboard(one_time=False)
    keyboard.add_button('🏋️ Моя тренировка', color=VkKeyboardColor.PRIMARY)
    keyboard.add_button('📝 Изменить план', color=VkKeyboardColor.SECONDARY)
    keyboard.add_line()
    keyboard.add_button('🏆 Добавить достижение', color=VkKeyboardColor.PRIMARY)
    keyboard.add_button('📊 Моя статистика', color=VkKeyboardColor.SECONDARY)
    keyboard.add_line()
    keyboard.add_button('🏅 Топ пользователей', color=VkKeyboardColor.PRIMARY)
    keyboard.add_button('❓ Помощь', color=VkKeyboardColor.SECONDARY)
    if role == 'admin':
        keyboard.add_line()
        keyboard.add_button('👑 Админ панель', color=VkKeyboardColor.NEGATIVE)
    return keyboard

def get_admin_keyboard():
    keyboard = VkKeyboard(one_time=False)
    keyboard.add_button('👥 Список пользователей', color=VkKeyboardColor.PRIMARY)
    keyboard.add_button('📊 Статистика бота', color=VkKeyboardColor.SECONDARY)
    keyboard.add_line()
    keyboard.add_button('📝 Назначить план', color=VkKeyboardColor.PRIMARY)
    keyboard.add_button('🗑️ Сбросить план', color=VkKeyboardColor.NEGATIVE)
    keyboard.add_line()
    keyboard.add_button('🔙 Назад в главное меню', color=VkKeyboardColor.SECONDARY)
    return keyboard

def get_cancel_keyboard():
    keyboard = VkKeyboard(one_time=True)
    keyboard.add_button('❌ Отмена', color=VkKeyboardColor.NEGATIVE)
    return keyboard

# ========== ОТПРАВКА СООБЩЕНИЙ ==========
@retry_on_connection_error(max_retries=3, delay=1)
def send_message(vk, peer_id, message, keyboard=None):
    params = {
        'peer_id': peer_id,
        'message': message,
        'random_id': int(time.time() * 1000)
    }
    if keyboard:
        params['keyboard'] = keyboard.get_keyboard()
    vk.messages.send(**params)

def safe_send_message(vk, peer_id, message, keyboard=None):
    try:
        send_message(vk, peer_id, message, keyboard)
        return True
    except Exception as e:
        logger.error(f"Ошибка отправки: {e}")
        return False

# ========== ОБРАБОТЧИК СООБЩЕНИЙ ==========
def handle_message(vk, event):
    try:
        msg = event.object.message
        user_id = msg['from_id']
        text = msg['text'].strip()
        peer_id = msg['peer_id']
        
        logger.info(f"📩 Получено от {user_id}: {text}")
        
        # Проверяем состояние пользователя
        if user_id in user_states:
            state = user_states[user_id]
            
            if text == "❌ Отмена":
                del user_states[user_id]
                user = get_user(user_id)
                role = user[2] if user else 'user'
                safe_send_message(vk, peer_id, "❌ Действие отменено", get_main_keyboard(role))
                return
            
            if state == 'waiting_plan':
                if update_plan(user_id, text):
                    safe_send_message(vk, peer_id, f"✅ План тренировок обновлён!\n\n{text}", get_main_keyboard('admin' if user_id in ADMIN_IDS else 'user'))
                else:
                    safe_send_message(vk, peer_id, "❌ Ошибка при сохранении плана", get_main_keyboard('admin' if user_id in ADMIN_IDS else 'user'))
                del user_states[user_id]
                return
            
            elif state == 'waiting_achievement':
                if add_achievement(user_id, text):
                    safe_send_message(vk, peer_id, f"🏆 Достижение добавлено!\n\n{text}", get_main_keyboard('admin' if user_id in ADMIN_IDS else 'user'))
                else:
                    safe_send_message(vk, peer_id, "❌ Ошибка при сохранении достижения", get_main_keyboard('admin' if user_id in ADMIN_IDS else 'user'))
                del user_states[user_id]
                return
            
            elif state == 'waiting_admin_plan':
                parts = text.split('|', 1)
                if len(parts) == 2:
                    try:
                        target_id = int(parts[0].strip())
                        plan_text = parts[1].strip()
                        if set_user_plan_by_admin(target_id, plan_text):
                            safe_send_message(vk, peer_id, f"✅ План назначен пользователю id{target_id}:\n\n{plan_text}", get_admin_keyboard())
                        else:
                            safe_send_message(vk, peer_id, "❌ Ошибка при назначении плана", get_admin_keyboard())
                    except ValueError:
                        safe_send_message(vk, peer_id, "❌ ID пользователя должен быть числом", get_admin_keyboard())
                else:
                    safe_send_message(vk, peer_id, "❌ Неверный формат. Используй: ID пользователя | текст плана", get_admin_keyboard())
                del user_states[user_id]
                return
            
            elif state == 'waiting_admin_clear':
                try:
                    target_id = int(text)
                    if clear_user_plan(target_id):
                        safe_send_message(vk, peer_id, f"🗑️ План для пользователя id{target_id} сброшен", get_admin_keyboard())
                    else:
                        safe_send_message(vk, peer_id, "❌ Ошибка при сбросе плана", get_admin_keyboard())
                except ValueError:
                    safe_send_message(vk, peer_id, "❌ Введи числовой ID пользователя", get_admin_keyboard())
                del user_states[user_id]
                return
        
        # Регистрация нового пользователя
        user = get_user(user_id)
        if not user:
            user_info = vk.users.get(user_ids=user_id)[0]
            full_name = f"{user_info['first_name']} {user_info['last_name']}"
            register_user(user_id, full_name)
            user = get_user(user_id)
            
            role = 'admin' if user_id in ADMIN_IDS else 'user'
            safe_send_message(vk, peer_id, 
                f"✅ Привет, {full_name}! Я бот для тренировок 💪\n\nВыбери действие на клавиатуре:",
                get_main_keyboard(role))
            return
        
        full_name, training_plan, role = user
        
        # Обработка кнопок
        if text == "🏋️ Моя тренировка":
            if training_plan:
                safe_send_message(vk, peer_id, f"🏋️ Твой план тренировок:\n\n{training_plan}", get_main_keyboard(role))
            else:
                safe_send_message(vk, peer_id, "❌ У тебя пока нет плана тренировок.\nНажми '📝 Изменить план' чтобы добавить", get_main_keyboard(role))
        
        elif text == "📝 Изменить план":
            user_states[user_id] = 'waiting_plan'
            safe_send_message(vk, peer_id, "📝 Напиши свой новый план тренировок:", get_cancel_keyboard())
        
        elif text == "🏆 Добавить достижение":
            user_states[user_id] = 'waiting_achievement'
            safe_send_message(vk, peer_id, "🏆 Напиши своё достижение:", get_cancel_keyboard())
        
        elif text == "📊 Моя статистика":
            achievements = get_achievements(user_id)
            if not achievements:
                safe_send_message(vk, peer_id, "📊 У тебя пока нет достижений. Нажми '🏆 Добавить достижение' чтобы добавить первое!", get_main_keyboard(role))
            else:
                msg_text = f"🏆 ТВОИ ДОСТИЖЕНИЯ ({len(achievements)}):\n\n"
                for idx, (aid, ach_text, created_at) in enumerate(achievements[:10], 1):
                    date_str = created_at.strftime("%d.%m.%Y") if created_at else "недавно"
                    msg_text += f"{idx}. {ach_text}\n   📅 {date_str}\n"
                if len(achievements) > 10:
                    msg_text += f"\n... и ещё {len(achievements) - 10} достижений"
                msg_text += "\n\n💡 Чтобы удалить достижение, напиши: Удалить [номер]"
                safe_send_message(vk, peer_id, msg_text, get_main_keyboard(role))
        
        elif text == "🏅 Топ пользователей":
            top_users = get_top_users(10)
            if not top_users or all(count == 0 for _, _, count in top_users):
                safe_send_message(vk, peer_id, "📊 Пока нет достижений ни у кого. Будь первым! 🏆", get_main_keyboard(role))
            else:
                msg_text = "🏆 ТОП ПОЛЬЗОВАТЕЛЕЙ ПО ДОСТИЖЕНИЯМ:\n\n"
                for idx, (uid, name, count) in enumerate(top_users, 1):
                    medal = "🥇" if idx == 1 else "🥈" if idx == 2 else "🥉" if idx == 3 else f"{idx}."
                    msg_text += f"{medal} {name} — {count} достиж.\n"
                safe_send_message(vk, peer_id, msg_text, get_main_keyboard(role))
        
        elif text == "❓ Помощь":
            help_text = """📚 ПОМОЩЬ ПО КНОПКАМ

🏋️ Моя тренировка - показать текущий план
📝 Изменить план - установить новый план
🏆 Добавить достижение - записать спортивное достижение
📊 Моя статистика - все твои достижения
🏅 Топ пользователей - рейтинг по достижениям

💡 Дополнительные команды:
• Удалить [номер] - удалить достижение по номеру"""
            if role == "admin":
                help_text += "\n\n👑 Администратору доступна кнопка 'Админ панель'"
            safe_send_message(vk, peer_id, help_text, get_main_keyboard(role))
        
        elif text == "👑 Админ панель" and role == "admin":
            safe_send_message(vk, peer_id, "👑 Панель администратора\n\nВыбери действие:", get_admin_keyboard())
        
        elif text == "🔙 Назад в главное меню":
            safe_send_message(vk, peer_id, "🔙 Главное меню:", get_main_keyboard(role))
        
        elif text == "👥 Список пользователей" and role == "admin":
            users = get_all_users()
            if not users:
                safe_send_message(vk, peer_id, "📋 Пользователей пока нет", get_admin_keyboard())
                return
            msg_text = "📋 СПИСОК ПОЛЬЗОВАТЕЛЕЙ:\n\n"
            for uid, name, plan, r in users:
                plan_status = "✅" if plan else "❌"
                admin_mark = " 👑" if uid in ADMIN_IDS else ""
                msg_text += f"{name}{admin_mark} (id:{uid})\n   План: {plan_status}\n\n"
                if len(msg_text) > 3500:
                    safe_send_message(vk, peer_id, msg_text, get_admin_keyboard())
                    msg_text = ""
            if msg_text:
                safe_send_message(vk, peer_id, msg_text, get_admin_keyboard())
        
        elif text == "📊 Статистика бота" and role == "admin":
            stats = get_bot_statistics()
            if stats:
                msg_text = f"""📊 СТАТИСТИКА БОТА

👥 Всего пользователей: {stats['total_users']}
🏆 Всего достижений: {stats['total_achievements']}
📋 Пользователей с планом: {stats['users_with_plan']}

💪 Средняя активность: {stats['total_achievements'] / max(1, stats['total_users']):.1f} достиж./пользователя"""
                safe_send_message(vk, peer_id, msg_text, get_admin_keyboard())
            else:
                safe_send_message(vk, peer_id, "❌ Ошибка получения статистики", get_admin_keyboard())
        
        elif text == "📝 Назначить план" and role == "admin":
            user_states[user_id] = 'waiting_admin_plan'
            safe_send_message(vk, peer_id, "📝 Назначить план пользователю\n\nВведи в формате:\nID пользователя | текст плана\n\nПример:\n123456789 | Приседать 100 раз в день", get_cancel_keyboard())
        
        elif text == "🗑️ Сбросить план" and role == "admin":
            user_states[user_id] = 'waiting_admin_clear'
            safe_send_message(vk, peer_id, "🗑️ Сбросить план пользователя\n\nВведи числовой ID пользователя:", get_cancel_keyboard())
        
        elif text.lower().startswith("удалить"):
            parts = text.split()
            if len(parts) >= 2:
                try:
                    achievement_num = int(parts[1])
                    achievements = get_achievements(user_id)
                    if 1 <= achievement_num <= len(achievements):
                        achievement_id = achievements[achievement_num - 1][0]
                        achievement_text = achievements[achievement_num - 1][1]
                        if delete_achievement(user_id, achievement_id):
                            safe_send_message(vk, peer_id, f"🗑️ Достижение удалено:\n\n{achievement_text}", get_main_keyboard(role))
                        else:
                            safe_send_message(vk, peer_id, "❌ Ошибка при удалении", get_main_keyboard(role))
                    else:
                        safe_send_message(vk, peer_id, f"❌ Достижения с номером {achievement_num} не найдено", get_main_keyboard(role))
                except ValueError:
                    safe_send_message(vk, peer_id, "❌ Напиши: Удалить [номер]", get_main_keyboard(role))
            else:
                safe_send_message(vk, peer_id, "❌ Чтобы удалить достижение, напиши:\nУдалить [номер]\n\nНомер можно посмотреть в 'Моя статистика'", get_main_keyboard(role))
        
        else:
            safe_send_message(vk, peer_id, "❓ Неизвестная команда\n\nИспользуй кнопки на клавиатуре 👇", get_main_keyboard(role))
    
    except Exception as e:
        logger.error(f"Ошибка в handle_message: {e}")
        import traceback
        traceback.print_exc()

# ========== ЗАПУСК БОТА ==========
def main():
    logger.info("=== ЗАПУСК БОТА ===")
    
    # Проверка переменных окружения
    if not VK_TOKEN:
        logger.error("❌ VK_TOKEN не установлен!")
        return
    if GROUP_ID == 0:
        logger.error("❌ GROUP_ID не установлен!")
        return
    if not ADMIN_IDS:
        logger.warning("⚠️ ADMIN_IDS не установлен, функции админа недоступны")
    if not DATABASE_URL:
        logger.error("❌ DATABASE_URL не установлен!")
        return
    
    # Инициализация БД
    try:
        init_db()
        logger.info("✅ База данных подключена")
    except Exception as e:
        logger.error(f"❌ Ошибка БД: {e}")
        return
    
    # Авторизация ВК
    try:
        vk_session = vk_api.VkApi(token=VK_TOKEN)
        vk = vk_session.get_api()
        logger.info("✅ Авторизация ВК успешна")
    except Exception as e:
        logger.error(f"❌ Ошибка авторизации: {e}")
        return
    
    # Запуск Long Poll
    try:
        longpoll = VkBotLongPoll(vk_session, GROUP_ID)
        logger.info(f"✅ Бот запущен!")
        logger.info(f"📱 Group ID: {GROUP_ID}")
        logger.info(f"👑 Администраторы: {ADMIN_IDS}")
        logger.info("🎧 Слушаю сообщения...")
    except Exception as e:
        logger.error(f"❌ Ошибка Long Poll: {e}")
        return
    
    # Основной цикл
    while True:
        try:
            for event in longpoll.listen():
                if event.type == VkBotEventType.MESSAGE_NEW:
                    try:
                        handle_message(vk, event)
                    except Exception as e:
                        logger.error(f"Ошибка обработки: {e}")
        except (ConnectionResetError, ConnectionError) as e:
            logger.warning(f"Потеря соединения: {e}")
            logger.info("🔄 Переподключение через 5 секунд...")
            time.sleep(5)
            continue
        except Exception as e:
            logger.error(f"Неизвестная ошибка: {e}")
            time.sleep(10)
            continue

if __name__ == "__main__":
    main()
