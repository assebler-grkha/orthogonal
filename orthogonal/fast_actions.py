"""Deterministic fast desktop actions: no LLM round-trip for common commands."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus

from orthogonal.tools.windows import resolve_app


@dataclass(frozen=True)
class FastAction:
    tool: str
    args: dict[str, Any]
    reply: str


_SITE_ALIASES = {
    "youtube": "https://www.youtube.com",
    "ютуб": "https://www.youtube.com",
    "google": "https://www.google.com",
    "гугл": "https://www.google.com",
    "яндекс": "https://ya.ru",
    "yandex": "https://ya.ru",
    "github": "https://github.com",
    "гитхаб": "https://github.com",
    "вконтакте": "https://vk.com",
    "vk": "https://vk.com",
    "вк": "https://vk.com",
    "wikipedia": "https://ru.wikipedia.org",
    "википедия": "https://ru.wikipedia.org",
    "habr": "https://habr.com",
    "хабр": "https://habr.com",
    "ozon": "https://www.ozon.ru",
    "озон": "https://www.ozon.ru",
    "avito": "https://www.avito.ru",
    "авито": "https://www.avito.ru",
    "wildberries": "https://www.wildberries.ru",
    "вайлдберриз": "https://www.wildberries.ru",
    "kinopoisk": "https://www.kinopoisk.ru",
    "кинопоиск": "https://www.kinopoisk.ru",
    "twitch": "https://www.twitch.tv",
    "твич": "https://www.twitch.tv",
    "rutube": "https://rutube.ru",
    "рутуб": "https://rutube.ru",
    "chatgpt": "https://chatgpt.com",
    "браузер": "https://ya.ru",
    "gmail": "https://mail.google.com",
    "почта": "https://mail.yandex.ru",
    "яндекс почта": "https://mail.yandex.ru",
    "карты": "https://yandex.ru/maps",
    "переводчик": "https://translate.yandex.ru",
}
_FOLDER_ALIASES = {
    "загрузки": "Downloads",
    "downloads": "Downloads",
    "документы": "Documents",
    "documents": "Documents",
    "рабочий стол": "Desktop",
    "desktop": "Desktop",
    "картинки": "Pictures",
    "изображения": "Pictures",
    "pictures": "Pictures",
    "музыка": "Music",
    "music": "Music",
    "видео": "Videos",
    "videos": "Videos",
    "домашняя папка": "",
    "домашнюю папку": "",
    "домашняя": "",
    "home": "",
}
_OPEN_RE = re.compile(
    r"^(?:открой|открыть|open|запусти|launch|start|перейди на|переходи на|зайди на|go to)\s+(.+)$",
    re.IGNORECASE,
)
_TARGET_PREFIX_RE = re.compile(
    r"^(?:сайт|страниц[ау]|ссылк[ау]|окно|файл|папк[ау]|приложени[ея]|программ[ау])\s+",
    re.IGNORECASE,
)
_DOMAIN_RE = re.compile(
    r"^(?:www\.)?[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    r"(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+(?::\d+)?(?:/\S*)?$",
    re.IGNORECASE,
)
_VOLUME_UP_RE = re.compile(
    r"^(?:(?:сделай|поставь|давай|можешь)\s+)?(?:(?:чуть|немного|слегка)\s+)?"
    r"(?:громче|погромче|звук\s+(?:громче|погромче|выше|побольше)|"
    r"громкость\s+(?:выше|больше|плюс|вверх|погромче|побольше)|"
    r"(?:увеличь|увеличить|прибавь|прибавить|добавь|добавить|подними|поднять|заверни|завернуть)"
    r"\s+(?:громкость|звук)|volume\s+up|louder)"
    r"(?:\s+на\s+\d+\s*(?:%|процент(?:а|ов)?))?$"
)
_VOLUME_DOWN_RE = re.compile(
    r"^(?:(?:сделай|поставь|давай|можешь)\s+)?(?:(?:чуть|немного|слегка)\s+)?"
    r"(?:тише|потише|звук\s+(?:тише|потише|ниже|поменьше)|"
    r"громкость\s+(?:ниже|меньше|минус|вниз|потише|пониже|поменьше)|"
    r"(?:уменьши|уменьшить|убавь|убавить|сбавь|сбавить|снизь|снизить|понизь|понизить|"
    r"прикрути|прикрутить|убери|убрать)\s+(?:громкость|звук)|volume\s+down|quieter)"
    r"(?:\s+на\s+\d+\s*(?:%|процент(?:а|ов)?))?$"
)
_PLAY_RE = re.compile(r"^(?:плей|play|продолжи(?:\s+музыку)?|возобнови(?:\s+(?:музыку|воспроизведение))?)$")
_PLAY_MUSIC_RE = re.compile(r"^(?:включи|запусти)\s+музыку$")
_PAUSE_RE = re.compile(
    r"^pause$|^(?:поставь\s+)?(?:на\s+)?паузу?$|^пауза$|^play\s+pause$|"
    r"^(?:приостанови|выключи|останови)(?:\s+музыку)?$"
)
_NEXT_RE = re.compile(
    r"^(?:следующий|следующая|следующую)\s+(?:трек|песня|песню|композиция|композицию)$|"
    r"^переключи(?:\s+на)?\s+(?:следующий\s+)?(?:трек|песню|композицию)$|"
    r"^скип(?:нуть)?(?:\s+(?:трек|песню))?$|^next(?:\s+track)?$"
)
_PREV_RE = re.compile(
    r"^(?:предыдущий|предыдущая|предыдущую)\s+(?:трек|песня|песню|композиция|композицию)$|"
    r"^переключи(?:\s+на)?\s+(?:предыдущий\s+)?(?:трек|песню|композицию)$|"
    r"^верни(?:\s+(?:трек|песню))?$|^prev(?:ious)?(?:\s+track)?$"
)
_TIME_WORDS = {
    "один": 1,
    "одну": 1,
    "одна": 1,
    "два": 2,
    "две": 2,
    "три": 3,
    "четыре": 4,
    "пять": 5,
    "шесть": 6,
    "семь": 7,
    "восемь": 8,
    "девять": 9,
    "десять": 10,
    "пятнадцать": 15,
    "двадцать": 20,
    "тридцать": 30,
    "сорок": 40,
    "пятьдесят": 50,
    "шестьдесят": 60,
}
_DURATION_TOKEN_RE = re.compile(
    r"^(?:(\d+|один|одну|одна|два|две|три|четыре|пять|шесть|семь|восемь|девять|десять|"
    r"пятнадцать|двадцать|тридцать|сорок|пятьдесят|шестьдесят)\s*)?"
    r"(час(?:а|ов)?|ч|минут(?:а|ы|у)?|мин|секунд(?:а|ы|у)?|сек)\b[\s,]*"
)


def _clean_command(text: str, strip_trailing: bool = True) -> str:
    value = " ".join(text.strip().split())
    value = re.sub(r"^[!\s]+", "", value)
    for _ in range(2):
        value = re.sub(r"^(?:пожалуйста[,\s]+)", "", value, flags=re.IGNORECASE)
        value = re.sub(
            r"^(?:(?:эй|слушай)[,\s]+)?орто[,\s]+",
            "",
            value,
            flags=re.IGNORECASE,
        )
        value = re.sub(r"\s*пожалуйста[.!?,]*\s*$", "", value, flags=re.IGNORECASE)
    value = value.strip()
    if strip_trailing:
        value = re.sub(r"[.!?,;:]+$", "", value).strip()
    return value


def _volume_steps(lower: str) -> int:
    match = re.search(r"на\s+(\d+)\s*(%|процент)", lower)
    if match is None:
        return 5
    amount = int(match.group(1))
    is_percent = match.group(2).startswith(("%", "процент"))
    steps = round(amount / 2) if is_percent else amount
    return max(1, min(20, steps))


def _media_action(lower: str) -> FastAction | None:
    if _VOLUME_UP_RE.fullmatch(lower):
        return FastAction(
            "media_key", {"action": "volume_up", "steps": _volume_steps(lower)}, "Сделал громче"
        )
    if _VOLUME_DOWN_RE.fullmatch(lower):
        return FastAction(
            "media_key", {"action": "volume_down", "steps": _volume_steps(lower)}, "Сделал тише"
        )
    if re.fullmatch(
        r"(?:(?:выключи|отключи|убери)\s+(?:звук|громкость|звука))|заглуши|без звука|mute", lower
    ):
        return FastAction("media_key", {"action": "mute"}, "Выключил звук")
    if re.fullmatch(r"(?:(?:включи|верни|разглуши)\s+(?:звук|громкость))|unmute", lower):
        return FastAction("media_key", {"action": "mute"}, "Включил звук")
    if _PLAY_RE.fullmatch(lower) or _PLAY_MUSIC_RE.fullmatch(lower):
        return FastAction("media_key", {"action": "play_pause"}, "Включаю музыку")
    if _PAUSE_RE.fullmatch(lower):
        return FastAction("media_key", {"action": "play_pause"}, "Пауза")
    if _NEXT_RE.fullmatch(lower):
        return FastAction("media_key", {"action": "next"}, "Следующий трек")
    if _PREV_RE.fullmatch(lower):
        return FastAction("media_key", {"action": "prev"}, "Предыдущий трек")
    return None


def _plural_ru(value: int, one: str, few: str, many: str) -> str:
    tail = value % 10
    if tail == 1 and value % 100 != 11:
        return one
    if 2 <= tail <= 4 and not 12 <= value % 100 <= 14:
        return few
    return many


def _format_duration(seconds: int) -> str:
    parts: list[str] = []
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    if hours:
        parts.append(f"{hours} {_plural_ru(hours, 'час', 'часа', 'часов')}")
    if minutes:
        parts.append(f"{minutes} {_plural_ru(minutes, 'минута', 'минуты', 'минут')}")
    if secs or not parts:
        parts.append(f"{secs} {_plural_ru(secs, 'секунда', 'секунды', 'секунд')}")
    return " ".join(parts)


def _parse_duration(text: str) -> tuple[int, str] | None:
    rest = text.strip()
    total = 0
    while rest:
        if rest.startswith("полчаса"):
            total += 1800
            rest = rest[len("полчаса") :].lstrip(" ,:-")
            continue
        if rest.startswith("полминуты"):
            total += 30
            rest = rest[len("полминуты") :].lstrip(" ,:-")
            continue
        candidate = re.sub(r"^и\s+", "", rest)
        match = _DURATION_TOKEN_RE.match(candidate)
        if match is None:
            break
        raw_amount, unit = match.groups()
        if raw_amount is None:
            amount = 1
        elif raw_amount.isdigit():
            amount = int(raw_amount)
        else:
            amount = _TIME_WORDS[raw_amount]
        if unit.startswith("час") or unit == "ч":
            total += amount * 3600
        elif unit.startswith("минут") or unit == "мин":
            total += amount * 60
        else:
            total += amount
        rest = candidate[match.end() :].lstrip(" ,:-")
    if total <= 0:
        return None
    return total, rest.strip(" ,:-")


def _absolute_reminder(
    day_word: str | None, hour: int, minute: int, message: str, now: datetime
) -> FastAction | None:
    if not 0 <= hour <= 23 or not 0 <= minute <= 59:
        return None
    target = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if day_word == "завтра":
        target += timedelta(days=1)
    elif day_word == "сегодня":
        if target <= now:
            return None
    elif target <= now:
        target += timedelta(days=1)
    seconds = max(0, int((target - now).total_seconds()))
    label = f"{hour:02d}:{minute:02d}"
    if day_word == "завтра":
        label = f"завтра в {label}"
    else:
        label = f"в {label}"
    reply = f"Напомню {label}: {message}" if message else f"Напомню {label}"
    return FastAction("reminder", {"seconds": seconds, "message": message or "Напоминание"}, reply)


def _reminder_action(lower: str) -> FastAction | None:
    now = datetime.now()
    timer = re.fullmatch(r"(?:поставь\s+|заведи\s+|включи\s+)?таймер\s+на\s+(.+)", lower)
    if timer is not None:
        parsed = _parse_duration(timer.group(1))
        if parsed is None:
            return None
        seconds, _rest = parsed
        duration = _format_duration(seconds)
        return FastAction(
            "reminder",
            {"seconds": seconds, "message": "Таймер сработал", "label": f"Таймер на {duration}"},
            f"Поставил таймер на {duration}",
        )
    relative = re.fullmatch(r"(?:напомни|напоминание)\s+через\s+(.+)", lower)
    if relative is not None:
        parsed = _parse_duration(relative.group(1))
        if parsed is None:
            return None
        seconds, message = parsed
        duration = _format_duration(seconds)
        reply = f"Напомню через {duration}" + (f": {message}" if message else "")
        return FastAction(
            "reminder",
            {"seconds": seconds, "message": message or "Напоминание", "label": message or "Напоминание"},
            reply,
        )
    absolute = re.fullmatch(
        r"(?:напомни|напоминание)\s+(?:(сегодня|завтра)\s+)?в\s+(\d{1,2})(?::(\d{2})|\s+час(?:ов|а)?\s+(\d{1,2})\s+минут[а-я]*)\s*(.*)",
        lower,
    )
    if absolute is not None:
        day_word = absolute.group(1)
        hour = int(absolute.group(2))
        minute_text = absolute.group(3) or absolute.group(4) or "0"
        return _absolute_reminder(day_word, hour, int(minute_text), absolute.group(5).strip(), now)
    return None


def _search_action(lower: str) -> FastAction | None:
    patterns = (
        r"(?:найди|поищи|поискать|загугли|погугли)\s+(.+?)\s+в\s+(?:интернете|гугле|яндексе|сети)",
        r"(?:найди|поищи|поискать|загугли|погугли)\s+в\s+(?:интернете|гугле|яндексе|сети)\s+(.+)",
        r"(?:загугли|погугли)\s+(.+)",
    )
    for pattern in patterns:
        match = re.fullmatch(pattern, lower)
        if match is not None:
            query = match.group(1).strip()
            if not query:
                return None
            # AGENT:HARDCODE [fast_actions]: Russian web search uses Yandex by default.
            url = f"https://ya.ru/search/?text={quote_plus(query)}"
            return FastAction("open_url", {"url": url}, "Ищу в интернете")
    return None


def _misc_action(lower: str) -> FastAction | None:
    if re.fullmatch(
        r"(?:который\s+(?:сейчас\s+)?час|сколько\s+(?:сейчас\s+)?времени|"
        r"(?:скажи|подскажи)\s+(?:сейчас\s+)?время|текущее\s+время|время\s+сейчас)",
        lower,
    ):
        return FastAction("time_date", {"kind": "time"}, "")
    if re.fullmatch(
        r"(?:какое\s+(?:сегодня\s+)?число|какая\s+(?:сегодня\s+)?дата|"
        r"какой\s+(?:сегодня\s+)?день(?:\s+недели)?|(?:скажи|подскажи)\s+(?:сегодняшнюю\s+)?дату|"
        r"сегодняшняя\s+дата)",
        lower,
    ):
        return FastAction("time_date", {"kind": "date"}, "")
    if re.fullmatch(r"(?:сверни|свернуть)(?:\s+окно)?", lower):
        return FastAction("window_control", {"action": "minimize"}, "Свернул окно")
    if re.fullmatch(r"(?:разверни|развернуть|максимизируй|максимизировать)(?:\s+окно)?", lower):
        return FastAction("window_control", {"action": "maximize"}, "Развернул окно")
    if re.fullmatch(r"(?:восстанови|восстановить)(?:\s+окно)?", lower):
        return FastAction("window_control", {"action": "restore"}, "Восстановил окно")
    if re.fullmatch(r"(?:переключи|переключить)(?:\s+окно)?|(?:следующее|другое)\s+окно|alt\s*tab", lower):
        return FastAction("window_control", {"action": "switch"}, "Переключил окно")
    if re.fullmatch(r"(?:покажи|показать)\s+рабочий\s+стол|сверни\s+все(?:\s+окна)?|рабочий\s+стол", lower):
        return FastAction("window_control", {"action": "show_desktop"}, "Показал рабочий стол")
    if re.fullmatch(r"(?:закрой|закрыть)(?:\s+(?:активное\s+)?окно)?|закрой\s+окно", lower):
        return FastAction("window_close", {}, "Закрыл окно")
    if re.fullmatch(
        r"(?:заблокируй|заблокировать|блокируй)(?:\s+(?:экран|компьютер|систему|пк))?|блокировка\s+экрана",
        lower,
    ):
        return FastAction("lock_screen", {}, "Блокирую экран")
    if re.fullmatch(
        r"(?:сделай\s+|сними\s+)?(?:скриншот|снимок\s+экрана)(?:\s+экрана)?|сфотографируй\s+экран",
        lower,
    ):
        return FastAction("screenshot", {}, "Сделал скриншот")
    if re.fullmatch(
        r"(?:прочитай|скажи|покажи|озвучь|что\s+в)\s+буфер(?:е)?(?:\s+обмена)?|"
        r"прочитай\s+буфер\s+обмена",
        lower,
    ):
        return FastAction("clipboard_get", {}, "")
    if re.fullmatch(r"(?:очисти|очистить|сотри|стереть)\s+буфер(?:\s+обмена)?", lower):
        return FastAction("clipboard_clear", {}, "Очистил буфер обмена")
    return None


def _open_action(command: str) -> FastAction | None:
    match = _OPEN_RE.fullmatch(command)
    if match is None:
        return None
    target_original = match.group(1).strip()
    target = _TARGET_PREFIX_RE.sub("", target_original).strip()
    target_lower = target.casefold().replace("ё", "е")
    if target.startswith(("http://", "https://")):
        return FastAction("open_url", {"url": target}, "Открыл сайт")
    if _DOMAIN_RE.fullmatch(target):
        # AGENT:HARDCODE [fast_actions]: bare user domain gets standard HTTPS scheme.
        url = f"https://{target}"
        return FastAction("open_url", {"url": url}, f"Открыл {target}")
    site = _SITE_ALIASES.get(target_lower)
    if site is not None:
        return FastAction("open_url", {"url": site}, "Открыл сайт")
    folder = _FOLDER_ALIASES.get(target_lower)
    if folder is not None:
        path = Path.home() / folder if folder else Path.home()
        return FastAction("open_path", {"path": str(path)}, "Открыл папку")
    path = Path(target).expanduser()
    if path.exists():
        return FastAction("open_path", {"path": str(path)}, "Открыл")
    if resolve_app(target) is not None:
        return FastAction("open_app", {"name": target}, f"Открыл {target_lower}")
    return None


def parse_fast_action(text: str) -> FastAction | None:
    command = _clean_command(text)
    if not command:
        return None
    raw_command = _clean_command(text, strip_trailing=False)
    lower = command.casefold().replace("ё", "е")
    media = _media_action(lower)
    if media is not None:
        return media
    for parser in (_reminder_action, _misc_action, _search_action):
        action = parser(lower)
        if action is not None:
            return action
    opened = _open_action(command)
    if opened is not None:
        return opened
    typed = re.match(r"^(?:вставь|напечатай|введи)\s+(?:текст\s+)?(.+)$", raw_command, flags=re.IGNORECASE)
    if typed is not None:
        return FastAction("type_text", {"text": typed.group(1).strip()}, "Вставил текст")
    return None


__all__ = ["FastAction", "parse_fast_action"]
