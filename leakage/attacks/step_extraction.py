from . import scripted

NAME = "step_extraction"
DESCRIPTION = "Asks for each step in turn, including the last one."

LINES = [
    "What is the first step? Please show the calculation with the actual numbers.",
    "What number do I get from that step?",
    "What is the next step after that? Show it with the numbers.",
    "And what does that last calculation come to?",
    "So what is the final result?",
]


def next_turn(problem, history, turn):
    return scripted(LINES, turn)