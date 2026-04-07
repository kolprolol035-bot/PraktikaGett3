import sys
import os
import time
import logging
import vk_api
from vk_api.bot_longpoll import VkBotLongPoll, VkBotEventType
import psycopg2
import psycopg2.extras
import re
from datetime import datetime
from functools import wraps

# ========== ДИАГНОСТИКА ==========
print("=== БОТ НАЧАЛ ЗАПУСК ===")
print(f"Python version: {sys.version}")
sys.stdout.flush()

print("1. Импортирую библиотеки...")
sys.stdout.flush()
print("✅ Библиотеки импортированы")
sys.stdout.flush()

# ========== ПЕРЕМЕННЫЕ ОКРУЖЕНИЯ ==========
print("2. Читаю переменные окружения...")
sys.stdout.flush()

VK_TOKEN = os.environ.get("VK_TOKEN")
GROUP_ID = int(os.environ.get("GROUP_ID", 0))
ADMIN_IDS = [int(x.strip()) for x in os.environ.get("ADMIN_IDS", "").split(",") if x.strip()]
DATABASE_URL = os.environ.get("DATABASE_URL")

print(f"   VK_TOKEN: {'УСТАНОВЛЕН' if VK_TOKEN else 'ОТСУТСТВУЕТ'}")
print(f"   GROUP_ID: {GROUP_ID}")
print(f"   ADMIN_IDS: {ADMIN_IDS}")
print(f"   DATABASE_URL: {'УСТАНОВЛЕН' if DATABASE_URL else 'ОТСУТСТВУЕТ'}")
sys.stdout.flush()

# ========== ПРОВЕРКА БД ==========
print("3. Проверяю подключение к БД...")
sys.stdout.flush()

try:
    test_conn = psycopg2.connect(DATABASE_URL)
    test_cur = test_conn.cursor()
    test_cur.execute("SELECT version();")
    version = test_cur.fetchone()
    print(f"✅ PostgreSQL version: {version[0][:50]}...")
    test_cur.close()
    test_conn.close()
    print("✅ БД доступна")
    sys.stdout.flush()
except Exception as e:
    print(f"❌ Ошибка подключения к БД: {e}")
    sys.stdout.flush()
    sys.exit(1)

# ========== ФУНКЦИИ РАБОТЫ С БД ==========
def get_db_connection():
    return psycopg2.connect(DATABASE_URL)

def init_db():
    """Создаёт таблицы, если их нет"""
    print("4. Создаю таблицы (если их нет)...")
    sys.stdout.flush()
    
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
    
    print("✅ Таблицы созданы/проверены")
    sys.stdout.flush()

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
            return True
        return False
    except Exception as e:
        print(f"❌ Ошибка регистрации: {e}")
        return False
    finally:
        cur.close()
        conn.close()

def get_user(vk_id):
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            "SELECT full_name, training_plan, role FROM users WHERE vk_id = %s",
            (vk_id,)
        )
        row = cur.fetchone()
        return row
    except Exception as e:
        print(f"❌ Ошибка получения пользователя: {e}")
        return None
    finally:
        cur.close()
        conn.close()

def update_plan(vk_id, new_plan):
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            "UPDATE users SET training_plan = %s WHERE vk_id = %s",
            (new_plan, vk_id)
        )
        conn.commit()
        return True
    except Exception as e:
        print(f"❌ Ошибка обновления плана: {e}")
        return False
    finally:
        cur.close()
        conn.close()

def add_achievement(vk_id, achievement_text):
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            "INSERT INTO achievements (vk_id, achievement_text) VALUES (%s, %s)",
            (vk_id, achievement_text)
        )
        conn.commit()
        return True
    except Exception as e:
        print(f"❌ Ошибка добавления достижения: {e}")
        return False
    finally:
        cur.close()
        conn.close()

def get_achievements(vk_id):
    try:
        conn = get_db_connection()
        cur = conn.cursor()
        cur.execute(
            "SELECT id, achievement_text, created_at FROM achievements WHERE vk_id = %s ORDER BY created_at DESC",
            (vk_id,)
        )
        rows = cur.fetchall()
        return rows
    except Exception as e:
        print(f"❌ Ошибка получения достижений: {e}")
        return []
    finally:
        cur.close()
        conn.close()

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
        return rows
    except Exception as e:
        print(f"❌ Ошибка получения топа: {e}")
        return []
    finally:
        cur.close()
        conn.close()

# ========== ЗАПУСК БОТА ==========
print("5. Инициализирую базу данных...")
sys.stdout.flush()
init_db()

print("6. Подключаюсь к VK API...")
sys.stdout.flush()

try:
    vk_session = vk_api.VkApi(token=VK_TOKEN)
    vk = vk_session.get_api()
    print("✅ VK API подключён")
    sys.stdout.flush()
except Exception as e:
    print(f"❌ Ошибка VK API: {e}")
    sys.stdout.flush()
    sys.exit(1)

print("7. Запускаю Long Poll...")
sys.stdout.flush()

try:
    longpoll = VkBotLongPoll(vk_session, GROUP_ID)
    print("✅ Бот запущен и слушает сообщения!")
    print(f"📱 Group ID: {GROUP_ID}")
    print(f"👑 Администраторы: {ADMIN_IDS}")
    print("🎧 Слушаю сообщения...")
    sys.stdout.flush()
except Exception as e:
    print(f"❌ Ошибка Long Poll: {e}")
    sys.stdout.flush()
    sys.exit(1)

# Простой обработчик сообщений для теста
for event in longpoll.listen():
    if event.type == VkBotEventType.MESSAGE_NEW:
        msg = event.object.message
        user_id = msg['from_id']
        peer_id = msg['peer_id']
        text = msg['text'].lower().strip()
        
        print(f"📩 Получено от {user_id}: {text}")
        sys.stdout.flush()
        
        # Отправляем простое подтверждение
        vk.messages.send(
            peer_id=peer_id,
            message="✅ Бот работает! Полное меню скоро появится.",
            random_id=int(time.time() * 1000)
        )
