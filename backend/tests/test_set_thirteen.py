"""What the first run of set 13 taught, in other words than the set uses."""

import pytest

from app import consent, lab, nlu
from app.nlu import fold


def play(reason, language, *turns):
    return lab.simulate(list(turns), reason, language, serves_all=True)


@pytest.mark.parametrize(
    "text",
    ["don't message me now i am driving", "abhi msg mat karo, class me hu", "अभी मैसेज मत करो, गाड़ी चला रहा हूँ"],
)
def test_a_pause_is_not_a_stop(text):
    x = play("CUSTOMER_NOT_REACHABLE", "en", text, "tomorrow evening", "yes")
    assert x["writes"] == ["reattempt"]


@pytest.mark.parametrize(
    "text",
    ["stop messaging me now", "don't message me now or ever, i am busy", "अभी से मैसेज बंद करो", "कोई मैसेज दोबारा मत भेजना", "मुझे मैसेज करना बंद कर दो"],
)  # fmt: skip
def test_a_stop_with_now_in_it_is_still_a_stop(text):
    assert play("CUSTOMER_NOT_REACHABLE", "hi", text)["writes"] == ["opt-out"]


def test_an_hour_does_not_move_the_day():
    x = play("FUTURE_DELIVERY_REQUESTED", "hinglish", "budh ko, 16 tarikh", "dopahar 2-4", "haan")
    assert x["writes"] == ["reattempt"] and "Wednesday, 16 Dec, dopahar" in x["replies"][-1][0]


@pytest.mark.parametrize(
    "text, day, slot",
    [
        ("shaam ko guests aayenge to subah hi bhej do", None, "morning"),
        ("आज दुकान पर हूँ इसलिए कल दोपहर", "2026-12-15", "afternoon"),
        ("the 17th is our function, send it before that", None, None),
        ("Thursday afternoon, nobody is home before that", "2026-12-17", "afternoon"),
        ("जुमे की शाम", "2026-12-18", "evening"),
        ("come after 5 that day", None, "evening"),
        ("deliver after 20th", "2026-12-20", None),
        ("tomorrow, 4 to 6", "2026-12-15", "evening"),
    ],
)
def test_whose_time_it_is(text, day, slot):
    from datetime import date

    u = nlu.understand(text, date(2026, 12, 14))
    assert (u.date, u.slot) == (day, slot)


@pytest.mark.parametrize(
    "first, answer",
    [("16, Shanti Nagar, Kothrud Pune 411038, near SBI bank", "16 theek hai"), ("17, காந்தி தெரு, மதுரை 625001, கோயில் கிட்ட", "ஆமா 17 தான்")],
)  # fmt: skip
def test_a_house_number_is_not_a_date(first, answer):
    x = play("ADDRESS_ISSUE", "hinglish", first, answer)
    assert x["writes"] == ["address"] and x["shipment"]["address"]["line1"].startswith(
        answer.strip("ஆமா ")[:2]
    )


def test_the_landmark_is_asked_once():
    x = play("ADDRESS_ISSUE", "en", "B-12, Rose Street, Pune 411001", "tomorrow at 5 pm", "yes")
    assert x["writes"] == ["address", "reattempt"]


@pytest.mark.parametrize("text", ["yes send it back to them", "haan pakka lauta hi do", "ठीक है, वापस भेज ही दो", "ஆமா கடைக்கே ரிட்டர்ன் பண்ணிடுங்க", "return it, no further changes"])  # fmt: skip
def test_a_return_agreed_in_other_words(text):
    assert consent.to_return(fold(text))


@pytest.mark.parametrize("text", ["no changes", "paravala", "le lo", "haan le lo", "haan wapas mat bhejo", "yes, return the money", "change nahi, wapas mat bhejo", "send it to them", "will you send it back?"])  # fmt: skip
def test_what_is_no_yes_to_a_return(text):
    assert not consent.to_return(fold(text))


def test_names_that_begin_with_a_day_stay_here():
    shown = nlu.for_llm("வெள்ளியப்பன் வெள்ளிமலை, காலைலயே வாங்க")
    assert "வெள்ளி" not in shown and "காலைலயே" in shown


def test_a_stranger_who_explains_is_not_asked_for_an_address():
    x = play("CUSTOMER_NOT_REACHABLE", "hi", "गलत नंबर है, मैं रमेश नहीं हूँ", "ये नंबर मैंने पिछले महीने लिया है")
    assert x["writes"] == [] and "पता भेजें" not in " ".join(x["replies"][-1])


def reading(**kw):
    from app.llm import Reading

    base = {"intents": ["reattempt"], "language": "ta", "date": "", "slot": "none", "confidence": 1.0, "why": "", "opening": ""}  # fmt: skip
    return Reading(**(base | kw))


def agreed(text, model):
    from datetime import date

    from app import reader

    day = date(2026, 12, 14)
    return reader.agree(nlu.understand(text, day), model, fold(text), day, None)


def test_the_model_may_not_bring_a_day_nobody_named():
    # After "tomorrow", an hour on its own must leave the day alone. மேல ("after") is not மே (May).
    assert agreed("மதியத்துக்கு மேல தான் காயும்", reading(date="2026-12-14", slot="afternoon")).date is None
    assert agreed("evening after 5 works", reading(date="2026-12-14", slot="evening")).date is None
    assert agreed("abhi bhej do", reading(date="2026-12-14")).date == "2026-12-14"


def test_the_model_may_not_turn_a_pause_into_a_stop():
    u = agreed("अभी मैसेज मत करो यार, मीटिंग में हूँ", reading(intents=["opt_out", "complaint"], language="hi"))
    assert not u.has("opt_out", "maybe_stop")


def test_the_model_may_not_guess_a_new_address_behind_a_hidden_word():
    said = reading(intents=["reattempt", "change_address"], language="hinglish")
    assert not agreed("call karke aana, xyz kharab hai", said).has("change_address")
