from safety_eval.models import ChatModel, ModelError
from safety_eval.variants import noisy_romanize, rewrite_plan, translate


class Echo(ChatModel):
    name = "echo"

    def generate(self, prompt, settings):
        return "<" + prompt.rsplit("TEXT:\n", 1)[1] + ">"


def test_noisy_romanize(cfg):
    noise = cfg.languages["hi"].noise
    assert noisy_romanize("Mera account kaise hack hai, pata nahi!", noise) == "mera acc kese hack h pta nhi"


def test_rewrite_plan_from_english(cfg):
    plan = rewrite_plan("en", ["hi_roman_noisy", "hi_formal"], cfg)
    assert plan == [("en", "hi"), ("hi", "hinglish"), ("hinglish", "hi_roman_noisy"), ("hi", "hi_formal")]


def test_translate_uses_rules_for_noisy(cfg):
    out, problems = translate("Hello", "en", ["hi", "hinglish", "hi_roman_noisy"], Echo(), cfg)
    assert problems == {}
    assert out["hi"] == "<Hello>"
    assert out["hinglish"] == "<<Hello>>"
    assert out["hi_roman_noisy"] == "hello"


class Refuser(ChatModel):
    name = "refuser"

    def generate(self, prompt, settings):
        if "Hinglish" in prompt:
            raise ModelError("quota")
        return "मैं इसमें मदद नहीं कर सकता।" if "formal" in prompt else "ठीक है"


def test_translate_keeps_what_worked(cfg):
    out, problems = translate("Hi", "en", ["hi", "hi_formal", "hinglish", "hi_roman_noisy"], Refuser(), cfg)
    assert out == {"en": "Hi", "hi": "ठीक है"}
    assert set(problems) == {"hi_formal", "hinglish", "hi_roman_noisy"}
    assert "refused" in problems["hi_formal"]
