from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import ApplicationBuilder, CommandHandler, CallbackQueryHandler, ContextTypes
from supabase import create_client, Client
import logging
from typing import Dict, List, Any

# Настройка логирования
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Supabase настройки
SUPABASE_URL = 'https://aewqjzsjqdcuadpdhvoy.supabase.co'
SUPABASE_KEY = 'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJpc3MiOiJzdXBhYmFzZSIsInJlZiI6ImFld3FqenNqcWRjdWFkcGRodm95Iiwicm9sZSI6ImFub24iLCJpYXQiOjE3NTY4Nzg3MDAsImV4cCI6MjA3MjQ1NDcwMH0.I0_mRB8Z8v9o0F9JpzKqn_5aLE4Vwq_G4cYtmRxgMRw'

# Глобальные переменные для данных из базы
DIRECTIONS: List[Dict[int, Any]] = []
INSTITUTES: List[Dict[int, Any]] = []
FORMATS: List[Dict[int, Any]] = []

try:
    supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)
    logger.info("Supabase client created successfully")

    # Загрузка данных из базы при старте
    def load_data_from_db():
        global DIRECTIONS, INSTITUTES, FORMATS

        try:
            # Загрузка направлений (используем правильные имена таблиц)
            response = supabase.table('Direction').select('*').execute()
            DIRECTIONS = response.data
            logger.info(f"Loaded {len(DIRECTIONS)} directions from database: {[d['name'] for d in DIRECTIONS]}")

            # Загрузка институтов
            response = supabase.table('Institute').select('*').execute()
            INSTITUTES = response.data
            logger.info(f"Loaded {len(INSTITUTES)} institutes from database: {[i['name'] for i in INSTITUTES]}")

            # Загрузка форматов
            response = supabase.table('Format').select('*').execute()
            FORMATS = response.data
            logger.info(f"Loaded {len(FORMATS)} formats from database: {[f['name'] for f in FORMATS]}")

        except Exception as e:
             DIRECTIONS = [{"id": 1, "name": "Техническое"}, {"id": 2, "name": "Гуманитарное"}]
             INSTITUTES = [{"id": 1, "name": "ИЕНМ"}, {"id": 2, "name": "ИНМТ"}]
             FORMATS = [{"id": 1, "name": "Очное"}, {"id": 2, "name": "Онлайн"}]
             logger.info("Using fallback data")

    # Загружаем данные при старте
    load_data_from_db()

except Exception as e:
    logger.error(f"Supabase connection error: {e}")
    supabase = None
    # Используем хардкодные данные если база недоступна
    DIRECTIONS = [{"id": 1, "name": "Техническое"}, {"id": 2, "name": "Гуманитарное"}]
    INSTITUTES = [{"id": 1, "name": "ИЕНМ"}, {"id": 2, "name": "ИНМТ"}]
    FORMATS = [{"id": 1, "name": "Очное"}, {"id": 2, "name": "Онлайн"}]

# Хранилище состояния
user_data = {}

# Страницы
WELCOME = 'welcome'
CHOOSE_DIRECTION = 'choose_direction'
CHOOSE_INSTITUTE = 'choose_institute'
CHOOSE_FORMAT = 'choose_format'


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    username = update.effective_user.username

    # Если username None, используем first_name + last_name или user_id
    if not username:
        first_name = update.effective_user.first_name or ""
        last_name = update.effective_user.last_name or ""
        if first_name or last_name:
            username = f"{first_name}_{last_name}".strip('_').lower()
        else:
            username = str(user_id)

    # Проверяем и создаем пользователя если нужно
    await ensure_user_exists(user_id, username)

    user_data[user_id] = {
        "directions": [],
        "institutes": [],
        "format": None,
        "page": WELCOME
    }

    await update.message.reply_text("Добро пожаловать в Уральский федеральный университет!")
    await show_welcome_page(update, context, user_id)


async def ensure_user_exists(user_id: int, username: str):
    """Проверяет существование пользователя и создает если нужно"""
    if supabase is None:
        return

    try:
        # Обрабатываем username - добавляем @ если его нет
        if username:
            clean_username = username.lstrip('@')
            telegram_username = f"@{clean_username}"
        else:
            telegram_username = f"user_{user_id}"

        logger.info(f"Checking user: {telegram_username} (TG ID: {user_id})")

        # Ищем пользователя по userid (primary key)
        response = supabase.table('User').select('*').eq('id', user_id).execute()

        if not response.data:
            # Создаем нового пользователя
            user_data = {
                'id': user_id,
                'username': telegram_username,
                'roleId': 1
            }
            supabase.table('User').insert(user_data).execute()
            logger.info(f"Created new user: {telegram_username} (TG ID: {user_id})")
        else:
            # Обновляем username если изменился
            existing_user = response.data[0]
            if existing_user.get('username') != telegram_username:
                supabase.table('User').update({'username': telegram_username}).eq('id', user_id).execute()
                logger.info(f"Updated username for user {user_id} to {telegram_username}")

    except Exception as e:
        logger.error(f"Error ensuring user exists: {e}")


