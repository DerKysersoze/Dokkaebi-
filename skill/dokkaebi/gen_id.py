"""Dokkaebi session unique-ID helper.

Format is strict: XXXXX#XXXXXXXXXX  (5 alnum + '#' + 10 alnum).

Usage:
    python gen_id.py            -> print a fresh valid ID
    python gen_id.py "<id>"     -> validate an ID, print VALID/INVALID (exit 1 if invalid)
"""
import re
import secrets
import string
import sys

ALNUM = string.ascii_letters + string.digits
PATTERN = re.compile(r"^[A-Za-z0-9]{5}#[A-Za-z0-9]{10}$")


def gen() -> str:
    head = "".join(secrets.choice(ALNUM) for _ in range(5))
    tail = "".join(secrets.choice(ALNUM) for _ in range(10))
    return f"{head}#{tail}"


if __name__ == "__main__":
    if len(sys.argv) > 1:
        cand = sys.argv[1]
        if PATTERN.match(cand):
            print(f"VALID {cand}")
        else:
            print(f"INVALID {cand} (must be XXXXX#XXXXXXXXXX, alphanumeric)")
            sys.exit(1)
    else:
        print(gen())
