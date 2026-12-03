import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from app import ModelerApp, card_height, minimum_card_height
from layout import auto_layout, bridged_segment, segment_crossing
from model import Attribute, Diagram, Entity, Relationship
from postgres_import import build_diagram, import_postgres


class ModelTests(unittest.TestCase):
    def test_save_load_and_remove_entity(self):
        first = Entity(name="orders", attributes=[Attribute(name="id", primary_key=True)])
        second = Entity(name="customers")
        diagram = Diagram(entities=[first, second], relationships=[
            Relationship(source_id=first.id, target_id=second.id,
                         source_cardinality="many", target_cardinality="many",
                         vertices=[[350, 140], [480, 180]])
        ])
        with TemporaryDirectory() as folder:
            path = Path(folder) / "model.schema.json"
            diagram.save(path)
            loaded = Diagram.load(path)
            self.assertEqual(loaded.entities[0].attributes[0].name, "id")
            self.assertEqual(len(loaded.relationships), 1)
            self.assertEqual((loaded.relationships[0].source_cardinality,
                              loaded.relationships[0].target_cardinality), ("many", "many"))
            self.assertEqual(loaded.relationships[0].vertices, [[350, 140], [480, 180]])
            loaded.remove_entity(second.id)
            self.assertEqual(loaded.relationships, [])

    def test_entity_size_persists_and_old_models_keep_automatic_height(self):
        entity = Entity(name="orders", width=420, auto_width=True, height=190,
                        attributes=[Attribute(name="id")])
        diagram = Diagram(entities=[entity])
        with TemporaryDirectory() as folder:
            path = Path(folder) / "model.schema.json"
            diagram.save(path)
            loaded = Diagram.load(path)
        self.assertEqual((loaded.entities[0].width, loaded.entities[0].height), (420, 190))
        self.assertTrue(loaded.entities[0].auto_width)

        old_data = diagram.to_dict()
        del old_data["entities"][0]["width"]
        del old_data["entities"][0]["height"]
        del old_data["entities"][0]["auto_width"]
        old_entity = Diagram.from_dict(old_data).entities[0]
        self.assertEqual(old_entity.width, 250)
        self.assertFalse(old_entity.auto_width)
        self.assertIsNone(old_entity.height)
        self.assertEqual(card_height(old_entity), minimum_card_height(old_entity))

    def test_default_width_fits_entity_name_and_attribute_details(self):
        class FixedFont:
            def __init__(self, character_width):
                self.character_width = character_width

            def measure(self, value):
                return len(value) * self.character_width

        app = ModelerApp.__new__(ModelerApp)
        app.header_font = FixedFont(10)
        app.attribute_font = FixedFont(8)
        app.type_font = FixedFont(7)
        entity = Entity(name="very_long_entity_name", attributes=[
            Attribute(name="long_property_name", data_type="character varying(255)")])
        width = app.preferred_card_width(entity)
        self.assertGreaterEqual(width, 45 + app.header_font.measure(entity.display_name))
        self.assertGreaterEqual(width, 62 + app.attribute_font.measure(entity.attributes[0].name) +
                                app.type_font.measure(entity.attributes[0].data_type))
        self.assertEqual(app._fit_text(entity.name, width - 45, app.header_font), entity.name)

    def test_entity_size_controls_relationship_endpoints(self):
        source = Entity(x=10, y=20, width=400, height=170)
        target = Entity(x=600, y=100, width=180, height=120)
        relation = Relationship(source_id=source.id, target_id=target.id)
        app = ModelerApp.__new__(ModelerApp)
        app.zoom = 1
        app.diagram = Diagram(entities=[source, target], relationships=[relation])
        self.assertEqual(app._relation_path(relation), [(410, 105), (600, 160)])
        relation.vertices = [[500, 350]]
        self.assertEqual(app._relation_path(relation), [(210, 190), (500, 350), (690, 220)])
        self.assertEqual(app._nearest_segment(relation, 600, 300), 1)
        source.attributes.extend(Attribute(name=f"column_{i}") for i in range(8))
        self.assertGreater(card_height(source), source.height)

    def test_old_relationships_get_default_cardinality_and_no_bends(self):
        first, second = Entity(), Entity()
        raw = Diagram(entities=[first, second], relationships=[
            Relationship(source_id=first.id, target_id=second.id)
        ]).to_dict()
        for field in ("source_cardinality", "target_cardinality", "vertices"):
            del raw["relationships"][0][field]
        relation = Diagram.from_dict(raw).relationships[0]
        self.assertEqual((relation.source_cardinality, relation.target_cardinality, relation.vertices),
                         ("one", "many", []))

    def test_auto_layout_separates_entities_and_routes_relationships(self):
        entities = [Entity(name=name, width=width, height=height) for name, width, height in (
            ("customers", 320, 180), ("orders", 230, 130), ("items", 280, 230),
            ("payments", 220, 120), ("unrelated", 400, 150))]
        relationships = [Relationship(source_id=entities[source].id, target_id=entities[target].id)
                         for source, target in ((0, 1), (1, 2), (1, 3), (0, 3))]
        diagram = Diagram(entities=entities, relationships=relationships)
        auto_layout(diagram, card_height)
        for index, first in enumerate(entities):
            for second in entities[index + 1:]:
                self.assertTrue(first.x + first.width <= second.x or
                                second.x + second.width <= first.x or
                                first.y + card_height(first) <= second.y or
                                second.y + card_height(second) <= first.y)
        self.assertTrue(any(relation.vertices for relation in relationships))
        self.assertGreater(entities[4].y, min(entity.y for entity in entities[:4]))
        diagram.validate()
        first_result = diagram.to_dict()
        auto_layout(diagram, card_height)
        self.assertEqual(diagram.to_dict(), first_result)

    def test_crossing_bridge_joins_straight_segments(self):
        self.assertEqual(segment_crossing((0, 0), (100, 0), (50, -20), (50, 20)), 0.5)
        self.assertIsNone(segment_crossing((0, 0), (100, 0), (100, 0), (100, 20)))
        pieces = bridged_segment((0, 0), (100, 0), [0.5], 8)
        self.assertEqual(len(pieces), 3)
        self.assertAlmostEqual(pieces[0][-1][0], pieces[1][0][0])
        self.assertAlmostEqual(pieces[1][-1][0], pieces[2][0][0])
        self.assertAlmostEqual(pieces[1][4][0], 50)
        self.assertAlmostEqual(pieces[1][4][1], -8)

    def test_import_maps_composite_foreign_key_and_avoids_overlap(self):
        tables = [
            {"schema_name": "public", "table_name": f"table_{i}", "table_oid": str(i)}
            for i in range(5)
        ]
        columns = [
            {"table_oid": "0", "attnum": str(i), "column_name": f"column_{i}",
             "data_type": "integer", "nullable": "false", "default_value": ""}
            for i in range(1, 23)
        ] + [
            {"table_oid": "4", "attnum": "1", "column_name": "ref_a",
             "data_type": "integer", "nullable": "true", "default_value": ""},
            {"table_oid": "4", "attnum": "2", "column_name": "ref_b",
             "data_type": "integer", "nullable": "true", "default_value": ""},
        ]
        foreign_keys = [
            {"constraint_oid": "99", "constraint_name": "fk_composite", "source_oid": "4",
             "target_oid": "0", "source_attnum": str(i), "target_attnum": str(i),
             "position": str(i)} for i in (1, 2)
        ]
        diagram = build_diagram(tables, columns,
                                [{"table_oid": "0", "attnum": "1"}], foreign_keys,
                                database="demo")
        self.assertEqual(len(diagram.entities), 5)
        self.assertTrue(diagram.entities[0].attributes[0].primary_key)
        self.assertGreater(diagram.entities[4].y, diagram.entities[0].y + 38 + 22 * 23)
        relation = diagram.relationships[0]
        self.assertEqual(len(relation.source_attributes), 2)
        self.assertEqual(len(relation.target_attributes), 2)
        self.assertEqual(diagram.entities[4].id, relation.source_id)
        self.assertEqual(diagram.entities[0].id, relation.target_id)
        self.assertEqual((relation.source_cardinality, relation.target_cardinality), ("many", "one"))

    def test_import_uses_read_only_session_and_closes_connection(self):
        class FakeConnection:
            closed = False
            queries = []

            def __enter__(self):
                return self

            def __exit__(self, *_args):
                self.closed = True

            def query(self, sql):
                self.queries.append(sql)
                return []

        connection = FakeConnection()

        class FakeClient:
            def connect(self, **_kwargs):
                return connection

        with patch("postgres_import.LibPQ", return_value=FakeClient()):
            diagram = import_postgres(host="localhost", port="5432", dbname="demo",
                                      user="reader", password="secret")
        self.assertEqual(connection.queries[0], "BEGIN TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        self.assertEqual(connection.queries[-1], "COMMIT")
        self.assertEqual(len(connection.queries), 6)
        self.assertTrue(connection.closed)
        self.assertNotIn("secret", json.dumps(diagram.to_dict()))


if __name__ == "__main__":
    unittest.main()
