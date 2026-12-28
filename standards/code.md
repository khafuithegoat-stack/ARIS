# Code
words: code, script, function, python, program, bug, fix, api, test

## Must
- It does the whole task, with nothing stubbed or left as a TODO
- Problems are never hidden: bad data stops with a message saying where, or is reported, never skipped quietly
- It gives the right answer in the awkward cases: empty, missing, odd formats, rounding
- It was run, and the real output is shown. It never deletes or overwrites the owner's files without being asked

## Good
Task: Python function that reads expenses.csv (date, item, amount) and gives the total for each month.

```python
import csv
from collections import defaultdict
from datetime import datetime
from decimal import Decimal, InvalidOperation


def monthly_totals(path):
    """Totals by month, like {"2026-12": Decimal("45.50")}. Raises ValueError naming the line it can't read."""
    totals = defaultdict(Decimal)
    with open(path, newline="", encoding="utf-8-sig") as f:
        rows = csv.DictReader(f)
        missing = {"date", "amount"} - set(rows.fieldnames or [])
        if missing:
            raise ValueError(f"{path} has no column called {', '.join(sorted(missing))}")
        for row in rows:
            try:
                month = datetime.strptime(row["date"].strip(), "%Y-%m-%d").strftime("%Y-%m")
                totals[month] += Decimal(row["amount"].replace(",", "").strip())
            except (ValueError, InvalidOperation, AttributeError):
                raise ValueError(f"{path}, line {rows.line_num}: can't read {row['date']!r} and {row['amount']!r}") from None
    return dict(sorted(totals.items()))
```

What I ran:
- Three rows, one with "1,200.10": {'2026-11': Decimal('1200.10'), '2026-12': Decimal('45.50')}
- A row with the amount "abc": ValueError: expenses.csv, line 3: can't read '2026-12-02' and 'abc'
- Headings only: {}

Decimal is used because ordinary decimals drift by a cent over many rows. The file is opened as utf-8-sig because Excel adds a hidden mark that would break the first heading.

Why it is good: a wrong total is worse than no total, so it stops and names the line. The tests are the cases that usually break.

## Weak
Task: Python function that reads expenses.csv (date, item, amount) and gives the total for each month.

```python
import csv
from collections import defaultdict


def monthly_totals(path):
    """Return total expenses per month."""
    totals = defaultdict(float)
    with open(path) as f:
        for row in csv.DictReader(f):
            try:
                totals[row["date"][:7]] += float(row["amount"])
            except (ValueError, KeyError):
                continue  # skip invalid rows
    return dict(totals)
```
It has error handling for invalid rows and works with any size of file.

Why it is weak: it is short, readable and runs. But a row like "1,200.10" is skipped without a word, so the biggest expense vanishes and the owner trusts a wrong total. Nothing shows it was run.
