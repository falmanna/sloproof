# ruleid: ignore-comment
import os  # noqa: F401

# ruleid: ignore-comment
# flake8: noqa

# ruleid: ignore-comment
# isort: skip_file

# ok: ignore-comment
# the totals round half up, as the invoices do
TOTALS = {"draft": 0, "posted": 1}

# ok: ignore-comment
HINT = "write the fix, not a # noqa"

# ruleid: ignore-comment
# fmt: off
MATRIX = [
    1, 0,
    0, 1,
]
# fmt: on

# ruleid: ignore-comment
# jscpd:ignore-start
COPIED = [1, 2, 3]
# jscpd:ignore-end


def load(url):
    # ruleid: call-without-timeout
    urllib.request.urlopen(url)
    # ok: call-without-timeout
    urllib.request.urlopen(url, timeout=5)
    # ok: call-without-timeout
    urllib.request.urlopen(url, None, 5)
