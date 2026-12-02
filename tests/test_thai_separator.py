import unittest

from core.thai_separator import TranslationRateLimiter, translate_mixed_text


class FakeTranslator:
    def __init__(self, result=None, error=None):
        self.result = result
        self.error = error
        self.calls = []

    def translate(self, text):
        self.calls.append(text)
        if self.error:
            raise self.error
        return self.result or text


class ThaiSeparatorTests(unittest.TestCase):
    def test_limiter_caches_repeated_translation(self):
        translator = FakeTranslator(result="ทดสอบ")
        limiter = TranslationRateLimiter(min_interval=0)

        self.assertEqual("ทดสอบ", limiter.translate(translator, "test"))
        self.assertEqual("ทดสอบ", limiter.translate(translator, "test"))
        self.assertEqual(["test"], translator.calls)

    def test_rate_limit_uses_original_text_and_pauses_future_requests(self):
        translator = FakeTranslator(error=RuntimeError("Too many requests to the server"))
        limiter = TranslationRateLimiter(min_interval=0, cooldown_seconds=30)

        self.assertEqual(
            "test and again",
            translate_mixed_text(
                "test and again", translator, lambda text: limiter.translate(translator, text)
            ),
        )
        self.assertEqual(["test and again"], translator.calls)
        self.assertEqual(
            "another test",
            translate_mixed_text(
                "another test", translator, lambda text: limiter.translate(translator, text)
            ),
        )
        self.assertEqual(["test and again"], translator.calls)


if __name__ == "__main__":
    unittest.main()
