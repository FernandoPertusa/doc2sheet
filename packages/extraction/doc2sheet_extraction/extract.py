"""Minimal positional field extractor, shared by every engine in the benchmark.

Engine-agnostic on purpose: it sees word tokens with page-normalised x/y (0-1000), so differences
between engines come from OCR quality, not from the parser. It is a seed for layer 3, not layer 3.

1. Rows: tokens grouped by vertical centre, sorted left to right.
2. Labels: synonyms and abbreviations from config/concepts.yaml matched as normalised token
   sequences, longest first.
3. Section: devengos until the first deduction-only concept, deducciones after it, bases table after
   its header, or after a total once a deduction label repeats. In the bases table a deduction label
   names a base, not a deduction: its row's first amount is the base it carries (concepts.yaml
   `bases_table.carries`), and the row's other amounts (employer rate and share) are consumed.
4. In-row values: amounts right of a label and left of the next label. For concept rows, the amount
   in the page's most frequent "amount column" (right edge) wins: that skips units, prices, bases,
   and values of a sidebar that shares the row.
5. Labels left without a value take the nearest unclaimed amount one row away, then two rows away,
   that starts at or right of the label (bases in boxes, totals printed under their amounts).
6. Identifiers by regex; the period is the first pair (day 1, last days of the same month).
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from doc2sheet_schemas.concepts import load_concepts, normalize_label
from doc2sheet_schemas.identifiers import cif_is_valid, mod97_is_valid, nif_is_valid

# Amounts: Spanish decimal comma; tolerate one stray OCR mark before (".153,94") and "€"/"." after.
AMOUNT_TOKEN = re.compile(r"[(.·'\u2019]?(-?)(\d{1,3}(?:\.\d{3})+|\d+),(\d{2})(%?)\)?[€.]?")
DATE = re.compile(r"(?<!\d)(\d{2})/(\d{2})/(\d{4})(?!\d)")  # OCR glues letters to dates
# No word boundaries: OCR glues labels to identifiers ("CIFB52924230"); digits around still exclude.
NIF = re.compile(r"(?<!\d)\d{8}[A-Z](?![0-9a-z])")
CIF = re.compile(r"[ABCDEFGHJNPQRSUVW]\d{7}[0-9A-J](?!\d)")
NAF = re.compile(r"(?<!\d)\d{12}(?!\d)")
CCC = re.compile(r"(?<!\d)\d{11}(?!\d)")
DIAS_LABELS = ("dias", "total dias")
COLUMN_TOLERANCE = 6.0  # in 1/1000 of page width
PERCENT_GAP = 20.0  # a separate "%" marks the amount before it as a rate only this close (1/1000 width)


@dataclass(frozen=True)
class Box:
    """A recognised piece of text with its box, in any unit; normalised by page size later."""

    text: str
    x0: float
    y0: float
    x1: float
    y1: float


@dataclass
class Token:
    text: str
    x0: float
    x1: float
    y: float
    norm: str = ""
    amount: Decimal | None = None
    is_rate: bool = False
    claimed: bool = False


@dataclass
class Label:
    key: str  # canonical field key, e.g. "devengos.salario_base", "base_cc", "dias"
    kind: str  # "concept" | "total" | "base" | "dias" | "table" (a bases-table row; key "" = not reported)
    row: int
    x0: float
    x1: float
    start: int  # token index span in the row
    end: int


@dataclass
class Extracted:
    fields: dict[str, object] = field(default_factory=dict)


# ------------------------------------------------------------------------------------- tokens and rows
def tokens_from_boxes(boxes: list[Box], width: float, height: float) -> list[list[Token]]:
    """Split each box into word tokens (x estimated by character offset), normalise, group into rows."""
    tokens: list[Token] = []
    for b in boxes:
        text = re.sub(r":(?=\S)", ": ", b.text)  # "NIF:10076758K", "DIAS:30" -> label and value tokens
        words = text.split()
        if not words:
            continue
        total = len(text)
        cursor = 0
        for w in words:
            at = text.find(w, cursor)
            cursor = at + len(w)
            x0 = b.x0 + (b.x1 - b.x0) * at / total
            x1 = b.x0 + (b.x1 - b.x0) * cursor / total
            tokens.append(_token(w, x0 / width * 1000, x1 / width * 1000, (b.y0 + b.y1) / 2 / height * 1000))
    heights = sorted((b.y1 - b.y0) / height * 1000 for b in boxes) or [10.0]
    return _rows(tokens, max(heights[len(heights) // 2] * 0.55, 1.0))


def tokens_from_text(text: str) -> list[list[Token]]:
    """For engines without boxes (markdown/plain text): x from character offset, one row per line."""
    rows: list[list[Token]] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or re.fullmatch(r"\|?[\s:|-]+\|?", line):
            continue
        line = re.sub(r"\s*\|\s*", "   ", line).strip()
        row = []
        for m in re.finditer(r"\S+", line):
            row.append(_token(m.group(0), m.start() * 6.0, m.end() * 6.0, float(len(rows))))
        rows.append(row)
    return rows


def _token(text: str, x0: float, x1: float, y: float) -> Token:
    t = Token(text=text, x0=x0, x1=x1, y=y, norm=normalize_label(text))
    m = AMOUNT_TOKEN.fullmatch(text)
    if m:
        t.amount = Decimal(f"{m.group(2).replace('.', '')}.{m.group(3)}")
        t.is_rate = bool(m.group(4))
    return t


def _rows(tokens: list[Token], tolerance: float) -> list[list[Token]]:
    rows: list[list[Token]] = []
    for t in sorted(tokens, key=lambda t: t.y):
        if rows and abs(t.y - sum(r.y for r in rows[-1]) / len(rows[-1])) <= tolerance:
            rows[-1].append(t)
        else:
            rows.append([t])
    for row in rows:
        row.sort(key=lambda t: t.x0)
        for i, t in enumerate(row):  # "21,27" followed closely by a separate "%" token is a rate
            if t.amount is None or i + 1 >= len(row):
                continue
            nxt = row[i + 1]
            if nxt.text.startswith("%") and nxt.x0 - t.x1 <= PERCENT_GAP:  # not "1.547,45   % IRPF 9,13"
                t.is_rate = True
    return rows


# ------------------------------------------------------------------------------------------- labels
class _Synonyms:
    def __init__(self) -> None:
        c = load_concepts()
        self.sections: dict[str, list[tuple[list[str], str, str]]] = {
            "devengos": [],
            "deducciones": [],
            "bases_table": [],
        }
        common: list[tuple[list[str], str, str]] = []
        for concept, (_, syn) in c.devengos.items():
            self.sections["devengos"] += [
                (normalize_label(s).split(), f"devengos.{concept}", "concept")
                for s in c.labels_for(concept, syn)
            ]
        for concept, syn in c.deducciones.items():
            labels = c.labels_for(concept, syn)
            self.sections["deducciones"] += [
                (normalize_label(s).split(), f"deducciones.{concept}", "concept") for s in labels
            ]
            if concept in c.bases_table.carries:
                carried = c.bases_table.carries[concept] or ""
                table = self.sections["bases_table"]
                table += [(normalize_label(s).split(), carried, "table") for s in labels]
        for carried_or_none, syn in c.bases_table.employer_rows.values():
            row_key = carried_or_none or ""
            self.sections["bases_table"] += [(normalize_label(s).split(), row_key, "table") for s in syn]
        self.table_headers = [(normalize_label(s).split(), "", "header") for s in c.bases_table.headers]
        for key, syn in c.totals.items():
            common += [(normalize_label(s).split(), key, "total") for s in c.labels_for(key, syn)]
        for key, syn in c.bases.items():
            common += [(normalize_label(s).split(), key, "base") for s in c.labels_for(key, syn)]
        common += [(s.split(), "dias", "dias") for s in DIAS_LABELS]
        # A deduction concept switches the section only if none of its synonyms is also a devengo label
        # ("Horas extraordinarias" is both).
        dev_words = {" ".join(w) for w, _, _ in self.sections["devengos"]}
        shared = {key for w, key, _ in self.sections["deducciones"] if " ".join(w) in dev_words}
        self.deduction_only = {key for _, key, _ in self.sections["deducciones"]} - shared
        for name in self.sections:
            self.sections[name] = sorted(self.sections[name] + common, key=lambda s: -len(s[0]))


def _find_labels(row: list[Token], r: int, synonyms: list[tuple[list[str], str, str]]) -> list[Label]:
    words: list[tuple[int, str]] = []  # (token index, word) — a token may normalise to several words
    for i, t in enumerate(row):
        if t.amount is None:
            words += [(i, w) for w in t.norm.split()]
    # Compared without spaces: OCR often drops them ("SAL.BASE", "COMPLEMENTODEPUESTO").
    taken: set[int] = set()
    found: list[Label] = []
    for seq, key, kind in synonyms:
        target = "".join(seq)
        for j in range(len(words)):
            joined, k = "", j
            while k < len(words) and len(joined) < len(target):
                joined += words[k][1]
                k += 1
            span = set(range(j, k))
            if joined == target and not taken & span:
                taken |= span
                first, last = words[j][0], words[k - 1][0]
                found.append(Label(key, kind, r, row[first].x0, row[last].x1, first, last))
    return sorted(found, key=lambda lab: lab.x0)


# ------------------------------------------------------------------------------------------ extract
def extract(rows: list[list[Token]]) -> Extracted:
    syn = _Synonyms()
    out = Extracted()
    section = "devengos"
    labels: list[Label] = []
    deductions_seen: set[str] = set()
    total_seen = False
    for r, row in enumerate(rows):
        if section != "bases_table":
            as_deductions = _find_labels(row, r, syn.sections["deducciones"])
            repeated = {lab.key for lab in as_deductions if lab.kind == "concept"} & deductions_seen
            if _find_labels(row, r, syn.table_headers) or (total_seen and repeated):
                section = "bases_table"
            elif any(lab.key in syn.deduction_only for lab in as_deductions):
                section = "deducciones"
        found = _find_labels(row, r, syn.sections[section])
        if section == "deducciones":
            deductions_seen |= {lab.key for lab in found if lab.kind == "concept"}
        total_seen = total_seen or any(lab.kind == "total" for lab in found)
        labels += found

    columns = _amount_columns(rows, [lab for lab in labels if lab.kind == "concept"])
    pending: list[Label] = []
    for lab in labels:
        row = rows[lab.row]
        nxt = min((o.x0 for o in labels if o.row == lab.row and o.x0 > lab.x0), default=1e9)
        if lab.kind == "table":  # base column first; employer rate and share are consumed, not reported
            amounts = [t for t in row[lab.end + 1 :] if t.x0 < nxt and not t.claimed and t.amount is not None]
            for t in amounts:
                t.claimed = True
            bases = [t for t in amounts if not t.is_rate]
            if lab.key and bases:
                out.fields.setdefault(lab.key, bases[0].amount)
            continue
        candidates = [t for t in row[lab.end + 1 :] if t.x0 < nxt and not t.claimed and _fits(lab, t)]
        if lab.kind == "concept" and len(candidates) > 1:
            section_columns = columns[lab.key.split(".")[0]]
            candidates.sort(key=lambda t: (section_columns[_column(t.x1)], t.x1))
        if candidates:
            chosen = candidates[-1] if lab.kind != "dias" else candidates[0]
            chosen.claimed = True
            out.fields.setdefault(lab.key, _value(lab, chosen))
        else:
            pending.append(lab)

    for lab in pending:  # second pass: values printed in an adjacent row
        for distance in (1, 2):
            near = [
                t
                for r in (lab.row - distance, lab.row + distance)
                if 0 <= r < len(rows)
                for t in rows[r]
                if not t.claimed and _fits(lab, t) and t.x0 >= lab.x0 - COLUMN_TOLERANCE
            ]
            if near:
                centre = (lab.x0 + lab.x1) / 2
                chosen = min(near, key=lambda t: abs((t.x0 + t.x1) / 2 - centre))
                chosen.claimed = True
                out.fields.setdefault(lab.key, _value(lab, chosen))
                break

    _ids("\n".join(" ".join(t.text for t in row) for row in rows), out)
    return out


def _fits(lab: Label, t: Token) -> bool:
    if lab.kind == "dias":
        return t.amount is None and t.text.isdigit() and 1 <= int(t.text) <= 31
    if t.amount is None:
        return False
    return t.is_rate == (lab.key == "tipo_irpf") or (lab.key == "tipo_irpf" and t.amount < 100)


def _value(lab: Label, t: Token) -> object:
    return int(t.text) if lab.kind == "dias" else t.amount


def _column(x1: float) -> int:
    return round(x1 / COLUMN_TOLERANCE)


def _amount_columns(rows: list[list[Token]], concept_labels: list[Label]) -> dict[str, Counter[int]]:
    """Per section, how often each right edge holds a non-rate amount on a concept row: the amount
    column wins. Per section because a price/rate column can hold more values than the deductions
    column overall, but never more than it on deduction rows."""
    counts: dict[str, Counter[int]] = {"devengos": Counter(), "deducciones": Counter()}
    for lab in concept_labels:
        section = counts[lab.key.split(".")[0]]
        for t in rows[lab.row][lab.end + 1 :]:
            if t.amount is not None and not t.is_rate:
                for c in (_column(t.x1) - 1, _column(t.x1), _column(t.x1) + 1):
                    section[c] += 1
    return counts


def _ids(page: str, out: Extracted) -> None:
    compact = re.sub(r"(?<=\d) (?=\d)", "", page)  # OCR often splits long digit runs
    # Prefer the first match whose check digits hold: OCR glues neighbours ("CIFB16945222CCC…" contains
    # an NIF-shaped "16945222C"). With none valid, keep the first match so validation can flag it.
    checks = (
        ("nif", NIF, nif_is_valid),
        ("cif", CIF, cif_is_valid),
        ("naf", NAF, mod97_is_valid),
        ("ccc", CCC, mod97_is_valid),
    )
    for key, pattern, valid in checks:
        matches = [m.group(0) for m in pattern.finditer(compact)]
        if matches:
            out.fields[key] = next((m for m in matches if valid(m)), matches[0])
    dates = []
    for d, m, y in DATE.findall(page):
        try:
            dates.append(date(int(y), int(m), int(d)))
        except ValueError:
            continue
    for start in (d for d in dates if d.day == 1):
        ends = [d for d in dates if (d.year, d.month) == (start.year, start.month) and d.day >= 28]
        if ends:
            out.fields["periodo_desde"], out.fields["periodo_hasta"] = start, ends[0]
            break
