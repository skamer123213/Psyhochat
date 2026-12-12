# -*- coding: utf-8 -*-
"""Автоматические unit-тесты независимых секторов Psyhochat Studio."""
import json
import tempfile
import unittest
from pathlib import Path

from sectors import ai_client, ai_engine, config_store, diagnostics


class AiEngineTests(unittest.TestCase):
    def test_all_mode_replies_without_mention(self):
        self.assertTrue(ai_engine.should_reply("all", "Привет, чат!", "mybot"))

    def test_mention_mode_requires_trigger(self):
        self.assertFalse(ai_engine.should_reply("mention", "Привет, чат!", "mybot"))
        self.assertTrue(ai_engine.should_reply("mention", "Привет @mybot", "mybot"))
        self.assertTrue(ai_engine.should_reply("mention", "!ai расскажи шутку", "mybot"))

    def test_own_nick_trigger_is_case_insensitive(self):
        self.assertTrue(ai_engine.should_reply("mention", "HEY @MyBot", "mybot"))

    def test_answer_is_single_line_and_limited(self):
        answer = ai_engine.clean_chat_answer("Привет\nмир", 10)
        self.assertEqual(answer, "Привет мир")


class AiClientTests(unittest.TestCase):
    def test_build_messages_includes_recent_context(self):
        messages = ai_client.build_messages(
            "viewer", "текущий вопрос", "channel", "будь кратким",
            [{"role": "user", "content": "прошлая реплика"},
             {"role": "assistant", "content": "прошлый ответ"}],
        )
        self.assertEqual(messages[0]["role"], "system")
        self.assertEqual(messages[1]["content"], "прошлая реплика")
        self.assertEqual(messages[2]["content"], "прошлый ответ")
        self.assertIn("текущий вопрос", messages[-1]["content"])

    def test_normalize_answer(self):
        self.assertEqual(ai_client.normalize_answer("  привет\n\nмир  "), "привет мир")
        self.assertLessEqual(len(ai_client.normalize_answer("x" * 600)), 430)


    def test_generate_response_updates_bounded_context(self):
        class FakeResponse:
            def __enter__(self):
                return self
            def __exit__(self, *_args):
                return False
            def read(self):
                return json.dumps({"choices": [{"message": {"content": "ответ"}}]}).encode("utf-8")

        captured = {}
        def fake_open(request, timeout):
            captured["payload"] = json.loads(request.data.decode("utf-8"))
            captured["timeout"] = timeout
            return FakeResponse()

        config = {
            "endpoint": "https://example.invalid/v1/chat/completions",
            "api_key": "test-key",
            "model": "test-model",
            "context_messages": 2,
            "context_history": {},
        }
        answer = ai_client.generate_response("viewer", "вопрос", "channel", config, opener=fake_open)
        self.assertEqual(answer, "ответ")
        self.assertEqual(captured["timeout"], 35)
        self.assertIn("вопрос", captured["payload"]["messages"][-1]["content"])
        self.assertEqual(len(config["context_history"]["channel"]), 2)
        self.assertEqual(config["context_history"]["channel"][-1]["content"], "ответ")


class ConfigStoreTests(unittest.TestCase):
    def test_atomic_json_roundtrip(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "settings.json"
            config_store.save_json_atomic(target, {"theme": "Стекло"})
            self.assertEqual(config_store.load_json_dict(target), {"theme": "Стекло"})

    def test_invalid_json_uses_default(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "broken.json"
            target.write_text("{broken", encoding="utf-8")
            self.assertEqual(config_store.load_json_dict(target, {"ok": True}), {"ok": True})


class DiagnosticsTests(unittest.TestCase):
    def test_report_does_not_expose_secrets(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            report = diagnostics.collect_runtime_report(
                base_dir=base,
                settings_path=base / "settings.json",
                messages_path=base / "messages.txt",
                log_path=base / "logs.log",
                history_path=base / "history.jsonl",
                ai_config_path=base / "ai_bot_config.json",
            )
            joined = "\n".join(report)
            self.assertIn("Python:", joined)
            self.assertIn("Конфигурация ИИ-бота", joined)
            self.assertNotIn("api_key", joined)


if __name__ == "__main__":
    unittest.main(verbosity=2)
