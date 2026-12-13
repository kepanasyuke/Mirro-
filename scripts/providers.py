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


def local(prompt, system=None, timeout=LOCAL_TIMEOUT, max_tokens=MAX_TOKENS):
    """Ответ локальной модели (Ollama). Один return: str|None."""
    messages = [
        {"role": "system", "content": system or SYS_PROMPT},
        {"role": "user", "content": prompt},
    ]
    body = {
        "model": LOCAL_MODEL,
        "messages": messages,
        "max_tokens": max_tokens,
        "temperature": 0.2,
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


def status():
    """Статус подключённых провайдеров (без ключей)."""
    out = {}
    for name in PROVIDERS:
        out[name] = bool(_resolve_key(name))
    out["local"] = local_available()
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