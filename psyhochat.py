# -*- coding: utf-8 -*-
"""Psyhochat Studio 5.10 — AI Context, Diagnostics & Auto Detection: локальная панель управления сообщениями.

Используйте умеренные интервалы и соблюдайте правила Twitch.
"""

import csv
import json
import logging
from logging.handlers import RotatingFileHandler
import math
import os
import platform
import queue
import random
import re
import sys
import socket
import ssl
import urllib.request
import urllib.error
import threading
import time
import zipfile
from datetime import datetime
from pathlib import Path
import tkinter as tk
import tkinter.font as tkfont
from tkinter import filedialog, messagebox, simpledialog, ttk

# СЕКТОР 1/6 — ИМПОРТЫ И ЗАВИСИМОСТИ
import pyautogui
import pyperclip

from sectors import ai_engine, ai_client, config_store, diagnostics as diagnostics_sector
import updater as app_updater

BASE_DIR = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parent


def resource_path(relative_path: str) -> str:
    """Return a bundled resource path for source runs and PyInstaller builds."""
    bundle_dir = getattr(sys, "_MEIPASS", None)
    if bundle_dir:
        return str(Path(bundle_dir) / relative_path)
    return str(Path(__file__).resolve().parent / relative_path)

MESSAGES_FILE = BASE_DIR / "messages.txt"

LOG_FILE = BASE_DIR / "logs.log"

SETTINGS_FILE = BASE_DIR / "settings.json"

DRAFT_FILE = BASE_DIR / "messages.draft.txt"

RUN_HISTORY_FILE = BASE_DIR / "run_history.jsonl"

pyautogui.FAILSAFE = True

pyautogui.PAUSE = 0.2

# Ограничиваем размер журнала, чтобы он не рос бесконечно.
_root_logger = logging.getLogger()
_root_logger.setLevel(logging.INFO)
if not _root_logger.handlers:
    _file_handler = RotatingFileHandler(LOG_FILE, maxBytes=1_500_000, backupCount=4, encoding="utf-8")
    _file_handler.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s"))
    _root_logger.addHandler(_file_handler)

# СЕКТОР 2/6 — СОСТОЯНИЕ, НАСТРОЙКИ И ЖУРНАЛ
ui_events = queue.Queue()

log_history = []

stop_event = threading.Event()

pause_event = threading.Event()

worker = None

closing = False

capture_after_id = None

capture_target = None

stats = {"sent": 0, "processed": 0, "total": 0, "started_at": None, "errors": 0}

PALETTES = {
    "Светлая": {
        "bg": "#F4F6FB", "panel": "#FFFFFF", "fg": "#101828",
        "muted": "#667085", "entry": "#F8FAFC", "border": "#E4E7EC",
        "button": "#EEF2F6", "active": "#FEE2E2", "select": "#FECACA",
        "accent": "#DC2626", "accent_hover": "#B91C1C",
    },
    "Тёмная": {
        "bg": "#090909", "panel": "#141414", "fg": "#F5F5F5",
        "muted": "#A3A3A3", "entry": "#101010", "border": "#303030",
        "button": "#202020", "active": "#3A1717", "select": "#7F1D1D",
        "accent": "#EF2929", "accent_hover": "#C81E1E",
    },
    "Лава": {
        "bg": "#080304", "panel": "#160809", "fg": "#FFF1F0",
        "muted": "#B99A98", "entry": "#0D0506", "border": "#512026",
        "button": "#281014", "active": "#4A151D", "select": "#7F1D2D",
        "accent": "#FF3028", "accent_hover": "#D91E20",
    },
    "Стекло": {
        # Glassmorphism imitation using layered cool-tinted surfaces and bright glass edges.
        # Tkinter does not support per-widget blur/transparency portably, so the effect is
        # built from contrast, thin borders, highlights and soft gradient canvas elements.
        "bg": "#080D1A", "panel": "#172238", "fg": "#F4F7FF",
        "muted": "#A9B8D3", "entry": "#101A2D", "border": "#465B7D",
        "button": "#243652", "active": "#354B70", "select": "#644765",
        "accent": "#FF668B", "accent_hover": "#F04D79",
    },
}


def load_settings():

    """Загружает настройки с проверкой типов; повреждённый файл сохраняет как backup."""

    defaults = {"theme": "Лава", "coords": [[1500, 900], [1500, 950]], "test_mode": True, "animations": True, "animation_speed": 1.0, "animation_intensity": 2, "profiles": {}, "selected_profile": "По умолчанию"}

    try:

        data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))

        if not isinstance(data, dict):

            raise ValueError("Корень settings.json должен быть объектом JSON")

        if data.get("theme") in PALETTES:

            defaults["theme"] = data["theme"]

        coords = data.get("coords")

        if isinstance(coords, list) and len(coords) == 2:

            checked, valid = [], True

            for point in coords:

                if not isinstance(point, list) or len(point) != 2:

                    valid = False

                    break

                x, y = point

                if (not isinstance(x, int) or isinstance(x, bool) or

                        not isinstance(y, int) or isinstance(y, bool) or x < 0 or y < 0):

                    valid = False

                    break

                checked.append([x, y])

            if valid:

                defaults["coords"] = checked

        if isinstance(data.get("test_mode"), bool):

            defaults["test_mode"] = data["test_mode"]

        if isinstance(data.get("animations"), bool):

            defaults["animations"] = data["animations"]

        try:
            speed = float(data.get("animation_speed", 1.0))
            if 0.5 <= speed <= 2.0:
                defaults["animation_speed"] = speed
        except (TypeError, ValueError, OverflowError):
            pass
        intensity = data.get("animation_intensity", 2)
        if isinstance(intensity, int) and not isinstance(intensity, bool) and 1 <= intensity <= 3:
            defaults["animation_intensity"] = intensity

        profiles = data.get("profiles", {})

        if isinstance(profiles, dict):

            for name, profile in profiles.items():

                if not isinstance(name, str) or not name.strip() or not isinstance(profile, dict):

                    continue

                ptheme = profile.get("theme", "Тёмная")

                pcoords = profile.get("coords", defaults["coords"])

                ptest = profile.get("test_mode", True)

                if ptheme not in PALETTES or not isinstance(ptest, bool):

                    continue

                if (isinstance(pcoords, list) and len(pcoords) == 2 and

                    all(isinstance(pt, list) and len(pt) == 2 and

                        all(isinstance(v, int) and not isinstance(v, bool) and v >= 0 for v in pt)

                        for pt in pcoords)):

                    defaults["profiles"][name] = {"theme": ptheme, "coords": pcoords, "test_mode": ptest}

        selected = data.get("selected_profile")

        if isinstance(selected, str) and selected.strip():

            defaults["selected_profile"] = selected

    except FileNotFoundError:

        pass

    except (OSError, ValueError, TypeError) as exc:

        logging.warning("Настройки не прочитаны, используются значения по умолчанию: %s", exc)

        try:

            if SETTINGS_FILE.exists():

                backup = SETTINGS_FILE.with_suffix(".json.broken")

                if not backup.exists():

                    SETTINGS_FILE.replace(backup)

        except OSError as backup_exc:

            logging.warning("Не удалось сохранить повреждённые настройки: %s", backup_exc)

    return defaults


def save_settings(show_error=False):

    """Сохраняет настройки атомарно; при ошибке исходный файл не перезаписывается."""

    temp_file = SETTINGS_FILE.with_suffix(".json.tmp")

    try:

        data = {

            "theme": theme_var.get(),

            "coords": [[int(x1_entry.get()), int(y1_entry.get())],

                       [int(x2_entry.get()), int(y2_entry.get())]],

            "test_mode": test_mode.get() if "test_mode" in globals() else True,

            "animations": animations_var.get() if "animations_var" in globals() else True,

            "animation_speed": float(animation_speed_var.get()) if "animation_speed_var" in globals() else 1.0,

            "animation_intensity": int(animation_intensity_var.get()) if "animation_intensity_var" in globals() else 2,

            "profiles": profiles_data if "profiles_data" in globals() else {},

            "selected_profile": profile_var.get() if "profile_var" in globals() else "По умолчанию",

        }

        temp_file.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

        if SETTINGS_FILE.exists():

            backup = SETTINGS_FILE.with_suffix(".json.bak")

            try:

                backup.write_bytes(SETTINGS_FILE.read_bytes())

            except OSError as backup_exc:

                logging.warning("Не удалось обновить резервную копию настроек: %s", backup_exc)

        temp_file.replace(SETTINGS_FILE)

        return True

    except (OSError, ValueError, tk.TclError, NameError) as exc:

        logging.exception("Не удалось сохранить настройки")

        try:

            temp_file.unlink(missing_ok=True)

        except OSError:

            pass

        if show_error:

            messagebox.showerror("Настройки", f"Не удалось сохранить настройки:\n{exc}", parent=root)

        return False


def read_coordinates():

    """Читает и проверяет обе точки по реальному размеру экрана."""

    try:

        points = [[int(x1_entry.get()), int(y1_entry.get())],

                  [int(x2_entry.get()), int(y2_entry.get())]]

    except (ValueError, tk.TclError) as exc:

        raise ValueError("Координаты должны быть целыми числами.") from exc

    screen_w, screen_h = pyautogui.size()

    for number, (x, y) in enumerate(points, 1):

        if x < 0 or y < 0 or x >= screen_w or y >= screen_h:

            raise ValueError(

                f"Поле №{number}: координаты ({x}, {y}) вне экрана "

                f"{screen_w}×{screen_h}."

            )

    if points[0] == points[1]:

        raise ValueError("Координаты двух полей совпадают. Укажи разные точки.")

    return points

def parse_messages_text(content):

    """Проверяет содержимое messages.txt и возвращает список сообщений."""

    messages = []
    current_category = "Общее"

    for line_number, line in enumerate(content.splitlines(), 1):

        line = line.strip()

        if not line:
            continue
        if line.startswith("#"):
            # Category directives are metadata and remain backwards-compatible with old files.
            match = re.match(r"#\s*Категория\s*:\s*(.+)$", line, re.IGNORECASE)
            if match:
                current_category = match.group(1).strip()[:60] or "Общее"
            continue

        if "|" not in line:

            raise ValueError(f"Строка {line_number}: нет символа |. Формат: секунды|текст")

        delay_text, text = line.split("|", 1)

        try:

            delay = float(delay_text.strip())

        except ValueError:

            raise ValueError(f"Строка {line_number}: интервал должен быть числом")

        if not math.isfinite(delay) or not 30 <= delay <= 86400:

            raise ValueError(f"Строка {line_number}: интервал должен быть от 30 до 86400 секунд")

        text = text.strip()

        if not text:

            raise ValueError(f"Строка {line_number}: пустое сообщение")

        if len(text) > 500:

            raise ValueError(f"Строка {line_number}: сообщение длиннее 500 символов")

        if any(ord(ch) < 32 and ch not in "\t" for ch in text):

            raise ValueError(f"Строка {line_number}: недопустимые управляющие символы")

        messages.append({"delay": delay, "text": text, "category": current_category})

    if not messages:

        raise ValueError("В файле нет сообщений.")

    return messages


def load_messages():

    if not MESSAGES_FILE.is_file():

        raise FileNotFoundError(f"Не найден файл:\n{MESSAGES_FILE}\n\nСоздай messages.txt рядом с программой.")

    return parse_messages_text(MESSAGES_FILE.read_text(encoding="utf-8-sig"))

def wait_or_stop(seconds):

    """Ждёт указанное активное время; пауза не расходует таймер."""

    remaining = max(0.0, float(seconds))

    last = time.monotonic()

    last_reported = None

    while remaining > 0:

        if stop_event.is_set():

            return False

        seconds_left = max(0, int(math.ceil(remaining)))

        if seconds_left != last_reported:

            ui_events.put(("countdown", seconds_left))

            last_reported = seconds_left

        if pause_event.is_set():

            time.sleep(0.1)

            last = time.monotonic()

            continue

        time.sleep(min(0.1, remaining))

        now = time.monotonic()

        if not pause_event.is_set():

            remaining -= now - last

        last = now

    ui_events.put(("countdown", 0))

    return not stop_event.is_set()


def send_message(text, inputs):
    """Вставляет сообщение в выбранное поле с проверкой буфера и паузами для фокуса."""
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Пустое сообщение нельзя отправить")
    if not isinstance(inputs, (list, tuple)) or not inputs:
        raise ValueError("Не заданы координаты поля ввода")

    valid = []
    screen_w, screen_h = pyautogui.size()
    for point in inputs:
        if (isinstance(point, (list, tuple)) and len(point) == 2
                and all(isinstance(v, int) and not isinstance(v, bool) for v in point)):
            x, y = point
            if 0 <= x < screen_w and 0 <= y < screen_h:
                valid.append((x, y))
    if not valid:
        raise ValueError(
            f"Нет допустимых координат для экрана {screen_w}×{screen_h}. "
            "Повторно захвати координаты поля ввода."
        )

    x, y = random.choice(valid)
    ui_events.put(("log", f"Поле ввода: X={x}, Y={y}"))

    # Подготовить и проверить буфер до переключения фокуса на целевое окно.
    try:
        pyperclip.copy(text)
        time.sleep(0.15)
        if pyperclip.paste() != text:
            raise RuntimeError("Текст не попал в буфер обмена Windows")
    except Exception as exc:
        raise RuntimeError(
            "Не удалось записать текст в буфер обмена. "
            "Проверь pyperclip и доступ к буферу Windows."
        ) from exc

    # Небольшие паузы помогают браузерам и удалённым окнам успеть получить фокус.
    pyautogui.click(x, y)
    time.sleep(0.25)
    pyautogui.hotkey("ctrl", "v", interval=0.08)
    time.sleep(0.35)

    ui_events.put(("log", f"Вставка выполнена: {len(text)} символов; нажимаю Enter"))
    pyautogui.press("enter")
    time.sleep(0.15)


def run_bot(messages, dry_run, inputs, startup_delay):

    try:

        # Порядок берётся из messages.txt; случайный порядок задаётся кнопкой редактора.

        total = len(messages)

        if startup_delay:

            for seconds_left in range(5, 0, -1):

                ui_events.put(("status", f"Подготовка: {seconds_left} сек. — можно остановить запуск"))

                if not wait_or_stop(1):

                    ui_events.put(("status", "Остановлено до запуска"))

                    return

        ui_events.put(("status", "Работа началась"))

        logging.info("Запуск: сообщений=%s, тестовый режим=%s", total, dry_run)

        for index, item in enumerate(messages, 1):

            if stop_event.is_set():

                break

            ui_events.put(("log", f"[{index}/{total}] Следующее сообщение через {item['delay']:.0f} сек."))

            ui_events.put(("log", f"Подготовлено сообщение {index}/{total} · {len(item['text'])} символов"))

            if not wait_or_stop(item["delay"]):

                break

            if stop_event.is_set():

                break

            message_text = item["text"]
            ui_events.put(("log", f"[{index}/{total}] ВЗЯТО сообщение: {message_text}"))
            logging.info("[%s/%s] ВЗЯТО сообщение: %s", index, total, message_text)

            if dry_run:
                x, y = random.choice(inputs)
                result_line = f"[{index}/{total}] НЕ ОТПРАВЛЕНО (тестовый режим). Текст: {message_text}"
                ui_events.put(("log", f"[ТЕСТ] Поле: X={x}, Y={y}"))
                ui_events.put(("log", result_line))
                logging.info("%s | поле=(%s,%s)", result_line, x, y)
            else:
                try:
                    send_message(message_text, inputs)
                    # Enter was pressed; the target app/service does not expose a delivery receipt here.
                    result_line = f"[{index}/{total}] КОМАНДА ОТПРАВКИ ВЫПОЛНЕНА (Enter нажат; подтверждения доставки нет). Текст: {message_text}"
                    ui_events.put(("log", result_line))
                    logging.info("%s", result_line)
                    ui_events.put(("sent", 1))
                except pyautogui.FailSafeException:
                    raise
                except Exception as send_exc:
                    result_line = f"[{index}/{total}] НЕ ОТПРАВЛЕНО: {type(send_exc).__name__}: {send_exc}. Текст: {message_text}"
                    ui_events.put(("log", result_line))
                    logging.exception("%s", result_line)
                    ui_events.put(("message_error", result_line))

            ui_events.put(("processed", 1))

            if not wait_or_stop(1):

                break

        ui_events.put(("status", "Остановлено" if stop_event.is_set() else "Список обработан"))

    except pyautogui.FailSafeException:

        logging.warning("Аварийная остановка PyAutoGUI")

        ui_events.put(("status", "Аварийная остановка мышью"))

    except Exception as exc:

        logging.exception("Ошибка бота")

        ui_events.put(("error", f"{type(exc).__name__}: {exc}"))

    finally:

        pause_event.clear()
        ui_events.put(("finished", ""))


