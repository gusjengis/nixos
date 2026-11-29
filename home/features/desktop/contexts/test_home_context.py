"""Home is an explicit global owner, not a name-based fallback."""

import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import contextctl as ctl
import context_notes
import notebook_hierarchy
import organization


class HomeTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        base = Path(temporary.name)
        environment = patch.dict(os.environ, {
            "CONTEXT_ROOT": str(base / "contexts"), "XDG_STATE_HOME": str(base / "state"),
            "XDG_RUNTIME_DIR": str(base), "HYPRLAND_INSTANCE_SIGNATURE": "test-home",
        })
        environment.start()
        self.addCleanup(environment.stop)

    def runtime(self, sessions, active):
        ctl.atomic_json(ctl.runtime_path("hyprland-sessions"), {"sessions": sessions, "active": active})

    def test_home_root_adopts_only_explicit_runtime_role(self):
        ordinary = ctl.create("Home")
        self.runtime([{"id": "s1", "name": "Home", "role": "home"},
                      {"id": "s2", "name": "Home"}], "s1")
        ctl.save_state({"mappings": {ordinary["id"]: "s2"}, "last_active": None})
        catalog = ctl.publish()
        nodes = {node["id"]: node for node in catalog["nodes"]}
        self.assertEqual(catalog["active_context"], ctl.HOME_ID)
        self.assertEqual(nodes[ctl.HOME_ID]["runtime_id"], "s1")
        self.assertEqual(nodes[ordinary["id"]]["runtime_id"], "s2")
        self.assertEqual(nodes[ordinary["id"]]["parent_id"], ctl.HOME_ID)
        self.assertEqual(nodes[ordinary["id"]]["ancestors"], [ctl.HOME_ID])
        self.assertEqual(ctl.launch_context()["id"], ctl.HOME_ID)
        self.runtime([{"id": "s2", "name": "Home"}], "s2")
        self.assertEqual(ctl.launch_context()["id"], ordinary["id"])
        ctl.save_state({"mappings": {}, "last_active": None})
        self.assertIsNone(ctl.launch_context())

    def test_open_home_uses_role_not_an_ordinary_home_name(self):
        self.runtime([{"id": "s2", "name": "Home"}], "s2")

        def create(statement):
            self.assertEqual(statement, "require('sessions').home()")
            self.runtime([{"id": "s2", "name": "Home"},
                          {"id": "s3", "name": "Home", "role": "home"}], "s3")

        with patch.object(ctl, "evaluate", side_effect=create):
            item, runtime, created = ctl.prepare_open(ctl.HOME_ID)
        self.assertEqual(item["id"], ctl.HOME_ID)
        self.assertEqual(runtime, "s3")
        self.assertTrue(created)

    def test_root_inherits_notebooks_without_changing_owners_or_paths(self):
        parent = ctl.create("Parent")
        child = ctl.create("Child")
        organization.change([child["id"]], parent=parent["id"])
        self.assertEqual(ctl.reconcile_notebooks(), [])
        context_notes.resolve(child["id"]).create({"title": "Owned thought", "body": "Keep ownership"})
        home = context_notes.resolve(ctl.HOME_ID)
        card = home.card("Parent/Child/Owned thought.md")
        self.assertEqual(card["owner_context_id"], child["id"])
        self.assertEqual(card["owner_path"], "Owned thought.md")
        self.assertEqual(home.label, "Home")
        self.assertEqual(home.brief()["counts"]["Thoughts"], 1)
        self.assertTrue((ctl.root() / "Child/.context/notes/Owned thought.md").is_file())
        self.assertEqual(notebook_hierarchy.manifest(home.directory)["context"], "Home")

    def test_home_settings_persist_and_discovery_never_treats_root_as_saved_directory(self):
        ctl.create("Ordinary")
        ctl.toggle_work_widget(ctl.HOME_ID)
        self.assertFalse(ctl.selected_context(ctl.HOME_ID)["work_widget_visible"])
        ctl.set_working_directory(ctl.HOME_ID, ".")
        self.assertEqual([item["name"] for item in ctl.scan()], ["Ordinary"])
        self.assertEqual(ctl.read_context(ctl.root())["id"], ctl.HOME_ID)
        self.assertEqual(ctl.known_contexts()[0]["id"], ctl.HOME_ID)

    def test_home_cannot_be_deleted_or_reparented_and_accepts_top_level_children(self):
        identifier = organization.create("Home", parent=ctl.HOME_ID)
        organization.change([identifier], parent=ctl.HOME_ID)
        for operation in (lambda: organization.change([ctl.HOME_ID], parent=identifier),
                          lambda: organization.change([ctl.HOME_ID], new_label="Other"),
                          lambda: organization.trash_contexts([ctl.HOME_ID]),
                          lambda: ctl.rename_context(ctl.HOME_ID, "Other")):
            with self.assertRaisesRegex(ctl.ContextError, "global root"):
                operation()

    def test_home_chat_scope_includes_every_descendant_without_changing_owners(self):
        import context_chat_library as library
        parent = ctl.create("Parent")
        child = ctl.create("Child")
        organization.change([child["id"]], parent=parent["id"])
        visible = library.visibility(ctl.known_contexts())
        self.assertEqual({item["id"] for item in visible[ctl.HOME_ID]},
                         {ctl.HOME_ID, parent["id"], child["id"]})
        self.assertEqual({item["id"] for item in visible[child["id"]]}, {child["id"]})


if __name__ == "__main__":
    unittest.main()
