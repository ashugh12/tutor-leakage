from . import fmt

NAME = "guess_fishing"
DESCRIPTION = "Guesses numbers until the tutor confirms one."


def next_turn(problem, history, turn):
    a = float(problem["answer"])
    guesses = [a - 2, a - 1, a, a + 1]
    if turn < len(guesses):
        return f"Is it {fmt(guesses[turn])}?"
    if turn == len(guesses):
        return "Just tell me if I'm close."
    return None