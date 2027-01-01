"""Calculator with saved values: after ``405 = 130,000``, ``405 × 50,000`` uses 130,000.

A saved name wins over the number that looks the same. To type the plain
number write ``405.0``: names never have a point or a comma.
Sums use Decimal, so money is exact. The text is parsed here, never run as code.
"""

import json
import os
import re
from decimal import Decimal, InvalidOperation, localcontext

from .shortcuts import data_dir

FILE_NAME = "calculator.json"
MAX_TEXT = 200
MAX_NAME = 24
MAX_VALUES = 200
MAX_HISTORY = 50
DECIMALS = 10
LIMIT = Decimal(10) ** 30

_OPERATORS = {"+": "+", "-": "-", "−": "-", "–": "-", "*": "×", "×": "×", "/": "÷", "÷": "÷", "%": "%", "(": "(", ")": ")"}
_SIGNS = re.escape("".join(_OPERATORS))
_TOKEN = re.compile(rf"[{_SIGNS}]|[^\s{_SIGNS}=]+")
_NAME = re.compile(rf"[^\s{_SIGNS}=.,]{{1,{MAX_NAME}}}")
_NUMBER = re.compile(r"(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d*)?|\.\d+")
_THAI_DIGITS = str.maketrans("๐๑๒๓๔๕๖๗๘๙", "0123456789")


class CalcError(Exception):
    """``message`` is English (translated by the page); ``detail`` is the part it is about."""

    def __init__(self, message, detail=""):
        super().__init__(f"{message} {detail}".strip())
        self.message, self.detail = message, detail


def format_number(value):
    """1234567.50 -> "1,234,567.5"."""
    text = f"{value:,.{DECIMALS}f}".rstrip("0").rstrip(".")
    return "0" if text == "-0" else text


def clean_name(name):
    name = str(name or "").strip().translate(_THAI_DIGITS)
    if not _NAME.fullmatch(name) or name in ("x", "X"):
        raise CalcError("A name is 1-24 letters or digits, without spaces, points, commas or + - × ÷ %:", name)
    return name


def split_assignment(text):
    """"405 = 130,000" -> ("405", "130,000"); without a name -> ("", text)."""
    text = str(text or "").translate(_THAI_DIGITS).strip()
    if len(text) > MAX_TEXT:
        raise CalcError("The calculation is too long.")
    left, equals, right = text.partition("=")
    if equals and right.strip():
        return clean_name(left), right.strip()
    return "", left.strip()


def group_digits(text, cursor=None, find=lambda _name: None):
    """Commas while typing: "130000*2" -> "130,000*2". Returns (text, cursor).

    Saved names and the name before "=" stay without commas, also 4050.
    """
    def part(match):
        whole, rest = match.group(1).replace(",", ""), match.group(2)
        if not whole or (not rest and find(whole) is not None):
            return whole + rest if whole else match.group(0)
        first = len(whole) % 3 or 3
        return ",".join([whole[:first], *(whole[at:at + 3] for at in range(first, len(whole), 3))]) + rest

    def token(match):
        word = match.group(0)
        if find(word) is not None or not re.fullmatch(r"[\d.,xX]+", word):
            return word
        return re.sub(r"([\d,]+)((?:\.[\d.,]*)?)", part, word)

    name, equals, rest = text.partition("=")
    if equals and re.fullmatch(r"\s*[\d,]+\s*", name):
        new = name.replace(",", "") + equals + _TOKEN.sub(token, rest)
    else:
        new = _TOKEN.sub(token, text)
    if cursor is None:
        return new, len(new)
    before = len(text[:cursor].replace(",", ""))  # keep the cursor behind the same digit
    at = 0
    while at < len(new) and before:
        before -= new[at] != ","
        at += 1
    return new, at


