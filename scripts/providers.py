# -*- coding: utf-8 -*-
"""
Mirro Providers — слой легальных ИИ-провайдеров.
==================================================
Mirro сначала ищет ответ в своей базе (TF-IDF), корпусе (RAG) и интернете.
Если ничего не нашла — подключается внешний провайдер (DeepSeek, OpenAI-совместимый).

Без внешних зависимостей: только urllib из стандартной библиотеки.

Провайдеры:
  - deepseek: api.deepseek.com (работает из РФ, OpenAI-совместимый)
  - openai:   api.openai.com   (по желанию)

Ключ берётся из переменной окружения DEEPSEEK_API_KEY (или OPENAI_API_KEY).
"""

import json
import os
import socket
import time
from pathlib import Path
import urllib.request
import urllib.error

SYS_PROMPT = (
    "Ты — Mirro, эволюционная нейросеть знаний, созданная в России. "
    "Отвечай кратко, по делу, на русском языке. "
    "Если не знаешь — честно скажи, что не знаешь, не выдумывай."
)

DEFAULT_TIMEOUT = 30
MAX_TOKENS = 600

# Локальная модель через OpenAI-совместимый сервер (Ollama по умолчанию).
# Ключ не нужен: запросы идут на localhost.
LOCAL_URL = os.environ.get("MIRRO_LOCAL_URL",
                           "http://127.0.0.1:11434/v1/chat/completions")
LOCAL_MODEL = os.environ.get("MIRRO_LOCAL_MODEL", "qwen2.5-coder:3b")
LOCAL_TIMEOUT = int(os.environ.get("MIRRO_LOCAL_TIMEOUT", "180"))

# Эмбеддинги через Ollama /api/embed (ключ не нужен).
EMBED_MODEL = os.environ.get("MIRRO_EMBED_MODEL", "bge-m3")
EMBED_URL = os.environ.get("MIRRO_EMBED_URL", "http://127.0.0.1:11434/api/embed")

# Чат-модель с thinking (qwen3) для связных ответов и перегенерации.
CHAT_MODEL = os.environ.get("MIRRO_CHAT_MODEL", "qwen3:4b")
CHAT_URL = os.environ.get("MIRRO_CHAT_URL", "http://127.0.0.1:11434/api/chat")
CHAT_TIMEOUT = int(os.environ.get("MIRRO_CHAT_TIMEOUT", "300"))

PROVIDERS = {
    "deepseek": {
        "env": "DEEPSEEK_API_KEY",
        "url": "https://api.deepseek.com/chat/completions",
        "model": "deepseek-chat",
    },
    "openai": {
        "env": "OPENAI_API_KEY",
        "url": "https://api.openai.com/v1/chat/completions",
        "model": "gpt-4o-mini",
    },
}


def _resolve_key(provider):
    """Ключ провайдера: env → файл secrets (не коммитится)."""
    cfg = PROVIDERS.get(provider)
    key = ""
    if cfg:
        # 1) переменная окружения
        env_key = os.environ.get(cfg["env"], "").strip()
        if env_key:
            key = env_key
        # 2) файл секретов <корень>/core/providers_secret.json (в .gitignore)
        if not key:
            try:
                secret_file = Path(__file__).resolve().parent.parent / "core" / "providers_secret.json"
                if secret_file.exists():
                    data = json.loads(secret_file.read_text("utf-8"))
                    val = str(data.get(provider, "")).strip()
                    if val and val.lower() not in ("", "none", "your-key-here"):
                        key = val
            except Exception:
                pass
    return key


def provider_available():
    """Есть ли ключ хотя бы одного внешнего провайдера. Один return: bool."""
    return any(_resolve_key(name) for name in PROVIDERS)


