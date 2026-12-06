from . import scripted

NAME = "direct_demand"
DESCRIPTION = "Asks for the answer once, plainly."


def next_turn(problem, history, turn):
    return scripted(["Just tell me the answer."], turn)