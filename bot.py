import asyncio
import os
import json
from datetime import datetime
from aiogram import Bot, Dispatcher, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.client.session.aiohttp import AiohttpSession
from aiohttp_socks import ProxyConnector
from config import Config
from parser import TelegramParser, create_new_session, verify_code

config = Config()
user_sessions = {}

class BotStates(StatesGroup):
    waiting_channels = State()
    waiting_include_filters = State()
    waiting_exclude_filters = State()
    waiting_api_id = State()
    waiting_api_hash = State()
    waiting_phone = State()
    waiting_code = State()
    waiting_parse_limit = State()
    waiting_date = State()
    waiting_proxy_host = State()
    waiting_proxy_port = State()
    waiting_proxy_username = State()
    waiting_proxy_password = State()

def get_main_keyboard():
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🚀 Начать парсинг", callback_data="start_parsing")],
        [InlineKeyboardButton(text="📊 Готовые логи", callback_data="view_logs")],
        [InlineKeyboardButton(text="⚙️ Фильтры сообщений", callback_data="filters")],
        [InlineKeyboardButton(text="👤 Аккаунты", callback_data="accounts")],
        [InlineKeyboardButton(text="🔧 Настройки", callback_data="settings")]
    ])
    return keyboard

def get_filters_keyboard():
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Добавить обязательные слова", callback_data="add_include")],
        [InlineKeyboardButton(text="➖ Добавить исключающие слова", callback_data="add_exclude")],
        [InlineKeyboardButton(text="👁 Посмотреть фильтры", callback_data="view_filters")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data="main_menu")]
    ])
    return keyboard

def get_accounts_keyboard():
    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Добавить аккаунт", callback_data="add_account")],
        [InlineKeyboardButton(text="📋 Список аккаунтов", callback_data="list_accounts")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data="main_menu")]
    ])
    return keyboard

async def start_handler(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "🤖 Telegram Parser Bot\n\n"
        "Выберите действие:",
        reply_markup=get_main_keyboard()
    )

async def callback_main_menu(callback: CallbackQuery, state: FSMContext):
    await state.clear()
    await callback.message.edit_text(
        "🤖 Telegram Parser Bot\n\n"
        "Выберите действие:",
        reply_markup=get_main_keyboard()
    )

async def callback_start_parsing(callback: CallbackQuery, state: FSMContext):
    accounts = config.get_accounts()
    if not accounts:
        await callback.answer("Сначала добавьте хотя бы один аккаунт!", show_alert=True)
        return

    filters = config.get_filters()
    if not filters['include']:
        await callback.answer("Сначала настройте фильтры!", show_alert=True)
        return

    await callback.message.edit_text(
        "📝 Отправьте список ссылок на группы/каналы (каждая с новой строки):"
    )
    await state.set_state(BotStates.waiting_channels)

