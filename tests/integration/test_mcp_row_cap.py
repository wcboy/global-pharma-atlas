"""Sanity guard: MAX_ROWS in db.queries is the documented 50,000 ceiling.

The full 50,001-row truncation behaviour is exercised in e2e tests against
a real warehouse with > 50K rows. Here we just lock in the constant so it
can't drift silently.
"""


def test_max_rows_constant():
    from bot003.db.queries import MAX_ROWS

    assert MAX_ROWS == 50_000
