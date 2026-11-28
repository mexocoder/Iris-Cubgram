import html
import time

from aiogram import Router, Bot, F
from aiogram.exceptions import TelegramBadRequest, TelegramForbiddenError
from aiogram.types import Message, ChatPermissions

import database
import utils

router = Router(name="moderation")
router.message.filter(F.chat.type.in_({"group", "supergroup"}))

AUTO_WARN_LIMIT = 3
AUTO_MUTE_SECONDS = 24 * 3600


async def _apply_mute(bot, chat_id, user_id, until):
    await bot.restrict_chat_member(
        chat_id, user_id,
        permissions=ChatPermissions(
            can_send_messages=False, can_send_audios=False, can_send_documents=False,
            can_send_photos=False, can_send_videos=False, can_send_video_notes=False,
            can_send_voice_notes=False, can_send_polls=False, can_send_other_messages=False,
            can_add_web_page_previews=False,
        ),
        until_date=int(until) if until else None,
    )


async def _apply_unmute(bot, chat_id, user_id):
    chat = await bot.get_chat(chat_id)
    perms = chat.permissions or ChatPermissions(
        can_send_messages=True, can_send_audios=True, can_send_documents=True,
        can_send_photos=True, can_send_videos=True, can_send_video_notes=True,
        can_send_voice_notes=True, can_send_polls=True, can_send_other_messages=True,
        can_add_web_page_previews=True,
    )
    await bot.restrict_chat_member(chat_id, user_id, permissions=perms)


async def cmd_bind(message, bot, args, key):
    try:
        member = await bot.get_chat_member(message.chat.id, message.from_user.id)
    except TelegramBadRequest:
        await message.reply("⚠️ Не удалось проверить твой статус в чате.")
        return
    if member.status != "creator":
        await message.reply("⛔ Привязать чат может только его создатель.")
        return
    await database.bind_chat(message.chat.id)
    await database.set_rank(message.chat.id, message.from_user.id, 5)
    await message.reply("✅ Чат привязан! Тебе выдан ранг создателя (5).")


async def cmd_warn(message, bot, args, key):
    if not await utils.check_access(message, "warn", utils.DEFAULT_MIN_RANK["warn"]):
        return
    target = await utils.resolve_target(message, args)
    if not target:
        await message.reply("Ответь на сообщение пользователя или укажи @username, чтобы выдать варн.")
        return
    duration = utils.parse_duration(target.rest)
    reason = utils.strip_duration(target.rest) or "не указана"
    await database.add_warn(message.chat.id, target.user_id, reason, message.from_user.id, duration)
    count = len(await database.get_active_warns(message.chat.id, target.user_id))
    mention = utils.mention_html(target.user_id, target.name)
    if count >= AUTO_WARN_LIMIT:
        try:
            await _apply_mute(bot, message.chat.id, target.user_id, time.time() + AUTO_MUTE_SECONDS)
            await database.clear_warns(message.chat.id, target.user_id)
            await message.reply(
                f"⚠️ {mention} получил(а) варн ({html.escape(reason)}) и достиг(ла) лимита {AUTO_WARN_LIMIT}.\n"
                f"🔇 Автоматически замучен(а) на 24 часа, варны сброшены."
            )
        except (TelegramForbiddenError, TelegramBadRequest):
            await message.reply(f"⚠️ {mention} получил(а) {count}-й варн, но боту не хватает прав на автомут.")
    else:
        await message.reply(f"⚠️ {mention} получил(а) варн ({html.escape(reason)}). Варнов: {count}/{AUTO_WARN_LIMIT}.")


async def cmd_warns_list(message, bot, args, key):
    resolved = await utils.resolve_target(message, args)
    if resolved and resolved.user_id != message.from_user.id:
        if not await utils.check_access(message, "warns_list", utils.DEFAULT_MIN_RANK["warns_list"]):
            return
        target = resolved
    else:
        target = resolved or utils.Target(message.from_user.id, utils.display_name(message.from_user), "")
    active = await database.get_active_warns(message.chat.id, target.user_id)
    mention = utils.mention_html(target.user_id, target.name)
    is_self = target.user_id == message.from_user.id
    if not active:
        await message.reply("✅ У тебя нет активных варнов." if is_self else f"✅ У {mention} нет активных варнов.")
        return
    lines = [f"⚠️ Варны {mention} ({len(active)}/{AUTO_WARN_LIMIT}):"]
    lines += [f"• {html.escape(w['reason'] or 'без причины')}" for w in active]
    await message.reply("\n".join(lines))


async def cmd_warn_remove_one(message, bot, args, key):
    if not await utils.check_access(message, "warn_remove_one", utils.DEFAULT_MIN_RANK["warn_remove_one"]):
        return
    target = await utils.resolve_target(message, args)
    if not target:
        await message.reply("Ответь на сообщение пользователя или укажи @username.")
        return
    ok = await database.remove_one_warn(message.chat.id, target.user_id)
    mention = utils.mention_html(target.user_id, target.name)
    await message.reply(f"✅ Снят один варн у {mention}." if ok else f"У {mention} нет активных варнов.")