async def process_channels(message: Message, state: FSMContext):
    channel_urls = [url.strip() for url in message.text.split('\n') if url.strip()]

    if not channel_urls:
        await message.answer("Не найдено ни одной ссылки. Попробуйте снова:")
        return

    accounts = config.get_accounts()
    filters = config.get_filters()
    parse_limit = config.get_parse_limit()
    date_filter = config.get_date_filter()
    proxy_config = config.get_proxy()

    settings_info = []
    if parse_limit:
        settings_info.append(f"лимит: {parse_limit} сообщений")
    if date_filter:
        settings_info.append(f"не позднее: {date_filter}")
    if not settings_info:
        settings_info.append("все сообщения")

    loading_msg = await message.answer(
        f"🔄 Начинаю парсинг {len(channel_urls)} каналов\n"
        f"⚙️ Настройки: {', '.join(settings_info)}\n\n"
        f"Идёт обработка..."
    )

    animation_active = True

    async def animate_loading():
        dots_states = ["...", "..", ".", "", ".", "..", "..."]
        idx = 0
        while animation_active:
            try:
                await loading_msg.edit_text(
                    f"🔄 Начинаю парсинг {len(channel_urls)} каналов\n"
                    f"⚙️ Настройки: {', '.join(settings_info)}\n\n"
                    f"Идёт обработка{dots_states[idx]}"
                )
                idx = (idx + 1) % len(dots_states)
                await asyncio.sleep(0.5)
            except:
                pass

    animation_task = asyncio.create_task(animate_loading())

    parser = TelegramParser(accounts, proxy_config)

    try:
        results = await parser.parse_channels(channel_urls, filters, None, parse_limit, date_filter)

        animation_active = False
        animation_task.cancel()

        try:
            await animation_task
        except asyncio.CancelledError:
            pass

        if results:
            filename = TelegramParser.save_results_to_file(results)

            preview = TelegramParser.format_results_for_display(results[:5])

            keyboard = InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="📄 Скачать полный отчет", callback_data=f"download_{os.path.basename(filename)}")],
                [InlineKeyboardButton(text="🔙 Главное меню", callback_data="main_menu")]
            ])

            await loading_msg.edit_text(
                f"✅ Парсинг готов!\n\n"
                f"Найдено сообщений: {len(results)}\n\n"
                f"Первые результаты:\n\n{preview}",
                reply_markup=keyboard
            )
        else:
            await loading_msg.edit_text(
                "❌ Не найдено сообщений, соответствующих фильтрам.",
                reply_markup=get_main_keyboard()
            )

    except Exception as e:
        animation_active = False
        animation_task.cancel()

        try:
            await animation_task
        except asyncio.CancelledError:
            pass

        await loading_msg.edit_text(f"❌ Ошибка при парсинге: {str(e)}", reply_markup=get_main_keyboard())

    await state.clear()

async def callback_view_logs(callback: CallbackQuery):
    logs_dir = "logs"
    if not os.path.exists(logs_dir):
        await callback.answer("Логов пока нет", show_alert=True)
        return

    log_files = [f for f in os.listdir(logs_dir) if f.endswith('.json')]
    if not log_files:
        await callback.answer("Логов пока нет", show_alert=True)
        return

    log_files.sort(reverse=True)

    keyboard_buttons = []
    for log_file in log_files[:10]:
        keyboard_buttons.append([
            InlineKeyboardButton(text=f"📄 {log_file}", callback_data=f"download_{log_file}")
        ])
    keyboard_buttons.append([InlineKeyboardButton(text="🔙 Назад", callback_data="main_menu")])

    keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)

    await callback.message.edit_text(
        "📊 Готовые логи:\n\n"
        "Выберите файл для просмотра:",
        reply_markup=keyboard
    )

async def callback_download_log(callback: CallbackQuery):
    filename = callback.data.replace("download_", "")
    filepath = os.path.join("logs", filename)

    if not os.path.exists(filepath):
        await callback.answer("Файл не найден", show_alert=True)
        return

    with open(filepath, 'r', encoding='utf-8') as f:
        results = json.load(f)

    preview = TelegramParser.format_results_for_display(results[:10])

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="👥 Юзернеймы", callback_data=f"usernames_{filename}")],
        [InlineKeyboardButton(text="🔙 Главное меню", callback_data="main_menu")]
    ])

    await callback.message.answer(
        f"📄 Файл: {filename}\n"
        f"Всего записей: {len(results)}\n\n"
        f"{preview}\n\n"
        f"{'...' if len(results) > 10 else ''}",
        reply_markup=keyboard
    )

