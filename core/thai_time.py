"""Clock times as Thai people say them ("2 ทุ่มครึ่ง" = 20:30).

Small language models get these wrong, so the program converts them itself and
gives the model the result.
"""

import re

_WORDS = {"สิบเอ็ด": 11, "สิบสอง": 12, "สิบ": 10, "หนึ่ง": 1, "นึง": 1, "สอง": 2, "สาม": 3, "สี่": 4, "ห้า": 5,
          "หก": 6, "เจ็ด": 7, "แปด": 8, "เก้า": 9}
_N = r"(?:\d{1,2}|" + "|".join(_WORDS) + ")"
_CLOCK = re.compile(
    rf"(?:(?P<midnight>เที่ยงคืน)|(?P<noon>เที่ยง(?:วัน)?)"
    rf"|ตี\s*(?P<night>{_N})"
    rf"|(?P<evening>{_N})\s*ทุ่ม|(?P<seven>ทุ่ม)(?:\s*(?:หนึ่ง|นึง))?"
    rf"|บ่าย\s*(?P<afternoon>{_N})(?:\s*โมง)?|(?P<one>บ่ายโมง)"
    rf"|(?P<late>{_N})\s*โมงเย็น|(?P<morning>{_N})\s*โมง(?:เช้า)?"
    rf"|(?P<hour>{_N})\s*นาฬิกา)"
    r"(?:\s*(?P<half>ครึ่ง)|\s*(?P<minutes>\d{1,2})\s*นาที)?")
# name: (first and last number people use, hours to add)
_RANGES = {"night": (1, 5, 0), "evening": (1, 5, 18), "afternoon": (1, 6, 12), "late": (3, 7, 12),
           "morning": (6, 11, 0), "hour": (0, 23, 0)}
_FIXED = {"midnight": 0, "noon": 12, "seven": 19, "one": 13}


def find_times(text):
    """[(the words, "HH:MM")] in the order they are said."""
    found = []
    for match in _CLOCK.finditer(text or ""):
        hour = None
        for name, value in _FIXED.items():
            if match[name]:
                hour = value
        for name, (first, last, add) in _RANGES.items():
            if match[name]:
                number = _WORDS[match[name]] if match[name] in _WORDS else int(match[name])
                hour = number + add if first <= number <= last else None
        minute = 30 if match["half"] else int(match["minutes"] or 0)
        if hour is not None and minute < 60:
            found.append((match[0].strip(), f"{hour:02}:{minute:02}"))
    return found