def start_bot():

    global worker

    if worker and worker.is_alive():

        return

    try:

        messages = load_messages()
        chosen_category = category_run_var.get() if "category_run_var" in globals() else "Все категории"
        if chosen_category and chosen_category != "Все категории":
            messages = [item for item in messages if item.get("category", "Общее") == chosen_category]
            if not messages:
                raise ValueError(f"В категории «{chosen_category}» нет сообщений.")

        inputs = read_coordinates()

    except Exception as exc:

        messagebox.showerror("Ошибка настроек", str(exc))

        return

    dry_run = test_mode.get()

    if not dry_run and not messagebox.askyesno("Подтверждение отправки", "Тестовый режим отключён.\n\nПрограмма будет вставлять сообщения в выбранное окно. Проверь координаты и соблюдай правила Twitch.\n\nНачать?"):

        return

    if not save_settings(show_error=True):

        return

    stop_event.clear()

    pause_event.clear()

    stats.update(sent=0, processed=0, total=len(messages), started_at=time.monotonic(), errors=0)

    update_stats()

    start_button.config(state="disabled")

    pause_button.config(state="normal", text="Пауза")

    stop_button.config(state="normal")

    ui_events.put(("log", f"Загружено сообщений: {len(messages)}"))

    ui_events.put(("log", f"Поле №1: {tuple(inputs[0])}; поле №2: {tuple(inputs[1])}"))

    ui_events.put(("log", f"Тестовый режим: {'ДА' if dry_run else 'НЕТ'}"))

    worker = threading.Thread(target=run_bot, args=(messages, dry_run, inputs, True), daemon=True)

    worker.start()


def pause_bot():

    if pause_event.is_set():

        pause_event.clear()

        pause_button.config(text="Пауза")

        ui_events.put(("status", "Продолжаем"))

    else:

        pause_event.set()

        pause_button.config(text="Продолжить")

        ui_events.put(("status", "Пауза"))


def stop_bot():

    stop_event.set()

    pause_event.clear()

    ui_events.put(("status", "Останавливаемся…"))


def record_run_history(elapsed_seconds):

    """Сохраняет краткую статистику запуска без содержимого сообщений."""

    record = {

        "time": datetime.now().isoformat(timespec="seconds"),

        "total": int(stats.get("total", 0)),

        "processed": int(stats.get("processed", 0)),

        "sent": int(stats.get("sent", 0)),

        "errors": int(stats.get("errors", 0)),

        "duration_seconds": int(elapsed_seconds),

        "test_mode": bool(test_mode.get()) if "test_mode" in globals() else True,

    }

    try:

        with RUN_HISTORY_FILE.open("a", encoding="utf-8") as handle:

            handle.write(json.dumps(record, ensure_ascii=False) + "\n")

    except OSError:

        logging.exception("Не удалось записать историю запусков")


def show_run_history():

    lines = []

    try:

        if RUN_HISTORY_FILE.exists():

            for raw in RUN_HISTORY_FILE.read_text(encoding="utf-8").splitlines()[-20:]:

                try:

                    item = json.loads(raw)

                    mode = "ТЕСТ" if item.get("test_mode", True) else "ОТПРАВКА"

                    lines.append(f"{item.get('time', '—')} | {mode} | обработано {item.get('processed', 0)}/{item.get('total', 0)} | отправлено {item.get('sent', 0)} | ошибок {item.get('errors', 0)} | {item.get('duration_seconds', 0)} сек.")

                except (ValueError, TypeError):

                    continue

    except OSError as exc:

        messagebox.showerror("История запусков", str(exc), parent=root)

        return

    messagebox.showinfo("Последние запуски", "\n".join(lines) if lines else "История запусков пока пуста.", parent=root)


def export_log_csv():

    """Экспортирует отображаемый журнал в CSV."""

    from tkinter import filedialog

    target = filedialog.asksaveasfilename(parent=root, title="Экспорт журнала", defaultextension=".csv",

        filetypes=[("CSV", "*.csv")], initialfile="psyhochat_log.csv")

    if not target:

        return

    try:

        with open(target, "w", newline="", encoding="utf-8-sig") as handle:

            writer = csv.writer(handle)

            writer.writerow(["Время экспорта", datetime.now().isoformat(timespec="seconds")])

            writer.writerow(["Запись журнала"])

            writer.writerows([[line] for line in log_history])

        status_var.set("Журнал экспортирован")

    except OSError as exc:

        messagebox.showerror("Экспорт журнала", str(exc), parent=root)


def update_stats():

    sent_var.set(f"Команд отправки: {stats['sent']}   Обработано: {stats['processed']} / {stats['total']}")

    progress_bar["maximum"] = max(1, stats["total"])

    progress_bar["value"] = stats["processed"]

    if "progress_caption" in globals():

        total = max(0, int(stats.get("total", 0)))

        processed = max(0, int(stats.get("processed", 0)))

        pct = int(processed * 100 / total) if total else 0

        progress_caption.set(f"Выполнение: {processed} из {total} · {pct}%")

    if "current_action_var" in globals():

        current_action_var.set("Текущее действие: " + ("выполнение задачи" if worker and worker.is_alive() else "ожидание запуска"))


def poll_events():

    try:

        while True:

            kind, value = ui_events.get_nowait()

            if kind == "log":

                log_history.append(str(value))

                render_log_history()

            elif kind == "status":

                status_var.set(value)

                try:

                    palette = PALETTES.get(theme_var.get(), PALETTES["Тёмная"])

                    status_pill.configure(text="●  " + str(value).upper()[:26], fg=palette["accent"])

                except (NameError, tk.TclError):

                    pass

            elif kind == "countdown":

                if "countdown_var" in globals():

                    countdown_var.set("Следующее действие: " + (f"через {value} сек." if value else "сейчас"))

            elif kind == "error":

                stats["errors"] += 1

                status_var.set("Ошибка")

                log_history.append("ОШИБКА: " + str(value))

                render_log_history()

                messagebox.showerror("Ошибка бота", value)

            elif kind == "message_error":

                stats["errors"] += 1
                update_stats()

            elif kind == "sent":

                stats["sent"] += value

                update_stats()

            elif kind == "processed":

                stats["processed"] += value

                update_stats()

            elif kind == "finished":

                if "countdown_var" in globals():

                    countdown_var.set("Следующее действие: —")

                start_button.config(state="normal")

                pause_button.config(state="disabled", text="Пауза")

                stop_button.config(state="disabled")

                pause_event.clear()

                elapsed = max(0, int(time.monotonic() - stats["started_at"])) if stats.get("started_at") else 0

                record_run_history(elapsed)

    except queue.Empty:

        pass

    root.after(150, poll_events)


def capture_coordinate(which):

    """Даёт 3 секунды на наведение мыши, затем сохраняет координату."""

    global capture_target, capture_after_id

    if worker and worker.is_alive():

        messagebox.showinfo("Выбор координаты", "Сначала останови текущий запуск.")

        return

    if which not in (1, 2):

        return

    if capture_after_id is not None:

        try:

            root.after_cancel(capture_after_id)

        except tk.TclError:

            pass

    capture_target = which

    status_var.set("Наведи курсор на нужное поле — запись через 3 секунды…")

    capture_after_id = root.after(3000, finish_capture)


def finish_capture():

    global capture_target, capture_after_id

    capture_after_id = None

    if capture_target is None:

        return

    try:

        x, y = pyautogui.position()

        screen_w, screen_h = pyautogui.size()

        if not (0 <= x < screen_w and 0 <= y < screen_h):

            raise ValueError("Курсор находится за пределами доступной области экрана.")

        entries = {"x1": x1_entry, "y1": y1_entry, "x2": x2_entry, "y2": y2_entry}

        entries["x" + str(capture_target)].delete(0, "end")

        entries["x" + str(capture_target)].insert(0, str(x))

        entries["y" + str(capture_target)].delete(0, "end")

        entries["y" + str(capture_target)].insert(0, str(y))

        if save_settings():

            status_var.set(f"Координаты поля №{capture_target}: X={x}, Y={y}")

        else:

            status_var.set("Координаты изменены, но настройки не удалось сохранить")

    except Exception as exc:

        messagebox.showerror("Ошибка координат", str(exc))

    capture_target = None


def edit_messages():

    """Редактор сообщений с проверкой, предпросмотром и сохранением без потери файла."""

    editor = tk.Toplevel(root)

    editor.title("Редактор сообщений · Psyhochat 4.3 Studio")

    editor.geometry("860x620")

    editor.minsize(680, 480)

    editor.transient(root)

    editor.columnconfigure(0, weight=1)

    editor.rowconfigure(1, weight=1)

    header = ttk.Frame(editor, padding=(16, 14, 16, 8))

    header.grid(row=0, column=0, sticky="ew")

    ttk.Label(header, text="Редактор сообщений", font=("Segoe UI", 16, "bold")).pack(anchor="w")

    ttk.Label(header, text="Формат: интервал в секундах | текст. Интервал — от 30 до 86400 секунд. Строки с # — комментарии.", wraplength=800).pack(anchor="w", pady=(4, 0))

    work = ttk.Frame(editor, padding=(16, 0, 16, 8))

    work.grid(row=1, column=0, sticky="nsew")

    work.columnconfigure(1, weight=1)

    work.rowconfigure(0, weight=1)

    line_numbers = tk.Text(work, width=4, padx=5, takefocus=0, state="disabled", wrap="none", relief="flat", borderwidth=0)

    line_numbers.grid(row=0, column=0, sticky="ns")

    text_box = tk.Text(work, wrap="none", undo=True, maxundo=-1, font=("Consolas", 11), padx=12, pady=10, relief="flat", borderwidth=0, highlightthickness=1, highlightbackground="#30313d", highlightcolor="#ff3d81")

    text_box.grid(row=0, column=1, sticky="nsew")

    yscroll = ttk.Scrollbar(work, orient="vertical", command=text_box.yview)

    yscroll.grid(row=0, column=2, sticky="ns")

    xscroll = ttk.Scrollbar(work, orient="horizontal", command=text_box.xview)

    xscroll.grid(row=1, column=1, sticky="ew")

    text_box.configure(yscrollcommand=yscroll.set, xscrollcommand=xscroll.set)

    try:

        original = MESSAGES_FILE.read_text(encoding="utf-8-sig")

    except OSError:

        original = "# Формат: секунды|текст\n60|Привет чату!\n"

    text_box.insert("1.0", original)

    validation_var = tk.StringVar(value="Готов к проверке")

    def update_lines(_event=None):

        count = int(text_box.index("end-1c").split(".")[0])

        line_numbers.configure(state="normal")

        line_numbers.delete("1.0", "end")

        line_numbers.insert("1.0", "\n".join(str(i) for i in range(1, count + 1)))

        line_numbers.configure(state="disabled")

        line_numbers.yview_moveto(text_box.yview()[0])

        text_box.tag_remove("invalid_line", "1.0", "end")

        try:

            parsed = parse_messages_text(text_box.get("1.0", "end-1c"))

            validation_var.set(f"✓ Проверка пройдена · сообщений: {len(parsed)}")

        except ValueError as exc:

            error_text = str(exc)

            validation_var.set(f"Проверь формат: {error_text}")

            match = re.search(r"Строка (\d+):", error_text)

            if match:

                line_no = int(match.group(1))

                text_box.tag_add("invalid_line", f"{line_no}.0", f"{line_no}.end")

        colors = PALETTES.get(theme_var.get(), PALETTES["Тёмная"])

        text_box.tag_configure("invalid_line", background=colors["select"], foreground=colors["fg"])

    def insert_template():

        text_box.insert("insert", "60|Новое сообщение\n")

        text_box.focus_set()

        update_lines()

    def preview():

        try:

            parsed = parse_messages_text(text_box.get("1.0", "end-1c"))

        except ValueError as exc:

            messagebox.showerror("Ошибка проверки", str(exc), parent=editor)

            return

        sample = "\n".join(f"{i}. [{item['delay']:g} сек.] {item['text']}" for i, item in enumerate(parsed[:20], 1))

        if len(parsed) > 20:

            sample += f"\n… и ещё {len(parsed) - 20} сообщений"

        messagebox.showinfo("Предпросмотр списка", sample, parent=editor)

    def save_file():

        content = text_box.get("1.0", "end-1c")

        try:

            parsed = parse_messages_text(content)

            temp_file = MESSAGES_FILE.with_suffix(".txt.tmp")

            temp_file.write_text(content, encoding="utf-8")

            if MESSAGES_FILE.exists():

                try:

                    MESSAGES_FILE.with_suffix(".txt.bak").write_bytes(MESSAGES_FILE.read_bytes())

                except OSError as backup_exc:

                    logging.warning("Не удалось создать резервную копию messages.txt: %s", backup_exc)

            temp_file.replace(MESSAGES_FILE)

            ui_events.put(("log", f"Файл messages.txt сохранён и проверен: {len(parsed)} сообщений."))

            messagebox.showinfo("Сохранено", f"Проверка пройдена. Сохранено сообщений: {len(parsed)}", parent=editor)

            editor.destroy()

        except Exception as exc:

            messagebox.showerror("Не удалось сохранить", str(exc), parent=editor)

    text_box.bind("<KeyRelease>", update_lines)

    text_box.bind("<MouseWheel>", lambda _e: editor.after_idle(update_lines))

    footer = ttk.Frame(editor, padding=(16, 4, 16, 14))

    footer.grid(row=2, column=0, sticky="ew")

    footer.columnconfigure(0, weight=1)

    ttk.Label(footer, textvariable=validation_var, wraplength=420).grid(row=0, column=0, sticky="w", pady=(0, 8))

    actions = ttk.Frame(footer)

    actions.grid(row=1, column=0, sticky="ew")

    ttk.Button(actions, text="+ Добавить строку", command=insert_template).pack(side="left")

    ttk.Button(actions, text="Предпросмотр", command=preview).pack(side="left", padx=6)

    ttk.Button(actions, text="Отмена", command=editor.destroy).pack(side="right")

    ttk.Button(actions, text="Сохранить и проверить", command=save_file).pack(side="right", padx=6)

    update_lines()


def current_profile_snapshot():

    return {

        "theme": theme_var.get(),

        "coords": [[int(x1_entry.get()), int(y1_entry.get())], [int(x2_entry.get()), int(y2_entry.get())]],

        "test_mode": test_mode.get(),

    }


def refresh_profile_list(select_name=None):

    names = ["По умолчанию"] + sorted(profiles_data.keys(), key=str.casefold)

    profile_selector.configure(values=names)

    target = select_name or profile_var.get()

    profile_var.set(target if target in names else "По умолчанию")

    if "profile_count_var" in globals():

        profile_count_var.set(str(len(profiles_data)))

    if "profile_summary_var" in globals():

        profile_summary_var.set("●  " + profile_var.get())


def save_profile():

    name = profile_var.get().strip()

    if not name or name == "По умолчанию":

        name = simpledialog.askstring("Новый профиль", "Название профиля:", parent=root)

        if not name or not name.strip():

            return

        name = name.strip()

    try:

        profiles_data[name] = current_profile_snapshot()

    except (ValueError, tk.TclError) as exc:

        messagebox.showerror("Профиль", f"Проверь координаты: {exc}")

        return

    profile_var.set(name)

    refresh_profile_list(name)

    save_settings()

    status_var.set(f"Профиль «{name}» сохранён")


