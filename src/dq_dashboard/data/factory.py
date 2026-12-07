"""SourceFactory: picks the right DataSource for a file from its extension."""

from __future__ import annotations

from pathlib import Path
from typing import IO

from ..exceptions import InvalidFileError
from .dataset import SurveyDataset
from .sources import CSVSource, DataSource, ExcelSource, JSONSource, StataSource


class SourceFactory:
    """Registry of loaders keyed by file extension.

    Supporting a new format takes a ``DataSource`` subclass and one ``register`` call.
    The rest of the system does not change.
    """

    _registry: dict[str, type[DataSource]] = {}

    @classmethod
    def register(cls, source_cls: type[DataSource]) -> type[DataSource]:
        """Register a loader for each of its extensions (usable as a class decorator)."""
        if not source_cls.extensions:
            raise ValueError(f"{source_cls.__name__} declares no file extensions")
        for ext in source_cls.extensions:
            cls._registry[ext.lower()] = source_cls
        return source_cls

    @classmethod
    def supported_extensions(cls) -> list[str]:
        return sorted(cls._registry)

    @classmethod
    def create(cls, source: str | Path | IO[bytes], *, name: str | None = None,
               **options) -> DataSource:
        """Return the loader for ``source``. ``name`` is needed for nameless file objects."""
        if name is None:
            name = (Path(source).name if isinstance(source, (str, Path))
                    else getattr(source, "name", None))
        if not name:
            raise InvalidFileError("Cannot tell the file type: no file name given")
        ext = Path(name).suffix.lower()
        source_cls = cls._registry.get(ext)
        if source_cls is None:
            raise InvalidFileError(
                f"Unsupported file type '{ext or name}'. "
                f"Supported: {', '.join(cls.supported_extensions())}")
        return source_cls(source, name=name, **options)

    @classmethod
    def load(cls, source: str | Path | IO[bytes], **options) -> SurveyDataset:
        """Shortcut for ``create(source).load()``."""
        return cls.create(source, **options).load()


for _source in (CSVSource, ExcelSource, JSONSource, StataSource):
    SourceFactory.register(_source)