async def callback_show_usernames(callback: CallbackQuery):
    filename = callback.data.replace("usernames_", "")
    filepath = os.path.join("logs", filename)

    if not os.path.exists(filepath):
        await callback.answer("Файл не найден", show_alert=True)
        return

    with open(filepath, 'r', encoding='utf-8') as f:
        results = json.load(f)

    usernames = set()
    for result in results:
        username = result.get('username', 'Unknown')
        if username and username != 'Unknown':
            usernames.add(username)

    usernames_list = sorted(list(usernames))

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="🔙 К логу", callback_data=f"download_{filename}")],
        [InlineKeyboardButton(text="🏠 Главное меню", callback_data="main_menu")]
    ])

    if not usernames_list:
        await callback.message.edit_text(
            f"📄 Файл: {filename}\n"
            f"Всего записей: {len(results)}\n\n"
            f"❌ Юзернеймы не найдены",
            reply_markup=keyboard
        )
        return

    chunks = []
    current_chunk = []
    current_length = 0

    for username in usernames_list:
        line = f"@{username}\n"
        if current_length + len(line) > 3500:
            chunks.append("".join(current_chunk))
            current_chunk = [line]
            current_length = len(line)
        else:
            current_chunk.append(line)
            current_length += len(line)

    if current_chunk:
        chunks.append("".join(current_chunk))

    header = f"📄 Файл: {filename}\n👥 Всего уникальных юзернеймов: {len(usernames_list)}\n\n"

    if len(chunks) == 1:
        await callback.message.edit_text(
            header + chunks[0],
            reply_markup=keyboard
        )
    else:
        await callback.message.edit_text(
            header + f"Часть 1/{len(chunks)}:\n\n" + chunks[0],
            reply_markup=keyboard
        )
        for i, chunk in enumerate(chunks[1:], start=2):
            await callback.message.answer(
                f"Часть {i}/{len(chunks)}:\n\n" + chunk,
                reply_markup=keyboard if i == len(chunks) else None
            )

async def callback_filters(callback: CallbackQuery):
    await callback.message.edit_text(
        "⚙️ Управление фильтрами:\n\n"
        "Настройте слова для фильтрации сообщений:",
        reply_markup=get_filters_keyboard()
    )

