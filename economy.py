import random
import time

from aiogram import Router, F
from aiogram.types import Message

import database
import utils

router = Router(name="economy")
router.message.filter(F.chat.type.in_({"group", "supergroup"}))

DAILY_COOLDOWN = 24 * 3600
DAILY_MIN, DAILY_MAX = 50, 150


async def _profile_card(message, user_id, name):
    chat_id = message.chat.id
    row = await database.get_or_create_user(chat_id, user_id)
    active_warns = await database.get_active_warns(chat_id, user_id)
    partner_id = await database.get_partner(chat_id, user_id)
    if partner_id:
        partner_row = await database.get_user(chat_id, partner_id)
        partner_name = (partner_row["full_name"] or partner_row["username"]) if partner_row else str(partner_id)
        marriage_line = f"в браке с {utils.mention_html(partner_id, partner_name)}"
    else:
        marriage_line = "не в браке"
    mention = utils.mention_html(user_id, name)
    text = (
        f"👤 Профиль {mention}\n"
        f"Ранг: {row['rank']} ({utils.RANK_LABELS[row['rank']]})\n"
        f"Сообщений: {row['messages']}\n"
        f"Активных варнов: {len(active_warns)}\n"
        f"Баланс: {row['balance']} ирисок\n"
        f"Статус: {marriage_line}"
    )
    await message.reply(text)


async def cmd_profile_me(message, args, key):
    if not await utils.check_access(message, key, utils.DEFAULT_MIN_RANK[key]):
        return
    await _profile_card(message, message.from_user.id, utils.display_name(message.from_user))


async def cmd_profile_you(message, args, key):
    if not await utils.check_access(message, key, utils.DEFAULT_MIN_RANK[key]):
        return
    if message.reply_to_message and message.reply_to_message.from_user:
        u = message.reply_to_message.from_user
        await _profile_card(message, u.id, utils.display_name(u))
    else:
        await _profile_card(message, message.from_user.id, utils.display_name(message.from_user))


async def cmd_top_active(message, args, key):
    if not await utils.check_access(message, key, utils.DEFAULT_MIN_RANK[key]):
        return
    top = await database.get_top_active(message.chat.id, 10)
    if not top:
        await message.reply("Пока нет статистики активности.")
        return
    lines = ["🏆 Топ активности чата:"]
    for i, row in enumerate(top, start=1):
        name = row["full_name"] or (f"@{row['username']}" if row["username"] else str(row["user_id"]))
        lines.append(f"{i}. {utils.mention_html(row['user_id'], name)} — {row['messages']} сообщ.")
    await message.reply("\n".join(lines))


async def cmd_balance(message, args, key):
    if not await utils.check_access(message, key, utils.DEFAULT_MIN_RANK[key]):
        return
    if message.reply_to_message and message.reply_to_message.from_user:
        u = message.reply_to_message.from_user
        balance = await database.get_balance(message.chat.id, u.id)
        await message.reply(f"💰 Баланс {utils.mention_html(u.id, utils.display_name(u))}: {balance} ирисок.")
    else:
        balance = await database.get_balance(message.chat.id, message.from_user.id)
        await message.reply(f"💰 Твой баланс: {balance} ирисок.")


async def cmd_daily(message, args, key):
    if not await utils.check_access(message, key, utils.DEFAULT_MIN_RANK[key]):
        return
    chat_id, user_id = message.chat.id, message.from_user.id
    last = await database.get_last_daily(chat_id, user_id)
    now = time.time()
    if last and now - last < DAILY_COOLDOWN:
        remaining = int(DAILY_COOLDOWN - (now - last))
        await message.reply(
            f"⏳ Бонус уже получен. Приходи через {remaining // 3600} ч {(remaining % 3600) // 60} мин."
        )
        return
    amount = random.randint(DAILY_MIN, DAILY_MAX)
    await database.add_balance(chat_id, user_id, amount)
    await database.set_last_daily(chat_id, user_id, now)
    await message.reply(f"🎁 Ты получил(а) ежедневный бонус: +{amount} ирисок!")


async def cmd_transfer(message, args, key):
    if not await utils.check_access(message, key, utils.DEFAULT_MIN_RANK[key]):
        return
    if not message.reply_to_message or not message.reply_to_message.from_user:
        await message.reply("Ответь на сообщение получателя и укажи сумму: передать 100")
        return
    args = args.strip()
    if not args.isdigit() or int(args) <= 0:
        await message.reply("Укажи положительную сумму: передать 100")
        return
    amount = int(args)
    target = message.reply_to_message.from_user
    if target.id == message.from_user.id:
        await message.reply("Нельзя перевести ириски самому себе.")
        return
    if target.is_bot:
        await message.reply("Нельзя перевести ириски боту.")
        return
    chat_id = message.chat.id
    sender_balance = await database.get_balance(chat_id, message.from_user.id)
    if sender_balance < amount:
        await message.reply(f"Недостаточно ирисок. Твой баланс: {sender_balance}.")
        return
    await database.add_balance(chat_id, message.from_user.id, -amount)
    await database.add_balance(chat_id, target.id, amount)
    await message.reply(
        f"✅ {utils.mention_html(message.from_user.id, utils.display_name(message.from_user))} "
        f"передал(а) {amount} ирисок {utils.mention_html(target.id, utils.display_name(target))}."
    )


_HANDLERS = {
    "profile_me": cmd_profile_me,
    "profile_you": cmd_profile_you,
    "top_active": cmd_top_active,
    "balance": cmd_balance,
    "daily": cmd_daily,
    "transfer": cmd_transfer,
}


@router.message(utils.CommandTextFilter(utils.ECONOMY_COMMANDS))
async def handle_economy(message: Message, cmd_key: str, cmd_args: str):
    handler = _HANDLERS.get(cmd_key)
    if handler:
        await handler(message, cmd_args, cmd_key)
