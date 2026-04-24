import os

# --- Telegram API ---
# Получить на my.telegram.org
TG_API_ID = int(os.getenv('TG_API_ID', '*********')) # Замени на свой API ID  
TG_API_HASH = os.getenv('TG_API_HASH', '************************') # Замени на свой API Hash
TG_PHONE_NUMBER = os.getenv('TG_PHONE_NUMBER', '*****************') # Номер телефона аккаунта, который будет авторизован в Telethon
# ID или username вашего Telegram-канала (пример: @my_channel_name или ************)
TG_CHANNEL_ID = os.getenv('TG_CHANNEL_ID',**************) 

# --- VK API ---
# Сервисный ключ доступа для вашей группы. Получить в Управлении группы -> Работа с API.
# Убедись, что есть права: Стена, Фотографии.
VK_TOKEN = os.getenv('VK_TOKEN', '**********************************') 
# ID вашей VK-группы (например, 123456789).
VK_GROUP_ID = int(os.getenv('VK_GROUP_ID', '*****************')) 

# --- Настройки бота ---
# Задержка между постами в VK (чтобы не превысить лимиты API и не выглядеть как спам)
POST_DELAY_SECONDS = int(os.getenv('POST_DELAY_SECONDS', '10')) 
# Период для загрузки истории (в годах). Если 1, то за последний год.
HISTORY_YEARS_AGO = int(os.getenv('HISTORY_YEARS_AGO', '2')) 
# Путь к файлу, где хранятся ID уже опубликованных постов
POSTED_IDS_FILE = 'posted_ids.txt'
# Папка для скачивания медиафайлов
DOWNLOAD_DIR = 'downloads'
# --- Настройки WordPress ---
WP_URL = "***************"
WP_USERNAME = "*****"
WP_APP_PASSWORD = "***************" # Пароль из 16 символов
DEBUG_MODE = True
WP_ENABLED = False

