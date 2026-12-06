"""Check digits of Spanish identifiers. Used by the generator (to build valid synthetic ones), by the
extractor (to reject OCR look-alikes) and by validation.

- NIF/DNI: letter = "TRWAGMYFPDXBNJZSQVHLCKE"[number % 23].
- CIF: control from the 7 digits (sum even positions + digit-sum of doubled odd positions).
- NAF (nº afiliación SS) and CCC: 2-digit province + number + 2-digit control = (province·number) mod 97.
"""

from __future__ import annotations

NIF_LETTERS = "TRWAGMYFPDXBNJZSQVHLCKE"
CIF_LETTER_CONTROL = "JABCDEFGHI"


def nif_is_valid(value: str) -> bool:
    return len(value) == 9 and value[:8].isdigit() and NIF_LETTERS[int(value[:8]) % 23] == value[8]


def _cif_number(digits: str) -> int:
    even = sum(int(d) for d in digits[1::2])
    odd = sum(sum(divmod(int(d) * 2, 10)) for d in digits[0::2])
    return (10 - (even + odd) % 10) % 10


def cif_control(letter: str, digits: str) -> str:
    """Control used when generating: P, Q, S, N, W take a letter; every other letter a digit."""
    n = _cif_number(digits)
    return CIF_LETTER_CONTROL[n] if letter in "PQSNW" else str(n)


def cif_is_valid(value: str) -> bool:
    if len(value) != 9 or value[0] not in "ABCDEFGHJNPQRSUVW" or not value[1:8].isdigit():
        return False
    n = _cif_number(value[1:8])
    if value[0] in "PQSNW":
        return value[8] == CIF_LETTER_CONTROL[n]
    if value[0] in "ABEH":
        return value[8] == str(n)
    return value[8] in (str(n), CIF_LETTER_CONTROL[n])  # the rest may use either


def mod97(province: int, number: int, width: int) -> str:
    return f"{province:02d}{number:0{width}d}{(province * 10**width + number) % 97:02d}"


def mod97_is_valid(value: str) -> bool:
    if not value.isdigit() or len(value) < 5:
        return False
    body = value[:-2]
    return mod97(int(body[:2]), int(body[2:]), len(body) - 2) == value
