"""Colours for the terminal. They only change how the text looks: when it goes to a file, or to another program, it comes out plain.

NO_COLOR=1 turns them off, and FORCE_COLOR=1 turns them on in a terminal that is not recognised.
"""

import os
import sys

# ANSI codes: the terminal does not show them, it changes the colour of what comes after.
STYLES = {"title": "1;94", "good": "92", "bad": "91", "warning": "93", "grey": "90", "command": "96"}
LETTERS = ["96", "95", "92", "93", "94"]  # one for each experiment of a comparison: A, B, C...

COLORS_ON = not os.getenv("NO_COLOR") and (sys.stdout.isatty() or bool(os.getenv("FORCE_COLOR")))
if COLORS_ON and os.name == "nt":
    os.system("")  # makes the old Windows console understand the codes


def paint(text, code):
    return f"\033[{code}m{text}\033[0m" if COLORS_ON else str(text)


def style(text, name):
    """The text with one of the STYLES."""
    return paint(text, STYLES[name])


def letter(text):
    """The letter of an experiment (A, B...), always with the same colour."""
    return paint(text, LETTERS[(ord(text) - ord("A")) % len(LETTERS)])


def pass_or_fail(passed):
    return style("PASS", "good") if passed else style("FAIL", "bad")


def right_or_wrong(right):
    """A tick or a cross. Some outputs of Windows cannot write them (a file, for example): there, it is a word."""
    try:
        "✅❌".encode(sys.stdout.encoding or "ascii")
    except UnicodeEncodeError:
        return "right" if right else "WRONG"
    return "✅" if right else "❌"


def show_field(name, value):
    """Print one line of a summary: its name in colour, and its value, one below the other."""
    print(f"  {style(f'{name:<10}', 'title')} {value}")


def count_problem(count, text, name="bad"):
    """A count of something that should be zero. It only has colour if it is not."""
    return style(f"{count} {text}", name) if count else f"{count} {text}"