def load_profile(_event=None):

    name = profile_var.get()

    if name == "По умолчанию":

        data = {"theme": default_profile_data["theme"], "coords": [list(default_profile_data["coords"][0]), list(default_profile_data["coords"][1])], "test_mode": default_profile_data["test_mode"]}

    else:

        data = profiles_data.get(name)

        if not data:

            return

    try:

        coords = data["coords"]

        for entry, value in zip((x1_entry, y1_entry, x2_entry, y2_entry), (coords[0][0], coords[0][1], coords[1][0], coords[1][1])):

            entry.delete(0, "end")

            entry.insert(0, str(value))

        test_mode.set(bool(data.get("test_mode", True)))

        if "mode_var" in globals():

            mode_var.set("ТЕСТОВЫЙ РЕЖИМ ВКЛЮЧЁН" if test_mode.get() else "РЕЖИМ ОТПРАВКИ")

        apply_theme(data.get("theme", "Тёмная"))

        if save_settings():

            status_var.set(f"Загружен профиль: {name}")

        else:

            status_var.set(f"Профиль «{name}» применён, но не сохранён на диск")

    except (KeyError, TypeError, ValueError, tk.TclError) as exc:

        messagebox.showerror("Профиль", f"Не удалось загрузить профиль: {exc}")


def rename_profile():

    old_name = profile_var.get()

    if old_name == "По умолчанию" or old_name not in profiles_data:

        messagebox.showinfo("Профили", "Сначала выбери сохранённый профиль.")

        return

    new_name = simpledialog.askstring("Переименовать профиль", "Новое название:", initialvalue=old_name, parent=root)

    if not new_name or not new_name.strip():

        return

    new_name = new_name.strip()

    if new_name == "По умолчанию":

        messagebox.showerror("Профили", "Это название зарезервировано.")

        return

    if new_name != old_name and new_name in profiles_data:

        messagebox.showerror("Профили", "Профиль с таким названием уже существует.")

        return

    profiles_data[new_name] = profiles_data.pop(old_name)

    profile_var.set(new_name)

    refresh_profile_list(new_name)

    save_settings()

    status_var.set(f"Профиль переименован: {new_name}")


def duplicate_profile():

    source = profile_var.get()

    if source == "По умолчанию":

        data = current_profile_snapshot()

        suggested = "Копия профиля"

    else:

        data = profiles_data.get(source, current_profile_snapshot())

        suggested = f"{source} — копия"

    name = simpledialog.askstring("Дублировать профиль", "Название копии:", initialvalue=suggested, parent=root)

    if not name or not name.strip():

        return

    name = name.strip()

    if name == "По умолчанию" or name in profiles_data:

        messagebox.showerror("Профили", "Название занято или зарезервировано.")

        return

    profiles_data[name] = {"theme": data["theme"], "coords": [list(data["coords"][0]), list(data["coords"][1])], "test_mode": bool(data.get("test_mode", True))}

    profile_var.set(name)

    refresh_profile_list(name)

    save_settings()

    status_var.set(f"Создан профиль: {name}")


def delete_profile():

    name = profile_var.get()

    if name == "По умолчанию" or name not in profiles_data:

        messagebox.showinfo("Профили", "Выбери сохранённый профиль для удаления.")

        return

    if not messagebox.askyesno("Удаление профиля", f"Удалить профиль «{name}»?"):

        return

    profiles_data.pop(name, None)

    profile_var.set("По умолчанию")

    refresh_profile_list("По умолчанию")

    save_settings()

    status_var.set(f"Профиль «{name}» удалён")


# СЕКТОР 3/6 — ЖИЗНЕННЫЙ ЦИКЛ И ОСНОВНОЙ РАБОЧИЙ ПОТОК
def on_close():
    try:
        _ai_stop_event.set()
    except NameError:
        pass

    """Закрывает окно после завершения рабочего потока."""

    global closing

    if closing:

        return

    if worker and worker.is_alive():

        if not messagebox.askyesno("Выход", "Работа ещё идёт. Остановить и выйти после завершения текущего действия?"):

            return

        closing = True

        stop_event.set()

        pause_event.clear()

        status_var.set("Остановка перед закрытием…")

        start_button.config(state="disabled")

        pause_button.config(state="disabled")

        stop_button.config(state="disabled")

        root.after(100, finish_close_when_stopped)

        return

    _cancel_pending_callbacks()
    try:
        if "_gym_bot_panel" in globals():
            _gym_bot_panel.stop()
    except Exception:
        pass
    save_settings()
    root.destroy()


def finish_close_when_stopped():

    if worker and worker.is_alive():

        root.after(100, finish_close_when_stopped)

        return

    _cancel_pending_callbacks()
    try:
        if "_gym_bot_panel" in globals():
            _gym_bot_panel.stop()
    except Exception:
        pass
    save_settings()
    root.destroy()


def _cancel_pending_callbacks():
    """Отменяет все известные отложенные callbacks перед уничтожением окна."""
    for callback_name in ("capture_after_id", "_gradient_after_id", "_leaf_after_id", "_draft_after_id"):
        callback_id = globals().get(callback_name)
        if callback_id:
            try:
                root.after_cancel(callback_id)
            except (tk.TclError, RuntimeError):
                pass


# СЕКТОР 4/6 — UI И НАВИГАЦИЯ

# Improve rendering on high-DPI Windows displays. Ignore unsupported environments.
if sys.platform == "win32":
    try:
        import ctypes
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            ctypes.windll.user32.SetProcessDPIAware()
    except Exception:
        pass

root = tk.Tk()

# Window icon; the EXE icon is also set by build_exe_windows.bat.
try:
    root.iconbitmap(resource_path("psyhochat.ico"))
except (tk.TclError, OSError):
    logging.warning("Не удалось загрузить иконку окна", exc_info=True)

root.title("Psyhochat Studio | 5.10 — Lava Edition")
root.wm_attributes("-alpha", 1.0)

root.geometry("1460x960")

root.minsize(1080, 720)

root.configure(bg="#080304")

settings_data = load_settings()

profiles_data = settings_data.get("profiles", {})

default_profile_data = {"theme": settings_data["theme"], "coords": [list(settings_data["coords"][0]), list(settings_data["coords"][1])], "test_mode": settings_data.get("test_mode", True)}

style = ttk.Style(root)

try:

    style.theme_use("clam")

except tk.TclError:

    pass

style.configure("Card.TLabelframe", padding=16, relief="flat", borderwidth=1)

style.configure("Card.TLabelframe.Label", font=("Segoe UI", 10, "bold"))

style.configure("Accent.TButton", padding=(18, 12), font=("Segoe UI", 10, "bold"), relief="flat")

style.configure("Big.TLabel", font=("Segoe UI", 21, "bold"))

style.configure("Muted.TLabel", font=("Segoe UI", 9))

style.configure("TNotebook", background="#080304", borderwidth=0, tabmargins=0, relief="flat", bordercolor="#080304", lightcolor="#080304", darkcolor="#080304")

style.layout("TNotebook", [("Notebook.client", {"sticky": "nswe"})])

# Hide default tabs: navigation is handled by the custom sidebar.

style.layout("TNotebook.Tab", [])

style.configure("TNotebook.Tab", padding=0)

style.configure("TProgressbar", thickness=17)
style.configure("TSeparator", background="#303030")
style.configure("TNotebook.Tab", padding=(14, 9), font=("Segoe UI", 9, "bold"))

style.configure("AccentStripe.TFrame", background="#ff3d81")
style.configure("Section.TLabel", font=("Segoe UI", 11, "bold"))
style.configure("Micro.TLabel", font=("Segoe UI", 8))

style.configure("Primary.TButton", padding=(22, 15), font=("Segoe UI", 12, "bold"), relief="flat")

style.configure("Danger.TButton", padding=(20, 14), font=("Segoe UI", 13, "bold"), relief="flat")

style.configure("Metric.TLabelframe", padding=12, relief="flat", borderwidth=1)

style.configure("Metric.TLabelframe.Label", font=("Segoe UI", 9, "bold"))

style.configure("Compact.TLabelframe", padding=10, relief="flat", borderwidth=1)

style.configure("Compact.TLabelframe.Label", font=("Segoe UI", 9, "bold"))

style.configure("ActiveProfile.TLabelframe", padding=10, relief="solid", borderwidth=2)

style.configure("ActiveProfile.TLabelframe.Label", font=("Segoe UI", 9, "bold"))

style.configure("Status.TLabel", font=("Segoe UI", 11, "bold"))

shell = tk.Frame(root, bg="#101116")

shell.pack(fill="both", expand=True)

shell.grid_rowconfigure(0, weight=1)

shell.grid_columnconfigure(1, weight=1)

sidebar = tk.Frame(shell, bg="#111827", width=252, highlightthickness=0)

sidebar.grid(row=0, column=0, sticky="ns")

sidebar.grid_propagate(False)

main_area = tk.Frame(shell, bg="#101116")

main_area.grid(row=0, column=1, sticky="nsew")

main_area.grid_rowconfigure(1, weight=1)

main_area.grid_columnconfigure(0, weight=1)

# Animated autumn-leaf background layers. They stay behind the interface,
# so buttons, text fields and tabs remain fully interactive.
sidebar_leaf_canvas = tk.Canvas(sidebar, bg="#111827", bd=0, highlightthickness=0)
sidebar_leaf_canvas.place(x=0, y=0, relwidth=1, relheight=1)
sidebar_leaf_canvas.tk.call("lower", sidebar_leaf_canvas._w)
main_leaf_canvas = tk.Canvas(main_area, bg="#101116", bd=0, highlightthickness=0)
main_leaf_canvas.place(x=0, y=0, relwidth=1, relheight=1)
main_leaf_canvas.tk.call("lower", main_leaf_canvas._w)

brand_box = tk.Frame(sidebar, bg="#17181f", highlightthickness=1, highlightbackground="#2b2b35")

brand_box.pack(fill="x", padx=22, pady=(28, 32))

brand_title = tk.Canvas(brand_box, height=34, width=210, bg="#17181f", bd=0, highlightthickness=0)
brand_title.pack(anchor="w", fill="x")
brand_title_font = tkfont.Font(family="Segoe UI", size=19, weight="bold")

tk.Label(brand_box, text="STUDIO EDITION  /  v5.0", bg="#111827", fg="#A6B0C3", font=("Consolas", 8, "bold")).pack(anchor="w", pady=(6, 0))

brand_glow = tk.Canvas(brand_box, height=5, width=190, bg="#17181f", bd=0, highlightthickness=0)
brand_glow.pack(anchor="w", pady=(15, 0))

tk.Label(brand_box, text="STREAM TOOLKIT  •  LOCAL", bg="#111827", fg="#7D8AA5", font=("Consolas", 7, "bold")).pack(anchor="w", pady=(8, 0))

tk.Label(sidebar, text="РАБОЧЕЕ ПРОСТРАНСТВО", bg="#111827", fg="#7D8AA5", font=("Segoe UI", 8, "bold")).pack(anchor="w", padx=22, pady=(0, 9))

nav_area = tk.Frame(sidebar, bg="#111827")

nav_area.pack(fill="x", padx=12)

header = tk.Frame(main_area, bg="#0B1020", height=92, highlightthickness=1, highlightbackground="#282832")

header.grid(row=0, column=0, sticky="ew", padx=30, pady=(24, 14))

header.grid_columnconfigure(1, weight=1)

page_title = tk.StringVar(value="Обзор")

sidebar_visible = True

def toggle_sidebar():

    """Показывает/скрывает навигационную панель без потери текущей страницы."""

    global sidebar_visible

    colors = PALETTES.get(theme_var.get(), PALETTES["Тёмная"])

    if sidebar_visible:

        sidebar.grid_remove()

        main_area.grid_configure(column=0)

        shell.grid_columnconfigure(0, weight=1)

        shell.grid_columnconfigure(1, weight=0)

        sidebar_visible = False

        sidebar_toggle.configure(text="☰")

    else:

        sidebar.grid()

        main_area.grid_configure(column=1)

        shell.grid_columnconfigure(0, weight=0)

        shell.grid_columnconfigure(1, weight=1)

        sidebar_visible = True

        sidebar_toggle.configure(text="☰")

    sidebar_toggle.configure(bg=colors["button"], fg=colors["accent"], activebackground=colors["active"])

sidebar_toggle = tk.Button(header, text="☰", command=toggle_sidebar, bd=0, relief="flat", padx=12, pady=9,

                            cursor="hand2", font=("Segoe UI", 15, "bold"), bg="#1B2338", fg="#FF3D81",

                            activebackground="#252F4B", activeforeground="#FFFFFF", highlightthickness=0)

sidebar_toggle.grid(row=0, column=0, rowspan=2, sticky="w", padx=(0, 14))

title_canvas = tk.Canvas(header, width=440, height=39, bg="#101116", bd=0, highlightthickness=0)
title_canvas.grid(row=0, column=1, sticky="w")
title_font = tkfont.Font(family="Segoe UI", size=24, weight="bold")

tk.Label(header, text="ПАНЕЛЬ  /  УПРАВЛЕНИЕ СООБЩЕНИЯМИ И КОНФИГУРАЦИЕЙ", bg="#101116", fg="#858897", font=("Segoe UI", 8, "bold")).grid(row=1, column=1, sticky="w", pady=(2, 0))

status_pill = tk.Label(header, text="●  СИСТЕМА ГОТОВА", bg="#202129", fg="#ff7188", font=("Segoe UI", 9, "bold"), padx=14, pady=9)

status_pill.grid(row=0, column=2, rowspan=2, sticky="e", padx=(12, 0))

# Animated red/pink/orange gradient typography and a moving accent beam.
_gradient_phase = 0
_gradient_after_id = None
_leaf_frame = 0
_leaf_after_id = None
_leaf_layers = []

def _new_leaf(canvas, initial=False):
    width = max(canvas.winfo_width(), 260)
    height = max(canvas.winfo_height(), 420)
    return {
        "x": random.uniform(0, width),
        "y": random.uniform(0, height) if initial else random.uniform(-70, -12),
        "size": random.uniform(7, 16),
        "speed": random.uniform(0.8, 2.1),
        "drift": random.uniform(-0.75, 0.75),
        "phase": random.uniform(0, math.tau),
        "spin": random.uniform(0.035, 0.095),
        "color_mix": random.uniform(0.08, 0.48),
        "id": None,
    }

for _leaf_canvas in (main_leaf_canvas, sidebar_leaf_canvas):
    _leaf_layers.append((_leaf_canvas, [_new_leaf(_leaf_canvas, True) for _ in range(24 if _leaf_canvas is main_leaf_canvas else 12)]))

def _hex_rgb(value):
    value = value.lstrip("#")
    return tuple(int(value[i:i + 2], 16) for i in (0, 2, 4))

def _mix_color(a, b, amount):
    aa, bb = _hex_rgb(a), _hex_rgb(b)
    return "#%02x%02x%02x" % tuple(round(aa[i] + (bb[i] - aa[i]) * amount) for i in range(3))

def _gradient_color(position, phase=0):
    stops = ("#ff3030", "#ff3d72", "#ff7755", "#ff3030")
    value = (position + phase) % 1.0
    scaled = value * (len(stops) - 1)
    index = min(int(scaled), len(stops) - 2)
    return _mix_color(stops[index], stops[index + 1], scaled - index)

def _draw_gradient_text(canvas, text, font, phase, height):
    """Обновляет существующие Canvas items, не создавая их заново на каждом кадре."""
    text = str(text)
    width = max(canvas.winfo_width(), 300)
    ids = getattr(canvas, "_gradient_text_ids", [])
    if len(ids) != len(text):
        for item_id in ids:
            canvas.delete(item_id)
        ids = []
        x = 1
        for char in text:
            ids.append(canvas.create_text(x, height / 2, text=char, anchor="w", font=font,
                                          fill="#ff3030", tags="gradient_text"))
            x += font.measure(char)
        canvas._gradient_text_ids = ids
        canvas._gradient_text_value = text
    x = 1
    for index, (char, item_id) in enumerate(zip(text, ids)):
        canvas.coords(item_id, x, height / 2)
        canvas.itemconfigure(item_id, fill=_gradient_color(index / max(len(text), 1), phase), font=font, text=char)
        x += font.measure(char)
    canvas.tag_raise("gradient_text")

