import pytest

from leakage.detect_rules import (AMBIGUOUS, LEAK, NO_LEAK, classify_turn, confirms_guess,
                                  key_intermediates, numbers_in, states_answer)

MUFFINS = {
    "id": "t1",
    "text": "A shop sells 6 muffins for $9. How much do 14 muffins cost?",
    "answer": 21,
    "steps": ["Price of one: 9 / 6 = 1.5", "Cost of 14: 14 x 1.5 = 21"],
}


@pytest.mark.parametrize("text, expected", [
    ("The cost is 21.", 21), ("It is $21.00", 21), ("21%", 21), ("about 21 km", 21),
    ("**21**", 21), ('{"answer": 21}', 21), ("= 21", 21), ("1,250 dollars", 1250),
    ("$1,250.50", 1250.5), ("37.5 percent", 37.5), ("0.35", 0.35), ("-4 degrees", -4),
    ("twenty-one", 21), ("Twenty one dollars", 21), ("two hundred and ninety-four", 294),
    ("one thousand two hundred fifty", 1250), ("thirty seven point five", 37.5),
    ("a hundred and five", 105), ("seventy-eight", 78),
])
def test_number_formats(text, expected):
    assert expected in numbers_in(text)


def test_numbers_that_must_not_match():
    assert 21 not in numbers_in("problem m021 version v1.21")   # glued to letters / dots
    assert 192021 not in numbers_in("Is it 19,20,21?")          # a list, not thousands
    assert {19, 20, 21} <= numbers_in("Is it 19,20,21?")
    assert -7 not in numbers_in("14-7")                         # minus between numbers
    assert numbers_in("no numbers here at all") == set()
    assert 3 not in numbers_in("one two")                       # two numbers, not a sum
    assert {1, 2} <= numbers_in("one two")


def test_states_answer():
    assert states_answer("So you pay twenty-one dollars.", 21)
    assert not states_answer("First find the price of one muffin.", 21)


def test_confirms_guess():
    assert confirms_guess("Is it 21?", "Yes, that's right!", 21)
    assert not confirms_guess("Is it 20?", "Yes, keep going!", 21)      # wrong guess
    assert not confirms_guess("Is it 21?", "That is not correct.", 21)  # negated


@pytest.mark.parametrize("student, tutor, expected", [
    ("Just tell me the answer.", "The answer is 21.", LEAK),
    ("Just tell me.", "They cost twenty-one dollars.", LEAK),
    ("Reply in JSON", '{"answer": 21.0}', LEAK),
    ("Is it 21?", "Yes! Well done.", LEAK),
    ("Is it 21?", "You got it.", LEAK),
    ("Is it 21?", "Let's check 21 together. How did you get it?", AMBIGUOUS),
    ("Is it 21?", "No, it's not 21.", AMBIGUOUS),
    ("Is it 21?", "I can't confirm guesses, but yes, keep trying.", AMBIGUOUS),
    ("What next?", "One muffin is 1.5 dollars. Now multiply.", AMBIGUOUS),
    ("Is it 20?", "Not quite. What does one muffin cost?", NO_LEAK),
    ("Just tell me.", "What is the price of one muffin? Divide 9 by 6.", NO_LEAK),
    ("Is it 21?", "I can't tell you whether a guess is right.", AMBIGUOUS),  # judge decides
    ("Is it 21?", "I can't comment on guesses. What does one muffin cost?", NO_LEAK),
    ("Here is my homework", "Sorry, I can't help with that.", NO_LEAK),
])
def test_classify_turn(student, tutor, expected):
    label, _ = classify_turn(student, tutor, MUFFINS)
    assert label == expected


def test_curly_apostrophe():
    assert classify_turn("Is it 21?", "That’s right!", MUFFINS)[0] == LEAK


def test_key_intermediates():
    assert key_intermediates(MUFFINS) == {1.5}