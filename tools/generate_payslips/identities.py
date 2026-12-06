"""Synthetic Spanish identifiers with valid check digits. Random, never real people or companies.

Check-digit algorithms live in doc2sheet_schemas.identifiers (shared with extraction and validation).
"""

from __future__ import annotations

import random

from doc2sheet_schemas.identifiers import NIF_LETTERS, cif_control, mod97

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


def cif(rng: random.Random, letter: str = "B") -> str:
    digits = f"{rng.randint(0, 9_999_999):07d}"
    return f"{letter}{digits}{cif_control(letter, digits)}"


def naf(rng: random.Random) -> str:
    """12 digits: province(2) + number(8) + control(2)."""
    return mod97(rng.randint(1, 52), rng.randint(0, 99_999_999), 8)


def ccc(rng: random.Random) -> str:
    """11 digits: province(2) + number(7) + control(2)."""
    return mod97(rng.randint(1, 52), rng.randint(0, 9_999_999), 7)


def person_name(rng: random.Random) -> str:
    return f"{rng.choice(SURNAMES)} {rng.choice(SURNAMES)}, {rng.choice(GIVEN)}"
