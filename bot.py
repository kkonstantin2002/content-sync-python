import asyncio
import os
import re
from datetime import datetime, timedelta
import requests

from telethon.sync import TelegramClient
from telethon.tl.types import (
    MessageMediaPhoto, MessageMediaDocument, MessageEntityUrl, 
    MessageEntityTextUrl, MessageEntityBold, MessageEntityItalic, MessageEntityHashtag
)
from telethon.events import NewMessage
import vk_api
from vk_api.upload import VkUpload

import config

# --- Инициализация клиентов ---
try:
    vk_session = vk_api.VkApi(token=config.VK_TOKEN)
    vk = vk_session.get_api()
    vk_upload = VkUpload(vk_session)
    print("Connected to VK.")
except Exception as e:
    print(f"Failed to connect to VK: {e}")
    exit()

tg_client = None
posted_ids = set()
order_cache = []
is_processing = False

if not os.path.exists(config.DOWNLOAD_DIR):
    os.makedirs(config.DOWNLOAD_DIR)

if os.path.exists(config.POSTED_IDS_FILE):
    with open(config.POSTED_IDS_FILE, 'r') as f:
        posted_ids.update(f.read().splitlines())
    print(f"Loaded {len(posted_ids)} previously posted IDs.")

def save_posted_id(tg_message_id):
    with open(config.POSTED_IDS_FILE, 'a') as f:
        f.write(str(tg_message_id) + '\n')
    posted_ids.add(str(tg_message_id))

# --- Функции форматирования и загрузки ---

def convert_tg_formatting_to_vk(text, entities):
    if not entities or not text: return text or ""
    text_utf16 = text.encode('utf-16-le')
    formatted_parts = []
    last_offset = 0
    sorted_entities = sorted(entities, key=lambda e: e.offset)
    for entity in sorted_entities:
        start_byte = entity.offset * 2
        end_byte = (entity.offset + entity.length) * 2
        if entity.offset > last_offset:
            formatted_parts.append(text_utf16[last_offset*2 : start_byte].decode('utf-16-le'))
        entity_text = text_utf16[start_byte:end_byte].decode('utf-16-le')
        if isinstance(entity, (MessageEntityUrl, MessageEntityTextUrl)):
            url = entity.url if isinstance(entity, MessageEntityTextUrl) else entity_text
            formatted_parts.append(f"{entity_text} ({url})" if entity_text.strip() != url.strip() else url)
        else:
            formatted_parts.append(entity_text)
        last_offset = entity.offset + entity.length
    if last_offset * 2 < len(text_utf16):
        formatted_parts.append(text_utf16[last_offset*2:].decode('utf-16-le'))
    return "".join(formatted_parts)

def upload_photo_to_vk_wall(photo_path):
    try:
        photos = vk_upload.photo_wall(photo_path, group_id=config.VK_GROUP_ID)
        return f"photo{photos[0]['owner_id']}_{photos[0]['id']}" if photos else None
    except Exception as e:
        print(f"[VK ERROR] Photo: {e}"); return None

def upload_video_to_vk_wall(video_path):
    try:
        res = vk.video.save(group_id=config.VK_GROUP_ID, name=os.path.basename(video_path), is_private=0)
        with open(video_path, 'rb') as f:
            requests.post(res['upload_url'], files={'video_file': f})
        return f"video{res['owner_id']}_{res['video_id']}"
    except Exception as e:
        print(f"[VK ERROR] Video: {e}"); return None

def upload_media_to_wp(file_path):
    try:
        url = f"{config.WP_URL.replace('/wp/v2', '/wp/v2/media')}"
        with open(file_path, 'rb') as img:
            res = requests.post(url, auth=(config.WP_USERNAME, config.WP_APP_PASSWORD), 
                                files={'file': img}, headers={'Content-Disposition': f'attachment; filename={os.path.basename(file_path)}'})
        return res.json().get('id') if res.status_code == 201 else None
    except: return None

# --- Основная обработка ---