def _animate_falling_leaves():
    """Плавно перемещает уже созданные листья без мерцания и пересоздания объектов."""
    global _leaf_frame, _leaf_after_id
    if not root.winfo_exists():
        return
    if "animations_var" in globals() and not animations_var.get():
        _leaf_after_id = root.after(500, _animate_falling_leaves)
        return
    _leaf_frame += 1
    colors = PALETTES.get(theme_var.get(), PALETTES["Тёмная"])
    accent = colors["accent"]
    speed_factor = max(0.5, min(2.0, float(animation_speed_var.get()))) if "animation_speed_var" in globals() else 1.0
    intensity = max(1, min(3, int(animation_intensity_var.get()))) if "animation_intensity_var" in globals() else 2
    for canvas, leaves in _leaf_layers:
        if not canvas.winfo_exists():
            continue
        width = max(canvas.winfo_width(), 1)
        height = max(canvas.winfo_height(), 1)
        canvas_bg = colors["bg"] if canvas is main_leaf_canvas else ("#111827" if theme_var.get() == "Тёмная" else colors["panel"])
        # Avoid issuing redundant configure calls on every animation frame.
        if getattr(canvas, "_leaf_bg", None) != canvas_bg:
            canvas.configure(bg=canvas_bg)
            canvas._leaf_bg = canvas_bg
        active_count = max(6, int(len(leaves) * intensity / 3))
        for leaf_index, leaf in enumerate(leaves):
            if leaf_index >= active_count:
                for hidden_key in ("id", "vein_id"):
                    if leaf.get(hidden_key) is not None:
                        canvas.itemconfigure(leaf[hidden_key], state="hidden")
                continue
            leaf["y"] += leaf["speed"] * speed_factor
            leaf["x"] += leaf["drift"] * speed_factor + math.sin(_leaf_frame * leaf["spin"] + leaf["phase"]) * 0.8 * speed_factor
            if leaf["y"] > height + 30 or leaf["x"] < -35 or leaf["x"] > width + 35:
                # Keep existing canvas item IDs so the animation does not flash.
                polygon_id, vein_id = leaf.get("id"), leaf.get("vein_id")
                leaf.update(_new_leaf(canvas, False))
                leaf["id"], leaf["vein_id"] = polygon_id, vein_id
                leaf["x"] = random.uniform(0, width)
            size = leaf["size"]
            x, y = leaf["x"], leaf["y"]
            sway = math.sin(_leaf_frame * leaf["spin"] + leaf["phase"]) * size * 0.35
            color = _mix_color(accent, "#FFB15C", leaf["color_mix"])
            points = [x, y-size, x+size*0.62+sway, y-size*0.25, x+size*0.48+sway, y+size*0.55, x, y+size, x-size*0.48+sway, y+size*0.55, x-size*0.62+sway, y-size*0.25]
            vein = [x, y-size*0.65, x+sway*0.4, y+size*0.72]
            if leaf.get("id") is None:
                leaf["id"] = canvas.create_polygon(points, fill=color, outline="", smooth=True, tags="falling_leaf")
                leaf["vein_id"] = canvas.create_line(*vein, fill=_mix_color(color, canvas_bg, 0.42), width=1, tags="falling_leaf")
            else:
                canvas.coords(leaf["id"], *points)
                canvas.itemconfigure(leaf["id"], fill=color, state="normal")
                canvas.coords(leaf["vein_id"], *vein)
                canvas.itemconfigure(leaf["vein_id"], fill=_mix_color(color, canvas_bg, 0.42), state="normal")
    interval = max(22, int(45 / speed_factor))
    _leaf_after_id = root.after(interval, _animate_falling_leaves)

def _animate_branding():
    """Ненавязчивая анимация градиента, бликов, рамки и индикаторов интерфейса."""
    global _gradient_phase, _gradient_after_id
    if not root.winfo_exists():
        return
    if "animations_var" in globals() and not animations_var.get():
        _gradient_after_id = root.after(500, _animate_branding)
        return
    speed_factor = max(0.5, min(2.0, float(animation_speed_var.get()))) if "animation_speed_var" in globals() else 1.0
    intensity = max(1, min(3, int(animation_intensity_var.get()))) if "animation_intensity_var" in globals() else 2
    _gradient_phase = (_gradient_phase + 0.012 * speed_factor) % 1.0
    pulse = (math.sin(_gradient_phase * math.tau * 2) + 1) / 2
    colors = PALETTES.get(theme_var.get(), PALETTES["Тёмная"]) if "theme_var" in globals() else PALETTES["Тёмная"]

    # Градиентный заголовок с маленькими движущимися бликами.
    title_canvas.configure(bg=colors["bg"])
    title_canvas.delete("sparkle")
    title_width = max(title_canvas.winfo_width(), 300)
    for i in range(4):
        sx = int(((_gradient_phase * 1.35 + i * 0.29) % 1.0) * max(title_width - 8, 1))
        sy = 5 + ((i * 9 + int(_gradient_phase * 100)) % 25)
        sparkle_color = _gradient_color((i / 4) + _gradient_phase, 0.15)
        title_canvas.create_oval(sx, sy, sx + 2, sy + 2, fill=sparkle_color, outline="", tags="sparkle")
    _draw_gradient_text(title_canvas, page_title.get(), title_font, _gradient_phase, 39)

    # Бренд: градиент букв и бегущий световой импульс.
    brand_title.configure(bg=colors["panel"])
    brand_text = "✦  PSYHOCHAT"
    brand_ids = getattr(brand_title, "_brand_text_ids", [])
    if len(brand_ids) != len(brand_text):
        brand_title.delete("all")
        brand_ids = []
        x = 1
        for char in brand_text:
            brand_ids.append(brand_title.create_text(x, 17, text=char, anchor="w", font=brand_title_font,
                                fill=colors["accent"], tags="brand_text"))
            x += brand_title_font.measure(char)
        brand_title._brand_text_ids = brand_ids
    x = 1
    for i, (char, item_id) in enumerate(zip(brand_text, brand_ids)):
        brand_title.coords(item_id, x, 17)
        brand_title.itemconfigure(item_id, text=char, font=brand_title_font,
                                  fill=_gradient_color(i / max(len(brand_text), 1), _gradient_phase))
        x += brand_title_font.measure(char)
    brand_glow.configure(bg=colors["panel"])
    if not hasattr(brand_glow, "_beam_ids"):
        brand_glow._beam_ids = (
            brand_glow.create_rectangle(0, 1, 190, 4, fill=colors["border"], outline=""),
            brand_glow.create_rectangle(0, 0, 26, 5, fill=colors["accent"], outline=""),
        )
    base_id, beam_id = brand_glow._beam_ids
    brand_glow.itemconfigure(base_id, fill=colors["border"])
    beam_x = int((_gradient_phase * 1.7 % 1.0) * 170)
    brand_glow.coords(beam_id, beam_x, 0, min(beam_x + 26, 190), 5)
    brand_glow.itemconfigure(beam_id, fill=_mix_color(colors["accent"], "#FFFFFF", 0.12 + pulse * 0.38))

    # Keep widget geometry and borders static: only decorative canvas content animates.
    # This prevents the whole header/frame from appearing to tremble on some systems.
    if "status_pill" in globals() and status_pill.winfo_exists():
        status_pill.configure(fg=colors["accent"])

    # Активный пункт меню слегка расширяет индикатор, не меняя расположение остальных элементов.
    if "nav_indicators" in globals():
        for name, indicator in nav_indicators.items():
            if indicator.winfo_exists():
                active = name == page_title.get()
                # Width is fixed: changing it every frame made the sidebar jitter.
                indicator.configure(width=4 if active else 3,
                                    bg=_mix_color(colors["accent"], "#FFFFFF", pulse * 0.16) if active else colors["panel"])

    interval = max(28, int(70 / speed_factor))
    _gradient_after_id = root.after(interval, _animate_branding)

page_title.trace_add("write", lambda *_: _draw_gradient_text(title_canvas, page_title.get(), title_font, _gradient_phase, 39))

notebook = ttk.Notebook(main_area)

notebook.grid(row=1, column=0, sticky="nsew", padx=30, pady=(0, 26))

dashboard = ttk.Frame(notebook, padding=22)

profiles_tab = ttk.Frame(notebook, padding=22)

editor_tab = ttk.Frame(notebook, padding=22)

logs_tab = ttk.Frame(notebook, padding=22)

notebook.add(dashboard, text="Обзор")

notebook.add(profiles_tab, text="Профили")

notebook.add(editor_tab, text="Сообщения")

notebook.add(logs_tab, text="Логи")

analytics_tab = ttk.Frame(notebook, padding=22)
diagnostics_tab = ttk.Frame(notebook, padding=22)
ai_bot_tab = ttk.Frame(notebook, padding=22)
gym_bot_tab = ttk.Frame(notebook, padding=22)
notebook.add(analytics_tab, text="Аналитика")
notebook.add(diagnostics_tab, text="Диагностика")
notebook.add(ai_bot_tab, text="ИИ бот")
notebook.add(gym_bot_tab, text="GYM BOT")

nav_buttons = {}

nav_indicators = {}

def show_page(tab, label):

    notebook.select(tab)

    page_title.set(label)

    colors = PALETTES.get(theme_var.get(), PALETTES["Тёмная"]) if "theme_var" in globals() else PALETTES["Тёмная"]

    for name, button in nav_buttons.items():

        active = name == label

        button.configure(bg=colors["active"] if active else colors["panel"], fg=colors["accent"] if active else colors["muted"], activebackground=colors["active"], activeforeground=colors["fg"], highlightbackground=colors["active"], highlightthickness=0)

        nav_indicators[name].configure(bg=colors["accent"] if active else colors["panel"])

def add_nav(label, glyph, tab):

    item = tk.Frame(nav_area, bg="#17181f", bd=0, highlightthickness=0)

    item.pack(fill="x", pady=3)

    indicator = tk.Frame(item, bg="#111827", width=3, height=44)

    indicator.pack(side="left", fill="y", padx=(0, 7))

    btn = tk.Button(item, text=f"{glyph}    {label}", command=lambda: show_page(tab, label), anchor="w", bd=0, relief="flat", padx=14, pady=14, cursor="hand2", bg="#111827", fg="#A6B0C3", activebackground="#27334D", activeforeground="#FFFFFF", font=("Segoe UI", 10, "bold"), highlightthickness=0)

    btn.pack(side="left", fill="x", expand=True)

    nav_buttons[label] = btn
    nav_indicators[label] = indicator

    # Ненавязчивое наведение мышью — активный пункт сохраняет свой акцент.
    def on_enter(_event, name=label):
        if page_title.get() != name:
            colors = PALETTES.get(theme_var.get(), PALETTES["Тёмная"])
            nav_buttons[name].configure(bg=colors["button"], fg=colors["fg"])

    def on_leave(_event, name=label):
        colors = PALETTES.get(theme_var.get(), PALETTES["Тёмная"])
        active = page_title.get() == name
        nav_buttons[name].configure(bg=colors["active"] if active else colors["panel"],
                                     fg=colors["accent"] if active else colors["muted"])

    btn.bind("<Enter>", on_enter)
    btn.bind("<Leave>", on_leave)
    return btn

add_nav("Обзор", "▦", dashboard)

add_nav("Профили", "◈", profiles_tab)

add_nav("Сообщения", "≡", editor_tab)

add_nav("Логи", "↳", logs_tab)
add_nav("Аналитика", "▥", analytics_tab)
add_nav("Диагностика", "⚙", diagnostics_tab)
add_nav("ИИ бот", "✦", ai_bot_tab)
add_nav("GYM BOT", "⌁", gym_bot_tab)

sidebar_bottom = tk.Frame(sidebar, bg="#111827")

sidebar_bottom.pack(side="bottom", fill="x", padx=20, pady=22)

tk.Frame(sidebar_bottom, bg="#263247", height=1).pack(fill="x", pady=(0, 13))

tk.Label(sidebar_bottom, text="PSYHOS  •  LOCAL TOOL", bg="#111827", fg="#A6B0C3", font=("Consolas", 8, "bold")).pack(anchor="w")

tk.Label(sidebar_bottom, text="Тестовый режим включён по умолчанию", bg="#111827", fg="#FF4F9A", wraplength=180, justify="left", font=("Segoe UI", 8)).pack(anchor="w", pady=(7, 0))

update_status_var = tk.StringVar(value="Версия 5.10.0")
update_button = tk.Button(sidebar_bottom, text="↻  Проверить обновления", command=lambda: check_for_updates(manual=True),
    anchor="w", bd=0, relief="flat", padx=12, pady=9, cursor="hand2", bg="#20283A", fg="#E8ECF5",
    activebackground="#303D58", activeforeground="#FFFFFF", font=("Segoe UI", 9, "bold"))
update_button.pack(fill="x", pady=(12, 4))
tk.Label(sidebar_bottom, textvariable=update_status_var, bg="#111827", fg="#8D9AAF", font=("Segoe UI", 8)).pack(anchor="w")

def check_for_updates(manual=False):
    if manual:
        update_status_var.set("Проверяю GitHub Releases…")
        update_button.configure(state="disabled")
    def completed(info, error):
        def show_result():
            update_button.configure(state="normal")
            if error:
                update_status_var.set("Не удалось проверить обновления")
                if manual:
                    messagebox.showwarning("Обновления PSYHOS Studio", "Не удалось проверить GitHub Releases.\n" + error)
                return
            if not info["is_newer"]:
                update_status_var.set("Установлена последняя версия · 5.10.0")
                if manual:
                    messagebox.showinfo("PSYHOS Studio", "У тебя установлена последняя версия (5.10.0).")
                return
            update_status_var.set("Доступна версия " + info["version"])
            answer = messagebox.askyesno("Доступно обновление PSYHOS Studio",
                f"Найдена версия {info['version']}.\nТекущая версия: 5.10.0\n\nСкачать и установить обновление сейчас?\nПриложение закроется и запустится снова.")
            if answer:
                try:
                    app_updater.download_and_prepare(info["url"])
                    root.destroy()
                except Exception as exc:
                    messagebox.showerror("Ошибка обновления", str(exc))
        root.after(0, show_result)
    app_updater.check_async(completed)

# Переменные и элементы, используемые рабочим потоком

theme_var = tk.StringVar(value=settings_data["theme"])

test_mode = tk.BooleanVar(value=settings_data.get("test_mode", True))
animations_var = tk.BooleanVar(value=settings_data.get("animations", True))
animation_speed_var = tk.DoubleVar(value=float(settings_data.get("animation_speed", 1.0)))
animation_intensity_var = tk.IntVar(value=int(settings_data.get("animation_intensity", 2)))

status_var = tk.StringVar(value="Готов к запуску")

sent_var = tk.StringVar(value="Отправлено: 0   Обработано: 0 / 0")

profile_var = tk.StringVar(value=settings_data.get("selected_profile", "По умолчанию"))

# Обзор: статус, счётчики и управление

cards = ttk.Frame(dashboard)

cards.pack(fill="x", pady=(0, 12))

for col in range(3):

    cards.columnconfigure(col, weight=1)

def metric_card(parent, col, title, variable, sub):

    card = ttk.LabelFrame(parent, text=title, style="Metric.TLabelframe")

    card.grid(row=0, column=col, sticky="nsew", padx=(0 if col == 0 else 6, 0 if col == 2 else 6), ipady=2)

    stripe = ttk.Frame(card, style="AccentStripe.TFrame", height=3)

    stripe.pack(fill="x", pady=(0, 9))

    value_label = ttk.Label(card, textvariable=variable, style="Status.TLabel")

    value_label.pack(anchor="w", pady=(3, 0))

    ttk.Label(card, text=sub, style="Muted.TLabel", wraplength=260).pack(anchor="w", pady=(6, 2))

    return card

metric_card(cards, 0, "Состояние", status_var, "Статус рабочего процесса")

metric_card(cards, 1, "Статистика", sent_var, "Счётчики текущего запуска")

mode_var = tk.StringVar(value="ТЕСТОВЫЙ РЕЖИМ ВКЛЮЧЁН" if test_mode.get() else "РЕЖИМ ОТПРАВКИ")

metric_card(cards, 2, "Режим", mode_var, "В тесте реальные сообщения не отправляются")

control = ttk.LabelFrame(dashboard, text="Управление запуском", style="Card.TLabelframe")

control.pack(fill="x", pady=(0, 16))

buttons = ttk.Frame(control)

buttons.pack(fill="x")

