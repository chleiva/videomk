"""R328, the edit director (docs/EDIT_DIRECTOR_R328.md). `direct(words, wish, source_info, available_renderers) -> EDL`; skills in `skills/*.json`; `hook.apply` is the off-by-default hook point."""
from .director import direct, classify, validate, SCHEMA, RENDERERS_ON_MAIN  # noqa: F401
