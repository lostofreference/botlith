import asyncio
import os
from telethon import TelegramClient, errors
from telethon.tl.functions.channels import JoinChannelRequest
from telethon.tl.types import User
from typing import List, Dict, Callable, Optional
from datetime import datetime
import json
import socks

class TelegramParser:
    def __init__(self, accounts: List[Dict], proxy_config: Optional[Dict] = None):
        self.accounts = accounts
        self.clients = []
        self.results = []
        self.proxy_config = proxy_config

    def get_proxy_settings(self):
        if not self.proxy_config or not self.proxy_config.get('enabled'):
            return None

        proxy_type_map = {
            'socks5': socks.SOCKS5,
            'socks4': socks.SOCKS4,
            'http': socks.HTTP
        }

        proxy = (
            proxy_type_map.get(self.proxy_config.get('type', 'socks5'), socks.SOCKS5),
            self.proxy_config.get('host'),
            self.proxy_config.get('port')
        )

        if self.proxy_config.get('username') and self.proxy_config.get('password'):
            return proxy + (True, self.proxy_config.get('username'), self.proxy_config.get('password'))

        return proxy

    async def init_clients(self):
        proxy = self.get_proxy_settings()

        for account in self.accounts:
            client = TelegramClient(
                f"sessions/{account['session_name']}",
                account['api_id'],
                account['api_hash'],
                proxy=proxy
            )
            await client.connect()

            if not await client.is_user_authorized():
                raise Exception(f"Account {account['phone']} not authorized")

            self.clients.append({
                'client': client,
                'account': account
            })

    async def close_clients(self):
        for client_data in self.clients:
            await client_data['client'].disconnect()

    def check_message_filters(self, message_text: str, filters: Dict[str, List[str]]) -> bool:
        if not message_text:
            return False

        message_lower = message_text.lower()

        include_filters = filters.get('include', [])
        exclude_filters = filters.get('exclude', [])

        if include_filters:
            has_include = any(keyword.lower() in message_lower for keyword in include_filters)
            if not has_include:
                return False

        if exclude_filters:
            has_exclude = any(keyword.lower() in message_lower for keyword in exclude_filters)
            if has_exclude:
                return False

        return True

    async def parse_channel(self, client_data: dict, channel_url: str, filters: Dict[str, List[str]],
                          progress_callback: Callable = None, limit: int = None, date_filter: str = None) -> List[Dict]:
        client = client_data['client']
        results = []
        total_checked = 0
        seen_users = set()

        date_limit = None
        if date_filter:
            try:
                date_limit = datetime.strptime(date_filter, '%Y-%m-%d')
            except:
                pass

        try:
            entity = await client.get_entity(channel_url)

            try:
                await client(JoinChannelRequest(entity))
                await asyncio.sleep(2)
            except:
                pass

            if progress_callback:
                await progress_callback(f"Начинаю парсинг: {getattr(entity, 'title', channel_url)}", 0)

            async for message in client.iter_messages(entity, limit=limit):
                total_checked += 1

                if date_limit and message.date.replace(tzinfo=None) < date_limit:
                    if progress_callback:
                        await progress_callback(
                            f"⏹ {getattr(entity, 'title', channel_url)}: достигнута дата фильтра ({date_filter})",
                            len(results)
                        )
                    break

                message_text = message.text or message.message
                if message_text is None and hasattr(message, 'media') and hasattr(message.media, 'caption'):
                    message_text = message.media.caption

                if not message_text:
                    continue

                if self.check_message_filters(message_text, filters):
                    sender = await message.get_sender()

                    if not sender:
                        continue

                    if isinstance(sender, User):
                        if sender.deleted:
                            continue

                        if getattr(sender, 'restricted', False):
                            continue

                        if not sender.username:
                            continue

                        username = sender.username
                    else:
                        continue

                    if username in seen_users:
                        continue

                    result = {
                        'username': username,
                        'message': message_text,
                        'channel_url': channel_url,
                        'channel_name': getattr(entity, 'title', channel_url),
                        'date': message.date.strftime('%Y-%m-%d %H:%M:%S'),
                        'message_id': message.id
                    }
                    results.append(result)
                    seen_users.add(username)

                if total_checked % 100 == 0 and progress_callback:
                    await progress_callback(
                        f"📊 {getattr(entity, 'title', channel_url)}: проверено {total_checked}, найдено {len(results)}",
                        len(results)
                    )

            if progress_callback:
                await progress_callback(
                    f"✅ {getattr(entity, 'title', channel_url)}: всего проверено {total_checked}, найдено {len(results)}",
                    len(results)
                )

        except errors.FloodWaitError as e:
            if progress_callback:
                await progress_callback(f"⏳ FloodWait для {channel_url}: ждем {e.seconds}с", 0)
            await asyncio.sleep(e.seconds)
        except Exception as e:
            if progress_callback:
                await progress_callback(f"❌ Ошибка для {channel_url}: {str(e)}", 0)

        return results

    async def parse_channels(self, channel_urls: List[str], filters: Dict[str, List[str]],
                           progress_callback: Callable = None, limit: int = None, date_filter: str = None) -> List[Dict]:
        await self.init_clients()

        if not self.clients:
            raise Exception("No clients available")

        channels_per_client = len(channel_urls) // len(self.clients)
        remainder = len(channel_urls) % len(self.clients)

        tasks = []
        start_idx = 0

        for i, client_data in enumerate(self.clients):
            end_idx = start_idx + channels_per_client + (1 if i < remainder else 0)
            client_channels = channel_urls[start_idx:end_idx]

            for channel_url in client_channels:
                task = self.parse_channel(client_data, channel_url, filters, progress_callback, limit, date_filter)
                tasks.append(task)

            start_idx = end_idx

        results_list = await asyncio.gather(*tasks, return_exceptions=True)

        all_results = []
        for result in results_list:
            if isinstance(result, list):
                all_results.extend(result)

        await self.close_clients()

        return all_results

    @staticmethod
    def save_results_to_file(results: List[Dict], filename: str = None):
        if not filename:
            timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
            filename = f"logs/parse_{timestamp}.json"

        os.makedirs('logs', exist_ok=True)

        with open(filename, 'w', encoding='utf-8') as f:
            json.dump(results, f, indent=4, ensure_ascii=False)

        return filename

    @staticmethod
    def format_results_for_display(results: List[Dict]) -> str:
        if not results:
            return "Результатов не найдено"

        output = []
        for result in results:
            output.append(f"👤 Юзернейм: @{result['username']}")
            output.append(f"💬 Сообщение: {result['message'][:200]}...")
            output.append(f"📍 Канал: {result['channel_name']}")
            output.append(f"🔗 Ссылка: {result['channel_url']}")
            output.append(f"📅 Дата: {result['date']}")
            output.append("")

        return "\n".join(output)


async def create_new_session(api_id: int, api_hash: str, phone: str, session_name: str, proxy_config: Optional[Dict] = None):
    proxy = None
    if proxy_config and proxy_config.get('enabled'):
        proxy_type_map = {
            'socks5': socks.SOCKS5,
            'socks4': socks.SOCKS4,
            'http': socks.HTTP
        }

        proxy = (
            proxy_type_map.get(proxy_config.get('type', 'socks5'), socks.SOCKS5),
            proxy_config.get('host'),
            proxy_config.get('port')
        )

        if proxy_config.get('username') and proxy_config.get('password'):
            proxy = proxy + (True, proxy_config.get('username'), proxy_config.get('password'))

    client = TelegramClient(f"sessions/{session_name}", api_id, api_hash, proxy=proxy)
    await client.connect()

    if not await client.is_user_authorized():
        await client.send_code_request(phone)
        return client, "code_required"

    return client, "already_authorized"

async def verify_code(client: TelegramClient, phone: str, code: str):
    try:
        await client.sign_in(phone, code)
        await client.disconnect()
        return True, "success"
    except errors.SessionPasswordNeededError:
        return False, "password_required"
    except Exception as e:
        return False, str(e)
