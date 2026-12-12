# -*- coding: utf-8 -*-
"""Сектор работы с OpenAI-compatible Chat Completions API и контекстом беседы."""
import json
import re
import urllib.request


def normalize_answer(value, limit=430):
    """Приводит ответ модели к одной безопасной строке для Twitch."""
    answer = re.sub(r"[\r\n\t]+", " ", str(value or ""))
    answer = re.sub(r"\s{2,}", " ", answer).strip()
    return answer[:max(1, min(450, int(limit)))]


def build_messages(user_name, chat_text, channel, system_prompt, history=None):
    """Формирует API-сообщения; history — только подтверждённые предыдущие реплики."""
    messages = [{
        "role": "system",
        "content": system_prompt or "Отвечай кратко, дружелюбно и без спама."
    }]
    if history:
        messages.extend(
            {"role": item["role"], "content": item["content"]}
            for item in history
            if isinstance(item, dict)
            and item.get("role") in ("user", "assistant")
            and isinstance(item.get("content"), str)
        )
    messages.append({
        "role": "user",
        "content": (
            f"Канал Twitch: #{channel}\n"
            f"Сообщение от @{user_name}: {chat_text}\n"
            "Ответь одним коротким сообщением, не используй markdown."
        )
    })
    return messages


def generate_response(user_name, chat_text, channel, config, opener=None):
    """Запрашивает модель и обновляет ограниченный контекст только после успешного ответа."""
    endpoint = str(config.get("endpoint", "")).strip()
    api_key = str(config.get("api_key", "")).strip()
    model = str(config.get("model", "gpt-4o-mini")).strip() or "gpt-4o-mini"
    if not endpoint or not api_key:
        raise RuntimeError("Не указан API endpoint или ключ ИИ.")
    if opener is None:
        opener = urllib.request.urlopen

    history_map = config.setdefault("context_history", {})
    context_lock = config.get("context_lock")
    if context_lock is None:
        from threading import Lock
        context_lock = config.setdefault("context_lock", Lock())
    channel_key = str(channel).casefold()
    with context_lock:
        history = list(history_map.get(channel_key, []))
    try:
        context_count = max(0, min(20, int(config.get("context_messages", 8))))
    except (TypeError, ValueError):
        context_count = 8
    # context_messages means number of prior messages, so keep exactly that many entries.
    history = history[-context_count:] if context_count else []
    messages = build_messages(
        user_name, chat_text, channel, str(config.get("system_prompt", "")), history
    )
    payload = {
        "model": model,
        "messages": messages,
        "temperature": 0.7,
        "max_tokens": 120,
    }
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {api_key}"},
        method="POST",
    )
    with opener(request, timeout=35) as response:
        result = json.loads(response.read().decode("utf-8"))
    try:
        answer = normalize_answer(result["choices"][0]["message"]["content"])
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError("API вернул ответ в неизвестном формате.") from exc
    if not answer:
        raise RuntimeError("ИИ вернул пустой ответ.")
    if context_count:
        new_entries = [
            {"role": "user", "content": f"@{user_name}: {normalize_answer(chat_text, 500)}"},
            {"role": "assistant", "content": answer},
        ]
        with context_lock:
            history_map[channel_key] = (history_map.get(channel_key, []) + new_entries)[-context_count:]
    return answer
