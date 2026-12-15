# -*- coding: utf-8 -*-
"""Состояние диалога: тема, сущности и разрешение коротких follow-up-реплик.

DialogueState хранит текущую тему разговора и сущности (значимые слова
последней содержательной реплики). resolve_followup(text, state=None)
распознаёт короткие реплики-продолжения («а что ещё?», «переформулируй»,
«объясни») и возвращает пару (intent, topic); для обычной реплики —
(None, None).
"""
import re

_WORD_RE = re.compile(r"[а-яёa-z0-9]{4,}")
_STOP = {
    "что", "такое", "такой", "такая", "такие", "какой", "какая", "какие",
    "как", "это", "кто", "где", "куда", "когда", "почему", "зачем", "чем",
    "чего", "ещё", "еще", "есть", "был", "была", "были", "быть", "для",
    "про", "при", "над", "под", "без", "или", "если", "его", "её", "ее",
    "они", "она", "оно", "мы", "вы", "ты", "нет", "так", "вот", "все",
    "всё", "уже", "только", "надо", "можно", "нужно", "скажи", "расскажи",
    "подробнее", "подробно", "ответ", "словом", "другими", "коротко",
    "кратко", "пожалуйста", "объясни", "переформулируй", "другое", "дальше",
}

_FOLLOWUP_INTENTS = (
    ("more", re.compile(
        r"(?<![а-яё])(а\s+что\s+(ещё|еще)|что\s+(ещё|еще)|что-то\s+(ещё|еще)|"
        r"ещё\s+(факты|подробности|что-нибудь)|что\s+там\s+(ещё|еще)|"
        r"продолжай|дальше)(?![а-яё])", re.I)),
    ("rephrase", re.compile(
        r"(?<![а-яё])(переформулир\w*|скажи\s+(это\s+)?(по-)?другому|"
        r"другими\s+словами|по-другому|иначе)(?![а-яё])", re.I)),
    ("explain", re.compile(
        r"(?<![а-яё])(объясн\w*|поясни\w*|растолкуй\w*|"
        r"расскажи\s+подробнее|подробнее)(?![а-яё])", re.I)),
)


def _meaningful_words(text):
    """Значимые слова реплики (без стоп-слов). Один return: list[str]."""
    return [w for w in _WORD_RE.findall(str(text or "").lower()) if w not in _STOP]


class DialogueState:
    """Состояние диалога: topic и entities обновляются по реплике пользователя."""

    def __init__(self, topic="", entities=None):
        self.topic = topic or ""
        self.entities = list(entities or [])

    def update(self, text):
        """Обновляет тему и сущности по новой реплике пользователя.

        Короткая follow-up-реплика без значимых слов («а что ещё?») тему не
        сбрасывает. Один return: self."""
        words = _meaningful_words(text)
        if words:
            self.topic = " ".join(words)
            self.entities = words
        return self


def resolve_followup(text, state=None):
    """Распознаёт follow-up-реплику: («а что ещё?», «переформулируй», «объясни»).

    Возвращает (intent, topic), где intent ∈ {"more", "rephrase", "explain"},
    topic — тема из state (или ""), для обычной реплики — (None, None).
    Один return: tuple."""
    q = str(text or "").lower().strip()
    intent = None
    for name, rx in _FOLLOWUP_INTENTS:
        if rx.search(q):
            intent = name
            break
    topic = state.topic if isinstance(state, DialogueState) else ""
    return (intent, topic) if intent else (None, None)
