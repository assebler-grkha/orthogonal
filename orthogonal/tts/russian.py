"""Turn digits, symbols and Latin words into speakable Russian for Silero TTS."""

from __future__ import annotations

import re

_UNITS_M = ("ноль", "один", "два", "три", "четыре", "пять", "шесть", "семь", "восемь", "девять")
_UNITS_F = ("ноль", "одна", "две", "три", "четыре", "пять", "шесть", "семь", "восемь", "девять")
_TEENS = (
    "десять",
    "одиннадцать",
    "двенадцать",
    "тринадцать",
    "четырнадцать",
    "пятнадцать",
    "шестнадцать",
    "семнадцать",
    "восемнадцать",
    "девятнадцать",
)
_TENS = (
    "",
    "",
    "двадцать",
    "тридцать",
    "сорок",
    "пятьдесят",
    "шестьдесят",
    "семьдесят",
    "восемьдесят",
    "девяносто",
)
_HUNDREDS = (
    "",
    "сто",
    "двести",
    "триста",
    "четыреста",
    "пятьсот",
    "шестьсот",
    "семьсот",
    "восемьсот",
    "девятьсот",
)
_SCALES = (
    (1_000_000_000, ("миллиард", "миллиарда", "миллиардов"), False),
    (1_000_000, ("миллион", "миллиона", "миллионов"), False),
    (1000, ("тысяча", "тысячи", "тысяч"), True),
)
_PERCENT = ("процент", "процента", "процентов")
_RUBLES = ("рубль", "рубля", "рублей")
_DOLLARS = ("доллар", "доллара", "долларов")
_EUROS = ("евро", "евро", "евро")
_FRACTION_WORDS = {
    1: ("десятая", "десятых"),
    2: ("сотая", "сотых"),
    3: ("тысячная", "тысячных"),
}
_LATIN_WORDS = {
    "opencode": "ОпенКод",
    "open code": "ОпенКод",
    "github": "ГитХаб",
    "youtube": "Ютуб",
    "google": "Гугл",
    "yandex": "Яндекс",
    "python": "Питон",
    "windows": "Виндовс",
    "linux": "Линукс",
    "rust": "Раст",
    "silero": "Сильеро",
    "deskdive": "Деск Драйв",
    "openai": "Опен Эй Ай",
    "chatgpt": "Чат Джи Пи Ти",
    "deepseek": "ДипСик",
    "claude": "Клод",
    "telegram": "Телеграм",
    "discord": "Дискорд",
    "chrome": "Хром",
    "nvidia": "Энвидиа",
    "geforce": "Джи Форс",
    "excel": "Эксель",
    "word": "Ворд",
    "pdf": "пи ди эф",
    "api": "апи",
    "url": "урл",
    "http": "эйч ти ти пи",
    "https": "эйч ти ти пи эс",
    "html": "аш ти эм эл",
    "css": "си эс эс",
    "json": "джейсон",
    "xml": "икс эм эл",
    "sql": "эс кью эл",
    "gpu": "джи пи ю",
    "cpu": "си пи ю",
    "ai": "эй ай",
    "tts": "ти ти эс",
    "stt": "эс ти ти",
    "mcp": "эм си пи",
    "usb": "ю эс би",
    "wifi": "вай фай",
    "wi-fi": "вай фай",
    "email": "имейл",
    "e-mail": "имейл",
    "ok": "окей",
    "id": "ай ди",
    "ip": "ай пи",
    "dns": "дэ эн эс",
    "ssd": "эс эс ди",
    "hdd": "эйч ди ди",
}
_LATIN_LETTERS = (
    "эй",
    "би",
    "си",
    "ди",
    "и",
    "эф",
    "джи",
    "эйч",
    "ай",
    "джей",
    "кей",
    "эл",
    "эм",
    "эн",
    "оу",
    "пи",
    "кью",
    "ар",
    "эс",
    "ти",
    "ю",
    "ви",
    "дабл ю",
    "экс",
    "уай",
    "зет",
)
_LATIN_RE = re.compile(r"[A-Za-z]+(?:['’\-][A-Za-z]+)*")
_NUMBER_RE = re.compile(r"[-+]?\d+(?:[.,]\d+)?")
_PERCENT_RE = re.compile(r"(-?\d+(?:[.,]\d+)?)\s*%")
_RUBLES_RE = re.compile(r"(-?\d+(?:[.,]\d+)?)\s*(?:₽|руб\.?|rub\b)", re.IGNORECASE)
_DOLLARS_RE = re.compile(r"\$\s*(-?\d+(?:[.,]\d+)?)|(-?\d+(?:[.,]\d+)?)\s*\$")
_EUROS_RE = re.compile(r"€\s*(-?\d+(?:[.,]\d+)?)|(-?\d+(?:[.,]\d+)?)\s*€")
_DEGREES_RE = re.compile(r"(-?\d+(?:[.,]\d+)?)\s*(?:°\s*C|℃)", re.IGNORECASE)
_DEGREE_RE = re.compile(r"(-?\d+(?:[.,]\d+)?)\s*°")
_SYMBOLS = {
    "№": " номер ",
    "&": " и ",
    "+": " плюс ",
    "=": " равно ",
    "±": " плюс-минус ",
    "→": " стрелка ",
    "←": " стрелка ",
    "°": " градусов ",
    "₽": " рублей ",
    "$": " долларов ",
    "€": " евро ",
    "@": " собака ",
    "#": " решетка ",
    "×": " на ",
    "÷": " делить на ",
    "%": " процентов ",
}
_CYRILLIC_FEMININE_AFTER = re.compile(
    r"^\s*(?:минут|секунд|недел|штук|страниц|книг|комнат|машин|песен|задач|ошибок|копе|тысяч|сотен|доллар?)"
)
_TRANSLIT_PAIRS = (
    ("shch", "щ"),
    ("sch", "щ"),
    ("sh", "ш"),
    ("ch", "ч"),
    ("zh", "ж"),
    ("ph", "ф"),
    ("th", "т"),
    ("ck", "к"),
    ("qu", "кв"),
    ("oo", "у"),
    ("ee", "и"),
    ("ea", "и"),
    ("ai", "эй"),
    ("ay", "эй"),
    ("ey", "ей"),
    ("oy", "ой"),
    ("oi", "ой"),
    ("ou", "ау"),
    ("ow", "оу"),
    ("aw", "о"),
    ("ew", "ью"),
)
_TRANSLIT_SINGLE = {
    "a": "а",
    "b": "б",
    "c": "к",
    "d": "д",
    "e": "е",
    "f": "ф",
    "g": "г",
    "h": "х",
    "i": "и",
    "j": "дж",
    "k": "к",
    "l": "л",
    "m": "м",
    "n": "н",
    "o": "о",
    "p": "п",
    "q": "к",
    "r": "р",
    "s": "с",
    "t": "т",
    "u": "у",
    "v": "в",
    "w": "в",
    "x": "кс",
    "y": "и",
    "z": "з",
}