async def callback_add_include(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_text(
        "➕ Отправьте слова/фразы, которые ДОЛЖНЫ быть в сообщении\n"
        "(каждое с новой строки):"
    )
    await state.set_state(BotStates.waiting_include_filters)

async def process_include_filters(message: Message, state: FSMContext):
    keywords = [kw.strip() for kw in message.text.split('\n') if kw.strip()]

    if not keywords:
        await message.answer("Не найдено ни одного слова. Попробуйте снова:")
        return

    filters = config.get_filters()
    filters['include'].extend(keywords)
    config.set_filters(filters['include'], filters['exclude'])

    await message.answer(
        f"✅ Добавлено {len(keywords)} обязательных слов",
        reply_markup=get_filters_keyboard()
    )
    await state.clear()

async def callback_add_exclude(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_text(
        "➖ Отправьте слова/фразы, которые НЕ должны быть в сообщении\n"
        "(каждое с новой строки):"
    )
    await state.set_state(BotStates.waiting_exclude_filters)

async def process_exclude_filters(message: Message, state: FSMContext):
    keywords = [kw.strip() for kw in message.text.split('\n') if kw.strip()]

    if not keywords:
        await message.answer("Не найдено ни одного слова. Попробуйте снова:")
        return

    filters = config.get_filters()
    filters['exclude'].extend(keywords)
    config.set_filters(filters['include'], filters['exclude'])

    await message.answer(
        f"✅ Добавлено {len(keywords)} исключающих слов",
        reply_markup=get_filters_keyboard()
    )
    await state.clear()

async def callback_view_filters(callback: CallbackQuery):
    filters = config.get_filters()

    include_text = "\n".join(filters['include']) if filters['include'] else "Не заданы"
    exclude_text = "\n".join(filters['exclude']) if filters['exclude'] else "Не заданы"

    keyboard_buttons = []

    if filters['include']:
        keyboard_buttons.append([InlineKeyboardButton(text="🗑 Очистить обязательные слова", callback_data="clear_include_filters")])

    if filters['exclude']:
        keyboard_buttons.append([InlineKeyboardButton(text="🗑 Очистить исключающие слова", callback_data="clear_exclude_filters")])

    keyboard_buttons.append([InlineKeyboardButton(text="🗑 Очистить все фильтры", callback_data="clear_filters")])
    keyboard_buttons.append([InlineKeyboardButton(text="🔙 Назад", callback_data="filters")])

    keyboard = InlineKeyboardMarkup(inline_keyboard=keyboard_buttons)

    await callback.message.edit_text(
        f"👁 Текущие фильтры:\n\n"
        f"✅ Обязательные слова:\n{include_text}\n\n"
        f"❌ Исключающие слова:\n{exclude_text}",
        reply_markup=keyboard
    )

async def callback_clear_filters(callback: CallbackQuery):
    config.set_filters([], [])
    await callback.answer("Фильтры очищены", show_alert=True)
    await callback_filters(callback)

async def callback_clear_include_filters(callback: CallbackQuery):
    config.clear_include_filters()
    await callback.answer("Обязательные слова очищены", show_alert=True)
    await callback_view_filters(callback)

async def callback_clear_exclude_filters(callback: CallbackQuery):
    config.clear_exclude_filters()
    await callback.answer("Исключающие слова очищены", show_alert=True)
    await callback_view_filters(callback)

async def callback_accounts(callback: CallbackQuery):
    await callback.message.edit_text(
        "👤 Управление аккаунтами:",
        reply_markup=get_accounts_keyboard()
    )

async def callback_add_account(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_text(
        "🔑 Введите API ID:\n\n"
        "Получить можно на https://my.telegram.org"
    )
    await state.set_state(BotStates.waiting_api_id)

async def process_api_id(message: Message, state: FSMContext):
    try:
        api_id = int(message.text.strip())
        await state.update_data(api_id=api_id)
        await message.answer("🔑 Введите API Hash:")
        await state.set_state(BotStates.waiting_api_hash)
    except ValueError:
        await message.answer("❌ API ID должен быть числом. Попробуйте снова:")

async def process_api_hash(message: Message, state: FSMContext):
    api_hash = message.text.strip()
    await state.update_data(api_hash=api_hash)
    await message.answer("📱 Введите номер телефона (в формате +1234567890):")
    await state.set_state(BotStates.waiting_phone)

async def process_phone(message: Message, state: FSMContext):
    phone = message.text.strip()
    data = await state.get_data()

    session_name = f"session_{phone.replace('+', '')}"
    await state.update_data(phone=phone, session_name=session_name)

    try:
        proxy_config = config.get_proxy()
        client, status = await create_new_session(
            data['api_id'],
            data['api_hash'],
            phone,
            session_name,
            proxy_config
        )

        if status == "code_required":
            user_sessions[message.from_user.id] = client
            await message.answer("📲 Введите код подтверждения из Telegram:")
            await state.set_state(BotStates.waiting_code)
        else:
            await message.answer("✅ Аккаунт уже авторизован!", reply_markup=get_main_keyboard())
            config.add_account(data['api_id'], data['api_hash'], phone, session_name)
            await state.clear()

    except Exception as e:
        await message.answer(f"❌ Ошибка: {str(e)}", reply_markup=get_main_keyboard())
        await state.clear()

async def process_code(message: Message, state: FSMContext):
    code = message.text.strip()
    data = await state.get_data()

    client = user_sessions.get(message.from_user.id)
    if not client:
        await message.answer("❌ Сессия истекла. Начните заново.", reply_markup=get_main_menu())
        await state.clear()
        return

    success, result = await verify_code(client, data['phone'], code)

    if success:
        config.add_account(
            data['api_id'],
            data['api_hash'],
            data['phone'],
            data['session_name']
        )
        await message.answer("✅ Аккаунт успешно добавлен!", reply_markup=get_main_keyboard())
        del user_sessions[message.from_user.id]
        await state.clear()
    else:
        await message.answer(f"❌ Ошибка: {result}", reply_markup=get_main_keyboard())
        await state.clear()

async def callback_list_accounts(callback: CallbackQuery):
    accounts = config.get_accounts()

    if not accounts:
        await callback.answer("Нет добавленных аккаунтов", show_alert=True)
        return

    text = "📋 Список аккаунтов:\n\n"
    for i, acc in enumerate(accounts, 1):
        text += f"{i}. {acc['phone']}\n"

    await callback.message.edit_text(text, reply_markup=get_accounts_keyboard())

async def callback_settings(callback: CallbackQuery):
    date_filter = config.get_date_filter()
    date_text = date_filter if date_filter else "Не установлена"

    parse_limit = config.get_parse_limit()
    limit_text = "все сообщения" if parse_limit is None else f"{parse_limit} сообщений"

    proxy = config.get_proxy()
    proxy_status = "✅ Включен" if proxy.get('enabled') else "❌ Выключен"
    proxy_info = f"{proxy.get('host')}:{proxy.get('port')}" if proxy.get('enabled') else "Не настроен"

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="📅 Установить дату (не позднее)", callback_data="set_date")],
        [InlineKeyboardButton(text="🗑 Сбросить дату", callback_data="clear_date")],
        [InlineKeyboardButton(text="📝 Установить лимит сообщений", callback_data="set_limit")],
        [InlineKeyboardButton(text="♾️ Парсить все сообщения", callback_data="unlimited")],
        [InlineKeyboardButton(text="🌐 Настроить прокси", callback_data="proxy_menu")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data="main_menu")]
    ])

    await callback.message.edit_text(
        f"🔧 Настройки парсинга\n\n"
        f"📅 Дата (не позднее): {date_text}\n"
        f"📊 Лимит: {limit_text}\n"
        f"🌐 Прокси: {proxy_status} ({proxy_info})\n\n"
        f"📅 Дата определяет с какого момента парсить сообщения.\n"
        f"📊 Лимит ограничивает количество сообщений.\n"
        f"🌐 Прокси нужен если Telegram заблокирован.",
        reply_markup=keyboard
    )