async def process_message_and_post_to_vk(messages):
    if not isinstance(messages, list): messages = [messages]
    messages = [m for m in messages if str(m.id) not in posted_ids]
    if not messages: return

    print(f"[LOG] Собираю всё в один пост: {[m.id for m in messages]}")
    
    attachments = []
    downloaded_files = []
    links = []
    vk_full_text = ""

    # Сбор контента
    for m in messages:
        if m.message:
            vk_full_text += convert_tg_formatting_to_vk(m.message, m.entities) + "\n"
            if m.entities:
                for ent in m.entities:
                    if isinstance(ent, (MessageEntityTextUrl, MessageEntityUrl)):
                        url = ent.url if hasattr(ent, 'url') else m.message[ent.offset:ent.offset+ent.length]
                        links.append(url)

    vk_final_text = vk_full_text.strip()
    if links and "🔗 Ссылки:" not in vk_final_text:
        vk_final_text += "\n\n🔗 Ссылки:\n" + "\n".join(list(dict.fromkeys(links)))

    # Медиа
    for msg in messages:
        if msg.media:
            path = None
            if isinstance(msg.media, MessageMediaPhoto):
                path = await tg_client.download_media(msg.media, file=os.path.join(config.DOWNLOAD_DIR, f'{msg.id}.jpg'))
            elif isinstance(msg.media, MessageMediaDocument) and 'video' in (msg.media.document.mime_type or ''):
                path = await tg_client.download_media(msg.media, file=os.path.join(config.DOWNLOAD_DIR, f'{msg.id}.mp4'))
            
            if path:
                downloaded_files.append(path)
                if not getattr(config, 'DEBUG_MODE', False):
                    att = upload_photo_to_vk_wall(path) if path.endswith('.jpg') else upload_video_to_vk_wall(path)
                    if att: attachments.append(att)

    # 1. ВК
    if not getattr(config, 'DEBUG_MODE', False):
        try:
            vk.wall.post(owner_id=f'-{config.VK_GROUP_ID}', message=vk_final_text, 
                         attachments=','.join(attachments) if attachments else None, from_group=1)
            print("[SUCCESS] ВК.")
        except Exception as e: print(f"[VK ERROR] {e}")

 # --- БЛОК WORDPRESS ---
    # Проверяем, включен ли постинг на сайт в конфиге
    if getattr(config, 'WP_ENABLED', True):
        wp_lines = []
        
        # Функция очистки от эмодзи
        def remove_emojis(text):
            return re.sub(r'[^\u0000-\uFFFF]', '', text) if text else ""

        # Собираем ID сообщений с видео (чтобы исключить их текст)
        video_msg_ids = [
            m.id for m in messages 
            if m.media and isinstance(m.media, MessageMediaDocument) and 'video' in (m.media.document.mime_type or '')
        ]

        for m in messages:
            if m.id in video_msg_ids:
                print(f"[LOG] Пропускаю текст сообщения {m.id} (привязан к видео)")
                continue
            if m.message:
                clean_message = remove_emojis(m.message)
                for line in clean_message.split('\n'):
                    l = line.strip()
                    if l.startswith('#') or 'http' in l or '🔗 Ссылки:' in l:
                        continue
                    if l: wp_lines.append(l)

        if wp_lines:
            raw_title = wp_lines[0]
            sentence_end = re.search(r'[.!?]', raw_title)
            wp_title = raw_title[:sentence_end.start() + 1] if (sentence_end and sentence_end.start() > 20) else raw_title
            
            wp_body_lines = wp_lines[1:] if len(wp_lines) > 1 else wp_lines
            wp_content = "<br>".join(wp_body_lines)
            
            wp_media_id = None
            photo_only = [f for f in downloaded_files if f.endswith('.jpg')]
            if photo_only:
                wp_media_id = upload_media_to_wp(photo_only[0])
            
            try:
                payload = {
                    'title': wp_title, 
                    'content': wp_content, 
                    'status': 'publish', # Сразу публикуем
                    'featured_media': wp_media_id
                }
                res = requests.post(config.WP_URL + "/posts", auth=(config.WP_USERNAME, config.WP_APP_PASSWORD), json=payload)
                if res.status_code == 201:
                    print(f"[SUCCESS] Сайт: Пост опубликован.")
            except Exception as e:
                print(f"[WP ERROR] {e}")
    else:
        print("[LOG] Постинг на WordPress отключен в настройках (WP_ENABLED = False)")

# --- Слушатель ---

async def new_message_handler(event):
    global is_processing, order_cache
    print(f"[LOG] Добавлено в очередь: {event.message.id}")
    order_cache.append(event.message)
    
    if is_processing: return
    is_processing = True
    await asyncio.sleep(10) 
    
    to_process = list(order_cache)
    order_cache.clear()
    is_processing = False
    await process_message_and_post_to_vk(to_process)

async def main():
    global tg_client
    tg_client = TelegramClient('tg_session', config.TG_API_ID, config.TG_API_HASH)
    await tg_client.start(phone=config.TG_PHONE_NUMBER)
    print("Bot started.")
    tg_client.add_event_handler(new_message_handler, NewMessage(chats=config.TG_CHANNEL_ID))
    await tg_client.run_until_disconnected()

if __name__ == '__main__':
    try: asyncio.run(main())
    except KeyboardInterrupt: pass