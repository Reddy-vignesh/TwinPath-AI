"""Curated skill seed loaded cleanly from the shared TaxonomyRegistry."""

from __future__ import annotations

from app.ml.taxonomy_registry import get_taxonomy_registry

SKILL_SEED: list[tuple[str, str, str]] = get_taxonomy_registry().seed_tuples()