def _plural(value: int, forms: tuple[str, str, str]) -> str:
    tail = abs(value) % 100
    if 11 <= tail <= 14:
        return forms[2]
    last = tail % 10
    if last == 1:
        return forms[0]
    if 2 <= last <= 4:
        return forms[1]
    return forms[2]


def _triplet(value: int, feminine: bool) -> list[str]:
    words: list[str] = []
    hundreds, rest = divmod(value, 100)
    if hundreds:
        words.append(_HUNDREDS[hundreds])
    if 10 <= rest <= 19:
        words.append(_TEENS[rest - 10])
        return words
    tens, units = divmod(rest, 10)
    if tens:
        words.append(_TENS[tens])
    if units:
        words.append((_UNITS_F if feminine else _UNITS_M)[units])
    return words


def number_to_words(value: int, feminine: bool = False) -> str:
    if value == 0:
        return "ноль"
    sign = "минус " if value < 0 else ""
    rest = abs(value)
    words: list[str] = []
    for scale, forms, scale_feminine in _SCALES:
        group, rest = divmod(rest, scale)
        if group:
            words.extend(_triplet(group, scale_feminine))
            words.append(_plural(group, forms))
    if rest:
        words.extend(_triplet(rest, feminine))
    return sign + " ".join(word for word in words if word)


