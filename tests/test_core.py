import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from app import ModelerApp, card_height, minimum_card_height
from model import Attribute, Diagram, Entity, Relationship
from postgres_import import build_diagram, import_postgres


class ModelTests(unittest.TestCase):
    def test_save_load_and_remove_entity(self):
        first = Entity(name="orders", attributes=[Attribute(name="id", primary_key=True)])
        second = Entity(name="customers")
        diagram = Diagram(entities=[first, second], relationships=[
            Relationship(source_id=first.id, target_id=second.id)
        ])
        with TemporaryDirectory() as folder:
            path = Path(folder) / "model.schema.json"
            diagram.save(path)
            loaded = Diagram.load(path)
            self.assertEqual(loaded.entities[0].attributes[0].name, "id")
            self.assertEqual(len(loaded.relationships), 1)
            loaded.remove_entity(second.id)
            self.assertEqual(loaded.relationships, [])

    def test_entity_size_persists_and_old_models_keep_automatic_height(self):
        entity = Entity(name="orders", width=420, height=190,
                        attributes=[Attribute(name="id")])
        diagram = Diagram(entities=[entity])
        with TemporaryDirectory() as folder:
            path = Path(folder) / "model.schema.json"
            diagram.save(path)
            loaded = Diagram.load(path)
        self.assertEqual((loaded.entities[0].width, loaded.entities[0].height), (420, 190))

        old_data = diagram.to_dict()
        del old_data["entities"][0]["width"]
        del old_data["entities"][0]["height"]
        old_entity = Diagram.from_dict(old_data).entities[0]
        self.assertEqual(old_entity.width, 250)
        self.assertIsNone(old_entity.height)
        self.assertEqual(card_height(old_entity), minimum_card_height(old_entity))

    def test_entity_size_controls_relationship_endpoints(self):
        source = Entity(x=10, y=20, width=400, height=170)
        target = Entity(x=600, y=100, width=180, height=120)
        app = ModelerApp.__new__(ModelerApp)
        app.zoom = 1
        self.assertEqual(app._relation_points(source, target), (410, 105, 600, 160))
        source.attributes.extend(Attribute(name=f"column_{i}") for i in range(8))
        self.assertGreater(card_height(source), source.height)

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
