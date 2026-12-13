"""Test dataset commenter source loading strictly from data/test/."""

from __future__ import annotations

from pathlib import Path

from app.adapters.sources.csv_commenters import CsvCommenterSource
from app.domain.models import AccessMethod, CommenterImportRow, DataLabel


class TestDatasetCommenterSource:
    """Loads labelled synthetic test commenters from data/test/comments.csv."""

    def __init__(self, csv_path: Path, confirmed_post_urls: set[str]) -> None:
        self._inner = CsvCommenterSource(
            csv_path=csv_path,
            confirmed_post_urls=confirmed_post_urls,
            data_label=DataLabel.TEST,
            access_method=AccessMethod.TEST_DATA,
        )

    def load_rows(self) -> tuple[list[CommenterImportRow], list[tuple[int, str, str | None]]]:
        return self._inner.load_rows()