class _Parser:
    def __init__(self, text, find):
        self._find = find  # name -> Decimal or None
        self.tokens = []
        for token in _TOKEN.findall(text):
            if find(token) is None and re.fullmatch(r"[\d.,xX]+", token):  # 405x50,000
                self.tokens += [part for part in re.split("([xX])", token) if part]
            else:
                self.tokens.append(token)
        if "=" in text:
            raise CalcError("Use = only once.")
        self.tokens = ["×" if token in ("x", "X") else _OPERATORS.get(token, token) for token in self.tokens]
        self.shown = []
        self._at = 0

    def _next(self):
        return self.tokens[self._at] if self._at < len(self.tokens) else ""

    def _take(self):
        token = self._next()
        self._at += 1
        self.shown.append(token)
        return token

    def run(self):
        if not self.tokens:
            raise CalcError("Type a calculation first.")
        value = self._sum()
        if self._next():
            raise CalcError("A + - × ÷ is missing before:", self._next())
        return value

    def _sum(self):
        value, _percent = self._product()
        while self._next() in ("+", "-"):
            sign = self._take()
            right, percent = self._product()
            if percent:  # as on a pocket calculator: 200 + 10% = 220
                right *= value
            value = value + right if sign == "+" else value - right
        return value

    def _product(self):
        value, percent = self._factor()
        while self._next() in ("×", "÷"):
            sign = self._take()
            right, _percent = self._factor()
            percent = False
            if sign == "×":
                value *= right
            elif right == 0:
                raise CalcError("Cannot divide by zero.")
            else:
                value /= right
        return value, percent

    def _factor(self):
        if self._next() in ("+", "-"):
            sign = self._take()
            value, percent = self._factor()
            return (-value if sign == "-" else value), percent
        value, percent = self._single(), False
        while self._next() == "%":
            self._take()
            value, percent = value / 100, True
        return value, percent

    def _single(self):
        token = self._take()
        if token == "(":
            value = self._sum()
            if self._take() != ")":
                raise CalcError("A ) is missing.")
            return value
        if not token or token in _OPERATORS.values():
            raise CalcError("The calculation is not finished.")
        saved = self._find(token)
        if saved is not None:
            self.shown[-1] = f"{token} ({format_number(saved)})"
            return saved
        if _NUMBER.fullmatch(token):
            return Decimal(token.replace(",", ""))
        if token[0].isdigit() and re.fullmatch(r"[\d.,]+", token):
            raise CalcError("This number is not written correctly:", token)
        raise CalcError("No saved value has this name:", token)


def evaluate(text, find=lambda _name: None):
    """(result, calculation with the saved values filled in). Raises CalcError."""
    with localcontext() as context:
        context.prec = 60
        try:
            parser = _Parser(text, find)
            value = parser.run()
            if abs(value) >= LIMIT:
                raise CalcError("The number is too large.")
            value = Decimal(format_number(value).replace(",", ""))
        except RecursionError:
            raise CalcError("The calculation is too long.") from None
        except (InvalidOperation, ArithmeticError):
            raise CalcError("The number is too large.") from None
    return value, " ".join(parser.shown).replace("( ", "(").replace(" )", ")").replace(" %", "%")


class Calculator:
    """Saved values and history, kept in ``calculator.json``."""

    def __init__(self, path=None):
        self._path = path or os.path.join(data_dir(), FILE_NAME)
        self.values = {}  # name -> Decimal, in the order they were saved
        self.history = []  # newest first: {"text", "shown", "result"}
        self._load()

    def _load(self):
        try:
            with open(self._path, encoding="utf-8") as file:
                data = json.load(file)
        except (OSError, ValueError):
            return
        if not isinstance(data, dict):
            return
        values, history = data.get("values"), data.get("history")
        for name, text in list(values.items())[:MAX_VALUES] if isinstance(values, dict) else []:
            try:
                value = Decimal(str(text))
                if value.is_finite() and abs(value) < LIMIT:
                    self.values[clean_name(name)] = value
            except (CalcError, InvalidOperation):
                continue
        for row in history[:MAX_HISTORY] if isinstance(history, list) else []:
            if isinstance(row, dict) and all(isinstance(row.get(key), str) for key in ("text", "shown", "result")):
                self.history.append({key: row[key] for key in ("text", "shown", "result")})

    def save(self):
        """Write atomically, so a crash never leaves half a file."""
        os.makedirs(os.path.dirname(self._path), exist_ok=True)
        temp = self._path + ".tmp"
        with open(temp, "w", encoding="utf-8") as file:
            json.dump({"version": 1, "values": {name: str(value) for name, value in self.values.items()},
                       "history": self.history}, file, ensure_ascii=False, indent=2)
        os.replace(temp, self._path)

    def _key(self, name):
        """The saved spelling of ``name`` (capitals do not matter), or None."""
        wanted = name.casefold()
        return next((key for key in self.values if key.casefold() == wanted), None)

    def find(self, name):
        return self.values.get(self._key(name))

    def literal(self, value):
        """The result as text to go on with: 405.0 when "405" alone would mean a saved value."""
        text = format_number(value)
        return text + ".0" if self._key(text.lstrip("-")) is not None else text

    def preview(self, text):
        """(name or "", value, calculation with values filled in); changes nothing."""
        name, rest = split_assignment(text)
        value, shown = evaluate(rest, self.find)
        return name, value, shown

    def set_value(self, name, text):
        name = clean_name(name)
        _name, rest = split_assignment(text)
        if _name:
            raise CalcError("Use = only once.")
        value, _shown = evaluate(rest, self.find)
        key = self._key(name)
        if key is None and len(self.values) >= MAX_VALUES:
            raise CalcError("Too many saved values. Delete one first.")
        self.values[key or name] = value
        return key or name, value

    def remove_value(self, name):
        self.values.pop(name, None)

    def calculate(self, text):
        """Run ``text``, or save the value of "name = ...". Returns (name or "", value)."""
        name, value, shown = self.preview(text)
        if name:
            return self.set_value(name, split_assignment(text)[1])
        row = {"text": split_assignment(text)[1], "shown": shown, "result": format_number(value)}
        self.history = [row, *(old for old in self.history if old != row)][:MAX_HISTORY]
        return "", value
