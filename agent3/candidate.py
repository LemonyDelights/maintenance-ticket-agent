import re


def clauses(text):
    return [dict(text=m.group(),start=m.start(),end=m.end())
            for m in re.finditer(r'[^，,。；;！!?？\n]+',text)]
