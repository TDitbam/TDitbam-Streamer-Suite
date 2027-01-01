import os
import tempfile
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from core.calculator import CalcError, Calculator, MAX_HISTORY, evaluate, format_number, group_digits


def result(text, calculator=None):
    return format_number(evaluate(text, calculator.find if calculator else lambda _name: None)[0])


class CalculatorTest(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), "data", "calculator.json")
        self.calc = Calculator(self.path)

    def test_plain_calculations(self):
        for text, expected in (("1 + 2 * 3", "7"), ("(1+2)×3", "9"), ("130,000 x 50,000", "6,500,000,000"), ("405x2", "810"),
                               ("0.1 + 0.2", "0.3"), ("10 / 3 * 3", "10"), ("10 ÷ 4", "2.5"), ("-5 - -2", "-3"), ("2 × -3", "-6"),
                               ("200 + 10%", "220"), ("200 - 10%", "180"), ("200 × 10%", "20"), ("50%", "0.5"),
                               ("๔๐๕ + ๕", "410"), (".5 + 1.", "1.5"), ("0 × -1", "0")):
            self.assertEqual(result(text), expected, text)

    def test_the_users_example(self):
        self.assertEqual(self.calc.calculate("405 = 130,000"), ("405", 130000))
        self.assertEqual(self.calc.history, [], "saving is no calculation")
        self.assertEqual(self.calc.calculate("405 × 50,000"), ("", 6500000000))
        self.assertEqual(self.calc.history[0], {"text": "405 × 50,000", "shown": "405 (130,000) × 50,000", "result": "6,500,000,000"})
        self.assertEqual(result("405x50000", self.calc), "6,500,000,000")
        self.assertEqual(result("1,405 + 4050 + 405.0", self.calc), "5,860", "only the whole name counts")

    def test_commas_while_typing(self):
        self.calc.calculate("4050 = 7")
        group = lambda text: group_digits(text, None, self.calc.find)[0]
        for text, expected in (("130000", "130,000"), ("405 * 50000", "405 * 50,000"), ("1,2345", "12,345"), ("1,23", "123"),
                               ("1234567.12345", "1,234,567.12345"), ("405x50000", "405x50,000"), ("(1000+2000)%", "(1,000+2,000)%"),
                               ("4050", "4050"), ("40500", "40,500"), ("4,050 × 2", "4050 × 2"), ("4050.0", "4,050.0"), ("5000 = 130000", "5000 = 130,000"),
                               ("5,000=", "5000="), ("rtx4090 + 1000", "rtx4090 + 1,000"), (",", ","), ("", ""), ("x", "x")):
            self.assertEqual(group(text), expected, text)
            self.assertEqual(group(expected), expected, "stays as it is")
        for text, cursor, expected in (("1300", 4, 5), ("1300 + 5", 2, 3), ("1234", 1, 1), ("12,34", 5, 5), ("5,000=", 6, 5), ("7+", 0, 0)):
            self.assertEqual(group_digits(text, cursor)[1], expected, text)

    def test_names(self):
        self.calc.calculate("ค่าน้ำ = 2 × 150")
        self.calc.calculate("Gold = ค่าน้ำ + 1")
        self.assertEqual(result("gold + ค่าน้ำ", self.calc), "601")
        self.calc.calculate("GOLD = gold × 2")
        self.assertEqual({name: str(value) for name, value in self.calc.values.items()}, {"ค่าน้ำ": "300", "Gold": "602"})
        for name in ("", "a b", "1.5", "1,000", "a+b", "x", "ก" * 25):
            with self.assertRaises(CalcError, msg=name):
                self.calc.set_value(name, "1")
        self.calc.remove_value("Gold")
        with self.assertRaises(CalcError) as caught:
            self.calc.calculate("Gold × 2")
        self.assertEqual(caught.exception.detail, "Gold")

    def test_a_result_that_looks_like_a_name_stays_a_number(self):
        self.calc.calculate("405 = 130,000")
        for text, literal in (("400 + 5", "405.0"), ("-400 - 5", "-405.0"), ("400 + 6", "406")):
            _name, value = self.calc.calculate(text)
            self.assertEqual(self.calc.literal(value), literal)
        self.assertEqual(result("405.0 × 2", self.calc), "810")

    def test_wrong_input_is_an_error(self):
        for text in ("", "=", "1 +", "1 2", "(1", "1)", "5 / 0", "13,0000", "1..2", "1 = 2 = 3", "400+5 = 9", "9" * 31, "1" * 201,
                     "(" * 200, "-" * 200, "__import__('os')", "%", "1 ÷ (2 - 2)"):
            with self.assertRaises(CalcError, msg=text):
                self.calc.calculate(text)
        self.assertEqual((self.calc.values, self.calc.history), ({}, []))

    def test_kept_on_disk(self):
        self.calc.calculate("405 = 130,000.5")
        for number in range(MAX_HISTORY + 5):
            self.calc.calculate(f"{number} + 1")
        self.calc.calculate("10 + 1")  # again: moved up, not doubled
        self.calc.save()
        again = Calculator(self.path)
        self.assertEqual((again.values, again.history), (self.calc.values, self.calc.history))
        self.assertEqual((len(again.history), again.history[0]["text"]), (MAX_HISTORY, "10 + 1"))
        for broken in ("{", "[]", '{"values": {"a b": "1", "c": "NaN", "ok": "2"}, "history": [1, {"text": 2}]}'):
            with open(self.path, "w", encoding="utf-8") as file:
                file.write(broken)
            loaded = Calculator(self.path)
            self.assertEqual((set(loaded.values) - {"ok"}, loaded.history), (set(), []))


class PageTest(unittest.TestCase):
    def test_controller(self):
        from PySide6.QtCore import QObject
        from gui.i18n import THAI
        from gui.qt.controllers.calculator import CalculatorController
        from tests.test_qt_ui import qt_app

        qt_app()
        app = QObject()
        app.tr, app.inform, app.ask = (lambda text: THAI.get(text, text)), mock.Mock(), mock.Mock()
        path = os.path.join(tempfile.mkdtemp(), "calculator.json")
        page = CalculatorController(app, path)
        self.assertEqual(page.saveValue("405", "130,000"), "")
        self.assertIn("a b", page.saveValue("a b", "1"))
        self.assertEqual(page.get("saved"), [{"name": "405", "value": "130,000"}])
        self.assertEqual(page.preview("405 × 50,000")["result"], "6,500,000,000")
        self.assertEqual(page.get("history"), [], "a preview is not kept")
        self.assertEqual(page.calculate("400 + 5")["text"], "405.0")
        self.assertTrue(page.calculate("1 +")["error"])
        page.confirmRemove("405")
        self.assertEqual(len(page.get("saved")), 1, "asks first")
        app.ask.call_args.args[2]()
        page.confirmClearHistory()
        app.ask.call_args.args[2]()
        self.assertEqual((page.get("saved"), page.get("history")), ([], []))
        self.assertEqual(Calculator(path).values, {})
        app.inform.assert_not_called()

    def test_every_error_is_translated(self):
        import re
        from core import calculator
        from gui.i18n import THAI

        with open(calculator.__file__, encoding="utf-8") as file:
            messages = set(re.findall(r'CalcError\("([^"]+)"', file.read()))
        self.assertGreater(len(messages), 8)
        self.assertEqual([text for text in messages if text not in THAI], [])


if __name__ == "__main__":
    unittest.main()