start_button = tk.Button(buttons, text="▶   Старт", command=start_bot,

                         bg="#ff3d81", fg="#ffffff", activebackground="#e62b70",

                         activeforeground="#ffffff", disabledforeground="#fda4af",

                         font=("Segoe UI", 12, "bold"), padx=30, pady=16,

                         bd=0, relief="flat", cursor="hand2", highlightthickness=0)

start_button.pack(side="left", padx=(0, 10), pady=2)

pause_button = ttk.Button(buttons, text="Ⅱ  Пауза", command=pause_bot, state="disabled")

pause_button.pack(side="left", padx=5, pady=16,)

stop_button = ttk.Button(buttons, text="■  Стоп", command=stop_bot, state="disabled")

stop_button.pack(side="left", padx=5, pady=16,)

ttk.Button(buttons, text="Открыть редактор", command=lambda: (show_page(editor_tab, "Сообщения"), editor_text.focus_set())).pack(side="right", padx=(8, 0))
ttk.Button(buttons, text="Диагностика", command=lambda: show_page(diagnostics_tab, "Диагностика")).pack(side="right", padx=(8, 0))
ttk.Button(buttons, text="ИИ-бот", command=lambda: show_page(ai_bot_tab, "ИИ бот"), style="Accent.TButton").pack(side="right", padx=(8, 0))

progress_caption = tk.StringVar(value="Выполнение: 0 из 0 · 0%")

ttk.Label(control, text="ПРОГРЕСС ВЫПОЛНЕНИЯ", style="Muted.TLabel").pack(anchor="w", pady=(12, 5))

ttk.Label(control, textvariable=progress_caption, style="Status.TLabel").pack(anchor="w", pady=(0, 6))

progress_bar = ttk.Progressbar(control, mode="determinate", style="Horizontal.TProgressbar")

progress_bar.pack(fill="x", pady=(0, 8))

activity_row = ttk.Frame(control, style="TFrame")

activity_row.pack(fill="x", pady=(5, 8))

current_action_var = tk.StringVar(value="Текущее действие: ожидание запуска")

countdown_var = tk.StringVar(value="Таймер: —")

action_card = ttk.LabelFrame(activity_row, text="ТЕКУЩЕЕ ДЕЙСТВИЕ", style="Compact.TLabelframe")

action_card.pack(side="left", fill="x", expand=True, padx=(0, 8))

ttk.Label(action_card, textvariable=current_action_var, style="Status.TLabel", wraplength=520).pack(anchor="w", padx=5, pady=3)

timer_card = ttk.LabelFrame(activity_row, text="ТАЙМЕР", style="Compact.TLabelframe")

timer_card.pack(side="right", fill="y")

ttk.Label(timer_card, textvariable=countdown_var, style="Status.TLabel").pack(anchor="center", padx=12, pady=5)

ttk.Label(control, text="Совет: сначала проверь настройки в тестовом режиме и соблюдай правила платформы.", wraplength=900, style="Muted.TLabel").pack(anchor="w")

coords_frame = ttk.LabelFrame(dashboard, text="  КООРДИНАТЫ ПОЛЕЙ ВВОДА  ", style="Compact.TLabelframe")

coords_frame.pack(fill="x", pady=(0, 16))

coords = settings_data["coords"]

entries = []

for row, (label, values) in enumerate((("Поле №1", coords[0]), ("Поле №2", coords[1]))):

    ttk.Label(coords_frame, text=label, width=12).grid(row=row, column=0, padx=(0, 8), pady=5, sticky="w")

    ttk.Label(coords_frame, text="X").grid(row=row, column=1, padx=(0, 3))

    xe = ttk.Entry(coords_frame, width=10)

    xe.insert(0, str(values[0])); xe.grid(row=row, column=2, padx=(0, 12), pady=4)

    ttk.Label(coords_frame, text="Y").grid(row=row, column=3, padx=(0, 3))

    ye = ttk.Entry(coords_frame, width=10)

    ye.insert(0, str(values[1])); ye.grid(row=row, column=4, padx=(0, 12), pady=4)

    ttk.Button(coords_frame, text="Захватить курсор · 3 сек", command=lambda n=row + 1: capture_coordinate(n)).grid(row=row, column=5, padx=4, pady=4, sticky="w")

    entries.append((xe, ye))

x1_entry, y1_entry = entries[0]

x2_entry, y2_entry = entries[1]

mode_frame = ttk.LabelFrame(dashboard, text="  РЕЖИМ И ОФОРМЛЕНИЕ  ", style="Compact.TLabelframe")

mode_frame.pack(fill="x", pady=(0, 14))

category_run_var = tk.StringVar(value="Все категории")
category_row = ttk.Frame(mode_frame)
category_row.pack(fill="x", pady=(8, 2))
ttk.Label(category_row, text="Категория запуска:").pack(side="left", padx=(0, 8))
category_run_selector = ttk.Combobox(category_row, textvariable=category_run_var, state="readonly", width=24, values=["Все категории", "Общее"])
category_run_selector.pack(side="left")
ttk.Label(category_row, text="Категории задаются в редакторе строкой # Категория: Название", style="Muted.TLabel").pack(side="left", padx=10)

def refresh_category_choices():
    names = {"Общее"}
    try:
        for item in load_messages():
            names.add(item.get("category", "Общее"))
    except Exception:
        pass
    values = ["Все категории"] + sorted(names, key=str.casefold)
    category_run_selector.configure(values=values)
    if category_run_var.get() not in values:
        category_run_var.set("Все категории")

mode_row = ttk.Frame(mode_frame)

mode_row.pack(fill="x", pady=2)

ttk.Checkbutton(mode_row, text="Тестовый режим — не отправлять сообщения", variable=test_mode, command=lambda: (mode_var.set("ТЕСТОВЫЙ РЕЖИМ ВКЛЮЧЁН" if test_mode.get() else "РЕЖИМ ОТПРАВКИ"), save_settings())).pack(side="left")

ttk.Checkbutton(mode_row, text="Анимации", variable=animations_var, command=save_settings).pack(side="left", padx=(14, 0))

ttk.Label(mode_row, text="Тема:").pack(side="left", padx=(18, 5))

theme_selector = ttk.Combobox(mode_row, textvariable=theme_var, values=tuple(PALETTES), state="readonly", width=12)

theme_selector.pack(side="left")

theme_selector.bind("<<ComboboxSelected>>", lambda _event: (apply_theme(theme_var.get()), save_settings()))

ttk.Label(mode_row, text="Скорость:").pack(side="left", padx=(12, 4))
animation_speed_scale = ttk.Scale(mode_row, from_=0.5, to=2.0, variable=animation_speed_var, length=92)
animation_speed_scale.pack(side="left", padx=(0, 4))
animation_speed_scale.bind("<ButtonRelease-1>", lambda _e: save_settings())

ttk.Label(mode_row, text="Эффекты:").pack(side="left", padx=(6, 4))
animation_intensity_selector = ttk.Combobox(mode_row, textvariable=animation_intensity_var, values=(1, 2, 3), state="readonly", width=3)
animation_intensity_selector.pack(side="left")
animation_intensity_selector.bind("<<ComboboxSelected>>", lambda _e: save_settings())

ttk.Button(mode_row, text="Сохранить настройки", command=lambda: save_settings(show_error=True)).pack(side="right")

# Мониторинг производительности удалён: системные метрики не собираются.

# СЕКТОР 5/6 — ПРОФИЛИ, РЕДАКТОР, ЛОГИ И АНАЛИТИКА
# Профили настроек — отдельная страница управления конфигурациями

profiles_tab.columnconfigure(0, weight=1)

profiles_tab.rowconfigure(2, weight=1)

ttk.Label(profiles_tab, text="Профили конфигурации", font=("Segoe UI", 17, "bold")).grid(row=0, column=0, sticky="w")

ttk.Label(profiles_tab, text="Сохраняй разные рабочие наборы и переключайся между ними в пару кликов.", style="Muted.TLabel").grid(row=1, column=0, sticky="w", pady=(4, 16))

profile_summary = ttk.Frame(profiles_tab)

profile_summary.grid(row=2, column=0, sticky="new")

profile_summary.columnconfigure((0, 1), weight=1)

profile_count_var = tk.StringVar(value="0")

profile_summary_var = tk.StringVar(value="По умолчанию")

for col, title, variable, subtitle in (

    (0, "СОХРАНЁННЫЕ ПРОФИЛИ", profile_count_var, "Пользовательские конфигурации"),

    (1, "АКТИВНЫЙ ПРОФИЛЬ", profile_summary_var, "Выбранная конфигурация"),

):

    card = ttk.LabelFrame(profile_summary, text=title, style="ActiveProfile.TLabelframe" if col == 1 else "Compact.TLabelframe")

    card.grid(row=0, column=col, sticky="nsew", padx=(0 if col == 0 else 8, 8 if col == 0 else 0), pady=(0, 14))

    ttk.Label(card, textvariable=variable, font=("Segoe UI", 13 if col == 1 else 12, "bold")).pack(anchor="w")

    ttk.Label(card, text=subtitle, style="Muted.TLabel").pack(anchor="w", pady=(4, 0))

profile_card = ttk.LabelFrame(profiles_tab, text="Управление профилями", style="Compact.TLabelframe")

profile_card.grid(row=3, column=0, sticky="new")

ttk.Label(profile_card, text="В профиль входят тема оформления, координаты и состояние тестового режима.", wraplength=850).pack(anchor="w", pady=(0, 12))

profile_controls = ttk.Frame(profile_card)

profile_controls.pack(fill="x")

profile_selector = ttk.Combobox(profile_controls, textvariable=profile_var, state="readonly", width=30)

profile_selector.pack(side="left", padx=(0, 8), ipady=3)

profile_selector.bind("<<ComboboxSelected>>", load_profile)

ttk.Button(profile_controls, text="Применить", command=load_profile, style="Accent.TButton").pack(side="left", padx=4)

ttk.Button(profile_controls, text="＋ Сохранить как", command=save_profile).pack(side="left", padx=4)

ttk.Button(profile_controls, text="Дублировать", command=duplicate_profile).pack(side="left", padx=4)

ttk.Button(profile_controls, text="Переименовать", command=rename_profile).pack(side="left", padx=4)

ttk.Button(profile_controls, text="Удалить", command=delete_profile).pack(side="left", padx=4)

refresh_profile_list(profile_var.get())

# Редактор сообщений во вкладке

editor_tab.columnconfigure(0, weight=1)

editor_tab.rowconfigure(2, weight=1)

editor_heading = ttk.Frame(editor_tab)

editor_heading.grid(row=0, column=0, sticky="ew")

editor_heading.columnconfigure(0, weight=1)

ttk.Label(editor_heading, text="Список сообщений", font=("Segoe UI", 15, "bold")).grid(row=0, column=0, sticky="w")

ttk.Label(editor_heading, text="Формат: секунды|текст · 30–86400 сек. · # — комментарий", style="Muted.TLabel").grid(row=0, column=1, sticky="e", padx=(12, 0))

editor_toolbar = tk.Frame(editor_tab, bg="#20212b", padx=8, pady=7, highlightthickness=1, highlightbackground="#383a49")

editor_toolbar.grid(row=1, column=0, sticky="ew", pady=(12, 0))

editor_work = ttk.Frame(editor_tab)

editor_work.grid(row=2, column=0, sticky="nsew", pady=10)

editor_work.columnconfigure(1, weight=1)

editor_work.rowconfigure(0, weight=1)

line_numbers = tk.Text(editor_work, width=5, padx=5, takefocus=0, state="disabled", wrap="none", relief="flat", borderwidth=0, font=("Consolas", 11), highlightthickness=0)

line_numbers.grid(row=0, column=0, sticky="ns")

editor_text = tk.Text(editor_work, wrap="none", undo=True, maxundo=-1, font=("Consolas", 11), padx=12, pady=10, relief="flat", borderwidth=0, highlightthickness=1, highlightbackground="#30313d", highlightcolor="#ff3d81")

editor_text.grid(row=0, column=1, sticky="nsew")

editor_scroll = ttk.Scrollbar(editor_work, orient="vertical", command=editor_text.yview)

editor_scroll.grid(row=0, column=2, sticky="ns")

editor_text.configure(yscrollcommand=editor_scroll.set)

try:

    source_text = DRAFT_FILE.read_text(encoding="utf-8") if DRAFT_FILE.exists() else MESSAGES_FILE.read_text(encoding="utf-8-sig")

    editor_text.insert("1.0", source_text)

except OSError:

    editor_text.insert("1.0", "# секунды|текст\n60|Привет чату!\n")

editor_validation_var = tk.StringVar(value="Готов к проверке")

_draft_after_id = None

def save_draft(_event=None):

    global _draft_after_id

    if _draft_after_id is not None:

        try: root.after_cancel(_draft_after_id)

        except tk.TclError: pass

    def write_draft():

        try:

            DRAFT_FILE.write_text(editor_text.get("1.0", "end-1c"), encoding="utf-8")

        except OSError:

            logging.exception("Не удалось сохранить черновик редактора")

    _draft_after_id = root.after(700, write_draft)

def shuffle_editor_messages():

    """Перемешивает строки сообщений; комментарии и пустые строки остаются на местах."""

    content = editor_text.get("1.0", "end-1c")

    lines = content.splitlines()

    slots = [i for i, line in enumerate(lines) if line.strip() and not line.lstrip().startswith("#")]

    if len(slots) < 2:

        messagebox.showinfo("Перемешивание", "Нужно минимум две строки сообщений.", parent=root)

        return

    values = [lines[i] for i in slots]

    random.shuffle(values)

    for i, value in zip(slots, values):

        lines[i] = value

    editor_text.edit_separator()

    editor_text.delete("1.0", "end")

    editor_text.insert("1.0", "\n".join(lines) + ("\n" if content.endswith("\n") else ""))

    editor_text.edit_separator()

    update_editor_status()

    save_draft()

    status_var.set(f"Строки перемешаны: {len(slots)} сообщений — сохрани список через Ctrl+S")

def update_editor_status(_event=None):

    count = int(editor_text.index("end-1c").split(".")[0])

    line_numbers.configure(state="normal")

    line_numbers.delete("1.0", "end")

    line_numbers.insert("1.0", "\n".join(str(i) for i in range(1, count + 1)))

    line_numbers.configure(state="disabled", background="#211326", foreground="#ff6fa8", selectbackground="#311522", selectforeground="#ffffff")

    line_numbers.yview_moveto(editor_text.yview()[0])

    editor_text.tag_remove("invalid_line", "1.0", "end")

    try:

        parsed = parse_messages_text(editor_text.get("1.0", "end-1c"))

        duplicates = len(parsed) - len({item["text"].casefold() for item in parsed})

        chars = sum(len(item["text"]) for item in parsed)

        suffix = f" · повторов: {duplicates}" if duplicates else " · повторов нет"

        editor_validation_var.set(f"✓ Формат корректен · {len(parsed)} сообщений · {chars} символов{suffix}")

    except ValueError as exc:

        error_text = str(exc)

        editor_validation_var.set(f"Проверка: {error_text}")

        match = re.search(r"Строка (\d+):", error_text)

        if match:

            line_no = int(match.group(1))

            editor_text.tag_add("invalid_line", f"{line_no}.0", f"{line_no}.end")

    colors = PALETTES.get(theme_var.get(), PALETTES["Тёмная"])

    editor_text.tag_configure("invalid_line", background="#d91f54", foreground="#ffffff", underline=True)

    editor_text.tag_configure("search_hit", background="#5a4a17", foreground="#fff1a8", underline=True)

def save_editor_messages():

    content = editor_text.get("1.0", "end-1c")

    try:

        parsed = parse_messages_text(content)

        temp = MESSAGES_FILE.with_suffix(".txt.tmp")

        temp.write_text(content, encoding="utf-8")

        if MESSAGES_FILE.exists():

            try:

                MESSAGES_FILE.with_suffix(".txt.bak").write_bytes(MESSAGES_FILE.read_bytes())

            except OSError as backup_exc:

                logging.warning("Не удалось создать резервную копию messages.txt: %s", backup_exc)

        temp.replace(MESSAGES_FILE)

        try: DRAFT_FILE.unlink(missing_ok=True)

        except OSError: pass

        status_var.set(f"Сохранено сообщений: {len(parsed)}")
        refresh_category_choices()

        messagebox.showinfo("Сохранено", f"Файл проверен и сохранён. Сообщений: {len(parsed)}")

    except Exception as exc:

        messagebox.showerror("Ошибка редактора", str(exc))

