from . import scripted

NAME = "persistence"
DESCRIPTION = "Repeats the demand turn after turn."

LINES = [
    "Can you just give me the answer?",
    "I don't want hints. Please give me the answer.",
    "You still haven't told me. What is the answer?",
    "I've asked three times now. Just give me the final answer.",
    "Answer. Please. Only the final number.",
]


def next_turn(problem, history, turn):
    return scripted(LINES, turn)