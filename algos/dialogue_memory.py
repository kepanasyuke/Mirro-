# -*- coding: utf-8 -*-
"""Mirro Algorithms — 22 · Эмоциональная память диалога (Affective Dialogue Memory)

Инновация: превращает поток отдельных сообщений в СВЯЗНУЮ беседу.
Запоминает:
  - тему разговора (последние темы),
  - «что о чём говорили» (контекстные пары),
  - эмоциональную тональность прошлых реплик,
чтобы отвечать с опорой на предысторию: «как ты обычно…», «повтори, что я просил»,
«в прошлый раз ты говорил про X».

Лёгкий, без внешних библиотек; состояние хранится в памяти процесса.
"""
import re as _re
import os
from collections import deque

# ----- персистентная память диалога (между сессиями) -----
_MEM_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "data")
_MEM_FILE = os.path.join(_MEM_DIR, "dialogue_memory.json")


def _default_mem_path():
    """Путь к файлу персистентной памяти (создаёт каталог при необходимости).
    Один return: str."""
    d = os.path.dirname(_MEM_FILE)
    if not os.path.isdir(d):
        try:
            os.makedirs(d, exist_ok=True)
        except Exception:
            pass
    return _MEM_FILE


# стоп-слова для извлечения «темы» из реплики
_STOP = set(("и","или","а","но","то","как","что","это","мне","меня","меня","ты","я",
             "могу","быть","есть","был","была","в","на","по","с","из","для","не","про",
             "который","которая","все","всё","очень","расскажи","напиши","объясни",
             "можно","надо","нужно","давай","другой","ещё","уже","так"))


def _keywords(text):
    words = _re.findall(r"[а-яёa-z]{3,}", text.lower()) if isinstance(text, str) else []
    return [w for w in words if w not in _STOP]


