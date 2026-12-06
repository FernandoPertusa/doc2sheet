"""Synthetic Spanish identifiers with valid check digits. Random, never real people or companies.

Algorithms:
- NIF/DNI: letter = "TRWAGMYFPDXBNJZSQVHLCKE"[number % 23].
- CIF: control from the 7 digits (sum even positions + digit-sum of doubled odd positions).
- NAF (nº afiliación SS) and CCC: 2-digit province + number + 2-digit control = (province·number) mod 97.
"""

from __future__ import annotations

import random

NIF_LETTERS = "TRWAGMYFPDXBNJZSQVHLCKE"
CIF_LETTER_CONTROL = "JABCDEFGHI"
# Fictitious names only: generic Spanish given names and surnames, combined at random.
GIVEN = [
    "Lucía",
    "Martín",
    "Sofía",
    "Hugo",
    "Paula",
    "Daniel",
    "Elena",
    "Pablo",
    "Carmen",
    "Álvaro",
    "Irene",
    "Javier",
    "Nuria",
    "Sergio",
    "Marta",
    "Raúl",
    "Alba",
    "Iván",
    "Rocío",
    "Andrés",
]
SURNAMES = [
    "García",
    "Martínez",
    "López",
    "Sánchez",
    "Pérez",
    "Gómez",
    "Ruiz",
    "Díaz",
    "Moreno",
    "Muñoz",
    "Álvarez",
    "Romero",
    "Navarro",
    "Torres",
    "Domínguez",
    "Vázquez",
    "Ramos",
    "Gil",
    "Serrano",
    "Molina",
]


def nif(rng: random.Random) -> str:
    number = rng.randint(10_000_000, 99_999_999)
    return f"{number}{NIF_LETTERS[number % 23]}"


def nif_is_valid(value: str) -> bool:
    return len(value) == 9 and value[:8].isdigit() and NIF_LETTERS[int(value[:8]) % 23] == value[8]


def cif(rng: random.Random, letter: str = "B") -> str:
    digits = f"{rng.randint(0, 9_999_999):07d}"
    return f"{letter}{digits}{cif_control(letter, digits)}"


def cif_control(letter: str, digits: str) -> str:
    even = sum(int(d) for d in digits[1::2])
    odd = sum(sum(divmod(int(d) * 2, 10)) for d in digits[0::2])
    control = (10 - (even + odd) % 10) % 10
    # Letters P, Q, S, N, W use a letter control; A, B, E, H use a digit; the rest may use either.
    return CIF_LETTER_CONTROL[control] if letter in "PQSNW" else str(control)


def _mod97(province: int, number: int, width: int) -> str:
    return f"{province:02d}{number:0{width}d}{(province * 10**width + number) % 97:02d}"


def naf(rng: random.Random) -> str:
    """12 digits: province(2) + number(8) + control(2)."""
    return _mod97(rng.randint(1, 52), rng.randint(0, 99_999_999), 8)


def ccc(rng: random.Random) -> str:
    """11 digits: province(2) + number(7) + control(2)."""
    return _mod97(rng.randint(1, 52), rng.randint(0, 9_999_999), 7)


def mod97_is_valid(value: str) -> bool:
    body, control = value[:-2], value[-2:]
    width = len(body) - 2
    return _mod97(int(body[:2]), int(body[2:]), width) == body + control


def person_name(rng: random.Random) -> str:
    return f"{rng.choice(SURNAMES)} {rng.choice(SURNAMES)}, {rng.choice(GIVEN)}"
