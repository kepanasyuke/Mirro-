# -*- coding: utf-8 -*-
"""
Mirro Algorithms — 06 · Строки и текст (10 алгоритмов)
"""

import re
from collections import Counter


def reverse_string(s):
    """Переворот строки. Один return: str."""
    return str(s)[::-1]


def is_palindrome(s):
    t = re.sub(r"[^a-zа-яё0-9]", "", s.lower())
    return t == t[::-1]


def longest_common_prefix(strs):
    """Общий префикс строк. Один return: str."""
    prefix = ""
    if strs:
        prefix = strs[0]
        for s in strs[1:]:
            while not s.startswith(prefix) and prefix:
                prefix = prefix[:-1]
    return prefix


def levenshtein(a, b):
    """Расстояние Левенштейна (минимум вставок/удалений/замен).
    Один return: int."""
    a, b = str(a), str(b)
    dp = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        prev = dp[0]
        dp[0] = i
        for j, cb in enumerate(b, 1):
            cur = dp[j]
            cost = 0 if ca == cb else 1
            dp[j] = min(dp[j] + 1, dp[j - 1] + 1, prev + cost)
            prev = cur
    return dp[-1]


def anagram(a, b):
    """Анаграммы ли? Пробелы и регистр игнорируются. Один return: bool."""
    return Counter(str(a).replace(" ", "").lower()) == Counter(str(b).replace(" ", "").lower())


def atbash(s):
    """Шифр Атбаш (a→z, b→y...)."""
    ru_lower = "абвгдеёжзийклмнопрстуфхцчшщъыьэюя"
    ru_rev = ru_lower[::-1]
    en_lower = "abcdefghijklmnopqrstuvwxyz"
    en_rev = en_lower[::-1]
    out = []
    for ch in s:
        if ch.islower() and ch in ru_lower:
            out.append(ru_rev[ru_lower.index(ch)])
        elif ch.islower() and ch in en_lower:
            out.append(en_rev[en_lower.index(ch)])
        elif ch.isupper() and ch.lower() in ru_lower:
            out.append(ru_rev[ru_lower.index(ch.lower())].upper())
        elif ch.isupper() and ch.lower() in en_lower:
            out.append(en_rev[en_lower.index(ch.lower())].upper())
        else:
            out.append(ch)
    return "".join(out)


def caesar(s, shift=3):
    try:
        s = str(s or "")
        shift = int(shift) % 26 if not isinstance(shift, bool) else 0
    except Exception:
        s, shift = "", 0
    out = []
    for ch in s:
        if ch.islower() and "а" <= ch <= "я":
            out.append(chr((ord(ch) - ord("а") + shift) % 32 + ord("а")))
        elif ch.isupper() and "А" <= ch <= "Я":
            out.append(chr((ord(ch) - ord("А") + shift) % 32 + ord("А")))
        elif ch.islower() and "a" <= ch <= "z":
            out.append(chr((ord(ch) - ord("a") + shift) % 26 + ord("a")))
        elif ch.isupper() and "A" <= ch <= "Z":
            out.append(chr((ord(ch) - ord("A") + shift) % 26 + ord("A")))
        else:
            out.append(ch)
    return "".join(out)


def substring_kmp(text, pattern):
    """Поиск подстроки алгоритмом Кнута-Морриса-Пратта. Один return: int."""
    found_at = 0
    if pattern:
        pi = _prefix_function(pattern)
        j = 0
        found_at = -1
        for i, ch in enumerate(text):
            while j > 0 and ch != pattern[j]:
                j = pi[j - 1]
            if ch == pattern[j]:
                j += 1
            if j == len(pattern):
                found_at = i - j + 1
                break
    return found_at


def _prefix_function(pattern):
    """Префикс-функция для KMP. Один return: list."""
    pi = [0] * len(pattern)
    for i in range(1, len(pattern)):
        j = pi[i - 1]
        while j > 0 and pattern[i] != pattern[j]:
            j = pi[j - 1]
        if pattern[i] == pattern[j]:
            j += 1
        pi[i] = j
    return pi


def word_count(text):
    """Число слов в тексте (0 для пустой/не-строки). Один return: int."""
    return len(re.findall(r"[a-zа-яё0-9]+", str(text).lower())) if text else 0


def truncate(s, n=100, suffix="..."):
    """Обрезает строку до n символов, стараясь не разрывать последнее слово
    (по умолчанию). Если настройка word_boundary выключена — режет ровно.
    Один return: str."""
    s = str(s)
    if len(s) > n:
        # не разрываем слово: откатываемся до пробела
        cut = s[:n]
        space = cut.rfind(" ")
        if space > n * 0.5:
            cut = cut[:space]
        s = cut + suffix
    return s


def char_freq(text):
    return Counter(ch.lower() for ch in text if ch.strip())


if __name__ == "__main__":
    print("pal:", is_palindrome("А роза упала на лапу Азора"))
    print("lcp:", longest_common_prefix(["abc", "abd", "abf"]))
    print("lev:", levenshtein("кот", "котенок"))
    print("kmp:", substring_kmp("hello world", "world"))
    print("atbash:", atbash("abc"))