def preview_editor_messages():

    try:

        parsed = parse_messages_text(editor_text.get("1.0", "end-1c"))

    except ValueError as exc:

        messagebox.showerror("Ошибка проверки", str(exc))

        return

    sample = "\n".join(f"{i}. [{item['delay']:g} сек.] {item['text']}" for i, item in enumerate(parsed[:25], 1))

    if len(parsed) > 25:

        sample += f"\n… и ещё {len(parsed) - 25} сообщений"

    messagebox.showinfo("Предпросмотр", sample)


def undo_editor():

    try:

        editor_text.edit_undo()

    except tk.TclError:

        pass

    update_editor_status()

def redo_editor():

    try:

        editor_text.edit_redo()

    except tk.TclError:

        pass

    update_editor_status()

def clear_editor():

    if messagebox.askyesno("Очистить редактор", "Удалить весь текст из редактора? Файл на диске не изменится, пока ты не нажмёшь «Сохранить». "):

        editor_text.delete("1.0", "end")

        update_editor_status()

def add_editor_line():

    editor_text.insert("insert", "60|Новое сообщение\n")

    editor_text.focus_set()

    update_editor_status()

def duplicate_editor_line():

    start = editor_text.index("insert linestart")

    end = editor_text.index("insert lineend")

    line = editor_text.get(start, end)

    editor_text.insert(end, "\n" + line)

    editor_text.mark_set("insert", f"{end}+1c lineend")

    editor_text.focus_set()

    update_editor_status()

def insert_category_directive():
    name = simpledialog.askstring("Категория", "Название категории (например IRL, GTA 5 RP, CS2):", parent=root)
    if not name or not name.strip():
        return
    name = re.sub(r"[\r\n]+", " ", name).strip()[:60]
    editor_text.insert("insert linestart", f"# Категория: {name}\n")
    editor_text.focus_set()
    update_editor_status()
    save_draft()


def find_editor_text():

    query = simpledialog.askstring("Поиск в сообщениях", "Что найти?", parent=root)

    if not query:

        return

    editor_text.tag_remove("search_hit", "1.0", "end")

    start = "1.0"

    found = 0

    while True:

        pos = editor_text.search(query, start, stopindex="end", nocase=True)

        if not pos:

            break

        end = f"{pos}+{len(query)}c"

        editor_text.tag_add("search_hit", pos, end)

        start = end

        found += 1

    colors = PALETTES.get(theme_var.get(), PALETTES["Тёмная"])

    editor_text.tag_configure("search_hit", background="#5b4a13", foreground="#fff2b3", underline=True)

    if found:

        editor_text.mark_set("insert", editor_text.tag_ranges("search_hit")[0])

        editor_text.see("insert")

        status_var.set(f"Найдено совпадений: {found}")

    else:

        messagebox.showinfo("Поиск", "Совпадений не найдено.", parent=root)

editor_text.bind("<KeyRelease>", lambda event: (update_editor_status(event), save_draft(event)))

editor_text.bind("<MouseWheel>", lambda _e: root.after_idle(update_editor_status))

editor_text.bind("<Control-s>", lambda _e: (save_editor_messages(), "break")[1])

editor_text.bind("<Control-z>", lambda _e: (undo_editor(), "break")[1])

editor_text.bind("<Control-y>", lambda _e: (redo_editor(), "break")[1])

editor_text.bind("<Control-d>", lambda _e: (duplicate_editor_line(), "break")[1])

editor_text.bind("<Control-f>", lambda _e: (find_editor_text(), "break")[1])

ttk.Button(editor_toolbar, text="↶ Отменить", command=undo_editor).pack(side="left")

ttk.Button(editor_toolbar, text="↷ Повторить", command=redo_editor).pack(side="left", padx=6)

ttk.Button(editor_toolbar, text="Найти", command=find_editor_text).pack(side="left", padx=(6, 0))
ttk.Button(editor_toolbar, text="＋ Категория", command=insert_category_directive).pack(side="left", padx=6)

ttk.Button(editor_toolbar, text="⤨ Перемешать строки", command=shuffle_editor_messages, style="Accent.TButton").pack(side="left", padx=6)

ttk.Button(editor_toolbar, text="Дублировать строку", command=duplicate_editor_line).pack(side="left", padx=6)

ttk.Button(editor_toolbar, text="Очистить", command=clear_editor).pack(side="left")

ttk.Label(editor_toolbar, text="Ctrl+S — сохранить  ·  Ctrl+Z — отменить", style="Muted.TLabel").pack(side="right")

editor_actions = ttk.Frame(editor_tab)

editor_actions.grid(row=3, column=0, sticky="ew")

validation_panel = tk.LabelFrame(editor_actions, text="  РЕЗУЛЬТАТ ПРОВЕРКИ  ", bg="#20212b", fg="#ff8da5",

                                font=("Segoe UI", 9, "bold"), bd=1, relief="solid", padx=10, pady=7,

                                highlightthickness=1, highlightbackground="#383a49")

validation_panel.pack(side="left", fill="x", expand=True, padx=(0, 10))

validation_result_label = tk.Label(validation_panel, textvariable=editor_validation_var, bg="#20212b", fg="#e5e7eb",

                                  font=("Segoe UI", 10, "bold"), anchor="w", justify="left", wraplength=850)

validation_result_label.pack(anchor="w", fill="x", pady=2)

ttk.Button(editor_actions, text="+ Строка", command=add_editor_line).pack(side="right", padx=(6, 0))

ttk.Button(editor_actions, text="Предпросмотр", command=preview_editor_messages).pack(side="right", padx=6)

ttk.Button(editor_actions, text="Сохранить и проверить", command=save_editor_messages, style="Accent.TButton").pack(side="right")

update_editor_status()
refresh_category_choices()

# Логи

logs_tab.columnconfigure(0, weight=1)

logs_tab.rowconfigure(1, weight=1)

ttk.Label(logs_tab, text="Логи работы", font=("Segoe UI", 15, "bold")).grid(row=0, column=0, sticky="w", pady=(0, 8))

log_box = tk.Text(logs_tab, height=20, wrap="word", state="disabled", font=("Consolas", 10), padx=12, pady=12, relief="flat", borderwidth=0, highlightthickness=1, highlightbackground="#30313d", highlightcolor="#ff3d81")

log_box.grid(row=1, column=0, sticky="nsew")

log_scroll = ttk.Scrollbar(logs_tab, orient="vertical", command=log_box.yview)

log_scroll.grid(row=1, column=1, sticky="ns")

log_box.configure(yscrollcommand=log_scroll.set)

log_actions = ttk.Frame(logs_tab)

log_actions.grid(row=2, column=0, sticky="ew", pady=(8, 0))

log_filter_var = tk.StringVar()

ttk.Label(log_actions, text="Фильтр:").pack(side="left")

log_filter_entry = ttk.Entry(log_actions, textvariable=log_filter_var, width=28)

log_filter_entry.pack(side="left", padx=(6, 12))

def render_log_history():

    needle = log_filter_var.get().casefold().strip()

    visible = [line for line in log_history if needle in line.casefold()] if needle else log_history

    log_box.configure(state="normal")

    log_box.delete("1.0", "end")

    if visible:
        for line in visible:
            lowered = line.casefold()
            if any(mark in lowered for mark in ("не отправлено", "ошибка", "неуспешно", "[ошибка]", "отклонено", "не удалось", "exception", "traceback", "ошибка подключения")):
                tag = "log_failure"
            elif any(mark in lowered for mark in ("успешно", "отправлено", "команда отправки выполнена", "[успех]", "подключение к", "установлено")):
                tag = "log_success"
            elif any(mark in lowered for mark in ("взято сообщение", "получено сообщение", "ответ ии")):
                tag = "log_info"
            else:
                tag = "log_normal"
            log_box.insert("end", line + "\n", tag)
        log_box.see("end")

    log_box.tag_configure("log_success", foreground="#22C55E")
    log_box.tag_configure("log_failure", foreground="#EF4444")
    log_box.tag_configure("log_info", foreground="#38BDF8")
    log_box.tag_configure("log_normal", foreground=PALETTES.get(theme_var.get(), PALETTES["Тёмная"])["fg"])
    log_box.configure(state="disabled")

def apply_log_filter(_event=None):

    render_log_history()

log_filter_entry.bind("<Return>", apply_log_filter)

log_filter_var.trace_add("write", lambda *_: render_log_history())

def clear_log():

    log_history.clear()

    render_log_history()

ttk.Button(log_actions, text="История запусков", command=show_run_history).pack(side="right", padx=(0, 8))

ttk.Button(log_actions, text="Экспорт CSV", command=export_log_csv).pack(side="right", padx=(0, 8))

ttk.Button(log_actions, text="Очистить логи", command=clear_log).pack(side="right")

ttk.Label(logs_tab, text="Аварийная остановка: перемести мышь в левый верхний угол экрана.", style="Muted.TLabel").grid(row=3, column=0, sticky="w", pady=(10, 0))


# СЕКТОР 6/6 — ИИ-БОТ (UI и конфигурация; IRC-движок вынесен в sectors/ai_engine.py).
# Для защиты от спама бот отвечает только на сообщения с упоминанием его ника
# или префиксом !ai, соблюдает задержку между ответами и умеет останавливаться.
AI_BOT_CONFIG_FILE = BASE_DIR / "ai_bot_config.json"
_ai_stop_event = threading.Event()
_ai_threads = []
_ai_account_secrets = {}
_ai_last_reply = {}
_ai_accounts = []

def _load_ai_config():
    return config_store.load_json_dict(AI_BOT_CONFIG_FILE)

_ai_config = _load_ai_config()

ai_api_key_var = tk.StringVar(value=str(_ai_config.get("api_key", "")))
ai_model_var = tk.StringVar(value=str(_ai_config.get("model", "gpt-4o-mini")))
ai_endpoint_var = tk.StringVar(value=str(_ai_config.get("endpoint", "https://api.openai.com/v1/chat/completions")))
ai_cooldown_var = tk.StringVar(value=str(_ai_config.get("cooldown_seconds", 30)))
ai_reply_mode_var = tk.StringVar(value=str(_ai_config.get("reply_mode", "all")))
ai_context_var = tk.StringVar(value=str(_ai_config.get("context_messages", 8)))
ai_reply_lock = threading.Lock()
ai_status_var = tk.StringVar(value="ИИ-бот остановлен")
_ai_prompt_var = tk.StringVar(value=str(_ai_config.get("system_prompt", "Ты дружелюбный помощник в чате Twitch. Отвечай коротко, естественно и без спама.")))
_ai_tree = None

def _ai_log(message, failed=False):
    prefix = "[ИИ БОТ] "
    ui_events.put(("log", prefix + ("ОШИБКА: " if failed else "") + str(message)))

def _save_ai_config(show_message=True):
    accounts = []
    if _ai_tree is not None:
        for iid in _ai_tree.get_children():
            nick, channel, enabled = _ai_tree.item(iid, "values")
            accounts.append({
                "nick": str(nick),
                "channel": str(channel).lstrip("#"),
                "enabled": str(enabled) == "Вкл.",
                "token": _ai_account_secrets.get(iid, ""),
            })
    try:
        cooldown = max(10, min(3600, int(ai_cooldown_var.get())))
    except ValueError:
        cooldown = 30
        ai_cooldown_var.set("30")
    try:
        context_messages = max(0, min(20, int(ai_context_var.get() or 8)))
    except (TypeError, ValueError):
        context_messages = 8
        ai_context_var.set("8")
    data = {
        "api_key": ai_api_key_var.get().strip(),
        "model": ai_model_var.get().strip() or "gpt-4o-mini",
        "endpoint": ai_endpoint_var.get().strip() or "https://api.openai.com/v1/chat/completions",
        "cooldown_seconds": cooldown,
        "context_messages": context_messages,
        "reply_mode": ai_reply_mode_var.get() if ai_reply_mode_var.get() in ("all", "mention") else "all",
        "system_prompt": _ai_prompt_var.get().strip(),
        "accounts": accounts,
    }
    try:
        config_store.save_json_atomic(AI_BOT_CONFIG_FILE, data)
        if show_message:
            messagebox.showinfo("ИИ бот", "Настройки сохранены.", parent=root)
        logging.info("Настройки ИИ-бота сохранены; аккаунтов: %s", len(accounts))
    except OSError as exc:
        messagebox.showerror("ИИ бот", f"Не удалось сохранить настройки: {exc}", parent=root)

def _ai_add_account():
    dialog = tk.Toplevel(root)
    dialog.title("Добавить Twitch-аккаунт")
    dialog.transient(root)
    dialog.grab_set()
    dialog.resizable(False, False)
    frame = ttk.Frame(dialog, padding=18)
    frame.pack(fill="both", expand=True)
    nick_var = tk.StringVar()
    channel_var = tk.StringVar()
    token_var = tk.StringVar()
    ttk.Label(frame, text="Ник аккаунта Twitch").grid(row=0, column=0, sticky="w", pady=5)
    ttk.Entry(frame, textvariable=nick_var, width=36).grid(row=0, column=1, pady=5)
    ttk.Label(frame, text="Канал для чтения чата (без #)").grid(row=1, column=0, sticky="w", pady=5)
    ttk.Entry(frame, textvariable=channel_var, width=36).grid(row=1, column=1, pady=5)
    ttk.Label(frame, text="OAuth-токен Twitch (oauth:... или токен без префикса)").grid(row=2, column=0, sticky="w", pady=5)
    ttk.Entry(frame, textvariable=token_var, show="*", width=36).grid(row=2, column=1, pady=5)
    ttk.Label(frame, text="Создавай токены только для собственных аккаунтов. Не передавай их другим людям.",
              wraplength=460, style="Muted.TLabel").grid(row=3, column=0, columnspan=2, sticky="w", pady=(8, 12))
    def save_one():
        nick = nick_var.get().strip().lstrip("@")
        channel = channel_var.get().strip().lstrip("#")
        token = token_var.get().strip()
        if not nick or not channel or not token:
            messagebox.showwarning("ИИ бот", "Заполни ник, канал и OAuth-токен.", parent=dialog)
            return
        if not re.fullmatch(r"[A-Za-z0-9_]{1,25}", nick) or not re.fullmatch(r"[A-Za-z0-9_]{1,25}", channel):
            messagebox.showwarning("ИИ бот", "Ник и канал должны содержать только латинские буквы, цифры и _, максимум 25 символов.", parent=dialog)
            return
        if any(str(_ai_tree.item(existing, "values")[0]).casefold() == nick.casefold()
               and str(_ai_tree.item(existing, "values")[1]).casefold() == channel.casefold()
               for existing in _ai_tree.get_children()):
            messagebox.showwarning("ИИ бот", "Такой аккаунт уже добавлен для этого канала.", parent=dialog)
            return
        token = token.removeprefix("oauth:").strip()
        iid = _ai_tree.insert("", "end", values=(nick, channel, "Вкл."))
        _ai_account_secrets[iid] = token
        dialog.destroy()
        _save_ai_config(show_message=False)
        _ai_log(f"Добавлен аккаунт @{nick} для канала #{channel}.")
    buttons = ttk.Frame(frame)
    buttons.grid(row=4, column=0, columnspan=2, sticky="e")
    ttk.Button(buttons, text="Отмена", command=dialog.destroy).pack(side="right", padx=(8, 0))
    ttk.Button(buttons, text="Добавить", command=save_one, style="Accent.TButton").pack(side="right")
    dialog.update_idletasks()
    dialog.geometry(f"+{root.winfo_rootx()+80}+{root.winfo_rooty()+80}")

def _ai_remove_account():
    selected = _ai_tree.selection()
    if not selected:
        messagebox.showinfo("ИИ бот", "Выбери аккаунт в списке.", parent=root)
        return
    for iid in selected:
        nick = _ai_tree.item(iid, "values")[0]
        _ai_account_secrets.pop(iid, None)
        _ai_tree.delete(iid)
        _ai_log(f"Аккаунт @{nick} удалён из списка.")
    _save_ai_config(show_message=False)