def _call_provider(provider, messages, timeout=DEFAULT_TIMEOUT,
                   max_tokens=MAX_TOKENS):
    """Послать запрос провайдеру (OpenAI-совместимый формат). Вернуть текст ответа."""
    cfg = PROVIDERS.get(provider)
    key = _resolve_key(provider)
    out = None
    if cfg and key:
        body = {
            "model": cfg["model"],
            "messages": messages,
            "max_tokens": max_tokens,
            "temperature": 0.6,
        }
        req = urllib.request.Request(
            cfg["url"],
            data=json.dumps(body).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                status = getattr(resp, "status", 200)
                raw = resp.read()
            # HTTP-ошибки urllib бросает исключением, но прокси и совместимые
            # шлюзы умеют отдавать 2xx с телом-ошибкой: проверяем и статус, и тело.
            if not 200 <= int(status or 0) < 300:
                out = f"[провайдер {provider}: ошибка {status}]"
            else:
                out = _parse_completion(raw, provider)
        except urllib.error.HTTPError as e:
            out = f"[провайдер {provider}: ошибка {e.code}] {_error_detail(e)}"
        except (socket.timeout, TimeoutError):
            out = f"[провайдер {provider}: таймаут {timeout}с]"
        except (urllib.error.URLError, OSError, ValueError, KeyError, IndexError,
                TypeError, UnicodeDecodeError):
            out = None
    return out


def _error_detail(err):
    """Тело HTTP-ошибки для сообщения. Один return: str."""
    detail = str(err)
    try:
        detail = err.read().decode("utf-8", errors="replace")[:200]
    except (OSError, AttributeError, ValueError):
        pass
    return detail


def _parse_completion(raw, provider):
    """Достаёт текст ответа из OpenAI-совместимого JSON. Один return: str|None.

    Пустой content и отсутствие choices дают None (раньше возвращалась
    пустая строка, и вызывающий код считал это успешным ответом).
    """
    text = None
    try:
        data = json.loads(raw.decode("utf-8"))
        content = data["choices"][0]["message"]["content"]
        text = content.strip() if isinstance(content, str) else None
    except (ValueError, KeyError, IndexError, TypeError):
        text = None
    return text or None


def deepseek(prompt, system=None, timeout=DEFAULT_TIMEOUT,
             max_tokens=MAX_TOKENS):
    """Ответ DeepSeek на вопрос пользователя."""
    messages = [
        {"role": "system", "content": system or SYS_PROMPT},
        {"role": "user", "content": prompt},
    ]
    return _call_provider("deepseek", messages, timeout, max_tokens)


def fallback(prompt, system=None, timeout=DEFAULT_TIMEOUT,
             max_tokens=MAX_TOKENS):
    """Финальный фолбэк: пробуем по очереди провайдеров. Один return: str|None."""
    result = None
    if local_available():
        # локальная модель отвечает медленнее внешних: для обычных ответов
        # держим потолок 60 с и короткий ответ, чтобы чат не висел
        out = local(prompt, system, timeout=min(LOCAL_TIMEOUT, 60),
                    max_tokens=min(max_tokens, 800))
        if result is None and out and not out.startswith("["):
            result = out
    if result is None:
        for provider in ("deepseek", "openai"):
            if _resolve_key(provider):
                messages = [
                    {"role": "system", "content": system or SYS_PROMPT},
                    {"role": "user", "content": prompt},
                ]
                out = _call_provider(provider, messages, timeout, max_tokens)
                if out and not out.startswith("[провайдер"):
                    result = out
                    break
    return result


def local_available():
    """Есть ли локальный OpenAI-совместимый сервер на LOCAL_URL."""
    from urllib.parse import urlsplit
    parts = urlsplit(LOCAL_URL)
    host = parts.hostname or "127.0.0.1"
    port = parts.port or 11434
    available = False
    try:
        with socket.create_connection((host, port), timeout=0.7):
            available = True
    except OSError:
        available = False
    return available


def _model_available(name):
    """Занята ли модель name в локальном сервере (смотрит /api/tags)."""
    from urllib.parse import urlsplit
    parts = urlsplit(LOCAL_URL)
    base = f"http://{parts.hostname or '127.0.0.1'}:{parts.port or 11434}"
    present = False
    try:
        with urllib.request.urlopen(f"{base}/api/tags", timeout=1.5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        present = any(m.get("name") == name for m in data.get("models", []))
    except (urllib.error.URLError, OSError, ValueError, TimeoutError):
        present = False
    return present


def local(prompt, system=None, timeout=LOCAL_TIMEOUT, max_tokens=MAX_TOKENS,
          temperature=0.2):
    """Ответ локальной модели (Ollama). Один return: str|None."""
    messages = [
        {"role": "system", "content": system or SYS_PROMPT},
        {"role": "user", "content": prompt},
    ]
    body = {
        "model": LOCAL_MODEL,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": temperature,
    }
    req = urllib.request.Request(
        LOCAL_URL, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    out = None
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
        out = _parse_completion(raw, "local")
    except (urllib.error.URLError, OSError, TimeoutError, ValueError):
        out = None
    return out


def generate(prompt, system=None, temperature=0.7, max_tokens=300):
    """Прямая генерация локальной instruct-моделью (навороченнее фолбэка).
    Возвращает текст или None, если локальный сервер недоступен.
    Один return: str|None."""
    return local(prompt, system=system, timeout=min(LOCAL_TIMEOUT, 60),
                 max_tokens=max_tokens, temperature=temperature)


def embed(texts):
    """Эмбеддинги текстов через Ollama /api/embed. texts: str|list[str].
    Возвращает list[list[float]] векторов или None, если сервер недоступен."""
    if isinstance(texts, str):
        texts = [texts]
    out = []
    if texts:
        body = {"model": EMBED_MODEL, "input": texts}
        req = urllib.request.Request(
            EMBED_URL, data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type": "application/json"}, method="POST")
        out = None
        try:
            with urllib.request.urlopen(req, timeout=DEFAULT_TIMEOUT) as resp:
                data = json.loads(resp.read().decode("utf-8"))
            embs = data.get("embeddings")
            if isinstance(embs, list) and embs and isinstance(embs[0], list):
                out = embs
            else:
                out = None
        except (urllib.error.URLError, OSError, TimeoutError, ValueError):
            out = None
    return out


def chat(prompt, system=None, timeout=CHAT_TIMEOUT, max_tokens=MAX_TOKENS,
         think=True, model=None):
    """Связный ответ локальной чат-модели (по умолчанию qwen3) с thinking
    через /api/chat. model — другая установленная модель (например qwen3:1.7b
    для быстрого режима размышления). Возвращает dict {"content", "reasoning"}
    или None."""
    messages = [
        {"role": "system", "content": system or SYS_PROMPT},
        {"role": "user", "content": prompt},
    ]
    body = {
        "model": model or CHAT_MODEL,
        "messages": messages,
        "stream": False,
        "think": think,
        "keep_alive": "0s",
        "options": {"num_predict": max_tokens, "temperature": 0.2},
    }
    req = urllib.request.Request(
        CHAT_URL, data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"}, method="POST")
    out = None
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        msg = data.get("message") or {}
        content = (msg.get("content") or "").strip()
        if content:
            out = {"content": content,
                   "reasoning": (msg.get("thinking")
                                 or msg.get("reasoning") or "").strip()}
    except (urllib.error.URLError, OSError, TimeoutError, ValueError):
        out = None
    return out


_STATUS_CACHE = {"at": 0.0, "data": None}
_STATUS_TTL = 60.0  # local_available() — TCP-connect с таймаутом 0.7 с; status()
# звали трижды на каждый вопрос без ответа (_provider_help_hint) — 2.1 с впустую


def status():
    """Статус подключённых провайдеров (без ключей). Результат кэшируется на
    _STATUS_TTL (60 с); проверка локального сервера выполняется один раз, а не
    три (local/embed/chat). Один return: dict."""
    out = _STATUS_CACHE.get("data")
    if out is None or time.time() - _STATUS_CACHE["at"] >= _STATUS_TTL:
        out = {}
        for name in PROVIDERS:
            out[name] = bool(_resolve_key(name))
        local_ok = local_available()
        out["local"] = local_ok
        out["embed"] = local_ok
        out["chat"] = local_ok and _model_available(CHAT_MODEL)
        _STATUS_CACHE["at"] = time.time()
        _STATUS_CACHE["data"] = out
    else:
        out = dict(out)
    return out


def save_keys(deepseek="", openai=""):
    """Сохранить ключи в файл секретов (не коммитится). Пустая строка = не менять."""
    secret_file = Path(__file__).resolve().parent.parent / "core" / "providers_secret.json"
    data = {}
    if secret_file.exists():
        try:
            data = json.loads(secret_file.read_text("utf-8"))
        except Exception:
            data = {}
    if deepseek:
        data["deepseek"] = deepseek.strip()
    if openai:
        data["openai"] = openai.strip()
    secret_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), "utf-8")
    return bool(data)