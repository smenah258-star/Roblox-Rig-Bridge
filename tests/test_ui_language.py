"""UI strings can be checked without a Blender process."""
import ast
from pathlib import Path
import re
from string import Formatter
from types import SimpleNamespace
import unittest

from blender_extension import ui_language


class LanguageTests(unittest.TestCase):
    def test_switch_preserves_user_names(self):
        name = "Игрок {A} · Test"
        caption = "Риг   ·   {}"
        self.addCleanup(ui_language.sync_language, SimpleNamespace(language="EN"))
        ui_language.sync_language(SimpleNamespace(language="EN"))
        self.assertEqual(ui_language.tr(caption, name), "Rig   ·   " + name)
        ui_language.sync_language(SimpleNamespace(language="RU"))
        self.assertEqual(ui_language.tr(caption, name), "Риг   ·   " + name)

    def test_panel_text_is_not_translated_twice(self):
        # Every caption and dynamic name passes through Blender's translator
        # by default. Even a Roblox bone named "Head" can become "Начало".
        calls = {"label", "prop", "prop_search", "operator", "invoke_props_dialog"}
        for path in Path(ui_language.__file__).parent.glob("*.py"):
            for call in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if not (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                        and call.func.attr in calls):
                    continue
                kw = {item.arg: item.value for item in call.keywords}
                if "text" in kw or "title" in kw:
                    with self.subTest(file=path.name, line=call.lineno):
                        self.assertIs(getattr(kw.get("translate"), "value", None), False)

    def test_translation_fields_match(self):
        def fields(text):
            return [(key, spec, conv) for _, key, spec, conv in Formatter().parse(text) if key is not None]
        for key, value in ui_language.EN.items():
            with self.subTest(key=key):
                self.assertEqual(fields(key), fields(value))

    def test_translated_panel_literals_have_english_entries(self):
        missing = []
        for path in Path(ui_language.__file__).parent.glob("*.py"):
            tree = ast.parse(path.read_text(encoding="utf-8"))
            for call in ast.walk(tree):
                if (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                        and call.func.id == "tr" and call.args and isinstance(call.args[0], ast.Constant)):
                    key = call.args[0].value
                    if re.search("[А-Яа-яЁё]", key) and key not in ui_language.EN:
                        missing.append(f"{path.name}:{call.lineno} {key}")
        self.assertEqual(missing, [])

    def test_messages_keep_user_data_intact(self):
        name = "Анимация {A} · Animation is missing"
        ui_language.sync_language(SimpleNamespace(language="RU"))
        self.addCleanup(ui_language.sync_language, SimpleNamespace(language="EN"))
        self.assertEqual(ui_language.message(f"Queued rig {name!r}"), f"Получен риг {name!r}")
        self.assertEqual(ui_language.message(name), name)
        self.assertEqual(ui_language.message("parts[2]: expected an object"),
                         "parts[2] — нужен объект данных")

    def test_english_dictionary_has_no_russian_system_text(self):
        for source, translated in ui_language.EN.items():
            with self.subTest(source=source):
                self.assertNotRegex(translated, "[А-Яа-яЁё]")