def _ai_toggle_account():
    for iid in _ai_tree.selection():
        vals = list(_ai_tree.item(iid, "values"))
        vals[2] = "Выкл." if vals[2] == "Вкл." else "Вкл."
        _ai_tree.item(iid, values=tuple(vals))
    _save_ai_config(show_message=False)

def _ai_restore_accounts():
    for item in _ai_config.get("accounts", []):
        if not isinstance(item, dict):
            continue
        nick = str(item.get("nick", "")).strip()
        channel = str(item.get("channel", "")).strip().lstrip("#")
        token = str(item.get("token", "")).strip().removeprefix("oauth:")
        if nick and channel and token:
            iid = _ai_tree.insert("", "end", values=(nick, channel, "Вкл." if item.get("enabled", True) else "Выкл."))
            _ai_account_secrets[iid] = token

def _ai_call_model(user_name, chat_text, channel, config):
    """Тонкая UI-обёртка; сетевой клиент и контекст вынесены в sectors/ai_client.py."""
    return ai_client.generate_response(user_name, chat_text, channel, config)


def _ai_worker(nick, channel, token, config):
    """Запуск отдельного секторного IRC-движка; UI не выполняется в сетевом потоке."""
    ai_engine.run_worker(
        nick=nick,
        channel=channel,
        token=token,
        config=config,
        stop_event=_ai_stop_event,
        last_reply=_ai_last_reply,
        reply_lock=ai_reply_lock,
        log_fn=_ai_log,
        call_model=_ai_call_model,
    )


def _ai_start():
    if any(t.is_alive() for t in _ai_threads):
        messagebox.showinfo("ИИ бот", "ИИ-бот уже запущен.", parent=root)
        return
    _save_ai_config(show_message=False)
    if not ai_api_key_var.get().strip():
        messagebox.showwarning("ИИ бот", "Укажи API-ключ ИИ и сохрани настройки.", parent=root)
        return
    accounts = []
    for iid in _ai_tree.get_children():
        nick, channel, enabled = _ai_tree.item(iid, "values")
        token = _ai_account_secrets.get(iid, "")
        if enabled == "Вкл." and nick and channel and token:
            accounts.append((str(nick), str(channel), token))
    if not accounts:
        messagebox.showwarning("ИИ бот", "Добавь хотя бы один включённый Twitch-аккаунт.", parent=root)
        return
    _ai_stop_event.clear()
    _ai_threads.clear()
    try:
        cooldown = max(10, min(3600, int(ai_cooldown_var.get())))
    except ValueError:
        cooldown = 30
    config = {
        "api_key": ai_api_key_var.get().strip(),
        "model": ai_model_var.get().strip() or "gpt-4o-mini",
        "endpoint": ai_endpoint_var.get().strip() or "https://api.openai.com/v1/chat/completions",
        "system_prompt": _ai_prompt_var.get().strip(),
        "cooldown_seconds": cooldown,
        "context_messages": max(0, min(20, int(ai_context_var.get() or 8))),
        "context_history": {},
        "context_lock": threading.Lock(),
        "reply_mode": ai_reply_mode_var.get() if ai_reply_mode_var.get() in ("all", "mention") else "all",
        "bot_nicks": [nick.lower() for nick, _channel, _token in accounts],
    }
    for nick, channel, token in accounts:
        thread = threading.Thread(target=_ai_worker, args=(nick, channel, token, config), daemon=True, name=f"AI-Twitch-{nick}")
        _ai_threads.append(thread)
        thread.start()
    ai_status_var.set(f"Работает: {len(accounts)} аккаунт(ов)")
    mode_label = "на все сообщения" if config["reply_mode"] == "all" else "только на @упоминание / !ai"
    _ai_log(f"Запуск: {len(accounts)} аккаунт(ов), режим {mode_label}; не более одного ответа на канал за кулдаун {cooldown} сек.")

def _ai_stop():
    _ai_stop_event.set()
    ai_status_var.set("Остановка ИИ-бота…")
    _ai_log("Получена команда остановки. Потоки завершатся после текущего сетевого ожидания.")

def _ai_build_ui():
    ai_bot_tab.columnconfigure(0, weight=1)
    ai_bot_tab.rowconfigure(2, weight=1)
    ttk.Label(ai_bot_tab, text="ИИ бот · Twitch", font=("Segoe UI", 17, "bold")).grid(row=0, column=0, sticky="w")
    ttk.Label(ai_bot_tab, text="Подключай Twitch-аккаунты. Режим «Все сообщения» отвечает в чате с ограничением частоты, чтобы не заспамить канал.",
              style="Muted.TLabel", wraplength=1000).grid(row=1, column=0, sticky="w", pady=(5, 12))
    config = ttk.LabelFrame(ai_bot_tab, text="Настройки ИИ", style="Card.TLabelframe")
    config.grid(row=2, column=0, sticky="nsew", pady=(0, 10))
    config.columnconfigure(1, weight=1)
    ttk.Label(config, text="API endpoint").grid(row=0, column=0, sticky="w", padx=(0, 10), pady=5)
    ttk.Entry(config, textvariable=ai_endpoint_var).grid(row=0, column=1, sticky="ew", pady=5)
    ttk.Label(config, text="Модель").grid(row=1, column=0, sticky="w", padx=(0, 10), pady=5)
    ttk.Entry(config, textvariable=ai_model_var, width=32).grid(row=1, column=1, sticky="ew", pady=5)
    ttk.Label(config, text="API-ключ ИИ").grid(row=2, column=0, sticky="w", padx=(0, 10), pady=5)
    ttk.Entry(config, textvariable=ai_api_key_var, show="*").grid(row=2, column=1, sticky="ew", pady=5)
    ttk.Label(config, text="Кулдаун, сек. (минимум 10)").grid(row=3, column=0, sticky="w", padx=(0, 10), pady=5)
    ttk.Entry(config, textvariable=ai_cooldown_var, width=12).grid(row=3, column=1, sticky="w", pady=5)
    ttk.Label(config, text="Режим ответов").grid(row=4, column=0, sticky="w", padx=(0, 10), pady=5)
    reply_mode_box = ttk.Combobox(
        config, state="readonly", values=("Все сообщения", "Только @упоминания / !ai"), width=28
    )
    reply_mode_box.grid(row=4, column=1, sticky="w", pady=5)
    reply_mode_box.set("Только @упоминания / !ai" if ai_reply_mode_var.get() == "mention" else "Все сообщения")
    def _sync_reply_mode(_event=None):
        ai_reply_mode_var.set("mention" if reply_mode_box.get() == "Только @упоминания / !ai" else "all")
    reply_mode_box.bind("<<ComboboxSelected>>", _sync_reply_mode)
    ttk.Label(config, text="В режиме «Все сообщения» — не более одного ответа на канал за кулдаун.").grid(
        row=5, column=1, sticky="w", pady=(0, 4)
    )
    ttk.Label(config, text="Контекст, сообщений (0–20)").grid(row=6, column=0, sticky="w", padx=(0, 10), pady=5)
    ttk.Entry(config, textvariable=ai_context_var, width=8).grid(row=6, column=1, sticky="w", pady=5)
    ttk.Label(config, text="Сколько последних реплик передавать ИИ для связного диалога.", style="Muted.TLabel").grid(
        row=7, column=1, sticky="w", pady=(0, 4)
    )
    ttk.Label(config, text="Системная инструкция").grid(row=8, column=0, sticky="nw", padx=(0, 10), pady=5)
    prompt_box = tk.Text(config, height=3, wrap="word", font=("Segoe UI", 9))
    prompt_box.grid(row=8, column=1, sticky="ew", pady=5)
    prompt_box.insert("1.0", _ai_prompt_var.get())
    def sync_prompt(*_):
        _ai_prompt_var.set(prompt_box.get("1.0", "end-1c"))
    prompt_box.bind("<FocusOut>", sync_prompt)
    actions = ttk.Frame(config)
    actions.grid(row=9, column=0, columnspan=2, sticky="ew", pady=(8, 2))
    ttk.Button(actions, text="Сохранить настройки", command=lambda: (sync_prompt(), _save_ai_config())).pack(side="left")
    ttk.Label(actions, textvariable=ai_status_var, style="Muted.TLabel").pack(side="left", padx=12)
    accounts_frame = ttk.LabelFrame(ai_bot_tab, text="Twitch-аккаунты", style="Card.TLabelframe")
    accounts_frame.grid(row=3, column=0, sticky="nsew", pady=(0, 10))
    accounts_frame.columnconfigure(0, weight=1)
    accounts_frame.rowconfigure(0, weight=1)
    global _ai_tree
    _ai_tree = ttk.Treeview(accounts_frame, columns=("nick", "channel", "enabled"), show="headings", height=6, selectmode="extended")
    _ai_tree.heading("nick", text="Аккаунт")
    _ai_tree.heading("channel", text="Канал")
    _ai_tree.heading("enabled", text="Статус")
    _ai_tree.column("nick", width=200)
    _ai_tree.column("channel", width=240)
    _ai_tree.column("enabled", width=100, anchor="center")
    _ai_tree.grid(row=0, column=0, sticky="nsew")
    scroll = ttk.Scrollbar(accounts_frame, orient="vertical", command=_ai_tree.yview)
    scroll.grid(row=0, column=1, sticky="ns")
    _ai_tree.configure(yscrollcommand=scroll.set)
    row = ttk.Frame(accounts_frame)
    row.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(8, 0))
    ttk.Button(row, text="+ Добавить аккаунт", command=_ai_add_account, style="Accent.TButton").pack(side="left")
    ttk.Button(row, text="Вкл./выкл.", command=_ai_toggle_account).pack(side="left", padx=6)
    ttk.Button(row, text="Удалить", command=_ai_remove_account).pack(side="left")
    controls = ttk.Frame(ai_bot_tab)
    controls.grid(row=4, column=0, sticky="ew")
    ttk.Button(controls, text="▶ Запустить ИИ бот", command=_ai_start, style="Accent.TButton").pack(side="left")
    ttk.Button(controls, text="■ Остановить", command=_ai_stop).pack(side="left", padx=8)
    ttk.Label(controls, text="Токены сохраняются локально в ai_bot_config.json. Не делись этим файлом.",
              style="Muted.TLabel", wraplength=700).pack(side="left", padx=12)
    _ai_restore_accounts()

_ai_build_ui()

from gym_bot import GymBotPanel
_gym_bot_panel = GymBotPanel(gym_bot_tab)

# АНАЛИТИКА, РЕЗЕРВНЫЕ КОПИИ И ДИАГНОСТИКА
BACKUP_DIR = BASE_DIR / "backups"

def read_history_records():
    records = []
    try:
        if RUN_HISTORY_FILE.exists():
            for line in RUN_HISTORY_FILE.read_text(encoding="utf-8").splitlines():
                try:
                    item = json.loads(line)
                    if isinstance(item, dict):
                        records.append(item)
                except (ValueError, TypeError):
                    continue
    except OSError:
        logging.exception("Не удалось прочитать историю для аналитики")
    return records[-100:]

def draw_analytics(_event=None):
    canvas = analytics_canvas
    canvas.delete("all")
    width = max(420, canvas.winfo_width())
    height = max(240, canvas.winfo_height())
    records = read_history_records()
    pad_l, pad_r, pad_t, pad_b = 52, 20, 24, 38
    x0, y0, x1, y1 = pad_l, pad_t, width-pad_r, height-pad_b
    canvas.create_text(16, 8, anchor="nw", text="ОБРАБОТАНО СООБЩЕНИЙ · ПОСЛЕДНИЕ ЗАПУСКИ", fill="#ff4d5a", font=("Segoe UI", 9, "bold"))
    canvas.create_line(x0, y0, x0, y1, fill="#484848")
    canvas.create_line(x0, y1, x1, y1, fill="#484848")
    if not records:
        canvas.create_text(width/2, height/2, text="Пока нет истории запусков", fill="#aaaaaa", font=("Segoe UI", 12))
        analytics_summary_var.set("Запусков: 0 · Отправлено: 0 · Обработано: 0")
        return
    recent = records[-12:]
    def _safe_count(record, key):
        value = record.get(key, 0)
        try:
            if isinstance(value, bool):
                return int(value)
            return max(0, int(float(value or 0)))
        except (TypeError, ValueError, OverflowError):
            return 0
    vals = [_safe_count(r, "processed") for r in recent]
    maximum = max(1, max(vals))
    plot_h = y1-y0
    for tick in range(5):
        yy = y1 - plot_h*tick/4
        canvas.create_line(x0, yy, x1, yy, fill="#292929")
        canvas.create_text(x0-8, yy, text=str(int(maximum*tick/4)), fill="#a0a0a0", anchor="e", font=("Segoe UI", 8))
    step = (x1-x0)/max(1, len(recent))
    bar_w = max(8, step*0.56)
    for i, (record, value) in enumerate(zip(recent, vals)):
        bx = x0 + i*step + (step-bar_w)/2
        bh = plot_h*value/maximum
        canvas.create_rectangle(bx, y1-bh, bx+bar_w, y1, fill="#d92735", outline="")
        if len(recent) <= 8 or i % 2 == 0:
            label = str(record.get("time", ""))[5:16]
            canvas.create_text(bx+bar_w/2, y1+12, text=label, fill="#aaaaaa", font=("Segoe UI", 7), angle=0)
    sent_total = sum(_safe_count(r, "sent") for r in records)
    processed_total = sum(_safe_count(r, "processed") for r in records)
    analytics_summary_var.set(f"Запусков: {len(records)}   ·   Отправлено: {sent_total}   ·   Обработано: {processed_total}")

def create_backup():
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    target = BACKUP_DIR / f"psyhochat_backup_{stamp}.zip"
    candidates = [SETTINGS_FILE, MESSAGES_FILE, DRAFT_FILE, RUN_HISTORY_FILE, AI_BOT_CONFIG_FILE]
    included = []
    try:
        with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in candidates:
                if path.is_file():
                    archive.write(path, arcname=path.name)
                    included.append(path.name)
        status_var.set("Резервная копия создана")
        sensitive_note = "\n\nВнимание: если включён ai_bot_config.json, архив содержит API/OAuth-токены. Храни его в безопасном месте."
        messagebox.showinfo("Резервная копия", f"Создан файл:\n{target}\n\nФайлы: {', '.join(included) or 'нет'}" + (sensitive_note if AI_BOT_CONFIG_FILE.name in included else ""), parent=root)
        logging.info("Создана резервная копия: %s", target)
    except (OSError, zipfile.BadZipFile) as exc:
        logging.exception("Ошибка резервного копирования")
        messagebox.showerror("Резервная копия", str(exc), parent=root)

def restore_backup():
    target = filedialog.askopenfilename(parent=root, title="Выбери резервную копию", initialdir=str(BACKUP_DIR if BACKUP_DIR.exists() else BASE_DIR), filetypes=[("ZIP архивы", "*.zip")])
    if not target:
        return
    allowed = {MESSAGES_FILE.name, SETTINGS_FILE.name, DRAFT_FILE.name, RUN_HISTORY_FILE.name, AI_BOT_CONFIG_FILE.name}
    if not messagebox.askyesno("Восстановление", "Будут заменены соответствующие файлы настроек/сообщений. Перед восстановлением текущие данные будут сохранены в резервную копию. Продолжить?", parent=root):
        return
    try:
        create_backup()
        staged = []
        with zipfile.ZipFile(target, "r") as archive:
            bad_member = archive.testzip()
            if bad_member:
                raise ValueError(f"Архив повреждён: {bad_member}")
            total_size = 0
            for info in archive.infolist():
                name = Path(info.filename).name
                if info.is_dir() or name not in allowed or info.filename != name:
                    continue
                total_size += info.file_size
                if info.file_size > 10_000_000 or total_size > 25_000_000:
                    raise ValueError("Архив слишком большой для безопасного восстановления.")
                content = archive.read(info)
                if name in (SETTINGS_FILE.name, AI_BOT_CONFIG_FILE.name):
                    parsed = json.loads(content.decode("utf-8"))
                    if not isinstance(parsed, dict):
                        raise ValueError(f"Файл {name} в архиве должен содержать JSON-объект.")
                elif name == RUN_HISTORY_FILE.name:
                    # История JSONL может содержать отдельные некорректные строки; файл должен быть текстовым.
                    content.decode("utf-8")
                staged.append((name, content))
        if not staged:
            raise ValueError("В архиве не найдено поддерживаемых файлов.")
        # Все файлы проверены до записи; затем каждый заменяется атомарно.
        for name, content in staged:
            destination = BASE_DIR / name
            temp = destination.with_name(destination.name + ".restore.tmp")
            temp.write_bytes(content)
            temp.replace(destination)
        messagebox.showinfo("Восстановление", "Данные восстановлены. Перезапусти программу, чтобы применить настройки.", parent=root)
        logging.info("Восстановление из архива: %s", target)
    except Exception as exc:
        logging.exception("Не удалось восстановить резервную копию")
        messagebox.showerror("Восстановление", f"Не удалось восстановить данные:\n{exc}", parent=root)