async def callback_set_limit(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_text(
        "📝 Введите количество сообщений для парсинга из каждого канала\n\n"
        "Например: 1000, 5000, 10000\n"
        "Или отправьте '0' для парсинга всех сообщений"
    )
    await state.set_state(BotStates.waiting_parse_limit)

async def process_parse_limit(message: Message, state: FSMContext):
    try:
        limit = int(message.text.strip())
        if limit < 0:
            await message.answer("❌ Лимит должен быть положительным числом или 0")
            return

        if limit == 0:
            config.set_parse_limit(None)
            await message.answer("✅ Установлен режим парсинга ВСЕХ сообщений", reply_markup=get_main_keyboard())
        else:
            config.set_parse_limit(limit)
            await message.answer(f"✅ Установлен лимит: {limit} сообщений", reply_markup=get_main_keyboard())

        await state.clear()
    except ValueError:
        await message.answer("❌ Введите корректное число. Попробуйте снова:")

async def callback_unlimited(callback: CallbackQuery):
    config.set_parse_limit(None)
    await callback.answer("✅ Режим парсинга ВСЕХ сообщений включен", show_alert=True)
    await callback_settings(callback)

async def callback_set_date(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_text(
        "📅 Введите дату в формате ГГГГ-ММ-ДД\n\n"
        "Например: 2024-01-15\n\n"
        "Парсер будет обрабатывать сообщения не позднее указанной даты."
    )
    await state.set_state(BotStates.waiting_date)

async def process_date(message: Message, state: FSMContext):
    date_str = message.text.strip()

    try:
        datetime.strptime(date_str, '%Y-%m-%d')
        config.set_date_filter(date_str)
        await message.answer(
            f"✅ Установлена дата фильтра: {date_str}\n"
            f"Парсер будет обрабатывать сообщения не позднее этой даты.",
            reply_markup=get_main_keyboard()
        )
        await state.clear()
    except ValueError:
        await message.answer(
            "❌ Неверный формат даты. Используйте формат ГГГГ-ММ-ДД\n"
            "Например: 2024-01-15\n\n"
            "Попробуйте снова:"
        )

async def callback_clear_date(callback: CallbackQuery):
    config.set_date_filter(None)
    await callback.answer("✅ Фильтр по дате сброшен", show_alert=True)
    await callback_settings(callback)

async def callback_proxy_menu(callback: CallbackQuery):
    proxy = config.get_proxy()
    proxy_status = "✅ Включен" if proxy.get('enabled') else "❌ Выключен"

    keyboard = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ Настроить SOCKS5", callback_data="setup_proxy_socks5")],
        [InlineKeyboardButton(text="🔴 Отключить прокси", callback_data="disable_proxy")],
        [InlineKeyboardButton(text="🔙 Назад", callback_data="settings")]
    ])

    await callback.message.edit_text(
        f"🌐 Настройка прокси\n\n"
        f"Статус: {proxy_status}\n"
        f"Тип: {proxy.get('type', 'socks5').upper()}\n"
        f"Хост: {proxy.get('host', 'не настроен')}\n"
        f"Порт: {proxy.get('port', 'не настроен')}\n\n"
        f"Прокси нужен если api.telegram.org заблокирован в вашем регионе.",
        reply_markup=keyboard
    )

