import vk_api
from vk_api.bot_longpoll import VkBotLongPoll, VkBotEventType
import psycopg2
import psycopg2.extras
import os
import re
import time
import logging
from datetime import datetime
from functools import wraps

import sys
print("=== БОТ НАЧАЛ ЗАПУСК ===")
print(f"Python version: {sys.version}")
sys.stdout.flush()

print("1. Импортирую библиотеки...")
import vk_api
from vk_api.bot_longpoll import VkBotLongPoll, VkBotEventType
import psycopg2
import psycopg2.extras
import os
import re
import time
import logging
from datetime import datetime
from functools import wraps
print("✅ Библиотеки импортированы")
import sys
print("=== БОТ НАЧАЛ ЗАПУСК ===")
print(f"Python version: {sys.version}")
sys.stdout.flush()

print("1. Импортирую библиотеки...")
import vk_api
from vk_api.bot_longpoll import VkBotLongPoll, VkBotEventType
import psycopg2
import psycopg2.extras
import os
import re
import time
import logging
from datetime import datetime
from functools import wraps
print("✅ Библиотеки импортированы")
sys.stdout.flush()

print("2. Читаю переменные окружения...")
VK_TOKEN = os.environ.get("VK_TOKEN", "НЕТ ТОКЕНА!")
GROUP_ID = int(os.environ.get("GROUP_ID", 0))
ADMIN_IDS = [int(x.strip()) for x in os.environ.get("ADMIN_IDS", "0").split(",")]
print(f"   VK_TOKEN: {'УСТАНОВЛЕН' if VK_TOKEN != 'НЕТ ТОКЕНА!' else 'ОТСУТСТВУЕТ'}")
print(f"   GROUP_ID: {GROUP_ID}")
print(f"   ADMIN_IDS: {ADMIN_IDS}")
sys.stdout.flush()

print("3. Подключаюсь к базе данных...")
DATABASE_URL = os.environ.get("DATABASE_URL", "")
print(f"   DATABASE_URL: {'УСТАНОВЛЕН' if DATABASE_URL else 'ОТСУТСТВУЕТ'}")
sys.stdout.flush()

# Дальше идёт init_db() и остальной код

# Дальше идёт init_db() и остальной код
# ========== НАСТРОЙКИ ==========
# Токен ВК - бери из переменных окружения Railway
VK_TOKEN = os.environ.get("VK_TOKEN", "vk1.a.JfQYO98XK7OY13qrDBwjQtKBUWIX3MP6AqPTlw7DT6Z8_-tIzzwxgOZKq7d4lvW4FE_jWfjUPmeN3tUV6RqqVz304_ipl7Dul3UaMqL7E2TbsNtOgNlOnp2jOfZkDWFY59GBm6H4YHP3mjbDWzcYqFSC2Dj-0MT5QN373HXe9k0HzGjtYziLq9xU90GMLosEEsk_7kpEjzjwy14fPIrixQ")

# ID группы (число) - тоже в переменные окружения
GROUP_ID = int(os.environ.get("GROUP_ID", 237230674))

# ID администраторов - через запятую в переменной ADMIN_IDS
ADMIN_IDS = [int(x.strip()) for x in os.environ.get("ADMIN_IDS", "535030936").split(",")]

# PostgreSQL - Railway сам подставит DATABASE_URL
DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://user:pass@localhost:5432/dbname")

# Настройка логирования
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# ========== СОСТОЯНИЯ ПОЛЬЗОВАТЕЛЕЙ ==========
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
    """Создаёт подключение к PostgreSQL"""
    return psycopg2.connect(DATABASE_URL)

def init_db():
    """Создаёт таблицы, если их нет"""
    conn = get_db_connection()
    cur = conn.cursor()
    
    # Таблица пользователей
    cur.execute("""
        CREATE TABLE IF NOT EXISTS users (
            vk_id INTEGER PRIMARY KEY,
            full_name VARCHAR(100) NOT NULL,
            training_plan TEXT,
            role VARCHAR(20) DEFAULT 'user',
            registered_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    # Таблица достижений
    cur.execute("""
        CREATE TABLE IF NOT EXISTS achievements (
            id SERIAL PRIMARY KEY,
            vk_id INTEGER REFERENCES users(vk_id) ON DELETE CASCADE,
            achievement_text VARCHAR(500) NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    """)
    
    # Индексы для ускорения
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

# ========== ОСТАЛЬНОЙ КОД (КЛАВИАТУРЫ, ОБРАБОТЧИК) ОСТАЁТСЯ БЕЗ ИЗМЕНЕНИЙ ==========
# ... (весь код с клавиатурами и handle_message из предыдущей версии)
# Просто замени все вызовы БД на новые функции выше