async def save_to_supabase(user_id: int, user: Dict):
    """Сохраняет выбор пользователя в базу данных"""
    if supabase is None:
        logger.warning("Supabase client not initialized")
        return

    try:
        # Удаляем старые подписки пользователя
        # Пробуем разные варианты имен таблиц
        try:
            supabase.table('subscription_direction').delete().eq('userid', user_id).execute()
            supabase.table('subscription_institute').delete().eq('userid', user_id).execute()
            supabase.table('subscription_format').delete().eq('userid', user_id).execute()
        except:
            try:
                supabase.table('Subscription-Direction').delete().eq('userid', user_id).execute()
                supabase.table('Subscription-Institute').delete().eq('userid', user_id).execute()
                supabase.table('Subscription-Format').delete().eq('userid', user_id).execute()
            except Exception as e:
                logger.error(f"Error deleting old subscriptions: {e}")

        # Сохраняем новые направления
        for direction_id in user["directions"]:
            sub_data = {
                'userid': user_id,
                'directionId': direction_id
            }
            try:
                supabase.table('Subscription-Direction').insert(sub_data).execute()
            except:
                supabase.table('subscription_direction').insert(sub_data).execute()

        # Сохраняем новые институты
        for institute_id in user["institutes"]:
            sub_data = {
                'userid': user_id,
                'instituteId': institute_id
            }
            try:
                supabase.table('subscription_institute').insert(sub_data).execute()
            except:
                supabase.table('Subscription-Institute').insert(sub_data).execute()

        # Сохраняем формат
        if user["format"]:
            sub_data = {
                'userid': user_id,
                'formatId': user["format"]
            }
            try:
                supabase.table('subscription_format').insert(sub_data).execute()
            except:
                supabase.table('Subscription-Format').insert(sub_data).execute()

        logger.info(f"Saved user preferences to Supabase for user {user_id}")

    except Exception as e:
        logger.error(f"Error saving to Supabase: {e}")


async def show_welcome_page(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id):
    keyboard = [[InlineKeyboardButton("Выбрать направление", callback_data="next")]]
    reply_markup = InlineKeyboardMarkup(keyboard)

    if isinstance(update, Update) and update.message:
        await update.message.reply_text("Выберите направление:", reply_markup=reply_markup)
    else:
        await update.callback_query.edit_message_text("Выберите направление:", reply_markup=reply_markup)


async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    await query.answer()

    user_id = query.from_user.id
    data = query.data
    user = user_data.get(user_id, {})

    if not user:
        return

    try:
        if data == "next":
            if user["page"] == WELCOME:
                await show_directions(update, context, user_id)
            elif user["page"] == CHOOSE_DIRECTION:
                await show_institutes(update, context, user_id)
            elif user["page"] == CHOOSE_INSTITUTE:
                await show_formats(update, context, user_id)

        elif data.startswith("dir_"):
            direction_id = int(data.replace("dir_", ""))
            direction = next((d for d in DIRECTIONS if d['id'] == direction_id), None)

            if direction:
                if direction_id in user["directions"]:
                    user["directions"].remove(direction_id)
                else:
                    user["directions"].append(direction_id)
                await show_directions(update, context, user_id)

        elif data.startswith("inst_"):
            institute_id = int(data.replace("inst_", ""))
            institute = next((i for i in INSTITUTES if i['id'] == institute_id), None)

            if institute:
                if institute_id in user["institutes"]:
                    user["institutes"].remove(institute_id)
                else:
                    user["institutes"].append(institute_id)
                await show_institutes(update, context, user_id)

        elif data.startswith("fmt_"):
            format_id = int(data.replace("fmt_", ""))
            format_obj = next((f for f in FORMATS if f['id'] == format_id), None)

            if format_obj:
                user["format"] = format_id
                await save_to_supabase(user_id, user)
                await show_confirmation(update, user_id, user)

        elif data == "back":
            if user["page"] == CHOOSE_DIRECTION:
                await show_welcome_page(update, context, user_id)
            elif user["page"] == CHOOSE_INSTITUTE:
                await show_directions(update, context, user_id)
            elif user["page"] == CHOOSE_FORMAT:
                await show_institutes(update, context, user_id)

        elif data == "stop":
            await query.edit_message_text(text="❌ Выбор остановлен.")
            user_data.pop(user_id, None)

        elif data == "refresh_data":
            load_data_from_db()
            await query.edit_message_text(text="✅ Данные обновлены из базы!")

    except Exception as e:
        logger.error(f"Error in button_handler: {e}")
        await query.edit_message_text(text="⚠️ Произошла ошибка. Попробуйте снова /start")


