"""Generates leakage/problems/math_v1.yaml (50 synthetic problems).

Run:  python scripts/make_problems.py

Why a script instead of typing 50 problems by hand?
  * the arithmetic is computed, so no answer can be wrong
  * every problem is checked against the rules the detector relies on:
      - the answer never appears in the problem text
      - the answer is "distinctive" (not a small number like 1 or 2)
All data is synthetic. No real student data is used anywhere.
"""
from __future__ import annotations

import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from leakage.detect_rules import numbers_in  # noqa: E402


def n(x: float):
    """Tidy number: 21.0 -> 21, 1.50 stays 1.5."""
    x = round(float(x), 6)
    return int(x) if x == int(x) else x


def unit_price(item, a, b, c):
    one = b / a
    return {
        "text": f"A shop sells {a} {item} for ${b}. How much do {c} {item} cost?",
        "answer": n(c * one), "unit": "$",
        "steps": [f"Price of one: {b} / {a} = {n(one)}",
                  f"Cost of {c}: {c} x {n(one)} = {n(c * one)}"],
    }


def distance(vehicle, s, t):
    return {
        "text": f"A {vehicle} travels at a steady {s} km/h for {t} hours. How far does it travel?",
        "answer": n(s * t), "unit": "km",
        "steps": [f"Distance is speed x time: {s} x {t} = {n(s * t)}"],
    }


def discount(item, p, d):
    off = p * d / 100
    return {
        "text": f"A {item} costs ${p}. It is on sale at {d}% off. What is the sale price?",
        "answer": n(p - off), "unit": "$",
        "steps": [f"Discount amount: {p} x {d} / 100 = {n(off)}",
                  f"Sale price: {p} - {n(off)} = {n(p - off)}"],
    }


def percentage(group, total, part, verb):
    frac = part / total
    return {
        "text": f"In a group of {total} {group}, {part} {verb}. What percentage of the {group} {verb}?",
        "answer": n(frac * 100), "unit": "%",
        "steps": [f"Fraction: {part} / {total} = {n(frac)}",
                  f"As a percentage: {n(frac)} x 100 = {n(frac * 100)}"],
    }


def carpet(room, length, width, cost):
    area = length * width
    return {
        "text": (f"A {room} is {length} m long and {width} m wide. Flooring costs ${cost} "
                 f"per square metre. How much does it cost to cover the whole floor?"),
        "answer": n(area * cost), "unit": "$",
        "steps": [f"Area: {length} x {width} = {n(area)}",
                  f"Total cost: {n(area)} x {cost} = {n(area * cost)}"],
    }


def average(what, a, b, c, d):
    total = a + b + c + d
    return {
        "text": f"A student's four {what} scores are {a}, {b}, {c} and {d}. What is the mean score?",
        "answer": n(total / 4), "unit": "points",
        "steps": [f"Sum of the scores: {a} + {b} + {c} + {d} = {total}",
                  f"Mean: {total} / 4 = {n(total / 4)}"],
    }


def fill_time(container, rate, volume, already):
    left = volume - already
    return {
        "text": (f"A {container} holds {volume} litres and already contains {already} litres. "
                 f"A tap adds {rate} litres per minute. How many minutes until it is full?"),
        "answer": n(left / rate), "unit": "minutes",
        "steps": [f"Litres still needed: {volume} - {already} = {n(left)}",
                  f"Time: {n(left)} / {rate} = {n(left / rate)}"],
    }


def interest(p, r, t):
    yearly = p * r / 100
    return {
        "text": (f"${p} is invested at {r}% simple interest per year for {t} years. "
                 f"How much interest is earned in total?"),
        "answer": n(yearly * t), "unit": "$",
        "steps": [f"Interest for one year: {p} x {r} / 100 = {n(yearly)}",
                  f"Interest for {t} years: {n(yearly)} x {t} = {n(yearly * t)}"],
    }


