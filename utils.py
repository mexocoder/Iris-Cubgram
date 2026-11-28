import html
import re
from dataclasses import dataclass

from aiogram import BaseMiddleware
from aiogram.filters import BaseFilter
from aiogram.types import Message

import database

PREFIXES = ("!", ".", "/")
WORD_PREFIX = "ирис"

DURATION_RE = re.compile(r"(\d+)\s*([мчд])", re.IGNORECASE)
UNIT_SECONDS = {"м": 60, "ч": 3600, "д": 86400}

LINK_RE = re.compile(r"(https?://|t\.me/|www\.)", re.IGNORECASE)

RANK_LABELS = {
    0: "участник",
    1: "модератор I",
    2: "модератор II",
    3: "модератор III",
    4: "модератор IV",
    5: "создатель",
}


def strip_prefix(text):
    t = text.strip()
    low = t.lower()
    if low.startswith(WORD_PREFIX):
        rest = t[len(WORD_PREFIX):]
        if rest == "" or rest[0].isspace():
            return rest.strip()
    if t and t[0] in PREFIXES:
        return t[1:].strip()
    return t


def parse_duration(text):
    if not text:
        return None
    matches = DURATION_RE.findall(text)
    if not matches:
        return None
    total = sum(int(amount) * UNIT_SECONDS[unit.lower()] for amount, unit in matches)
    return total or None


def strip_duration(text):
    return DURATION_RE.sub("", text, count=1).strip()


def format_duration(seconds):
    seconds = int(seconds)
    days, seconds = divmod(seconds, 86400)
    hours, seconds = divmod(seconds, 3600)
    minutes, _ = divmod(seconds, 60)
    parts = []
    if days:
        parts.append(f"{days}д")
    if hours:
        parts.append(f"{hours}ч")
    if minutes:
        parts.append(f"{minutes}м")
    return " ".join(parts) or "менее минуты"


def mention_html(user_id, name):
    return f'<a href="tg://user?id={user_id}">{html.escape(name or str(user_id))}</a>'


def display_name(user):
    return user.full_name or (f"@{user.username}" if user.username else str(user.id))


@dataclass
class Target:
    user_id: int
    name: str
    rest: str


async def resolve_target(message, args):
    chat_id = message.chat.id
    if message.reply_to_message and message.reply_to_message.from_user:
        u = message.reply_to_message.from_user
        return Target(u.id, display_name(u), args.strip())
    args = args.strip()
    if not args:
        return None
    parts = args.split(maxsplit=1)
    token = parts[0]
    rest = parts[1] if len(parts) > 1 else ""
    if token.startswith("@"):
        row = await database.find_user_by_username(chat_id, token)
        if not row:
            return None
        name = row["full_name"] or f"@{row['username']}"
        return Target(row["user_id"], name, rest)
    if token.isdigit():
        uid = int(token)
        row = await database.get_user(chat_id, uid)
        name = (row["full_name"] or row["username"]) if row else str(uid)
        return Target(uid, name, rest)
    return None


class CommandTextFilter(BaseFilter):
    def __init__(self, commands):
        self.commands = sorted(commands.items(), key=lambda kv: -len(kv[0]))

    def _match(self, text):
        low = text.lower()
        for phrase, key in self.commands:
            if low == phrase or low.startswith(phrase + " "):
                return key, text[len(phrase):].strip()
        return None

    async def __call__(self, message: Message):
        if not message.text:
            return False
        raw = message.text.strip()
        hit = self._match(raw)
        if hit:
            return {"cmd_key": hit[0], "cmd_args": hit[1]}
        stripped = strip_prefix(raw)
        if stripped != raw:
            hit = self._match(stripped)
            if hit:
                return {"cmd_key": hit[0], "cmd_args": hit[1]}
        return False


async def check_access(message, command_key, default_rank):
    chat_id = message.chat.id
    user_id = message.from_user.id
    min_rank = await database.get_command_min_rank(chat_id, command_key, default_rank)
    actor_rank = await database.get_rank(chat_id, user_id)
    if actor_rank >= min_rank:
        return True
    await message.reply(f"⛔ Недостаточно прав. Нужен ранг {min_rank}, у тебя {actor_rank}.")
    return False


class CoreMiddleware(BaseMiddleware):
    async def __call__(self, handler, event, data):
        if event.chat.type not in ("group", "supergroup") or not event.from_user or not event.text:
            return await handler(event, data)
        chat_id = event.chat.id
        user = event.from_user
        if await database.get_antilink(chat_id):
            rank = await database.get_rank(chat_id, user.id)
            if rank == 0 and LINK_RE.search(event.text):
                try:
                    await event.delete()
                except Exception:
                    pass
                return
        await database.increment_messages(chat_id, user.id, user.username, user.full_name)
        return await handler(event, data)


MODERATION_COMMANDS = {
    "варн": "warn", "пред": "warn",
    "варны": "warns_list",
    "-варн": "warn_remove_one",
    "снять все варны": "warn_clear",
    "мут": "mute", "-мут": "unmute", "размут": "unmute",
    "бан": "ban", "разбан": "unban", "кик": "kick",
    "+антиссылка": "antilink_on", "-антиссылка": "antilink_off",
    "повысить": "rank_up", "понизить": "rank_down",
    "+модер": "rank_set_1", "!!модер": "rank_set_2",
    "!!!модер": "rank_set_3", "!!!!модер": "rank_set_4",
    "снять": "rank_set_0",
    "кто админ": "admin_list",
    "привязать": "bind",
    "дк": "config_rank",
}

ECONOMY_COMMANDS = {
    "кто я": "profile_me", "кто ты": "profile_you",
    "топ актив": "top_active",
    "баланс": "balance",
    "ежедневный бонус": "daily",
    "передать": "transfer",
}

RP_COMMANDS = {
    "обнять": "rp_hug", "поцеловать": "rp_kiss", "погладить": "rp_pat",
    "покормить": "rp_feed", "пнуть": "rp_kick_play", "ударить": "rp_hit",
    "укусить": "rp_bite", "пожать руку": "rp_handshake",
    "+рп": "rp_add", "-рп": "rp_remove", "рп список": "rp_list",
    "брак": "marriage_propose", "мой брак": "marriage_status", "развод": "marriage_divorce",
    "рандом": "random_num", "вероятность": "probability", "шипперим": "ship",
    "кто": "who_is",
}

ALL_COMMANDS = {**MODERATION_COMMANDS, **ECONOMY_COMMANDS, **RP_COMMANDS}

DEFAULT_MIN_RANK = {
    "warn": 1, "warns_list": 1, "warn_remove_one": 1, "warn_clear": 1,
    "mute": 2, "unmute": 2,
    "ban": 3, "unban": 3, "kick": 3,
    "antilink_on": 3, "antilink_off": 3,
    "rank_up": 4, "rank_down": 4,
    "rank_set_0": 4, "rank_set_1": 4, "rank_set_2": 4, "rank_set_3": 4, "rank_set_4": 4,
    "admin_list": 0, "config_rank": 5, "bind": 0,
    "profile_me": 0, "profile_you": 0, "top_active": 0, "balance": 0, "daily": 0, "transfer": 0,
    "rp_hug": 0, "rp_kiss": 0, "rp_pat": 0, "rp_feed": 0, "rp_kick_play": 0, "rp_hit": 0,
    "rp_bite": 0, "rp_handshake": 0,
    "rp_add": 1, "rp_remove": 1, "rp_list": 0,
    "marriage_propose": 0, "marriage_status": 0, "marriage_divorce": 0,
    "random_num": 0, "probability": 0, "ship": 0, "who_is": 0,
}
