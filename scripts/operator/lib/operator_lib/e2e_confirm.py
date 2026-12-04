"""The confirmation code and the typed confirmation of `--apply` and `--cleanup --apply` (CR-39 design 15.3, T-24, T-33), plan row 12.

The code is the first 8 hexadecimal characters of the SHA-256 over the release commit, the pin file digest, and the UTC date, so two dry runs of one
tag on one day print the same code, and another day, commit, or pin gives another. A wrong code, no code, and the end of input all decline; the
caller then changes nothing.
"""
import datetime
import hashlib
import hmac


def utc_date(now=None):
    moment = now if now is not None else datetime.datetime.now(datetime.timezone.utc)
    return moment.astimezone(datetime.timezone.utc).strftime("%Y-%m-%d")


def confirmation_code(commit, pin_digest, date):
    return hashlib.sha256(f"{commit}\n{pin_digest}\n{date}\n".encode("ascii")).hexdigest()[:8]


def typed(prompt, input_fn=input):
    """One typed line, or None at the end of input."""
    try:
        return input_fn(prompt)
    except EOFError:
        return None


def confirmed(expected, input_fn=input, prompt="Type the confirmation code that the dry run printed: "):
    """True only for the exact code. The end of input, an empty line, and a wrong code decline."""
    answer = typed(prompt, input_fn)
    return isinstance(answer, str) and hmac.compare_digest(answer.strip().encode("utf-8"), expected.encode("utf-8"))
