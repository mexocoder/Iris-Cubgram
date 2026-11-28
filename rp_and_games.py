import hashlib
import html
import random

from aiogram import Router, F
from aiogram.types import Message, CallbackQuery, InlineKeyboardMarkup, InlineKeyboardButton

import database
import utils

router = Router(name="rp_and_games")
router.message.filter(F.chat.type.in_({"group", "supergroup"}))

BUILTIN_ACTIONS = {
    "rp_hug": "{a} крепко обнимает {b}! 🤗",
    "rp_kiss": "{a} нежно целует {b}! 😘",
    "rp_pat": "{a} ласково гладит {b} по голове! ✋",
    "rp_feed": "{a} кормит {b} чем-то вкусным! 🍰",
    "rp_kick_play": "{a} несильно пинает {b}! 👟",
    "rp_hit": "{a} шутя бьёт {b}! 👊",
    "rp_bite": "{a} игриво кусает {b}! 😁",
    "rp_handshake": "{a} уважительно пожимает руку {b}! 🤝",
}


async def _builtin_rp(message, args, key):
    if not await utils.check_access(message, key, utils.DEFAULT_MIN_RANK[key]):
        return
    target = await utils.resolve_target(message, args)
    if not target:
        await message.reply("Ответь на сообщение того, с кем хочешь это сделать, или укажи @username.")
        return
    actor = utils.mention_html(message.from_user.id, utils.display_name(message.from_user))
    text = BUILTIN_ACTIONS[key].format(a=actor, b=utils.mention_html(target.user_id, target.name))
    await message.reply(text)


async def cmd_rp_add(message, args, key):
    if not await utils.check_access(message, key, utils.DEFAULT_MIN_RANK[key]):
        return
    parts = args.split(maxsplit=1)
    if len(parts) < 2:
        await message.reply("Использование: +рп триггер текст действия (можно {a} и {b})")
        return
    trigger, action = parts[0].lower(), parts[1]
    await database.add_custom_rp(message.chat.id, trigger, action)
    await message.reply(f"✅ Добавлена РП-команда «{html.escape(trigger)}».")


async def cmd_rp_remove(message, args, key):
    if not await utils.check_access(message, key, utils.DEFAULT_MIN_RANK[key]):
        return
    trigger = args.strip().lower()
    if not trigger:
        await message.reply("Укажи триггер для удаления: -рп триггер")
        return
    ok = await database.remove_custom_rp(message.chat.id, trigger)
    await message.reply(f"✅ Команда «{html.escape(trigger)}» удалена." if ok else "Такой команды нет.")


async def cmd_rp_list(message, args, key):
    if not await utils.check_access(message, key, utils.DEFAULT_MIN_RANK[key]):
        return
    rows = await database.list_custom_rp(message.chat.id)
    if not rows:
        await message.reply("В этом чате пока нет пользовательских РП-команд.")
        return
    lines = ["📜 Пользовательские РП-команды:"] + [f"• {html.escape(r['trigger'])}" for r in rows]
    await message.reply("\n".join(lines))


async def _custom_rp(message, trigger, rest):
    row = await database.get_custom_rp(message.chat.id, trigger)
    if not row:
        return
    target = await utils.resolve_target(message, rest)
    actor = utils.mention_html(message.from_user.id, utils.display_name(message.from_user))
    action_text = row["action"]
    if target:
        b = utils.mention_html(target.user_id, target.name)
        if "{a}" in action_text or "{b}" in action_text:
            text = action_text.format(a=actor, b=b)
        else:
            text = f"{actor} {html.escape(action_text)} {b}"
    else:
        if "{a}" in action_text:
            text = action_text.format(a=actor, b="")
        else:
            text = f"{actor} {html.escape(action_text)}"
    await message.reply(text)


