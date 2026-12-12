# -*- coding: utf-8 -*-
"""GYM BOT integration adapted from Gta5rpGymBotAutoeat Open Source v2.1.
The standalone PyQt/Tk launcher is intentionally replaced by the PSYHOS Studio tab UI.
"""
from __future__ import annotations

import configparser
import os
from pathlib import Path
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox

import cv2
import keyboard
import mss
import numpy as np
import pyautogui


# Resolution-independent detection: capture the complete primary monitor.
END_REGION = None
END_THRESHOLD = 0.75
END_STABLE_TIME = 0.7
REST_TIME = 30
MIN_GAP = 8
MAX_GAP = 25
PRESS_COOLDOWN = 0.25
WHITE_LOWER = np.array([0, 0, 180], dtype=np.uint8)
WHITE_UPPER = np.array([180, 70, 255], dtype=np.uint8)
GREEN_LOWER = np.array([25, 40, 40], dtype=np.uint8)
GREEN_UPPER = np.array([95, 255, 255], dtype=np.uint8)
MIN_WHITE_RADIUS = 15
MIN_GREEN_RADIUS = 30
SMOOTHIE_COOLDOWN = 7.0
MAX_APPROACHES_DEFAULT = 30


def _config_path() -> Path:
    base = Path(os.getenv("LOCALAPPDATA", Path.home() / ".local")) / "PSYHOSStudio" / "GymBot"
    base.mkdir(parents=True, exist_ok=True)
    return base / "gym_config.ini"


def _resource_path(name: str) -> Path:
    import sys
    root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    return root / name