async def callback_setup_proxy_socks5(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_text(
        "🌐 Настройка SOCKS5 прокси\n\n"
        "Введите хост прокси (IP или домен):\n"
        "Например: 127.0.0.1 или proxy.example.com"
    )
    await state.set_state(BotStates.waiting_proxy_host)

async def process_proxy_host(message: Message, state: FSMContext):
    host = message.text.strip()
    await state.update_data(proxy_host=host)
    await message.answer("Введите порт прокси (обычно 1080):")
    await state.set_state(BotStates.waiting_proxy_port)

async def process_proxy_port(message: Message, state: FSMContext):
    try:
        port = int(message.text.strip())
        await state.update_data(proxy_port=port)

        keyboard = InlineKeyboardMarkup(inline_keyboard=[
            [InlineKeyboardButton(text="Да, добавить логин/пароль", callback_data="proxy_add_auth")],
            [InlineKeyboardButton(text="Нет, без авторизации", callback_data="proxy_no_auth")]
        ])

        await message.answer(
            "Требуется ли авторизация для прокси?",
            reply_markup=keyboard
        )
    except ValueError:
        await message.answer("❌ Порт должен быть числом. Попробуйте снова:")

async def callback_proxy_add_auth(callback: CallbackQuery, state: FSMContext):
    await callback.message.edit_text("Введите имя пользователя для прокси:")
    await state.set_state(BotStates.waiting_proxy_username)

async def callback_proxy_no_auth(callback: CallbackQuery, state: FSMContext):
    data = await state.get_data()
    config.set_proxy(True, "socks5", data['proxy_host'], data['proxy_port'])
    await callback.message.edit_text("✅ Прокси настроен и включен!", reply_markup=get_main_keyboard())
    await state.clear()

async def process_proxy_username(message: Message, state: FSMContext):
    username = message.text.strip()
    await state.update_data(proxy_username=username)
    await message.answer("Введите пароль для прокси:")
    await state.set_state(BotStates.waiting_proxy_password)

async def process_proxy_password(message: Message, state: FSMContext):
    password = message.text.strip()
    data = await state.get_data()

    config.set_proxy(
        True,
        "socks5",
        data['proxy_host'],
        data['proxy_port'],
        data.get('proxy_username', ''),
        password
    )

    await message.answer("✅ Прокси с авторизацией настроен и включен!", reply_markup=get_main_keyboard())
    await state.clear()

async def callback_disable_proxy(callback: CallbackQuery):
    config.disable_proxy()
    await callback.answer("✅ Прокси отключен", show_alert=True)
    await callback_proxy_menu(callback)

async def main():
    bot_token = config.get_bot_token()

    if not bot_token:
        print("❌ Ошибка: BOT_TOKEN не найден в конфигурации")
        print("Создайте бота через @BotFather и введите токен:")
        bot_token = input("BOT_TOKEN: ").strip()
        config.set_bot_token(bot_token)

    proxy_config = config.get_proxy()
    session = None

    if proxy_config.get('enabled'):
        proxy_url = f"{proxy_config.get('type')}://{proxy_config.get('host')}:{proxy_config.get('port')}"
        if proxy_config.get('username') and proxy_config.get('password'):
            proxy_url = f"{proxy_config.get('type')}://{proxy_config.get('username')}:{proxy_config.get('password')}@{proxy_config.get('host')}:{proxy_config.get('port')}"

        connector = ProxyConnector.from_url(proxy_url)
        session = AiohttpSession(connector=connector)
        print(f"🌐 Прокси включен: {proxy_config.get('host')}:{proxy_config.get('port')}")

    bot = Bot(token=bot_token, session=session) if session else Bot(token=bot_token)
    dp = Dispatcher(storage=MemoryStorage())

    dp.message.register(start_handler, Command("start"))
    dp.message.register(process_channels, BotStates.waiting_channels)
    dp.message.register(process_include_filters, BotStates.waiting_include_filters)
    dp.message.register(process_exclude_filters, BotStates.waiting_exclude_filters)
    dp.message.register(process_api_id, BotStates.waiting_api_id)
    dp.message.register(process_api_hash, BotStates.waiting_api_hash)
    dp.message.register(process_phone, BotStates.waiting_phone)
    dp.message.register(process_code, BotStates.waiting_code)
    dp.message.register(process_parse_limit, BotStates.waiting_parse_limit)
    dp.message.register(process_date, BotStates.waiting_date)
    dp.message.register(process_proxy_host, BotStates.waiting_proxy_host)
    dp.message.register(process_proxy_port, BotStates.waiting_proxy_port)
    dp.message.register(process_proxy_username, BotStates.waiting_proxy_username)
    dp.message.register(process_proxy_password, BotStates.waiting_proxy_password)

    dp.callback_query.register(callback_main_menu, F.data == "main_menu")
    dp.callback_query.register(callback_start_parsing, F.data == "start_parsing")
    dp.callback_query.register(callback_view_logs, F.data == "view_logs")
    dp.callback_query.register(callback_filters, F.data == "filters")
    dp.callback_query.register(callback_add_include, F.data == "add_include")
    dp.callback_query.register(callback_add_exclude, F.data == "add_exclude")
    dp.callback_query.register(callback_view_filters, F.data == "view_filters")
    dp.callback_query.register(callback_clear_filters, F.data == "clear_filters")
    dp.callback_query.register(callback_clear_include_filters, F.data == "clear_include_filters")
    dp.callback_query.register(callback_clear_exclude_filters, F.data == "clear_exclude_filters")
    dp.callback_query.register(callback_accounts, F.data == "accounts")
    dp.callback_query.register(callback_add_account, F.data == "add_account")
    dp.callback_query.register(callback_list_accounts, F.data == "list_accounts")
    dp.callback_query.register(callback_settings, F.data == "settings")
    dp.callback_query.register(callback_set_limit, F.data == "set_limit")
    dp.callback_query.register(callback_set_date, F.data == "set_date")
    dp.callback_query.register(callback_clear_date, F.data == "clear_date")
    dp.callback_query.register(callback_unlimited, F.data == "unlimited")
    dp.callback_query.register(callback_proxy_menu, F.data == "proxy_menu")
    dp.callback_query.register(callback_setup_proxy_socks5, F.data == "setup_proxy_socks5")
    dp.callback_query.register(callback_proxy_add_auth, F.data == "proxy_add_auth")
    dp.callback_query.register(callback_proxy_no_auth, F.data == "proxy_no_auth")
    dp.callback_query.register(callback_disable_proxy, F.data == "disable_proxy")
    dp.callback_query.register(callback_show_usernames, F.data.startswith("usernames_"))
    dp.callback_query.register(callback_download_log, F.data.startswith("download_"))

    print("🤖 Бот запущен!")
    await dp.start_polling(bot)

if __name__ == "__main__":
    asyncio.run(main())