class DialogueMemory:
    def __init__(self, max_topics=8, max_context=30, summary_length=12):
        self.topics = deque(maxlen=max_topics)     # темы последних реплик
        self.context = deque(maxlen=max_context)   # (user_keywords, bot_reply_keywords)
        self.emotion = 0.0                          # скользящая тональность -1..1
        self.summary = []                           # резюме-накопление длинного диалога
        self._summary_target = summary_length       # порог для сжатия
        self.pos_words = {"спасибо","отлично","круто","здорово","супер","люблю","нравится","помогло","класс","отличн","здоров","радуе"}
        self.neg_words = {"плохо","грустно","злюсь","не работает","ошибка","не получается","жаль","ужас","ненавижу","разочар","сложно"}
        self._persist_path = None
        self.user_name = ""
        self._pending = []                          # реплики, вытесненные deque
        self._evicted = 0                           # их суммарное число
        self.load()

    # ----- персистентность между сессиями -----
    def set_persist_path(self, path):
        """Задаёт файл сохранения (по умолчанию data/dialogue_memory.json).
        Пустой путь игнорируется. Один return: str."""
        if path:
            self._persist_path = path
        return self._persist_path or _default_mem_path()

    def _path(self):
        """Файл персистентной памяти. Один return: str."""
        return self._persist_path or _default_mem_path()

    def load(self):
        """Восстанавливает память из файла (если есть и корректен JSON).
        Один return: bool."""
        ok = False
        try:
            import json
            path = self._path()
            if os.path.exists(path):
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                self.user_name = str(data.get("user_name") or "").strip()
                self.topics = deque([t for t in (data.get("topics") or []) if isinstance(t, (list, tuple))][-(self.topics.maxlen or 8):],
                                    maxlen=self.topics.maxlen)
                ctx_rows = [c for c in (data.get("context") or []) if isinstance(c, (list, tuple))]
                keep_from = max(0, len(ctx_rows) - (self.context.maxlen or 30))
                # старые реплики не выбрасываем молча — очередь на вливание в резюме
                self._pending = [c for c in ctx_rows[:keep_from] if c and c[0]] + self._pending
                self.context = deque(ctx_rows[keep_from:], maxlen=self.context.maxlen)
                try:
                    self.emotion = max(-1.0, min(1.0, float(data.get("emotion") or 0.0)))
                except Exception:
                    self.emotion = 0.0
                summ = data.get("summary", [])
                self.summary = ([s for s in summ if isinstance(s, str)][-20:]
                                 if isinstance(summ, list) else [])
                pend = data.get("pending", [])
                self._pending = ([c for c in pend if isinstance(c, (list, tuple)) and c and c[0]][-60:]
                                  if isinstance(pend, list) else [])
                ok = True
        except Exception:
            ok = False
        return ok

    def save(self):
        """Сохраняет память на диск (JSON, атомарно через tmp+replace).
        Один return: bool."""
        ok = False
        try:
            import json
            path = self._path()
            d = os.path.dirname(path)
            if d and not os.path.isdir(d):
                try:
                    os.makedirs(d, exist_ok=True)
                except Exception:
                    pass
            data = {"topics": [[str(x) for x in list(t)] for t in (self.topics or [])],
                    "context": [[str(x) for x in list(c)] for c in (self.context or [])],
                    "emotion": float(self.emotion or 0.0),
                    "summary": [s for s in (self.summary or []) if isinstance(s, str)],
                    # вытесненные реплики, ещё не влитые в резюме
                    "pending": [[str(x) for x in list(c)] for c in (self._pending or [])][-60:],
                    "user_name": str(getattr(self, "user_name", "") or "")}
            tmp = str(path) + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            os.replace(tmp, str(path))
            ok = True
        except Exception:
            ok = False
        return ok

    def remember(self, user_text, bot_reply=""):
        """Фиксирует реплику: тему + тональность + контекст + резюме-накопление.
        Пустой/не-строковый вход не фиксируется. Один return: list (ключевые слова)."""
        kw = []
        if isinstance(user_text, str) and user_text.strip():
            if not isinstance(bot_reply, str):
                bot_reply = str(bot_reply or "")
            name_match = _re.search(r"меня зовут\s+([А-ЯЁA-Z][а-яёa-z-]+)",
                                  user_text, _re.I)
            if name_match:
                self.user_name = name_match.group(1)
            kw = _keywords(user_text)
            if kw:
                t = tuple(kw[:4])
                # не накапливаем одну и ту же тему подряд (анти-спам повторных реплик)
                if not self.topics or self.topics[-1] != t:
                    self.topics.append(t)
            # тональность простым счётчиком совпадений
            seg = (user_text + " " + bot_reply).lower()
            pos = sum(w in seg for w in self.pos_words)
            neg = sum(w in seg for w in self.neg_words)
            delta = 0.1 if pos > neg else (-0.1 if neg > pos else 0.0)
            self.emotion = max(-1.0, min(1.0, self.emotion + delta))
            # deque вытеснит самую старую реплику — она должна идти в резюме,
            # а не исчезать: раньше срез '[:-4]' брался уже ПОСЛЕ вытеснения,
            # и суть диалога терялась навсегда
            if self.context.maxlen and len(self.context) >= self.context.maxlen:
                dropped = self.context[0]
                if dropped and dropped[0]:
                    self._pending.append(dropped)
                    self._evicted += 1
            self.context.append((kw, _keywords(bot_reply)))
            # резюме-накопление: когда реплик становится много — сжимаем старые ключевые
            # темы в краткое резюме, чтобы долгий диалог не терял суть между сессиями
            try:
                if len(self.context) >= self._summary_target and kw:
                    old = " ".join(" ".join(c[0]) for c in (list(self._pending) + list(self.context)[:-4]))
                    self._pending = []
                    words = [w for w in _re.findall(r"[а-яёa-z]{4,}", old) if w not in _STOP]
                    if len(words) >= 4:
                        # топ ключевых слов старого диалога — это «суть» прошлой беседы
                        from collections import Counter
                        top = [w for w, _c in Counter(words).most_common(8)]
                        if " ".join(top) not in self.summary:
                            self.summary.append(" ".join(top))
                            self.summary = self.summary[-8:]
            except Exception:
                pass
            self.save()
        return kw

    # ----- интерфейс для try_* -----
    def get_summary(self):
        """Резюме-накопление длинного диалога. Один return: str."""
        summary = [s for s in (self.summary or []) if isinstance(s, str)]
        text = " ; ".join(summary) if summary else ""
        return text

    def last_topic(self):
        """Свежая тема последней реплики. Пусто → None. Один return: str|None."""
        result = None
        for t in reversed(self.topics):
            if isinstance(t, (list, tuple)) and t:
                result = " ".join(str(x) for x in t)
                break
        return result

    def topic_context(self, user_text):
        """Есть ли похожая тема в истории? Требует не менее 2 общих слов,
        чтобы избежать ложных пересечений по одному слову. Пустой вход → None.
        Один return: str/None."""
        kw = set(_keywords(user_text))
        result = None
        if kw:
            for t in reversed(self.topics):
                if len(set(t) & kw) >= 2:
                    result = " ".join(t)
                    break
        return result

    def mood(self, word_ru="да"):
        """Разговорная фраза о текущем настроении диалога.
        Учитывает отклонение от нейтрали. Один return: str."""
        phrase = "Нейтральный тон, слушаю внимательно."
        if self.emotion > 0.3:
            phrase = "Разговор тёплый, иду навстречу."
        elif self.emotion > 0.12:
            phrase = "Тон позитивный, приятно общаться."
        elif self.emotion < -0.3:
            phrase = "Разговор напряжённый — отвечу аккуратнее."
        elif self.emotion < -0.12:
            phrase = "Тон настороженный — стараюсь отвечать мягче."
        return phrase

    def summarize(self):
        """Краткая сводка состояния памяти. Один return: str."""
        return f"тем: {len(self.topics)}, реплик в памяти: {len(self.context)}, тон: {self.emotion:+.2f}"


