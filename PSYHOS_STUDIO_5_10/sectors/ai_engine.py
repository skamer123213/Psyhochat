# -*- coding: utf-8 -*-
"""Сектор ИИ-бота: Twitch IRC-подключение и безопасная маршрутизация ответов.

UI, настройки и состояние приложения остаются в psyhochat.py.
Этот модуль занимается только сетевым циклом одного аккаунта.
"""
import re
import socket
import ssl
import time



def should_reply(mode, chat_text, nick):
    """Определяет, требуется ли отвечать на сообщение по выбранному режиму."""
    if str(mode).lower() == "all":
        return True
    text = str(chat_text).casefold()
    bot = str(nick).lstrip("@").casefold()
    return f"@{bot}" in text or text.startswith("!ai ")


def clean_chat_answer(value, limit=430):
    """Удаляет переносы строк и ограничивает ответ размером одного сообщения."""
    return re.sub(r"\s+", " ", str(value or "")).strip()[:max(1, min(450, int(limit)))]

def run_worker(*, nick, channel, token, config, stop_event, last_reply,
               reply_lock, log_fn, call_model):
    """Подключается к Twitch IRC и отвечает по выбранному режиму.

    Ограничение частоты общее для канала: несколько подключённых аккаунтов
    не могут отвечать чаще одного раза за заданный кулдаун.
    """
    sock = None
    irc = None
    try:
        sock = socket.create_connection(("irc.chat.twitch.tv", 6697), timeout=20)
        irc = ssl.create_default_context().wrap_socket(
            sock, server_hostname="irc.chat.twitch.tv"
        )
        irc.settimeout(1.0)
        clean_token = str(token).strip()
        if clean_token.lower().startswith("oauth:"):
            clean_token = clean_token.split(":", 1)[1]
        irc.sendall(
            f"PASS oauth:{clean_token}\r\nNICK {nick.lower()}\r\nJOIN #{channel.lower()}\r\n"
            .encode("utf-8", errors="replace")
        )
        log_fn(f"@{nick}: подключение к #{channel} установлено.")
        pending = ""
        bot_nicks = {str(x).lower() for x in config.get("bot_nicks", [])}
        bot_nicks.add(nick.lower())
        while not stop_event.is_set():
            try:
                data = irc.recv(4096)
                if not data:
                    raise ConnectionError("Twitch закрыл соединение.")
                pending += data.decode("utf-8", errors="replace")
            except socket.timeout:
                continue
            while "\r\n" in pending:
                line, pending = pending.split("\r\n", 1)
                if line.startswith("PING"):
                    irc.sendall(b"PONG :tmi.twitch.tv\r\n")
                    continue
                match = re.match(r":([^! ]+)!.* PRIVMSG #([^ ]+) :(.*)$", line)
                if not match:
                    continue
                sender, actual_channel, chat_text = match.groups()
                if sender.lower() in bot_nicks:
                    continue
                mode = config.get("reply_mode", "all")
                if not should_reply(mode, chat_text, nick):
                    continue

                cooldown = max(10, min(3600, int(config.get("cooldown_seconds", 30))))
                now = time.monotonic()
                channel_key = ("__global_channel__", actual_channel.lower())
                account_key = (nick.lower(), actual_channel.lower())
                with reply_lock:
                    # One response per channel across all configured bot accounts.
                    last_global = last_reply.get(channel_key, 0.0)
                    last_account = last_reply.get(account_key, 0.0)
                    if now - last_global < cooldown or now - last_account < cooldown:
                        continue
                    last_reply[channel_key] = now
                    last_reply[account_key] = now

                log_fn(
                    f"@{nick} получил сообщение от @{sender}: {chat_text[:180]}"
                )
                try:
                    answer = call_model(sender, chat_text, actual_channel, config)
                    if stop_event.is_set():
                        break
                    # Twitch chat messages have a 500-character hard limit in this client.
                    answer = re.sub(r"[\r\n]+", " ", str(answer)).strip()[:430]
                    irc.sendall(
                        f"PRIVMSG #{actual_channel} :@{sender} {answer}\r\n"
                        .encode("utf-8", errors="replace")
                    )
                    log_fn(
                        f"[УСПЕХ] Команда отправки передана соединению @{nick} → "
                        f"#{actual_channel}: @{sender} {answer} "
                        "(доставка Twitch отдельно не подтверждена)"
                    )
                except Exception as exc:
                    log_fn(
                        f"[ОШИБКА] @{nick}, ответ @{sender} не отправлен: "
                        f"{type(exc).__name__}: {exc}",
                        True,
                    )
    except Exception as exc:
        log_fn(
            f"@{nick} / #{channel}: соединение завершилось ошибкой: "
            f"{type(exc).__name__}: {exc}",
            True,
        )
    finally:
        try:
            if irc:
                irc.close()
            elif sock:
                sock.close()
        except Exception:
            pass
