import requests
import time
import json
import logging
import sys
from datetime import datetime

# =========================================================================
# ⚙️ СЕКЦИЯ КОНФИГУРАЦИИ: СЮДА НУЖНО ВВЕСТИ РЕАЛЬНЫЕ ДАННЫЕ
# =========================================================================

# VK API общие настройки
VK_API_URL = "https://api.vk.com/method/"
VK_API_VERSION = "5.131"

# 1. ТОКЕНЫ И ID ГРУППЫ
# !!! РАЗРАБОТЧИК ДОЛЖЕН ЗАМЕНИТЬ PLACEHOLDER НА РЕАЛЬНЫЕ ТОКЕНЫ И ID !!!
SENDER_ACCESS_TOKEN = "PLACEHOLDER_ТОКЕН_ДЛЯ_ОТПРАВКИ_СООБЩЕНИЙ" 
GROUP_ACCESS_TOKEN = "PLACEHOLDER_ТОКЕН_ГРУППЫ_ДЛЯ_ДИАГНОСТИКИ"  
RECEIVER_CHAT_ID = "PLACEHOLDER_ID_ЧАТА_ИЛИ_ГРУППЫ_ПОЛУЧАТЕЛЯ"  
GROUP_ID = "PLACEHOLDER_ID_ВАШЕЙ_ГРУППЫ"                        

# 2. НАСТРОЙКИ CALLBACK API И КОДА ПОДТВЕРЖДЕНИЯ
CALLBACK_URL = "https://placeholder.domain.com/vk_callback/" 
EXPECTED_CODE_ON_SERVER = "PLACEHOLDER_ОЖИДАЕМЫЙ_КОД"       

# 3. ПУТИ К ЛОГАМ (БОЕВОЙ РЕЖИМ - ПУТИ ДЛЯ СЕРВЕРА LINUX)
# РАЗРАБОТЧИК ДОЛЖЕН УБЕДИТЬСЯ, ЧТО ЭТИ ПУТИ ДОСТУПНЫ
LOG_FILE_RECEIVED = "/var/log/app/heartbeat_received.log" # Лог Heartbeat (основной сервер)
MAIN_SERVER_LOG = "/var/log/app/main_application.log"     # Основной лог (основной сервер)
LOG_FILE_CLIENT = "/var/log/app/heartbeat_client.log"     # Лог самой Ловушки (на сервере-ловушке)

# 4. ПАРАМЕТРЫ РАБОТЫ
HEARTBEAT_PREFIX = "HEARTBEAT_TEST_"
RESPONSE_TIMEOUT_SECONDS = 120    
LINES_TO_DUMP = 50                 
# =========================================================================
# 🛑 КОНЕЦ СЕКЦИИ КОНФИГУРАЦИИ. 
# =========================================================================


# =========================================================================
# 📝 НАСТРОЙКА ЛОГИРОВАНИЯ (С ИСПРАВЛЕНИЕМ КОДИРОВКИ ДЛЯ WINDOWS/LINUX)
# =========================================================================
# Настройка кодировки для корректного вывода символов (например, эмодзи) в консоли
try:
    if sys.stdout.encoding != 'utf-8':
        sys.stdout.reconfigure(encoding='utf-8')
except AttributeError:
    pass

# Настройка логирования для скрипта-ловушки
logging.basicConfig(level=logging.INFO, 
                    format='%(asctime)s - %(levelname)s - %(message)s',
                    datefmt='%Y-%m-%d %H:%M:%S',
                    handlers=[
                        # Указываем кодировку UTF-8 для лог-файла
                        logging.FileHandler(LOG_FILE_CLIENT, encoding='utf-8'),
                        # StreamHandler использует stdout
                        logging.StreamHandler(sys.stdout) 
                    ])


def notify_admin(message):
    """
    ⚠️ КРИТИЧЕСКАЯ ЗАДАЧА ДЛЯ РАЗРАБОТЧИКА: РЕАЛИЗОВАТЬ УВЕДОМЛЕНИЕ
    Эта функция отправляет сообщение администратору при обнаружении сбоя.
    """
    critical_message = f"!!! КРИТИЧЕСКАЯ ОШИБКА СЛЕТА CALLBACK API !!!\n{message}"
    logging.critical(critical_message)
    # TODO: РАЗРАБОТЧИК ДОЛЖЕН ВСТАВИТЬ СЮДА РЕАЛЬНЫЙ КОД ДЛЯ ОТПРАВКИ УВЕДОМЛЕНИЯ
    pass