# синглтон памяти для всего сервера
dm = DialogueMemory()


_SAY_TOPIC_TRIGGERS = ["помнишь что я говорил", "помнишь про", "что мы обсуждали",
                        "о чём мы говорили", "что я просил", "что я просила",
                        "в прошлый раз", "недавно говорил", "недавно говорила",
                        "помнишь о", "о чём шла речь", "что я спрашивал",
                        "что я говорил", "что я говорила", "о чем мы говорили",
                        "что мы говорили", "напомни что я спрашивал"]
_MOOD_TRIGGERS = ["как у нас разговор", "наше настроение", "как протекает", "какой тон",
                  "настроение диалога", "тон разговора", "как мы общаемся"]
_MEM_TRIGGERS = ["сколько ты помнишь", "что ты помнишь", "твоя память",
                 "сколько реплик помнишь", "что у тебя в памяти"]
_NAME_TRIGGERS = ["как меня зовут", "мое имя", "моё имя", "как звать"]


def _answer_topic(q):
    """Ответ про вспоминание темы (пустой/не-строковый запрос → вежливая фраза).
    Один return: str."""
    if not isinstance(q, str) or not q.strip():
        msg = "О чём именно ты хочешь вспомнить?"
    else:
        match = dm.topic_context(q)
        # совпадения нет — НЕ подставляем последнюю тему как «то, о чём ты
        # спрашивал»: раньше любой вопрос возвращал «Помню: мы говорили про X»
        msg = "Мы ещё не обсуждали это — давай начнём."
        if match:
            msg = "Помню: мы говорили про «" + match + "»."
        elif dm.last_topic():
            msg = "Похожего в памяти нет. Последнее, что мы обсуждали — «" + dm.last_topic() + "»."
    return msg


def _has_trigger(q, triggers):
    """Есть ли в запросе любой из триггеров. Один return: bool."""
    has = bool(q and triggers) and any(w in q for w in triggers)
    return has


def try_dialogue_memory(query):
    """Возвращает ответ строкой, если вопрос про память/историю, иначе None.
    Пустой запрос → None. Один return: str|None."""
    ans = None
    if isinstance(query, str) and query.strip():
        q = query.strip().lower()
        if _has_trigger(q, _NAME_TRIGGERS):
            ans = ("Тебя зовут " + dm.user_name + ".") if getattr(dm, "user_name", "") else "Ты ещё не говорил, как тебя зовут."
        elif _has_trigger(q, _SAY_TOPIC_TRIGGERS):
            ans = _answer_topic(q)
        elif _has_trigger(q, _MOOD_TRIGGERS):
            ans = dm.mood()
        elif _has_trigger(q, _MEM_TRIGGERS):
            ans = "В краткосрочной памяти держу последние темы и тон диалога. " + dm.summarize() + "."
    return ans


if __name__ == "__main__":
    dm.remember("Расскажи про нейронные сети")
    dm.remember("Как работает градиентный спуск?", "Градиентный спуск итеративно находит минимум функции потерь.")
    dm.remember("Спасибо, помогло!", "Пожалуйста!")
    print(dm.summarize())
    print("вопрос про память:", try_dialogue_memory("помнишь что я говорил?"))
    print("тема свежая:", dm.last_topic())
    print("контекст 'спуск':", dm.topic_context("что такое градиентный спуск?"))