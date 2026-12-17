"""An immutable ID index over a reviewed public-file snapshot."""

from types import MappingProxyType

from app.sources import PublicFileSource, PublicRecord


class PublicOpportunityRepository:
    def __init__(self, source: PublicFileSource):
        self._by_id = MappingProxyType({record.id: record for record in source.load()})

    def all(self) -> tuple[PublicRecord, ...]:
        return tuple(self._by_id.values())

    def get(self, sample_id: str) -> PublicRecord | None:
        return self._by_id.get(sample_id)
