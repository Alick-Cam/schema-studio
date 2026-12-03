"""Data model and JSON persistence for the diagram editor."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import math
from pathlib import Path
from uuid import uuid4


def new_id() -> str:
    return uuid4().hex


@dataclass
class Attribute:
    id: str = field(default_factory=new_id)
    name: str = "new_attribute"
    data_type: str = "text"
    nullable: bool = True
    primary_key: bool = False
    default: str = ""


@dataclass
class Entity:
    id: str = field(default_factory=new_id)
    name: str = "New entity"
    schema: str = ""
    x: float = 0
    y: float = 0
    width: float = 250
    auto_width: bool = False
    height: float | None = None
    attributes: list[Attribute] = field(default_factory=list)
    note: str = ""

    @property
    def display_name(self) -> str:
        return f"{self.schema}.{self.name}" if self.schema else self.name


@dataclass
class Relationship:
    id: str = field(default_factory=new_id)
    source_id: str = ""
    target_id: str = ""
    name: str = ""
    source_cardinality: str = "one"
    target_cardinality: str = "many"
    vertices: list[list[float]] = field(default_factory=list)
    source_attributes: list[str] = field(default_factory=list)
    target_attributes: list[str] = field(default_factory=list)


@dataclass
class Diagram:
    title: str = "Untitled model"
    entities: list[Entity] = field(default_factory=list)
    relationships: list[Relationship] = field(default_factory=list)
    imported_from: str = ""

    def entity(self, entity_id: str) -> Entity | None:
        return next((item for item in self.entities if item.id == entity_id), None)

    def remove_entity(self, entity_id: str) -> None:
        self.entities = [e for e in self.entities if e.id != entity_id]
        self.relationships = [
            r for r in self.relationships
            if r.source_id != entity_id and r.target_id != entity_id
        ]

    def validate(self) -> None:
        entity_ids = [e.id for e in self.entities]
        if len(entity_ids) != len(set(entity_ids)):
            raise ValueError("Duplicate entity IDs in model")
        ids = set(entity_ids)
        for entity in self.entities:
            attr_ids = [a.id for a in entity.attributes]
            if len(attr_ids) != len(set(attr_ids)):
                raise ValueError(f"Duplicate attribute IDs in {entity.display_name}")
        for relation in self.relationships:
            if relation.source_id not in ids or relation.target_id not in ids:
                raise ValueError("A relationship refers to a missing entity")
            if relation.source_cardinality not in ("one", "many") or relation.target_cardinality not in ("one", "many"):
                raise ValueError("Invalid relationship cardinality")
            if any(not isinstance(point, (list, tuple)) or len(point) != 2 or
                   not all(isinstance(value, (int, float)) and math.isfinite(value) for value in point)
                   for point in relation.vertices):
                raise ValueError("Invalid relationship vertex")

    def to_dict(self) -> dict:
        self.validate()
        return {"format_version": 1, **asdict(self)}

    @classmethod
    def from_dict(cls, data: dict) -> "Diagram":
        if data.get("format_version") != 1:
            raise ValueError("Unsupported model format version")
        if not isinstance(data.get("entities"), list) or not isinstance(data.get("relationships"), list):
            raise ValueError("Invalid model file")
        entities = []
        for raw in data["entities"]:
            attrs = [Attribute(**a) for a in raw.get("attributes", [])]
            entities.append(Entity(**{**raw, "attributes": attrs}))
        diagram = cls(
            title=data.get("title", "Untitled model"),
            entities=entities,
            relationships=[Relationship(**r) for r in data["relationships"]],
            imported_from=data.get("imported_from", ""),
        )
        diagram.validate()
        return diagram

    def save(self, path: str | Path) -> None:
        target = Path(path)
        temp = target.with_name(target.name + ".tmp")
        temp.write_text(json.dumps(self.to_dict(), indent=2, ensure_ascii=False), encoding="utf-8")
        temp.replace(target)

    @classmethod
    def load(cls, path: str | Path) -> "Diagram":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