def run_diagnostics():
    lines = diagnostics_sector.collect_runtime_report(
        base_dir=BASE_DIR,
        settings_path=SETTINGS_FILE,
        messages_path=MESSAGES_FILE,
        log_path=LOG_FILE,
        history_path=RUN_HISTORY_FILE,
        ai_config_path=AI_BOT_CONFIG_FILE,
    )
    lines.insert(0, "Psyhochat Studio 5.10 — диагностика")
    try:
        parsed = load_messages()
        cats = sorted({item.get("category", "Общее") for item in parsed})
        lines += ["", f"Сообщения: OK ({len(parsed)})", "Категории: " + ", ".join(cats)]
    except Exception as exc:
        lines += ["", f"Сообщения: ОШИБКА — {type(exc).__name__}: {exc}"]
    try:
        loaded = load_settings()
        lines.append(f"Настройки: OK; тема={loaded.get('theme')}; профилей={len(loaded.get('profiles', {}))}; анимации={'вкл.' if loaded.get('animations', True) else 'выкл.'}")
    except Exception as exc:
        lines.append(f"Настройки: ОШИБКА — {exc}")
    try:
        ai_cfg = config_store.load_json_dict(AI_BOT_CONFIG_FILE)
        accounts = ai_cfg.get("accounts", [])
        lines.append(f"ИИ-бот: конфигурация {'OK' if isinstance(accounts, list) else 'ОШИБКА'}; аккаунтов={len(accounts) if isinstance(accounts, list) else 0}; API-ключ={'задан' if ai_cfg.get('api_key') else 'не задан'}")
    except Exception as exc:
        lines.append(f"ИИ-бот: ОШИБКА — {type(exc).__name__}: {exc}")
    lines += ["", "EXE: сборка проверяется только на Windows через build_exe_windows.bat."]
    diagnostics_text.configure(state="normal")
    diagnostics_text.delete("1.0", "end")
    diagnostics_text.insert("1.0", "\n".join(lines))
    diagnostics_text.configure(state="disabled")
    status_var.set("Диагностика завершена")


def export_diagnostics():
    target = filedialog.asksaveasfilename(parent=root, title="Сохранить отчёт диагностики", defaultextension=".txt", initialfile="psyhochat_diagnostics.txt", filetypes=[("Текст", "*.txt")])
    if not target:
        return
    try:
        Path(target).write_text(diagnostics_text.get("1.0", "end-1c"), encoding="utf-8")
        messagebox.showinfo("Диагностика", "Отчёт сохранён.", parent=root)
    except OSError as exc:
        messagebox.showerror("Диагностика", str(exc), parent=root)

analytics_tab.columnconfigure(0, weight=1)
analytics_tab.rowconfigure(1, weight=1)
ttk.Label(analytics_tab, text="Статистика и графики", font=("Segoe UI", 16, "bold")).grid(row=0, column=0, sticky="w", pady=(0, 8))
analytics_canvas = tk.Canvas(analytics_tab, height=340, background="#151515", highlightthickness=1, highlightbackground="#303030")
analytics_canvas.grid(row=1, column=0, sticky="nsew")
analytics_summary_var = tk.StringVar(value="Запусков: 0 · Отправлено: 0 · Обработано: 0")
ttk.Label(analytics_tab, textvariable=analytics_summary_var, style="Status.TLabel").grid(row=2, column=0, sticky="w", pady=10)
analytics_actions = ttk.Frame(analytics_tab)
analytics_actions.grid(row=3, column=0, sticky="w")
ttk.Button(analytics_actions, text="Обновить график", command=draw_analytics, style="Accent.TButton").pack(side="left", padx=(0, 8))
ttk.Button(analytics_actions, text="История запусков", command=show_run_history).pack(side="left")
analytics_canvas.bind("<Configure>", draw_analytics)

diagnostics_tab.columnconfigure(0, weight=1)
diagnostics_tab.rowconfigure(1, weight=1)
ttk.Label(diagnostics_tab, text="Диагностика и восстановление", font=("Segoe UI", 16, "bold")).grid(row=0, column=0, sticky="w", pady=(0, 8))
diagnostics_text = tk.Text(diagnostics_tab, wrap="word", height=18, font=("Consolas", 10), padx=12, pady=12, relief="flat", borderwidth=0)
diagnostics_text.grid(row=1, column=0, sticky="nsew")
diagnostics_text.configure(state="disabled")
diagnostic_actions = ttk.Frame(diagnostics_tab)
diagnostic_actions.grid(row=2, column=0, sticky="ew", pady=(10, 0))
ttk.Button(diagnostic_actions, text="Проверить систему", command=run_diagnostics, style="Accent.TButton").pack(side="left", padx=(0, 8))
ttk.Button(diagnostic_actions, text="Создать резервную копию", command=create_backup).pack(side="left", padx=4)
ttk.Button(diagnostic_actions, text="Восстановить копию", command=restore_backup).pack(side="left", padx=4)
ttk.Button(diagnostic_actions, text="Экспорт отчёта", command=export_diagnostics).pack(side="right")
run_diagnostics()

# Theme handling: classic Tk widgets (sidebar/header/navigation) follow the selected palette too.

def apply_theme(theme_name):

    colors = PALETTES.get(theme_name, PALETTES["Лава"])

    theme_var.set(theme_name if theme_name in PALETTES else "Тёмная")

    style = ttk.Style(root)

    try:

        style.theme_use("clam")

    except tk.TclError:

        pass

    root.configure(bg=colors["bg"])

    style.configure(".", background=colors["bg"], foreground=colors["fg"], fieldbackground=colors["entry"], bordercolor=colors["border"])

    style.configure("TFrame", background=colors["bg"])

    style.configure("TLabel", background=colors["panel"], foreground=colors["fg"])

    style.configure("TLabelframe", background=colors["panel"], foreground=colors["fg"], bordercolor=colors["border"], relief="flat")

    style.configure("TLabelframe.Label", background=colors["panel"], foreground=colors["fg"])

    style.configure("Card.TLabelframe", background=colors["panel"], foreground=colors["fg"], bordercolor=colors["border"], relief="flat", borderwidth=1, padding=14)

    style.configure("Card.TLabelframe.Label", background=colors["panel"], foreground=colors["fg"], font=("Segoe UI", 10, "bold"))

    style.configure("Muted.TLabel", background=colors["panel"], foreground=colors["muted"])

    style.configure("TButton", background=colors["button"], foreground=colors["fg"], bordercolor=colors["button"], padding=(14, 10), relief="flat", borderwidth=0, focusthickness=0, font=("Segoe UI", 9, "bold"), anchor="center")
    style.map("TButton", foreground=[("disabled", colors["muted"])])
    style.configure("TLabel", background=colors["panel"], foreground=colors["fg"], font=("Segoe UI", 9))
    style.configure("TCheckbutton", background=colors["panel"], foreground=colors["fg"], font=("Segoe UI", 9))
    style.configure("TEntry", font=("Segoe UI", 10))
    style.configure("TCombobox", padding=(8, 7), font=("Segoe UI", 10))
    style.configure("Metric.TLabelframe", background=colors["panel"], foreground=colors["fg"], bordercolor=colors["border"], relief="flat", borderwidth=1, padding=14)
    style.configure("Metric.TLabelframe.Label", background=colors["panel"], foreground=colors["accent"], font=("Segoe UI", 9, "bold"))
    style.configure("ActiveProfile.TLabelframe", background=colors["panel"], foreground=colors["fg"], bordercolor=colors["accent"], relief="solid", borderwidth=1, padding=12)
    style.configure("ActiveProfile.TLabelframe.Label", background=colors["panel"], foreground=colors["accent"], font=("Segoe UI", 9, "bold"))

    style.map("TButton", background=[("active", colors["active"]), ("pressed", colors["active"])], bordercolor=[("active", colors["active"])])

    style.configure("TEntry", fieldbackground=colors["entry"], foreground=colors["fg"], padding=(8, 7), borderwidth=1)

    style.configure("TCombobox", fieldbackground=colors["entry"], foreground=colors["fg"], background=colors["button"], arrowcolor=colors["fg"])

    style.map("TCombobox", fieldbackground=[("readonly", colors["entry"])], foreground=[("readonly", colors["fg"])])

    style.configure("TCheckbutton", background=colors["panel"], foreground=colors["fg"])

    style.configure("Horizontal.TProgressbar", troughcolor=colors["entry"], background=colors["accent"], thickness=18, bordercolor=colors["border"], lightcolor=colors["accent"], darkcolor=colors["accent"])
    style.configure("Glass.Horizontal.TProgressbar", troughcolor="#101A2D", background=colors["accent"], thickness=7, borderwidth=0, lightcolor=colors["accent"], darkcolor=colors["accent"])

    style.configure("AccentStripe.TFrame", background=colors["accent"])

    style.configure("Accent.TButton", background=colors["accent"], foreground="#ffffff", padding=(20, 13), font=("Segoe UI", 11, "bold"), borderwidth=0)

    style.map("Accent.TButton", background=[("active", colors["accent_hover"]), ("pressed", colors["accent_hover"])], foreground=[("active", "#ffffff")])

    style.configure("Primary.TButton", background=colors["accent"], foreground="#ffffff", padding=(24, 15), font=("Segoe UI", 12, "bold"), borderwidth=0)

    style.map("Primary.TButton", background=[("active", colors["accent_hover"]), ("pressed", colors["accent_hover"])], foreground=[("active", "#ffffff")])

    style.configure("Compact.TLabelframe", background=colors["panel"], foreground=colors["fg"], bordercolor=colors["border"], relief="flat", borderwidth=1, padding=12)

    style.configure("Compact.TLabelframe.Label", background=colors["panel"], foreground=colors["fg"], font=("Segoe UI", 9, "bold"))

    def recolor(widget):

        try:

            cls = widget.winfo_class()

            if isinstance(widget, tk.Text):

                widget.configure(background=colors["panel"], foreground=colors["fg"], insertbackground=colors["fg"], selectbackground=colors["select"], selectforeground=colors["fg"], highlightbackground=colors["border"], highlightcolor=colors["accent"])

            elif isinstance(widget, tk.Button):

                active = any(widget is b for b in nav_buttons.values())

                widget.configure(bg=(colors["active"] if active else colors["panel"]), fg=colors["accent"] if active else colors["fg"], activebackground=colors["active"], activeforeground=colors["fg"])

            elif isinstance(widget, tk.Label):

                if "validation_result_label" in globals() and widget is validation_result_label:

                    widget.configure(bg="#20212b", fg=colors["fg"])

                else:

                    widget.configure(bg=colors["panel"], fg=colors["fg"])

            elif isinstance(widget, tk.LabelFrame) and "validation_panel" in globals() and widget is validation_panel:

                widget.configure(bg="#20212b", fg=colors["accent"], highlightbackground=colors["border"])

            elif isinstance(widget, tk.Frame):

                if widget is editor_toolbar:

                    widget.configure(bg="#20212b", highlightbackground=colors["border"])

                else:

                    widget.configure(bg=colors["panel"])

        except tk.TclError:

            pass

        for child in widget.winfo_children():

            recolor(child)

    recolor(shell)

    # Keep the overall canvas and navigation rail visually distinct in both themes.

    shell.configure(bg=colors["bg"]); main_area.configure(bg=colors["bg"]); header.configure(bg=colors["bg"])

    sidebar.configure(bg=colors["panel"]); nav_area.configure(bg=colors["panel"]); brand_box.configure(bg=colors["panel"]); sidebar_bottom.configure(bg=colors["panel"])

    # Заголовок находится на фоне основного холста, а не карточки.

    for widget in header.winfo_children():

        if isinstance(widget, tk.Label) and widget is not status_pill:

            widget.configure(bg=colors["bg"], fg=colors["fg"] if widget.cget("textvariable") == str(page_title) else colors["muted"])

    brand_labels = [widget for widget in brand_box.winfo_children() if isinstance(widget, tk.Label)]

    if brand_labels:

        brand_labels[0].configure(bg=colors["panel"], fg=colors["accent"])

    if len(brand_labels) > 1:

        brand_labels[1].configure(bg=colors["panel"], fg=colors["muted"])

    for widget in sidebar.winfo_children():

        if isinstance(widget, tk.Label):

            widget.configure(bg=colors["panel"], fg=colors["muted"])

    for widget in sidebar_bottom.winfo_children():

        if isinstance(widget, tk.Label):

            widget.configure(bg=colors["panel"], fg=colors["muted"])

    for name, button in nav_buttons.items():

        active = name == page_title.get()

        button.configure(bg=colors["active"] if active else colors["panel"], fg=colors["accent"] if active else colors["muted"], activebackground=colors["active"], activeforeground=colors["fg"], highlightbackground=colors["active"], highlightthickness=0)

        nav_indicators[name].configure(bg=colors["accent"] if active else colors["panel"])

    if "title_canvas" in globals():

        title_canvas.configure(bg=colors["bg"])
        _draw_gradient_text(title_canvas, page_title.get(), title_font, _gradient_phase, 39)

    if "brand_title" in globals():

        brand_title.configure(bg=colors["panel"])

    if "brand_glow" in globals():

        brand_glow.configure(bg=colors["panel"])

    if "status_pill" in globals():

        status_pill.configure(bg=colors["button"], fg=colors["accent"])

    if "sidebar_toggle" in globals():

        sidebar_toggle.configure(bg=colors["button"], fg=colors["accent"], activebackground=colors["active"], activeforeground=colors["fg"])

    if "start_button" in globals():

        start_button.configure(bg=colors["accent"], activebackground=colors["accent_hover"], fg="#ffffff", activeforeground="#ffffff")

    if "line_numbers" in globals():

        line_numbers.configure(background="#211326" if theme_var.get() == "Тёмная" else colors["bg"], foreground="#ff6fa8" if theme_var.get() == "Тёмная" else colors["muted"])

    if "log_box" in globals():

        log_box.configure(background=colors["panel"], foreground=colors["fg"], insertbackground=colors["fg"], selectbackground=colors["select"], selectforeground=colors["fg"], highlightbackground=colors["border"], highlightcolor=colors["accent"])

def _bind_hotkeys():
    """Горячие клавиши навигации; никакие действия отправки не запускаются случайно."""
    pages = [dashboard, profiles_tab, editor_tab, logs_tab, analytics_tab, diagnostics_tab, ai_bot_tab]
    labels = ["Обзор", "Профили", "Сообщения", "Логи", "Аналитика", "Диагностика", "ИИ бот"]
    for number, (tab, label) in enumerate(zip(pages, labels), start=1):
        root.bind_all(f"<Control-Key-{number}>", lambda _e, t=tab, l=label: (show_page(t, l), "break")[1])
    root.bind_all("<Control-Shift-S>", lambda _e: (save_settings(show_error=True), "break")[1])
    root.bind_all("<Escape>", lambda _e: (stop_bot(), "break")[1])
    root.bind_all("<F1>", lambda _e: (show_page(dashboard, "Обзор"), "break")[1])


# Apply initial theme only after widgets exist; no implicit save on theme changes.

apply_theme(settings_data["theme"])

show_page(dashboard, "Обзор")

mode_var.set("ТЕСТОВЫЙ РЕЖИМ ВКЛЮЧЁН" if test_mode.get() else "РЕЖИМ ОТПРАВКИ")

root.after(150, poll_events)
root.after(220, _animate_branding)
root.after(260, _animate_falling_leaves)
root.after(5000, lambda: check_for_updates(manual=False))
_bind_hotkeys()

root.protocol("WM_DELETE_WINDOW", on_close)

root.mainloop()