async def cmd_warn_clear(message, bot, args, key):
    if not await utils.check_access(message, "warn_clear", utils.DEFAULT_MIN_RANK["warn_clear"]):
        return
    target = await utils.resolve_target(message, args)
    if not target:
        await message.reply("Ответь на сообщение пользователя или укажи @username.")
        return
    await database.clear_warns(message.chat.id, target.user_id)
    await message.reply(f"✅ Все варны {utils.mention_html(target.user_id, target.name)} сняты.")


async def cmd_mute(message, bot, args, key):
    if not await utils.check_access(message, "mute", utils.DEFAULT_MIN_RANK["mute"]):
        return
    target = await utils.resolve_target(message, args)
    if not target:
        await message.reply("Ответь на сообщение пользователя или укажи @username, чтобы замутить.")
        return
    duration = utils.parse_duration(target.rest)
    until = time.time() + duration if duration else None
    await _apply_mute(bot, message.chat.id, target.user_id, until)
    mention = utils.mention_html(target.user_id, target.name)
    if duration:
        await message.reply(f"🔇 {mention} замучен(а) на {utils.format_duration(duration)}.")
    else:
        await message.reply(f"🔇 {mention} замучен(а) навсегда.")


async def cmd_unmute(message, bot, args, key):
    if not await utils.check_access(message, "unmute", utils.DEFAULT_MIN_RANK["unmute"]):
        return
    target = await utils.resolve_target(message, args)
    if not target:
        await message.reply("Ответь на сообщение пользователя или укажи @username.")
        return
    await _apply_unmute(bot, message.chat.id, target.user_id)
    await message.reply(f"🔊 {utils.mention_html(target.user_id, target.name)} размучен(а).")


async def cmd_ban(message, bot, args, key):
    if not await utils.check_access(message, "ban", utils.DEFAULT_MIN_RANK["ban"]):
        return
    target = await utils.resolve_target(message, args)
    if not target:
        await message.reply("Ответь на сообщение пользователя или укажи @username, чтобы забанить.")
        return
    duration = utils.parse_duration(target.rest)
    until = int(time.time() + duration) if duration else None
    await bot.ban_chat_member(message.chat.id, target.user_id, until_date=until)
    mention = utils.mention_html(target.user_id, target.name)
    if duration:
        await message.reply(f"🚫 {mention} забанен(а) на {utils.format_duration(duration)}.")
    else:
        await message.reply(f"🚫 {mention} забанен(а) навсегда.")


async def cmd_unban(message, bot, args, key):
    if not await utils.check_access(message, "unban", utils.DEFAULT_MIN_RANK["unban"]):
        return
    target = await utils.resolve_target(message, args)
    if not target:
        await message.reply("Укажи @username или ID пользователя для разбана.")
        return
    await bot.unban_chat_member(message.chat.id, target.user_id, only_if_banned=True)
    await message.reply(f"✅ {utils.mention_html(target.user_id, target.name)} разбанен(а).")


async def cmd_kick(message, bot, args, key):
    if not await utils.check_access(message, "kick", utils.DEFAULT_MIN_RANK["kick"]):
        return
    target = await utils.resolve_target(message, args)
    if not target:
        await message.reply("Ответь на сообщение пользователя или укажи @username, чтобы кикнуть.")
        return
    await bot.ban_chat_member(message.chat.id, target.user_id)
    await bot.unban_chat_member(message.chat.id, target.user_id, only_if_banned=True)
    await message.reply(f"👢 {utils.mention_html(target.user_id, target.name)} исключён(а) из чата.")


async def cmd_antilink(message, bot, args, key):
    enable = key == "antilink_on"
    if not await utils.check_access(message, key, utils.DEFAULT_MIN_RANK[key]):
        return
    await database.set_antilink(message.chat.id, enable)
    await message.reply("🔗 Антиссылка включена для участников с рангом 0." if enable else "🔗 Антиссылка выключена.")


async def _set_rank_relative(message, args, key, delta):
    if not await utils.check_access(message, key, utils.DEFAULT_MIN_RANK[key]):
        return
    target = await utils.resolve_target(message, args)
    if not target:
        await message.reply("Ответь на сообщение пользователя или укажи @username.")
        return
    actor_rank = await database.get_rank(message.chat.id, message.from_user.id)
    target_rank = await database.get_rank(message.chat.id, target.user_id)
    new_rank = max(0, min(5, target_rank + delta))
    if new_rank >= actor_rank:
        await message.reply("⛔ Нельзя выдать ранг выше или равный своему.")
        return
    await database.set_rank(message.chat.id, target.user_id, new_rank)
    await message.reply(
        f"✅ {utils.mention_html(target.user_id, target.name)} теперь ранг {new_rank} ({utils.RANK_LABELS[new_rank]})."
    )


