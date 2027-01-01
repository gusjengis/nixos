"""Repair oversized phoneme batches without dropping their suffix."""


def bounded_phonemes(phonemes, limit):
    """Prefer word boundaries, but also handle a single overlong word."""
    if limit < 1:
        raise ValueError("Phoneme limit must be positive")
    remaining = phonemes.strip()
    while len(remaining) > limit:
        boundary = max(
            (i for i, char in enumerate(remaining[:limit + 1]) if char.isspace()),
            default=0,
        )
        boundary = boundary or limit
        yield remaining[:boundary]
        remaining = remaining[boundary:].lstrip()
    if remaining:
        yield remaining
