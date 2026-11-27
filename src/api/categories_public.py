"""Item types offered on the campus staff form: the ML-supported categories, plus 'other'.

Derived from ``src.categories.CANONICAL_CATEGORIES`` so the form can never offer a class the
model does not have. 'other' files a report without a category; the ML open-set gate still
decides what the photo is.
"""
from src.categories import CANONICAL_CATEGORIES

CAMPUS_CATEGORIES: tuple[str, ...] = tuple(CANONICAL_CATEGORIES) + ("other",)