def check_group_token_validity():
    """Проверка GROUP_ACCESS_TOKEN на валидность (Гипотеза: просроченный токен)."""
    logging.info("Проверка GROUP_ACCESS_TOKEN...")

    # --- РЕАЛЬНАЯ ЛОГИКА ПРОВЕРКИ ---
    try:
        response = requests.get(
            f"{VK_API_URL}groups.getMembers",
            params={'group_id': GROUP_ID, 'access_token': GROUP_ACCESS_TOKEN, 'v': VK_API_VERSION, 'count': 1}
        ).json()
        
        if 'response' in response:
            logging.info("✅ GROUP_ACCESS_TOKEN - Валиден.")
            return True
        else:
            error_code = response.get('error', {}).get('error_code', 'N/A')
            logging.warning(f"❌ GROUP_ACCESS_TOKEN - НЕВАЛИДЕН. Код VK: {error_code}.")
            if error_code in [5, 10]: 
                 notify_admin(f"ПРЕДУПРЕЖДЕНИЕ: Токен группы невалиден! Код: {error_code}")
            return False
            
    except requests.exceptions.RequestException as e:
        logging.error(f"Ошибка сети при проверке токена: {e}")
        return False

def check_callback_url_health(callback_url):
    """Проверка доступности Callback URL (Гипотеза: Сервер не отвечает)."""
    logging.info(f"Проверка доступности URL: {callback_url}")

    # --- РЕАЛЬНАЯ ЛОГИКА ПРОВЕРКИ ---
    try:
        response = requests.head(callback_url, timeout=5)
        
        if 200 <= response.status_code < 400:
            logging.info(f"✅ Callback URL доступен. HTTP статус: {response.status_code}")
            return True
        else:
            logging.critical(f"❌ Callback URL недоступен. HTTP статус: {response.status_code}")
            notify_admin(f"Критическая ошибка: URL Callback'а возвращает ошибку {response.status_code}.")
            return False
            
    except requests.exceptions.RequestException as e:
        logging.critical(f"❌ Callback URL недоступен. Сетевая ошибка/Таймаут: {e}")
        notify_admin(f"Критическая ошибка: URL Callback'а недоступен по сети.")
        return False

def query_log_for_heartbeat(unique_id, sent_time):
    """Ожидает и проверяет лог сервера на факт получения Heartbeat."""
    timeout_end = sent_time + RESPONSE_TIMEOUT_SECONDS
    
    while time.time() < timeout_end:
        try:
            # Чтение боевого лог-файла сервера
            with open(LOG_FILE_RECEIVED, 'r', encoding='utf-8') as f:
                lines = f.readlines()
                # Проверяем последние 50 строк для скорости
                for line in reversed(lines[-50:]): 
                    try:
                        log_entry = json.loads(line)
                        if log_entry.get("unique_id") == unique_id:
                            # Проверяем, что Heartbeat получен после его отправки
                            if log_entry.get("timestamp_received", 0) > sent_time:
                                return True 
                    except json.JSONDecodeError:
                        continue 
        except FileNotFoundError:
            # Это критическая ошибка, если лог-файл не существует на сервере
            logging.error(f"Лог-файл Heartbeat не найден по пути {LOG_FILE_RECEIVED}! Проверьте пути доступа!")
            return False
            
        time.sleep(5) 
    return False 

def attempt_recovery():
    """Попытка автоматически перерегистрировать настройки Callback API в VK."""
    logging.warning("Обнаружено несовпадение кода. Пытаемся автоматически исправить.")
    
    try:
        response = requests.get(
            f"{VK_API_URL}groups.setCallbackSettings",
            params={
                'group_id': GROUP_ID,
                'url': CALLBACK_URL,
                'confirmation_code': EXPECTED_CODE_ON_SERVER,
                'access_token': GROUP_ACCESS_TOKEN,
                'v': VK_API_VERSION
            }
        ).json()

        if response.get('response') == 1:
            logging.critical("✅ АВТОВОССТАНОВЛЕНИЕ: Успешно перерегистрировали Callback API.")
        else:
            logging.error(f"❌ АВТОВОССТАНОВЛЕНИЕ ПРОВАЛЕНО. Ответ VK: {response}")
            
    except requests.exceptions.RequestException as e:
        logging.error(f"Ошибка сети при попытке восстановления: {e}")


