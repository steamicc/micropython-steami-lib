"""Read an RSA key from text: key_from_text("(n, e)") gives (n, e).

The key of the cybersecurity kit is two integers, as the kit prints them.
The text is parsed by hand: nothing is evaluated.
"""

_DIGITS = "0123456789"


def key_from_text(text: str) -> tuple[int, int]:
    """The key (n, e) of "(n, e)", "(n,e)", "[n, e]" or "n e", as two ints.

    Raises ValueError for anything else: other text, other than two
    numbers, a sign, a decimal point.
    """
    if not isinstance(text, str):
        raise ValueError("a key is a text such as '(n, e)'")
    s = text.strip()
    if (s[:1] == "(" and s[-1:] == ")") or (s[:1] == "[" and s[-1:] == "]"):
        s = s[1:-1]
    parts = s.replace(",", " ").split()
    if len(parts) != 2:
        raise ValueError("a key is two integers, such as '(n, e)': {!r}".format(text))
    for p in parts:
        for c in p:
            if c not in _DIGITS:
                raise ValueError("a key is two integers, such as '(n, e)': {!r}".format(text))
    return int(parts[0]), int(parts[1])
