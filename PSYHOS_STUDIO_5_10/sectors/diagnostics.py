# -*- coding: utf-8 -*-
"""Сектор базовой диагностики окружения и файлов приложения."""
import importlib.util
import os
import platform
import sys


def collect_runtime_report(*, base_dir, settings_path, messages_path, log_path,
                           history_path, ai_config_path=None):
    """Возвращает локальный отчёт о среде без чтения/вывода секретных значений."""
    lines = [
        f"Python: {sys.version.split()[0]}",
        f"ОС: {platform.platform()}",
        f"Путь программы: {base_dir}",
        f"Папка программы доступна для записи: {'да' if os.access(base_dir, os.W_OK) else 'НЕТ'}",
        "",
        "Зависимости:",
    ]
    for module in ("tkinter", "pyautogui", "pyperclip"):
        try:
            found = importlib.util.find_spec(module) is not None
        except (ImportError, ValueError, ModuleNotFoundError):
            found = False
        lines.append(f"  {module}: {'найден' if found else 'НЕ НАЙДЕН'}")
    lines += [
        "",
        f"Файл настроек: {'есть' if settings_path.exists() else 'нет (будут использованы значения по умолчанию)'}",
        f"Файл сообщений: {'есть' if messages_path.exists() else 'нет (создай messages.txt)'}",
        f"Файл логов: {'есть' if log_path.exists() else 'пока отсутствует'}",
        f"История запусков: {'есть' if history_path.exists() else 'пока отсутствует'}",
    ]
    if ai_config_path is not None:
        lines.append(
            f"Конфигурация ИИ-бота: {'есть' if ai_config_path.exists() else 'не создана'} "
            "(секреты в отчёт не включаются)"
        )
    return lines