async def cmd_rank_up(message, bot, args, key):
    await _set_rank_relative(message, args, "rank_up", 1)


async def cmd_rank_down(message, bot, args, key):
    await _set_rank_relative(message, args, "rank_down", -1)


async def _set_rank_absolute(message, args, key, rank):
    if not await utils.check_access(message, key, utils.DEFAULT_MIN_RANK[key]):
        return
    target = await utils.resolve_target(message, args)
    if not target:
        await message.reply("Ответь на сообщение пользователя или укажи @username.")
        return
    actor_rank = await database.get_rank(message.chat.id, message.from_user.id)
    if rank >= actor_rank:
        await message.reply("⛔ Нельзя выдать ранг выше или равный своему.")
        return
    await database.set_rank(message.chat.id, target.user_id, rank)
    mention = utils.mention_html(target.user_id, target.name)
    if rank == 0:
        await message.reply(f"✅ С {mention} снят ранг.")
    else:
        await message.reply(f"✅ {mention} назначен ранг {rank} ({utils.RANK_LABELS[rank]}).")


async def cmd_rank_set_0(message, bot, args, key):
    await _set_rank_absolute(message, args, "rank_set_0", 0)


async def cmd_rank_set_1(message, bot, args, key):
    await _set_rank_absolute(message, args, "rank_set_1", 1)


async def cmd_rank_set_2(message, bot, args, key):
    await _set_rank_absolute(message, args, "rank_set_2", 2)


async def cmd_rank_set_3(message, bot, args, key):
    await _set_rank_absolute(message, args, "rank_set_3", 3)


async def cmd_rank_set_4(message, bot, args, key):
    await _set_rank_absolute(message, args, "rank_set_4", 4)


async def cmd_admin_list(message, bot, args, key):
    if not await utils.check_access(message, "admin_list", utils.DEFAULT_MIN_RANK["admin_list"]):
        return
    admins = await database.get_admins(message.chat.id)
    if not admins:
        await message.reply("В этом чате пока нет назначенных админов.")
        return
    lines = ["👮 Админы чата:"]
    for row in admins:
        name = row["full_name"] or (f"@{row['username']}" if row["username"] else str(row["user_id"]))
        lines.append(
            f"• {utils.mention_html(row['user_id'], name)} — ранг {row['rank']} ({utils.RANK_LABELS[row['rank']]})"
        )
    await message.reply("\n".join(lines))


async def cmd_config_rank(message, bot, args, key):
    if not await utils.check_access(message, "config_rank", utils.DEFAULT_MIN_RANK["config_rank"]):
        return
    parts = args.rsplit(maxsplit=1)
    if len(parts) != 2 or not parts[1].isdigit():
        await message.reply("Использование: ! дк {команда} {ранг от 0 до 5}")
        return
    command_word, rank_str = parts[0].strip().lower(), parts[1]
    target_key = utils.ALL_COMMANDS.get(command_word)
    if not target_key:
        await message.reply(f"Неизвестная команда: {html.escape(command_word)}")
        return
    rank = int(rank_str)
    if not (0 <= rank <= 5):
        await message.reply("Ранг должен быть от 0 до 5.")
        return
    await database.set_command_min_rank(message.chat.id, target_key, rank)
    await message.reply(f"✅ Минимальный ранг для «{html.escape(command_word)}» установлен: {rank}.")


_HANDLERS = {
    "bind": cmd_bind,
    "warn": cmd_warn,
    "warns_list": cmd_warns_list,
    "warn_remove_one": cmd_warn_remove_one,
    "warn_clear": cmd_warn_clear,
    "mute": cmd_mute,
    "unmute": cmd_unmute,
    "ban": cmd_ban,
    "unban": cmd_unban,
    "kick": cmd_kick,
    "antilink_on": cmd_antilink,
    "antilink_off": cmd_antilink,
    "rank_up": cmd_rank_up,
    "rank_down": cmd_rank_down,
    "rank_set_0": cmd_rank_set_0,
    "rank_set_1": cmd_rank_set_1,
    "rank_set_2": cmd_rank_set_2,
    "rank_set_3": cmd_rank_set_3,
    "rank_set_4": cmd_rank_set_4,
    "admin_list": cmd_admin_list,
    "config_rank": cmd_config_rank,
}


@router.message(utils.CommandTextFilter(utils.MODERATION_COMMANDS))
async def handle_moderation(message: Message, bot: Bot, cmd_key: str, cmd_args: str):
    handler = _HANDLERS.get(cmd_key)
    if not handler:
        return
    try:
        await handler(message, bot, cmd_args, cmd_key)
    except TelegramForbiddenError:
        await message.reply("⚠️ Боту не хватает прав администратора в этом чате.")
    except TelegramBadRequest as e:
        await message.reply(f"⚠️ Не удалось выполнить действие: {html.escape(str(e))}")
