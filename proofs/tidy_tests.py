"""The intent of the tidy_notes job, written before any model tried it.

Each case is (name, messy input, required output). BASE is the first job.
HARDER is the next generation: the bar that the inheritor and the forks must also meet.
"""

SPEC = ("Write a Python function tidy(text: str) -> str that tidies a messy notes file. "
        "Each note line starts with a date, then a colon or a dash, then the note text. "
        "Output one header line '## YYYY-MM-DD' per date, oldest first, each followed by its notes as '- note' lines. "
        "Return the result as one string.")

HARDER_SPEC = ("New requirement: dates can also be written with a month name, like '3 Dec 2026' or 'Dec 3, 2026' "
               "(three-letter or full English month names, any case). Two notes that differ only in letter case or "
               "spacing are the same note; keep the first spelling. A time after the date, like '2026-12-01 09:30', "
               "is dropped.")

BASE = [
    ("simple", "2026-12-02: buy milk\n2026-12-01: call Ana\n",
     "## 2026-12-01\n- call Ana\n## 2026-12-02\n- buy milk\n"),
    ("blank lines and spaces", "\n\n  2026-12-01:   call   Ana  \n\n\n2026-12-01 : fix sink\n\n",
     "## 2026-12-01\n- call Ana\n- fix sink\n"),
    ("duplicate dates merge, order kept", "2026-12-03: a\n2026-12-01: b\n2026-12-03: c\n",
     "## 2026-12-01\n- b\n## 2026-12-03\n- a\n- c\n"),
    ("exact duplicate note dropped", "2026-12-01: pay rent\n2026-12-01: pay rent\n",
     "## 2026-12-01\n- pay rent\n"),
    ("stray slash date", "2026/12/1: plant bulbs\n2026-12-01: water them\n",
     "## 2026-12-01\n- plant bulbs\n- water them\n"),
    ("dash separator", "2026-12-05 - book flight\n",
     "## 2026-12-05\n- book flight\n"),
    ("undated line goes last", "remember the keys\n2026-12-01: call Ana\n",
     "## 2026-12-01\n- call Ana\n## undated\n- remember the keys\n"),
    ("empty file", "\n \n", ""),
]

HARDER = [
    ("month name day first", "3 Dec 2026: wrap gifts\n2026-12-03: post cards\n",
     "## 2026-12-03\n- wrap gifts\n- post cards\n"),
    ("month name first with comma", "December 1, 2026: call Ana\nnov 30, 2026 - pack\n",
     "## 2026-11-30\n- pack\n## 2026-12-01\n- call Ana\n"),
    ("case and space duplicates", "2026-12-01: Pay  Rent\n2026-12-01: pay rent\n",
     "## 2026-12-01\n- Pay Rent\n"),
    ("time after date dropped", "2026-12-01 09:30: standup\n2026-12-01: lunch\n",
     "## 2026-12-01\n- standup\n- lunch\n"),
]

ALL = BASE + HARDER


def run_cases(tidy, cases):
    """Run each case. Return (passed names, failed list of (name, input, want, got))."""
    ok, bad = [], []
    for name, inp, want in cases:
        try:
            got = tidy(inp)
        except Exception as e:  # a crash is a failed case, with its reason kept
            got = "ERROR: %s: %s" % (type(e).__name__, e)
        (ok if got == want else bad).append(name if got == want else (name, inp, want, got))
    return ok, bad
