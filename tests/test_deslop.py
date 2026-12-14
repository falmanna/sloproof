"""The deslop rules, on small Python apps (the Odoo extractor reads plain Python too), and the
Odoo specifics: models by name, extensions, relational fields."""

import tempfile
import textwrap
import unittest
from pathlib import Path

from sloproof.context import App
from sloproof.deslop import check, findings, odoo
from sloproof.diagnostics import ToolError


class Case(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def project(self, files: dict[str, str], roots=("src",)):
        for name, text in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(textwrap.dedent(text), encoding="utf-8")
        return findings(odoo.build(self.root, list(roots)))

    def keys(self, found, rule):
        return [f.key for f in found if f.rule == rule]


class ModuleCycleTest(Case):
    def test_siblings_that_use_each_other_are_a_circle(self):
        found = self.project(
            {
                "src/socket.py": "from .kinds import Stream\nLIMIT = 4\ndef open_(s: Stream):\n    return s\n",
                "src/kinds.py": "from .socket import LIMIT\nclass Stream:\n    pass\ndef fits(n):\n    return n < LIMIT\n",
            }
        )
        [cycle] = [f for f in found if f.rule == "module-cycle"]
        self.assertEqual(cycle.key, "src/kinds.py,src/socket.py")
        self.assertEqual(cycle.message, "2 modules in `src` use each other in a circle")
        self.assertEqual(
            cycle.notes[:3],
            [
                "members: kinds.py, socket.py",
                "src/kinds.py:5:1: `kinds.py` uses `socket.py` by 1 item: LIMIT",
                "src/socket.py:3:1: `socket.py` uses `kinds.py` by 1 item: Stream",
            ],
        )
        self.assertEqual(cycle.anchor, ("src/kinds.py", None))

    def test_a_circle_is_between_the_children_of_the_module_that_holds_it(self):
        found = self.project(
            {
                "src/kinds/epoll.py": "from ..socket.address import parse\ndef wait():\n    return parse()\n",
                "src/socket/address.py": "from ..kinds.epoll import wait\ndef parse():\n    return wait()\n",
            }
        )
        self.assertEqual(self.keys(found, "module-cycle"), ["src/kinds,src/socket"])

    def test_a_module_and_what_is_inside_it_make_no_circle(self):
        found = self.project(
            {
                "src/kinds/__init__.py": "from .epoll import wait\nclass Kind:\n    pass\ndef poll():\n    return wait()\n",
                "src/kinds/epoll.py": "from . import Kind\ndef wait():\n    return Kind()\n",
            }
        )
        self.assertEqual(self.keys(found, "module-cycle"), [])


class TangleTest(Case):
    def test_two_things_in_a_circle_across_two_modules(self):
        found = self.project(
            {
                "src/kernel/__init__.py": "from .timers import Timers\nclass Tasks:\n    def spawn(self, t: Timers):\n        return t\n",
                "src/kernel/timers.py": "from . import Tasks\nclass Timers:\n    def fire(self, t: Tasks):\n        return t\n",
            }
        )
        self.assertEqual(
            self.keys(found, "tangle"), ["src/kernel/timers.py::Timers,src/kernel::Tasks"]
        )
        self.assertEqual(self.keys(found, "module-cycle"), [])

    def test_a_circle_in_one_module_only_when_too_big_to_hold_in_mind(self):
        def ring(size):
            return "".join(
                f"class T{i}:\n    def next(self, n: 'T{(i + 1) % size}'):\n        return n\n"
                for i in range(size)
            )

        self.assertEqual(self.keys(self.project({"src/ring.py": ring(7)}), "tangle"), [])
        self.assertEqual(len(self.keys(self.project({"src/ring.py": ring(8)}), "tangle")), 1)


RUN_QUEUE = """
class RunQueue:
    def __init__(self):
        self.items = []
        self.head = 0
        self.limit = 8

    def full(self):
        return len(self.items) - self.head >= self.limit
"""


class FieldLeakTest(Case):
    def test_a_field_an_outsider_reaches_into_leaks(self):
        found = self.project(
            {
                "src/queue.py": RUN_QUEUE,
                "src/sched.py": "from .queue import RunQueue\ndef admit(q: RunQueue, n):\n    q.items.append(n)\n    return q.head\n",
            }
        )
        self.assertEqual(self.keys(found, "field-leak"), ["src/queue.py::RunQueue.items"])
        leak = next(f for f in found if f.rule == "field-leak")
        self.assertEqual(
            leak.message, "`RunQueue.items` is known outside `RunQueue`: 1 place in 1 module"
        )
        self.assertEqual(leak.notes[0], "src/sched.py:3:1: `src/sched.py::admit`")
        self.assertEqual(leak.anchor, ("src/queue.py", 4))

    def test_a_class_that_keeps_nothing_guards_nothing(self):
        everything = "from .queue import RunQueue\ndef admit(q: RunQueue):\n    q.items.append(1)\n    q.head += 1\n    q.limit = 2\n"
        found = self.project({"src/queue.py": RUN_QUEUE, "src/sched.py": everything})
        self.assertEqual(self.keys(found, "field-leak"), [])

    def test_a_getter_is_seen_through(self):
        lending = RUN_QUEUE + "\n    @property\n    def queued(self):\n        return self.items\n"
        sched = "from .queue import RunQueue\ndef admit(q: RunQueue, n):\n    q.queued.append(n)\n"
        found = self.project({"src/queue.py": lending, "src/sched.py": sched})
        self.assertEqual(self.keys(found, "field-leak"), ["src/queue.py::RunQueue.items"])


class ShallowModuleTest(Case):
    def test_a_directory_that_shows_as_much_as_it_hides(self):
        methods = "".join(f"    def m{i}(self):\n        return {i}\n" for i in range(8))
        calls = "".join(f"    s.m{i}()\n" for i in range(8))
        found = self.project(
            {
                "src/store/__init__.py": "",
                "src/store/store.py": f"class Store:\n{methods}",
                "src/app.py": f"from .store.store import Store\ndef run(s: Store):\n{calls}",
            }
        )
        self.assertEqual(self.keys(found, "shallow-module"), ["src/store"])
        [shallow] = [f for f in found if f.rule == "shallow-module"]
        self.assertEqual(shallow.message, "`src/store` is shallow: it shows 8 of its 8 functions")

    def test_a_call_on_some_of_the_parameters_in_any_order_is_a_forwarder(self):
        core = "".join(f"def m{i}(a, b):\n    return a - b + {i}\n" for i in range(8))
        names = ", ".join(f"m{i}" for i in range(8))
        api = "".join(
            f"def f{i}(a, b, *rest, c=0):\n    return m{i}(b, a, *rest)\n" for i in range(8)
        )
        calls = "".join(f"    f{i}(1, 2)\n" for i in range(8))
        found = self.project(
            {
                "src/store/__init__.py": "",
                "src/store/core.py": core,
                "src/store/api.py": f"from .core import {names}\n{api}",
                "src/app.py": f"from .store.api import {', '.join(f'f{i}' for i in range(8))}\n"
                f"def run():\n{calls}",
            }
        )
        [shallow] = [f for f in found if f.rule == "shallow-module"]
        self.assertEqual(shallow.message, "`src/store` is shallow: it shows 8 of its 8 functions")

    def test_excluded_code_is_not_counted_as_hidden(self):
        methods = "".join(f"    def m{i}(self):\n        return {i}\n" for i in range(8))
        calls = "".join(f"    s.m{i}()\n" for i in range(8))
        legacy = "".join(f"def old{i}():\n    return {i}\n" for i in range(20))
        self.project(
            {
                "src/store/__init__.py": "",
                "src/store/store.py": f"class Store:\n{methods}",
                "src/store/legacy/old.py": legacy,
                "src/app.py": f"from .store.store import Store\ndef run(s: Store):\n{calls}",
                ".sloproof/config.toml": 'stack = "odoo"\n[deslop]\nsrc = "src"\n'
                'exclude = ["src/store/legacy/**"]\n',
            }
        )
        [shallow] = check(App(self.root))
        self.assertIn("it shows 8 of its 8 functions", shallow.message)


class OdooTest(Case):
    def addons(self, files):
        files = {f"addons/{name}": text for name, text in files.items()}
        files["addons/fleet/__manifest__.py"] = "{'depends': ['base']}"
        files["addons/fleet_extra/__manifest__.py"] = "{'depends': ['fleet']}"
        return self.project(files, roots=("addons",))

    def test_models_by_name_extensions_and_relations(self):
        found = self.addons(
            {
                "fleet/models/vehicle.py": """
                    from odoo import fields, models
                    class Vehicle(models.Model):
                        _name = 'fleet.vehicle'
                        name = fields.Char()
                        trip_ids = fields.One2many('fleet.trip', 'vehicle_id')
                        def start(self):
                            return self.env['fleet.trip'].search([]).close()
                    """,
                "fleet/models/trip.py": """
                    from odoo import fields, models
                    class Trip(models.Model):
                        _name = 'fleet.trip'
                        vehicle_id = fields.Many2one('fleet.vehicle')
                        def close(self):
                            return self.vehicle_id.name
                    """,
                "fleet_extra/models/vehicle.py": """
                    from odoo import models
                    class Vehicle(models.Model):
                        _inherit = 'fleet.vehicle'
                        def stop(self):
                            return self.name
                    """,
            }
        )
        tangles = self.keys(found, "tangle")
        self.assertEqual(
            tangles,
            ["addons/fleet/models/trip.py::Trip,addons/fleet/models/vehicle.py::Vehicle"],
        )
        self.assertEqual(self.keys(found, "field-leak"), [])

    def test_a_one2many_alone_is_no_use(self):
        found = self.addons(
            {
                "fleet/models/vehicle.py": """
                    from odoo import fields, models
                    class Vehicle(models.Model):
                        _name = 'fleet.vehicle'
                        trip_ids = fields.One2many('fleet.trip', 'vehicle_id')
                    """,
                "fleet/models/trip.py": """
                    from odoo import fields, models
                    class Trip(models.Model):
                        _name = 'fleet.trip'
                        vehicle_id = fields.Many2one('fleet.vehicle')
                    """,
            }
        )
        self.assertEqual(self.keys(found, "tangle"), [])
        self.assertEqual(self.keys(found, "module-cycle"), [])


class CheckTest(Case):
    def test_config_chooses_rules_and_leaves_out_composition_roots(self):
        self.project(
            {
                "src/socket.py": "from .kinds import Stream\nLIMIT = 4\ndef open_(s: Stream):\n    return s\n",
                "src/kinds.py": "from .socket import LIMIT\nclass Stream:\n    pass\ndef fits(n):\n    return n < LIMIT\n",
            }
        )
        config = self.root / ".sloproof/config.toml"
        config.parent.mkdir()
        config.write_text('stack = "odoo"\n[deslop]\nsrc = "src"\n', encoding="utf-8")
        [cycle] = check(App(self.root))
        self.assertEqual((cycle.path, cycle.rule), ("src/kinds.py", "module-cycle"))
        self.assertIn("\n  members: kinds.py, socket.py", cycle.message)
        config.write_text(
            'stack = "odoo"\n[deslop]\nsrc = "src"\ncomposition-roots = ["src/socket.py"]\n',
            encoding="utf-8",
        )
        self.assertEqual(check(App(self.root)), [])
        config.write_text(
            'stack = "odoo"\n[deslop]\nsrc = "src"\nrules = ["tangle"]\n', encoding="utf-8"
        )
        self.assertEqual(check(App(self.root)), [])

    def test_src_is_read_however_it_is_written_and_a_wrong_one_fails(self):
        self.project(
            {
                "src/socket.py": "from .kinds import Stream\nLIMIT = 4\ndef open_(s: Stream):\n    return s\n",
                "src/kinds.py": "from .socket import LIMIT\nclass Stream:\n    pass\ndef fits(n):\n    return n < LIMIT\n",
                "docs/.keep": "",
            }
        )
        config = self.root / ".sloproof/config.toml"
        config.parent.mkdir()
        config.write_text('stack = "odoo"\n[deslop]\nsrc = "./src/"\n', encoding="utf-8")
        self.assertEqual([f.rule for f in check(App(self.root))], ["module-cycle"])
        for src, error in [("srcs", "srcs is not a directory"), ("docs", "no source files")]:
            config.write_text(f'stack = "odoo"\n[deslop]\nsrc = "{src}"\n', encoding="utf-8")
            with self.assertRaisesRegex(ToolError, error):
                check(App(self.root))


if __name__ == "__main__":
    unittest.main()
