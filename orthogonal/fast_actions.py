"""Deterministic fast desktop actions: no LLM round-trip for common commands."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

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
}
_FOLDER_ALIASES = {
    "загрузки": "Downloads",
    "downloads": "Downloads",
    "документы": "Documents",
    "documents": "Documents",
    "рабочий стол": "Desktop",
    "desktop": "Desktop",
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
    opened = _open_action(command)
    if opened is not None:
        return opened
    typed = re.match(r"^(?:вставь|напечатай|введи)\s+(?:текст\s+)?(.+)$", raw_command, flags=re.IGNORECASE)
    if typed is not None:
        return FastAction("type_text", {"text": typed.group(1).strip()}, "Вставил текст")
    return None


__all__ = ["FastAction", "parse_fast_action"]