def _number_phrase(raw: str, feminine: bool = False, noun_forms: tuple[str, str, str] | None = None) -> str:
    value = raw.strip().replace(",", ".")
    negative = value.startswith("-")
    if value[:1] in "+-":
        value = value[1:]
    whole, _, fraction = value.partition(".")
    whole_number = int(whole or "0")
    if fraction:
        fraction = fraction.rstrip("0") or "0"
        fraction_number = int(fraction)
        whole_words = number_to_words(whole_number, feminine=True)
        whole_noun = _plural(whole_number, ("целая", "целых", "целых"))
        fraction_words = number_to_words(fraction_number, feminine=True)
        digits = min(len(fraction), 3)
        one, many = _FRACTION_WORDS[digits]
        fraction_noun = one if fraction_number % 10 == 1 and fraction_number % 100 != 11 else many
        phrase = f"{whole_words} {whole_noun} {fraction_words} {fraction_noun}"
        if negative:
            phrase = f"минус {phrase}"
        if noun_forms is not None:
            phrase = f"{phrase} {noun_forms[1]}"
        return phrase
    phrase = number_to_words(whole_number, feminine=feminine)
    if negative:
        phrase = f"минус {phrase}"
    if noun_forms is not None:
        phrase = f"{phrase} {_plural(whole_number, noun_forms)}"
    return phrase


def _transliterate_word(word: str) -> str:
    lowered = word.casefold()
    known = _LATIN_WORDS.get(lowered)
    if known is not None:
        return known
    if len(word) >= 2 and word.isupper() and not word.isdigit():
        return " ".join(_LATIN_LETTERS[ord(char) - ord("A")] for char in word)
    source = lowered.replace("-", " ")
    result: list[str] = []
    index = 0
    while index < len(source):
        if source[index] == " ":
            result.append(" ")
            index += 1
            continue
        for pair, replacement in _TRANSLIT_PAIRS:
            if source.startswith(pair, index):
                result.append(replacement)
                index += len(pair)
                break
        else:
            char = source[index]
            result.append(_TRANSLIT_SINGLE.get(char, char))
            index += 1
    return "".join(result)


def _latin_to_cyrillic(match: re.Match[str]) -> str:
    word = match.group(0)
    result = _transliterate_word(word)
    if (
        word[:1].isupper()
        and result[:1].islower()
        and not word.isupper()
        and word.casefold() not in _LATIN_WORDS
    ):
        return result[:1].upper() + result[1:]
    return result


def _replace_currency(pattern: re.Pattern[str], text: str, forms: tuple[str, str, str]) -> str:
    def replace(match: re.Match[str]) -> str:
        raw = next(group for group in match.groups() if group is not None)
        return f" {_number_phrase(raw, noun_forms=forms)} "

    return pattern.sub(replace, text)


def normalize_for_silero(text: str) -> str:
    value = str(text or "").strip()
    if not value:
        return ""
    value = _replace_currency(_PERCENT_RE, value, _PERCENT)
    value = _replace_currency(_RUBLES_RE, value, _RUBLES)
    value = _replace_currency(_DOLLARS_RE, value, _DOLLARS)
    value = _replace_currency(_EUROS_RE, value, _EUROS)
    value = _replace_currency(_DEGREES_RE, value, ("градус Цельсия", "градуса Цельсия", "градусов Цельсия"))
    value = _replace_currency(_DEGREE_RE, value, ("градус", "градуса", "градусов"))

    def number_replace(match: re.Match[str]) -> str:
        following = value[match.end() : match.end() + 24]
        feminine = bool(_CYRILLIC_FEMININE_AFTER.match(following))
        return _number_phrase(match.group(0), feminine=feminine)

    value = _NUMBER_RE.sub(number_replace, value)
    for symbol, replacement in _SYMBOLS.items():
        value = value.replace(symbol, replacement)
    value = _LATIN_RE.sub(_latin_to_cyrillic, value)
    value = re.sub(r"[\"'«»„“”]+", " ", value)
    value = " ".join(value.split())
    return re.sub(r"\s+([.,!?;:])", r"\1", value)


__all__ = ["normalize_for_silero", "number_to_words"]