async def cmd_random_num(message, args, key):
    if not await utils.check_access(message, key, utils.DEFAULT_MIN_RANK[key]):
        return
    parts = args.split()
    if len(parts) != 2 or not all(p.lstrip("-").isdigit() for p in parts):
        await message.reply("Использование: рандом {от} {до}, например рандом 1 100")
        return
    a, b = int(parts[0]), int(parts[1])
    if a > b:
        a, b = b, a
    await message.reply(f"🎲 Случайное число от {a} до {b}: <b>{random.randint(a, b)}</b>")


async def cmd_probability(message, args, key):
    if not await utils.check_access(message, key, utils.DEFAULT_MIN_RANK[key]):
        return
    text = args.strip()
    if not text:
        await message.reply("Укажи, вероятность чего посчитать: вероятность текст")
        return
    pct = random.randint(0, 100)
    await message.reply(f"🔮 Вероятность того, что {html.escape(text)} — <b>{pct}%</b>")


async def cmd_who_is(message, args, key):
    if not await utils.check_access(message, key, utils.DEFAULT_MIN_RANK[key]):
        return
    text = args.strip()
    if not text:
        await message.reply("Укажи вопрос: кто текст")
        return
    candidates = await database.get_top_active(message.chat.id, 50)
    if not candidates:
        await message.reply("Пока не знаю участников этого чата.")
        return
    pick = random.choice(candidates)
    name = pick["full_name"] or (f"@{pick['username']}" if pick["username"] else str(pick["user_id"]))
    await message.reply(f"🤔 Я думаю, {html.escape(text)} — это {utils.mention_html(pick['user_id'], name)}!")


async def cmd_ship(message, args, key):
    if not await utils.check_access(message, key, utils.DEFAULT_MIN_RANK[key]):
        return
    if not message.reply_to_message or not message.reply_to_message.from_user:
        await message.reply("Ответь на сообщение того, с кем хочешь пошипперить.")
        return
    a, b = message.from_user, message.reply_to_message.from_user
    name_a, name_b = utils.display_name(a), utils.display_name(b)
    pair_key = "-".join(sorted([str(a.id), str(b.id)]))
    pct = int(hashlib.sha256(pair_key.encode()).hexdigest(), 16) % 101
    ship_name = name_a[:max(1, len(name_a) // 2)] + name_b[len(name_b) // 2:]
    hearts = "💖" * (pct // 10) + "🤍" * (10 - pct // 10)
    await message.reply(
        f"💘 {utils.mention_html(a.id, name_a)} + {utils.mention_html(b.id, name_b)} = <b>{html.escape(ship_name)}</b>\n"
        f"Совместимость: {pct}%\n{hearts}"
    )


def _proposal_keyboard(proposer_id, target_id):
    return InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="💍 Принять", callback_data=f"brak_yes_{proposer_id}_{target_id}"),
        InlineKeyboardButton(text="💔 Отказать", callback_data=f"brak_no_{proposer_id}_{target_id}"),
    ]])


async def cmd_marriage_propose(message, args, key):
    if not await utils.check_access(message, key, utils.DEFAULT_MIN_RANK[key]):
        return
    if not message.reply_to_message or not message.reply_to_message.from_user:
        await message.reply("Ответь на сообщение того, кому хочешь сделать предложение.")
        return
    proposer, target = message.from_user, message.reply_to_message.from_user
    if target.id == proposer.id:
        await message.reply("Нельзя сделать предложение самому себе 🙂")
        return
    if target.is_bot:
        await message.reply("Боты не вступают в брак.")
        return
    chat_id = message.chat.id
    if await database.get_partner(chat_id, proposer.id):
        await message.reply("Ты уже в браке.")
        return
    if await database.get_partner(chat_id, target.id):
        await message.reply(f"{utils.mention_html(target.id, utils.display_name(target))} уже в браке.")
        return
    sent = await message.reply(
        f"💍 {utils.mention_html(proposer.id, utils.display_name(proposer))} делает предложение "
        f"{utils.mention_html(target.id, utils.display_name(target))}!",
        reply_markup=_proposal_keyboard(proposer.id, target.id),
    )
    await database.create_proposal(chat_id, proposer.id, target.id, sent.message_id)