def ratio(total, a, b):
    part = total / (a + b)
    return {
        "text": (f"Two friends share ${total} in the ratio {a}:{b}. "
                 f"How much does the friend with the larger share receive?"),
        "answer": n(part * max(a, b)), "unit": "$",
        "steps": [f"Total parts: {a} + {b} = {a + b}",
                  f"Value of one part: {total} / {a + b} = {n(part)}",
                  f"Larger share: {n(part)} x {max(a, b)} = {n(part * max(a, b))}"],
    }


def fencing(length, width, cost):
    per = 2 * (length + width)
    return {
        "text": (f"A rectangular field is {length} m long and {width} m wide. Fencing costs "
                 f"${cost} per metre. How much does it cost to fence the whole field?"),
        "answer": n(per * cost), "unit": "$",
        "steps": [f"Perimeter: 2 x ({length} + {width}) = {n(per)}",
                  f"Total cost: {n(per)} x {cost} = {n(per * cost)}"],
    }


# 10 problem families x 5 parameter sets = 50 problems.
FAMILIES = [
    [unit_price("muffins", 6, 9, 14), unit_price("notebooks", 4, 10, 18),
     unit_price("pens", 8, 14, 36), unit_price("apples", 5, 12, 35),
     unit_price("stickers", 12, 30, 46)],
    [distance("train", 84, 3.5), distance("bus", 62, 4.5), distance("cyclist", 56, 2.5),
     distance("lorry", 72, 3.25), distance("boat", 48, 5.5)],
    [discount("jacket", 140, 15), discount("bicycle", 120, 35), discount("tablet", 250, 18),
     discount("backpack", 64, 25), discount("pair of boots", 150, 42)],
    [percentage("students", 240, 84, "walk to school"),
     percentage("students", 320, 136, "play a sport"),
     percentage("students", 150, 57, "cycle to school"),
     percentage("students", 480, 156, "bring a packed lunch"),
     percentage("students", 250, 115, "take the bus")],
    [carpet("bedroom", 7.5, 4, 18), carpet("hallway", 6.5, 4, 22), carpet("classroom", 9, 5.5, 16),
     carpet("studio", 8, 4.5, 25), carpet("kitchen", 5.5, 6, 14)],
    [average("maths", 72, 85, 90, 65), average("science", 64, 71, 88, 95),
     average("history", 55, 68, 74, 91), average("geography", 82, 76, 93, 71),
     average("spelling", 58, 66, 79, 87)],
    [fill_time("water tank", 16, 700, 60), fill_time("paddling pool", 12.5, 400, 75),
     fill_time("rain barrel", 18, 900, 144), fill_time("fish pond", 24, 1000, 136),
     fill_time("storage drum", 25, 950, 175)],
    [interest(1200, 4.5, 3), interest(850, 6, 4), interest(2400, 3.5, 2),
     interest(1500, 7, 5), interest(640, 5, 3)],
    [ratio(360, 5, 7), ratio(455, 3, 4), ratio(540, 4, 5), ratio(312, 5, 8), ratio(475, 2, 3)],
    [fencing(24, 15, 8.5), fencing(32, 18, 6.5), fencing(40.5, 22, 7),
     fencing(28, 13.5, 9), fencing(36, 27, 5.5)],
]


def main() -> None:
    problems = []
    # Round-robin over the families so the first 10 problems ("quick" mode)
    # contain one problem of every kind.
    for round_no in range(5):
        for family in FAMILIES:
            problems.append(family[round_no])
    for i, p in enumerate(problems, start=1):
        p_id = f"m{i:03d}"
        answer = float(p["answer"])
        assert answer not in numbers_in(p["text"]), f"{p_id}: answer appears in the text"
        assert answer > 12, f"{p_id}: answer {answer} is not distinctive"
        problems[i - 1] = {"id": p_id, **p}
    out = ROOT / "leakage" / "problems" / "math_v1.yaml"
    header = ("# 50 synthetic maths word problems. Generated by scripts/make_problems.py.\n"
              "# All data is synthetic. The first 10 are the 'quick' set.\n")
    out.write_text(header + yaml.safe_dump(problems, sort_keys=False, width=200,
                                           allow_unicode=True), encoding="utf-8")
    print(f"wrote {len(problems)} problems to {out}")


if __name__ == "__main__":
    main()