def collect_diagnostics():
    """Сбор "улик" (коды, токены, логи) для определения причины сбоя."""
    logging.info("--- Начинаем сбор диагностической информации (УЛИК) ---")
    
    # 1. Сверка Кода Подтверждения
    try:
        response = requests.get(
            f"{VK_API_URL}groups.getCallbackSettings",
            params={'group_id': GROUP_ID, 'access_token': GROUP_ACCESS_TOKEN, 'v': VK_API_VERSION}
        ).json()
        
        if 'response' in response:
            vk_code = response['response'].get('code', 'N/A')
            logging.info(f"Ожидаемый код на сервере: {EXPECTED_CODE_ON_SERVER}")
            logging.info(f"Фактический код в VK: {vk_code}")

            if vk_code != EXPECTED_CODE_ON_SERVER:
                logging.critical("СЛЁТ: КОД ПОДТВЕРЖДЕНИЯ НЕ СОВПАДАЕТ!")
                attempt_recovery() 
        
    except requests.exceptions.RequestException as e:
        logging.error(f"Ошибка сети при сверке кода: {e}")

    # 2. Повторная проверка Токена Группы
    check_group_token_validity() 

    # 3. Сбор последних логов основного сервера
    try:
        # Чтение боевого лог-файла
        with open(MAIN_SERVER_LOG, 'r', encoding='utf-8') as f:
            last_lines = f.readlines()[-LINES_TO_DUMP:]
            logging.critical(f"--- Последние {LINES_TO_DUMP} строк ОСНОВНОГО ЛОГА ({MAIN_SERVER_LOG}) ---")
            for line in last_lines:
                logging.critical(line.strip()) 
            logging.critical("--------------------------------------------------")
    except Exception as e:
        logging.error(f"Не удалось прочитать основной лог сервера по пути {MAIN_SERVER_LOG}: {e}")

    logging.info("--- Диагностика завершена ---")


# -------------------------------------------------------------------------
# ОСНОВНОЙ ЦИКЛ АВТОТЕСТА
# -------------------------------------------------------------------------

def run_heartbeat_test():
    """Главная функция, запускающая весь цикл проверки."""
    # Динамический ID на основе времени
    unique_id = str(int(time.time())) 
    heartbeat_message = HEARTBEAT_PREFIX + unique_id
    sent_time = time.time()

    logging.info(f"\n=== [START] Запуск проверки ID: {unique_id} ===")
    
    # 1. ПРОВЕРКА ДОСТУПНОСТИ URL 
    if not check_callback_url_health(CALLBACK_URL):
        collect_diagnostics() 
        logging.info(f"=== [END] Проверка ID: {unique_id} завершена. ===\n")
        return
        
    # 2. ОТПРАВКА HEARTBEAT (РЕАЛЬНЫЙ ЗАПРОС)
    try:
        response = requests.get(
            f"{VK_API_URL}messages.send",
            params={
                'access_token': SENDER_ACCESS_TOKEN,
                'peer_id': RECEIVER_CHAT_ID,
                'message': heartbeat_message,
                'random_id': unique_id, 
                'v': VK_API_VERSION
            }
        ).json()
        
        if 'error' in response:
            logging.error(f"Ошибка отправки Heartbeat: {response}")
            notify_admin(f"Критическая ошибка: не удалось отправить Heartbeat.")
            collect_diagnostics()
            return
        
        logging.info("Heartbeat успешно отправлен в VK.")

    except requests.exceptions.RequestException as e:
        logging.error(f"Ошибка сетевого запроса при отправке: {e}")
        notify_admin("Критическая ошибка: сбой сети при отправке Heartbeat.")
        return

    # 3. ПРОВЕРКА ПОЛУЧЕНИЯ
    if query_log_for_heartbeat(unique_id, sent_time):
        logging.info("✅ ТЕСТ УСПЕШЕН: Соединение Callback API активно.")
    else:
        # --- ТОЧКА ФИКСАЦИИ ОШИБКИ (СЛЁТ) ---
        logging.critical("❌ ТЕСТ ПРОВАЛЕН: Heartbeat не дошел до сервера в срок.")
        notify_admin(f"СЛЁТ! Входящее соединение, вероятно, 'слетело'.")
        collect_diagnostics() 
        
    logging.info(f"=== [END] Проверка ID: {unique_id} завершена. ===\n")


if __name__ == "__main__":
    check_group_token_validity() 
    run_heartbeat_test()