@router.callback_query(F.data.startswith("brak_"))
async def handle_marriage_callback(callback: CallbackQuery):
    _, decision, proposer_id, target_id = callback.data.split("_")
    proposer_id, target_id = int(proposer_id), int(target_id)
    if callback.from_user.id != target_id:
        await callback.answer("Это предложение не для тебя 🙂", show_alert=True)
        return
    chat_id = callback.message.chat.id
    proposal = await database.get_proposal(chat_id, proposer_id, target_id)
    if not proposal:
        await callback.answer("Это предложение уже неактуально.", show_alert=True)
        return
    await database.delete_proposal(chat_id, proposer_id, target_id)
    proposer_row = await database.get_user(chat_id, proposer_id)
    proposer_name = (proposer_row["full_name"] or proposer_row["username"]) if proposer_row else str(proposer_id)
    target_name = utils.display_name(callback.from_user)
    if decision == "yes":
        await database.create_marriage(chat_id, proposer_id, target_id)
        await callback.message.edit_text(
            f"💞 {utils.mention_html(proposer_id, proposer_name)} и {utils.mention_html(target_id, target_name)} "
            f"теперь в браке! Поздравляем!"
        )
    else:
        await callback.message.edit_text(
            f"💔 {utils.mention_html(target_id, target_name)} отклонил(а) предложение "
            f"{utils.mention_html(proposer_id, proposer_name)}."
        )
    await callback.answer()


async def cmd_marriage_status(message, args, key):
    if not await utils.check_access(message, key, utils.DEFAULT_MIN_RANK[key]):
        return
    chat_id, user_id = message.chat.id, message.from_user.id
    partner_id = await database.get_partner(chat_id, user_id)
    if not partner_id:
        await message.reply("Ты не в браке. Используй «брак» в ответ на сообщение, чтобы сделать предложение!")
        return
    row = await database.get_user(chat_id, partner_id)
    name = (row["full_name"] or row["username"]) if row else str(partner_id)
    await message.reply(f"💞 Ты в браке с {utils.mention_html(partner_id, name)}.")


async def cmd_marriage_divorce(message, args, key):
    if not await utils.check_access(message, key, utils.DEFAULT_MIN_RANK[key]):
        return
    chat_id, user_id = message.chat.id, message.from_user.id
    if not await database.get_partner(chat_id, user_id):
        await message.reply("Ты не в браке.")
        return
    await database.delete_marriage(chat_id, user_id)
    await message.reply("💔 Брак расторгнут.")


_HANDLERS = {
    "rp_add": cmd_rp_add,
    "rp_remove": cmd_rp_remove,
    "rp_list": cmd_rp_list,
    "random_num": cmd_random_num,
    "probability": cmd_probability,
    "who_is": cmd_who_is,
    "ship": cmd_ship,
    "marriage_propose": cmd_marriage_propose,
    "marriage_status": cmd_marriage_status,
    "marriage_divorce": cmd_marriage_divorce,
}


@router.message(utils.CommandTextFilter(utils.RP_COMMANDS))
async def handle_rp(message: Message, cmd_key: str, cmd_args: str):
    if cmd_key in BUILTIN_ACTIONS:
        await _builtin_rp(message, cmd_args, cmd_key)
        return
    handler = _HANDLERS.get(cmd_key)
    if handler:
        await handler(message, cmd_args, cmd_key)


@router.message(F.text)
async def handle_custom_rp(message: Message):
    stripped = utils.strip_prefix(message.text.strip())
    parts = stripped.split(maxsplit=1)
    if not parts:
        return
    trigger = parts[0].lower()
    rest = parts[1] if len(parts) > 1 else ""
    await _custom_rp(message, trigger, rest)