class GymBotPanel:
    def __init__(self, parent, palette_getter=None):
        self.parent = parent
        self.running = False
        self.paused = False
        self.stop_event = threading.Event()
        self.worker = None
        self._hotkey_handles = []
        self._auto_eat_enabled = False
        self._food_type = "bar"
        self._eat_key = "f4"
        self._max_approaches = MAX_APPROACHES_DEFAULT
        self._rest_time = REST_TIME
        self.last_space_time = 0.0
        self._last_white_radius = None
        self._space_fired_this_round = False
        self._screen_size = (0, 0)
        self.approach_count = 0
        self.end_template = self._load_template()
        self.status = tk.StringVar(value="Готов. Автопоиск по всему экрану — разрешение определяется автоматически.")
        self.auto_eat = tk.BooleanVar(value=False)
        self.food_type = tk.StringVar(value="bar")
        self.eat_key = tk.StringVar(value="f4")
        self.max_approaches = tk.IntVar(value=MAX_APPROACHES_DEFAULT)
        self.rest_time = tk.IntVar(value=REST_TIME)
        self._build()
        self._load_config()

    def _load_template(self):
        path = _resource_path("end_approach.png")
        if not path.exists():
            return None
        data = np.fromfile(str(path), dtype=np.uint8)
        return cv2.imdecode(data, cv2.IMREAD_GRAYSCALE)

    def _build(self):
        root = ttk.Frame(self.parent)
        root.pack(fill="both", expand=True)
        ttk.Label(root, text="GYM BOT · AUTOEAT", font=("Segoe UI", 18, "bold")).pack(anchor="w", pady=(0, 5))
        ttk.Label(root, text="Интеграция исходного Gta5rpGymBotAutoeat v2.1: поиск кругов, Space по разнице радиусов, контроль окончания подхода, отдых и автоеда.", wraplength=950).pack(anchor="w", pady=(0, 14))

        capture = ttk.LabelFrame(root, text="Автоматическое распознавание", padding=10)
        capture.pack(fill="x", pady=(0, 10))
        ttk.Label(capture, text="Вся область основного монитора · автоматическое определение разрешения · ручной выбор зоны не требуется.").pack(anchor="w")
        ttk.Label(capture, text="Круги ищутся по цвету, форме и общему центру; срабатывание — при совпадении радиусов с адаптивным допуском.").pack(anchor="w", pady=(4, 0))
        if self.end_template is None:
            ttk.Label(capture, text="Шаблон завершения не найден: автоопределение окончания отключено, остальные функции доступны.").pack(anchor="w", pady=(8, 0))

        settings = ttk.LabelFrame(root, text="Настройки подходов", padding=10)
        settings.pack(fill="x", pady=(0, 10))
        row = ttk.Frame(settings); row.pack(fill="x")
        ttk.Label(row, text="Подходов до автоеды:").pack(side="left")
        ttk.Spinbox(row, from_=1, to=500, textvariable=self.max_approaches, width=6).pack(side="left", padx=(5, 18))
        ttk.Label(row, text="Отдых (сек.):").pack(side="left")
        ttk.Spinbox(row, from_=0, to=600, textvariable=self.rest_time, width=6).pack(side="left", padx=5)

        eat = ttk.LabelFrame(root, text="Автоеда", padding=10)
        eat.pack(fill="x", pady=(0, 10))
        ttk.Checkbutton(eat, text="Включить автоеду", variable=self.auto_eat).pack(side="left")
        ttk.Label(eat, text="Тип:").pack(side="left", padx=(15, 4))
        ttk.Radiobutton(eat, text="Батончики (1 раз)", variable=self.food_type, value="bar").pack(side="left")
        ttk.Radiobutton(eat, text="Смузи (5 раз)", variable=self.food_type, value="smoothie").pack(side="left", padx=8)
        ttk.Label(eat, text="Клавиша еды:").pack(side="left", padx=(15, 4))
        ttk.Entry(eat, textvariable=self.eat_key, width=8).pack(side="left")

        actions = ttk.Frame(root); actions.pack(fill="x", pady=8)
        self.start_btn = ttk.Button(actions, text="▶ Запустить", command=self.start)
        self.start_btn.pack(side="left")
        self.pause_btn = ttk.Button(actions, text="Ⅱ Пауза", command=self.pause, state="disabled")
        self.pause_btn.pack(side="left", padx=8)
        self.stop_btn = ttk.Button(actions, text="■ Остановить", command=self.stop, state="disabled")
        self.stop_btn.pack(side="left")
        ttk.Button(actions, text="Сохранить настройки", command=self._save_config).pack(side="left", padx=8)
        ttk.Label(root, textvariable=self.status, font=("Segoe UI", 10, "bold"), wraplength=950).pack(anchor="w", pady=8)
        ttk.Label(root, text="F7 — продолжить · F8 — пауза · F9 — остановить. Автопоиск работает по всему основному экрану и не привязан к разрешению. Результат зависит от масштаба интерфейса, эффектов и видимости кругов.", wraplength=950).pack(anchor="w", pady=8)

    def _load_config(self):
        cfg = configparser.ConfigParser(); cfg.read(_config_path(), encoding="utf-8")
        if cfg.has_section("AutoEat"):
            s = cfg["AutoEat"]
            self.eat_key.set(s.get("Key", "f4") or "f4")
            self.food_type.set(s.get("FoodType", "bar"))
            self.auto_eat.set(s.getboolean("Enabled", fallback=False))
            self.max_approaches.set(s.getint("MaxApproaches", fallback=30))
            self.rest_time.set(s.getint("RestTime", fallback=30))

    def _save_config(self):
        cfg = configparser.ConfigParser()
        cfg["AutoEat"] = {"Key": self.eat_key.get().strip().lower(), "FoodType": self.food_type.get(),
                          "Enabled": str(self.auto_eat.get()), "MaxApproaches": str(self.max_approaches.get()),
                          "RestTime": str(self.rest_time.get())}
        with _config_path().open("w", encoding="utf-8") as f: cfg.write(f)
        self.status.set("Настройки сохранены в AppData.")

    @staticmethod
    def get_radii(img_hsv):
        """Return (green radius, white radius) for concentric circular contours.

        Selects a plausible green ring first, then the white contour closest to
        its center. This avoids treating unrelated white HUD text as the target.
        """
        mask_g = cv2.inRange(img_hsv, GREEN_LOWER, GREEN_UPPER)
        mask_w = cv2.inRange(img_hsv, WHITE_LOWER, WHITE_UPPER)
        kernel = np.ones((3, 3), np.uint8)
        mask_g = cv2.morphologyEx(mask_g, cv2.MORPH_CLOSE, kernel, iterations=1)
        mask_w = cv2.morphologyEx(mask_w, cv2.MORPH_CLOSE, kernel, iterations=1)

        def candidates(mask, min_area):
            found, _ = cv2.findContours(mask, cv2.RETR_LIST, cv2.CHAIN_APPROX_SIMPLE)
            out = []
            for contour in found:
                area = cv2.contourArea(contour)
                if area < min_area:
                    continue
                (cx, cy), radius = cv2.minEnclosingCircle(contour)
                if radius < 5:
                    continue
                perimeter = cv2.arcLength(contour, True)
                circularity = (4.0 * np.pi * area / (perimeter * perimeter)) if perimeter else 0
                x, y, w, h = cv2.boundingRect(contour)
                aspect = min(w, h) / max(w, h) if max(w, h) else 0
                if circularity >= 0.28 and aspect >= 0.62:
                    out.append((float(cx), float(cy), float(radius), float(circularity)))
            return out

        greens = candidates(mask_g, 90)
        whites = candidates(mask_w, 55)
        if not greens or not whites:
            return 0.0, 0.0

        # Prefer the largest plausible green circle, then require white center alignment.
        greens.sort(key=lambda c: c[2], reverse=True)
        for gx, gy, gr, gc in greens[:8]:
            aligned = []
            max_offset = max(8.0, gr * 0.22)
            for wx, wy, wr, wc in whites:
                offset = float(np.hypot(wx - gx, wy - gy))
                if offset <= max_offset and wr >= gr * 0.55 and wr <= gr * 2.8:
                    aligned.append((offset, abs(wr - gr), wr))
            if aligned:
                aligned.sort(key=lambda item: (item[0], item[1]))
                return gr, aligned[0][2]
        return 0.0, 0.0

    @staticmethod
    def can_press_space(rg, rw, last_press, tolerance_ratio=0.045):
        """Trigger only while radii overlap within a scale-relative tolerance."""
        if rg <= 0 or rw <= 0:
            return False
        if time.monotonic() - last_press < PRESS_COOLDOWN:
            return False
        tolerance = max(2.5, rg * tolerance_ratio)
        return abs(rg - rw) <= tolerance

    def _check_end(self, sct):
        if self.end_template is None:
            return False
        try:
            monitor = sct.monitors[1]
            shot = np.asarray(sct.grab(monitor))
            gray = cv2.cvtColor(shot[:, :, :3], cv2.COLOR_BGR2GRAY)
            # Search the full screen at a few scale factors to tolerate resolution/UI scaling.
            for scale in (0.75, 0.85, 1.0, 1.15, 1.3):
                th, tw = self.end_template.shape[:2]
                nw, nh = int(tw * scale), int(th * scale)
                if nw < 8 or nh < 8 or nw > gray.shape[1] or nh > gray.shape[0]:
                    continue
                templ = cv2.resize(self.end_template, (nw, nh), interpolation=cv2.INTER_AREA if scale < 1 else cv2.INTER_CUBIC)
                result = cv2.matchTemplate(gray, templ, cv2.TM_CCOEFF_NORMED)
                if cv2.minMaxLoc(result)[1] >= END_THRESHOLD:
                    return True
        except Exception:
            return False
        return False

    def _smart_sleep(self, seconds):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            if self.stop_event.is_set() or self.paused: return False
            time.sleep(0.1)
        return not self.stop_event.is_set() and not self.paused

    def _eat(self):
        key = self._eat_key
        if not key: return
        if self._food_type == "bar":
            self._set_status(f"ЕСТ БАТОНЧИК: {key.upper()}")
            pyautogui.press(key); time.sleep(1.0)
        else:
            for i in range(1, 6):
                if self.stop_event.is_set() or self.paused: return
                self._set_status(f"ЕСТ СМУЗИ: {key.upper()} ({i}/5)")
                pyautogui.press(key)
                if i < 5 and not self._smart_sleep(SMOOTHIE_COOLDOWN): return

    def _set_status(self, value):
        try: self.parent.after(0, lambda v=value: self.status.set(v))
        except tk.TclError: pass

    def _scan(self):
        last_space = 0.0
        last_end_check = 0.0
        try:
            with mss.mss() as sct:
                monitor = sct.monitors[1]  # primary monitor; dimensions are read at runtime
                self._screen_size = (monitor["width"], monitor["height"])
                self._set_status(f"АВТОПОИСК · экран {monitor['width']}×{monitor['height']}")
                while not self.stop_event.is_set():
                    if self.paused:
                        self._set_status("ПАУЗА (F7 — продолжить)"); time.sleep(0.1); continue
                    self._set_status("НАЖИМАЮ E")
                    keyboard.press("e"); time.sleep(0.05); keyboard.release("e")
                    time.sleep(0.1); self._set_status("ПОИСК КРУГОВ ПО ВСЕМУ ЭКРАНУ")
                    last_space = 0.0; last_end = None
                    self._last_white_radius = None
                    self._space_fired_this_round = False
                    while not self.stop_event.is_set() and not self.paused:
                        frame = np.asarray(sct.grab(monitor))
                        bgr = cv2.cvtColor(frame, cv2.COLOR_BGRA2BGR)
                        # Process a reduced frame for consistent speed on high-resolution displays.
                        scale = min(1.0, 1100.0 / max(bgr.shape[1], bgr.shape[0]))
                        if scale < 1.0:
                            small = cv2.resize(bgr, None, fx=scale, fy=scale, interpolation=cv2.INTER_AREA)
                        else:
                            small = bgr
                        hsv = cv2.cvtColor(small, cv2.COLOR_BGR2HSV)
                        rg, rw = self.get_radii(hsv)
                        if scale < 1.0:
                            rg /= scale; rw /= scale
                        now = time.monotonic()
                        if (not self._space_fired_this_round and
                                self.can_press_space(rg, rw, last_space)):
                            pyautogui.press("space")
                            last_space = now
                            self._space_fired_this_round = True
                            self._set_status(f"СОВПАДЕНИЕ · зелёный R={rg:.1f}px / белый R={rw:.1f}px")
                        elif rg > 0 and rw > 0:
                            delta = abs(rg - rw)
                            self._set_status(f"ПОИСК · зелёный R={rg:.0f}px / белый R={rw:.0f}px / разница {delta:.1f}px")
                        else:
                            self._set_status("ПОИСК КРУГОВ · проверь, что мини-игра видна на основном мониторе")

                        if now - last_end_check >= 0.25:
                            last_end_check = now
                            if self._check_end(sct):
                                if last_end is None: last_end = now
                                elif now - last_end >= END_STABLE_TIME:
                                    self._set_status("ПОДХОД ЗАВЕРШЁН")
                                    time.sleep(0.2); break
                            else:
                                last_end = None
                        time.sleep(0.025)
                    if self.stop_event.is_set(): break
                    if self.paused: continue
                    self.approach_count += 1
                    if self._auto_eat_enabled and self.approach_count >= self._max_approaches:
                        self._eat(); self.approach_count = 0
                    for remain in range(self._rest_time, 0, -1):
                        self._set_status(f"ОТДЫХ: {remain} сек. · Подходов: {self.approach_count}")
                        if not self._smart_sleep(1): break
        except Exception as exc:
            self._set_status(f"Ошибка GYM BOT: {exc}")
        finally:
            self.running = False
            try: self.parent.after(0, self._stopped_ui)
            except tk.TclError: pass

    def _stopped_ui(self):
        self.start_btn.configure(state="normal"); self.pause_btn.configure(state="disabled"); self.stop_btn.configure(state="disabled")

    def _register_hotkeys(self):
        self._unregister_hotkeys()
        try:
            self._hotkey_handles = [
                keyboard.add_hotkey("f7", lambda: self.parent.after(0, self._resume_from_hotkey)),
                keyboard.add_hotkey("f8", lambda: self.parent.after(0, self._pause_from_hotkey)),
                keyboard.add_hotkey("f9", lambda: self.parent.after(0, self.stop)),
            ]
        except Exception as exc:
            self._set_status(f"Горячие клавиши недоступны: {exc}")

    def _unregister_hotkeys(self):
        for handle in self._hotkey_handles:
            try: keyboard.remove_hotkey(handle)
            except Exception: pass
        self._hotkey_handles = []

    def _resume_from_hotkey(self):
        if self.running:
            self.paused = False
            self.pause_btn.configure(text="Ⅱ Пауза")
            self.status.set("ПРОДОЛЖАЮ РАБОТУ")

    def _pause_from_hotkey(self):
        if self.running:
            self.paused = True
            self.pause_btn.configure(text="▶ Продолжить")
            self.status.set("ПАУЗА (F7 — продолжить)")

    def start(self):
        if self.running: return
        try:
            if self.auto_eat.get() and not self.eat_key.get().strip(): raise ValueError
            self._save_config()
        except Exception:
            messagebox.showwarning("GYM BOT", "Проверь клавишу автоеды и настройки."); return
        self._auto_eat_enabled = bool(self.auto_eat.get())
        self._food_type = self.food_type.get()
        self._eat_key = self.eat_key.get().strip().lower()
        self._max_approaches = max(1, int(self.max_approaches.get()))
        self._rest_time = max(0, int(self.rest_time.get()))
        self.stop_event.clear(); self.paused = False; self.running = True
        self.start_btn.configure(state="disabled"); self.pause_btn.configure(state="normal"); self.stop_btn.configure(state="normal")
        self.status.set("Запуск…")
        self._register_hotkeys()
        self.worker = threading.Thread(target=self._scan, daemon=True, name="PSYHOS-GymBot")
        self.worker.start()

    def pause(self):
        if self.running:
            self.paused = not self.paused
            self.pause_btn.configure(text="▶ Продолжить" if self.paused else "Ⅱ Пауза")
            self.status.set("ПАУЗА" if self.paused else "Продолжаю работу")

    def stop(self):
        self._unregister_hotkeys()
        self.stop_event.set(); self.paused = False
        if self.running: self.status.set("Останавливаю…")
        else: self._stopped_ui()
