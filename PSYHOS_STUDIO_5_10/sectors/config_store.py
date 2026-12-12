# -*- coding: utf-8 -*-
"""Сектор хранения конфигураций: безопасная загрузка JSON и атомарная запись."""
import json
from pathlib import Path


def load_json_dict(path, default=None):
    """Возвращает JSON-объект-словарь; при повреждении возвращает копию default."""
    fallback = dict(default or {})
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else fallback
    except (OSError, ValueError, TypeError):
        return fallback


def save_json_atomic(path, data):
    """Пишет JSON во временный файл и заменяет целевой файл атомарно."""
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_suffix(target.suffix + ".tmp")
    temp.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    temp.replace(target)