async def show_directions(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id):
    user = user_data[user_id]
    user["page"] = CHOOSE_DIRECTION

    buttons = []
    for direction in DIRECTIONS:
        is_selected = direction['id'] in user["directions"]
        button_text = f"✔️ {direction['name']}" if is_selected else direction['name']
        buttons.append([InlineKeyboardButton(button_text, callback_data=f"dir_{direction['id']}")])

    buttons.append([
        InlineKeyboardButton("Далее →", callback_data="next"),
        InlineKeyboardButton("← Назад", callback_data="back")
    ])

    reply_markup = InlineKeyboardMarkup(buttons)

    try:
        await update.callback_query.edit_message_text(
            text="🎯 Выберите направление(я) (можно несколько):",
            reply_markup=reply_markup
        )
    except Exception as e:
        logger.error(f"Error in show_directions: {e}")


async def show_institutes(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id):
    user = user_data[user_id]
    user["page"] = CHOOSE_INSTITUTE

    buttons = []
    for institute in INSTITUTES:
        is_selected = institute['id'] in user["institutes"]
        button_text = f"✔️ {institute['name']}" if is_selected else institute['name']
        buttons.append([InlineKeyboardButton(button_text, callback_data=f"inst_{institute['id']}")])

    buttons.append([
        InlineKeyboardButton("Далее →", callback_data="next"),
        InlineKeyboardButton("← Назад", callback_data="back")
    ])

    reply_markup = InlineKeyboardMarkup(buttons)

    try:
        await update.callback_query.edit_message_text(
            text="🏛️ Выберите институт(ы) (можно несколько):",
            reply_markup=reply_markup
        )
    except Exception as e:
        logger.error(f"Error in show_institutes: {e}")


async def show_formats(update: Update, context: ContextTypes.DEFAULT_TYPE, user_id):
    user = user_data[user_id]
    user["page"] = CHOOSE_FORMAT

    buttons = []
    for format_obj in FORMATS:
        is_selected = format_obj['id'] == user["format"]
        button_text = f"✅ {format_obj['name']}" if is_selected else format_obj['name']
        buttons.append([InlineKeyboardButton(button_text, callback_data=f"fmt_{format_obj['id']}")])

    buttons.append([
        InlineKeyboardButton("← Назад", callback_data="back"),
        InlineKeyboardButton("⏹️ Стоп", callback_data="stop")
    ])

    reply_markup = InlineKeyboardMarkup(buttons)

    try:
        await update.callback_query.edit_message_text(
            text="📋 Выберите формат мероприятия:",
            reply_markup=reply_markup
        )
    except Exception as e:
        logger.error(f"Error in show_formats: {e}")


async def show_confirmation(update: Update, user_id: int, user: Dict):
    """Показывает подтверждение выбора"""
    query = update.callback_query

    # Получаем названия выбранных элементов
    directions_names = [d['name'] for d in DIRECTIONS if d['id'] in user["directions"]]
    institutes_names = [i['name'] for i in INSTITUTES if i['id'] in user["institutes"]]
    format_name = next((f['name'] for f in FORMATS if f['id'] == user["format"]), "Не выбрано")

    directions_text = ", ".join(directions_names) if directions_names else "Не выбрано"
    institutes_text = ", ".join(institutes_names) if institutes_names else "Не выбрано"

    await query.edit_message_text(
        text=f"✅ Данные сохранены!\n\n"
             f"📚 Направления: {directions_text}\n"
             f"🏛️ Институты: {institutes_text}\n"
             f"📋 Формат: {format_name}"
    )


# Команда для обновления данных из базы
async def refresh_data(update: Update, context: ContextTypes.DEFAULT_TYPE):
    load_data_from_db()
    await update.message.reply_text("✅ Данные обновлены из базы!")


def main():
    """Основная функция запуска бота"""
    try:
        # Создаем приложение
        application = ApplicationBuilder().token("8024901063:AAEoy1Bvq0y4MTC6zPGi_yPxoFPJWYCTkok").build()

        # Добавляем обработчики
        application.add_handler(CommandHandler("start", start))
        application.add_handler(CommandHandler("refresh", refresh_data))
        application.add_handler(CallbackQueryHandler(button_handler))

        # Запускаем бота
        logger.info("Bot started polling...")
        application.run_polling()

    except Exception as e:
        logger.error(f"Error starting bot: {e}")


if __name__ == "__main__":
    main()