from __future__ import annotations

from orthogonal.tts.russian import normalize_for_silero, number_to_words


def test_number_to_words_ru() -> None:
    assert number_to_words(0) == "ноль"
    assert number_to_words(11) == "одиннадцать"
    assert number_to_words(21) == "двадцать один"
    assert number_to_words(101) == "сто один"
    assert number_to_words(1000) == "одна тысяча"
    assert number_to_words(2026) == "две тысячи двадцать шесть"
    assert number_to_words(-5) == "минус пять"


def test_normalize_numbers_percent_currency_and_degrees() -> None:
    assert normalize_for_silero("Скидка 25%.") == "Скидка двадцать пять процентов."
    assert normalize_for_silero("Цена 1500 руб.") == "Цена одна тысяча пятьсот рублей"
    assert (
        normalize_for_silero("3,5% и -5°C") == "три целых пять десятых процента и минус пять градусов Цельсия"
    )
    assert normalize_for_silero("Это 100%") == "Это сто процентов"


def test_normalize_latin_words_acronyms_and_transliteration() -> None:
    assert normalize_for_silero("OpenCode и GitHub") == "ОпенКод и ГитХаб"
    assert normalize_for_silero("PDF, GPU, API") == "пи ди эф, джи пи ю, апи"
    assert normalize_for_silero("Hello world") == "Хелло ворлд"
    assert normalize_for_silero("Привет") == "Привет"
