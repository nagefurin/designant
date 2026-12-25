import ast
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from core import (
    build_order,
    flatten_config,
    is_active_normal_new_card,
    parse_frequency,
    reposition_preserving_user_defaults,
)


class ConfigFlatteningTests(unittest.TestCase):
    DEFAULTS = {
        "search_to_sort": "deck:mining is:new",
        "frequency_field": "FreqSort",
        "sorting_options": {
            "frequency_count": 20,
            "enable_freq_sort": True,
            "created_time_count": 5,
            "enable_time_sort": True,
            "frequency_reverse": False,
            "created_reverse": False,
        },
        "automatic_reordering": {
            "reorder_on_open": True,
            "reorder_on_add": True,
            "reorder_on_note_update": True,
            "reorder_on_sync": True,
            "delay_ms": 5000,
            "show_tooltip": True,
        },
    }

    def test_nested_config_is_flattened_for_internal_use(self):
        config = flatten_config(
            {
                "search_to_sort": "deck:custom is:new",
                "frequency_field": "MyFrequency",
                "sorting_options": {
                    "frequency_count": 12,
                    "enable_freq_sort": False,
                },
                "automatic_reordering": {
                    "delay_ms": 2500,
                    "reorder_on_sync": False,
                },
            },
            self.DEFAULTS,
        )
        self.assertEqual(config["search_to_sort"], "deck:custom is:new")
        self.assertEqual(config["frequency_field"], "MyFrequency")
        self.assertEqual(config["frequency_count"], 12)
        self.assertFalse(config["enable_freq_sort"])
        self.assertEqual(config["created_time_count"], 5)
        self.assertEqual(config["delay_ms"], 2500)
        self.assertFalse(config["reorder_on_sync"])
        self.assertTrue(config["reorder_on_open"])

    def test_missing_nested_settings_use_current_defaults(self):
        config = flatten_config({}, self.DEFAULTS)
        self.assertEqual(config["frequency_count"], 20)
        self.assertEqual(config["created_time_count"], 5)
        self.assertEqual(config["delay_ms"], 5000)
        self.assertTrue(config["enable_freq_sort"])
        self.assertTrue(config["enable_time_sort"])

    def test_flat_legacy_keys_are_not_read(self):
        config = flatten_config(
            {
                "frequency_count": 99,
                "created_time_count": 88,
                "date_count": 77,
                "reorder_on_sync": False,
                "debounce_ms": 700,
            },
            self.DEFAULTS,
        )
        self.assertEqual(config["frequency_count"], 20)
        self.assertEqual(config["created_time_count"], 5)
        self.assertTrue(config["reorder_on_sync"])
        self.assertEqual(config["delay_ms"], 5000)


class FrequencyParsingTests(unittest.TestCase):
    def test_parses_numbers_and_commas(self):
        self.assertEqual(parse_frequency(" 1,234 "), 1234.0)
        self.assertEqual(parse_frequency("2.5"), 2.5)

    def test_missing_or_invalid_values(self):
        self.assertIsNone(parse_frequency(""))
        self.assertIsNone(parse_frequency("not a number"))
        self.assertIsNone(parse_frequency("inf"))


class BuildOrderTests(unittest.TestCase):
    def test_default_three_part_order_frequency_then_time_then_frequency(self):
        rows = [(card_id, str(1030 - card_id)) for card_id in range(1000, 1030)]
        expected = (
            list(range(1029, 1009, -1))
            + list(range(1000, 1005))
            + list(range(1009, 1004, -1))
        )
        self.assertEqual(
            build_order(rows, frequency_count=20, created_time_count=5),
            expected,
        )

    def test_only_frequency_sort_behaves_like_single_field_reorder(self):
        rows = [(30, "3"), (10, "1"), (20, "2"), (40, "")]
        self.assertEqual(
            build_order(rows, frequency_count=2, created_time_count=1,
                        enable_freq_sort=True, enable_time_sort=False),
            [10, 20, 30, 40],
        )

    def test_only_time_sort_sorts_entire_queue_by_full_creation_time(self):
        rows = [(30, "3"), (10, "1"), (20, "2"), (40, "")]
        self.assertEqual(
            build_order(rows, frequency_count=2, created_time_count=1,
                        enable_freq_sort=False, enable_time_sort=True),
            [10, 20, 30, 40],
        )

    def test_both_sort_modes_disabled_preserves_existing_due_order(self):
        rows = [(30, "3"), (10, "1"), (20, "2")]
        self.assertEqual(
            build_order(rows, enable_freq_sort=False, enable_time_sort=False),
            [30, 10, 20],
        )

    def test_frequency_count_twenty_daily_limit_twenty_is_frequency_only(self):
        rows = [(card_id, str(1030 - card_id)) for card_id in range(1000, 1030)]
        ordered = build_order(rows, frequency_count=20, created_time_count=5)
        self.assertEqual(ordered[:20], list(range(1029, 1009, -1)))
        self.assertEqual(len(ordered[:20]), 20)

    def test_date_group_is_selected_from_after_frequency_prefix(self):
        rows = [(10, "1"), (90, "2"), (30, "3"), (20, "4"),
                (40, "5"), (50, "6"), (60, "7")]
        self.assertEqual(
            build_order(rows, frequency_count=2, created_time_count=3),
            [10, 90, 20, 30, 40, 50, 60],
        )

    def test_missing_frequency_can_enter_time_group(self):
        rows = [(101, "1"), (102, "2"), (103, ""), (104, "3"), (105, "")]
        self.assertEqual(
            build_order(rows, frequency_count=1, created_time_count=2),
            [101, 102, 103, 104, 105],
        )

    def test_frequency_ties_use_older_card_id(self):
        rows = [(300, "5"), (100, "5"), (200, "5"), (400, "6")]
        self.assertEqual(
            build_order(rows, frequency_count=2, created_time_count=1),
            [100, 200, 300, 400],
        )

    def test_reverse_frequency_does_not_reverse_ties(self):
        rows = [(300, "5"), (100, "5"), (200, "8"), (400, "1")]
        self.assertEqual(
            build_order(rows, frequency_count=2, created_time_count=1,
                        frequency_reverse=True),
            [200, 100, 300, 400],
        )

    def test_created_reverse_changes_middle_group_order(self):
        rows = [(100, "1"), (200, "2"), (300, "3"), (400, "4"), (500, "5")]
        self.assertEqual(
            build_order(rows, frequency_count=1, created_time_count=2,
                        created_reverse=True),
            [100, 500, 400, 200, 300],
        )

    def test_same_day_cards_are_ordered_by_exact_creation_time(self):
        midnight = 1_800_000_000_000
        rows = [
            (midnight + 10_000, "1"),
            (midnight + 50_000, "2"),
            (midnight + 20_000, "3"),
            (midnight + 30_000, "4"),
            (midnight + 40_000, "5"),
            (midnight + 60_000, "6"),
            (midnight + 70_000, "7"),
        ]
        self.assertEqual(
            build_order(rows, frequency_count=2, created_time_count=3),
            [midnight + 10_000, midnight + 50_000, midnight + 20_000,
             midnight + 30_000, midnight + 40_000, midnight + 60_000,
             midnight + 70_000],
        )

    def test_zero_frequency_count_starts_with_time_group(self):
        rows = [(300, "3"), (100, "1"), (200, "2"), (400, "4")]
        self.assertEqual(
            build_order(rows, frequency_count=0, created_time_count=2),
            [100, 200, 300, 400],
        )


class UnscoredCardConsistencyTests(unittest.TestCase):
    def test_trailing_unscored_cards_are_oldest_first_in_both_frequency_modes(self):
        rows = [
            (100, "1"),
            (200, "2"),
            (300, ""),
            (400, ""),
            (500, ""),
        ]

        frequency_only = build_order(
            rows,
            frequency_count=1,
            created_time_count=1,
            created_reverse=True,
            enable_freq_sort=True,
            enable_time_sort=False,
        )
        both_enabled = build_order(
            rows,
            frequency_count=1,
            created_time_count=0,
            created_reverse=True,
            enable_freq_sort=True,
            enable_time_sort=True,
        )

        self.assertEqual(frequency_only[-3:], [300, 400, 500])
        self.assertEqual(both_enabled[-3:], [300, 400, 500])


def _load_addon_functions(*function_names):
    """Load selected pure hook helpers without importing Anki/Qt."""
    source_path = Path(__file__).resolve().parents[1] / "__init__.py"
    tree = ast.parse(source_path.read_text(encoding="utf-8"))
    selected = [
        node for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and node.name in function_names
    ]
    found = {node.name for node in selected}
    missing = set(function_names) - found
    if missing:
        raise AssertionError(f"Add-on helper(s) not found: {sorted(missing)}")

    namespace = {"Any": Any}
    module = ast.Module(body=selected, type_ignores=[])
    exec(compile(module, str(source_path), "exec"), namespace)
    return namespace


class AddonHookHelperTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bool_parser = staticmethod(
            _load_addon_functions("_parse_bool")["_parse_bool"]
        )
        cls.frequency_comparator = staticmethod(
            _load_addon_functions("_frequency_field_changed")["_frequency_field_changed"]
        )

    def test_parse_bool_handles_true_and_false_strings(self):
        self.assertFalse(self.bool_parser("false", True))
        self.assertTrue(self.bool_parser("true", False))
        self.assertFalse(self.bool_parser("  OFF  ", True))
        self.assertTrue(self.bool_parser("yes", False))
        self.assertFalse(self.bool_parser(0, True))
        self.assertTrue(self.bool_parser(1, False))
        self.assertTrue(self.bool_parser("unknown", True))

    def test_tag_only_note_edit_does_not_schedule_reorder(self):
        stored_note = {"FreqSort": "123", "tags": "old"}
        current_note = {"FreqSort": "123", "tags": "new"}

        class FakeCollection:
            def get_note(self, note_id):
                self.asserted_note_id = note_id
                return stored_note

        class FakeTaskManager:
            def __init__(self):
                self.callbacks = []

            def run_on_main(self, callback):
                self.callbacks.append(callback)

        class FakeNote(dict):
            id = 42

            def __init__(self, fields, collection):
                super().__init__(fields)
                self.col = collection

        collection = FakeCollection()
        note = FakeNote(current_note, collection)
        taskman = FakeTaskManager()
        scheduled = []

        addon_functions = _load_addon_functions("_on_note_will_flush")
        namespace = {
            "Any": Any,
            "_cached_frequency_field": "FreqSort",
            "_frequency_field_changed": self.frequency_comparator,
            "_schedule_note_update_if_enabled": lambda: scheduled.append(True),
            "mw": SimpleNamespace(taskman=taskman),
        }
        addon_function = addon_functions["_on_note_will_flush"]
        addon_function.__globals__.update(namespace)

        addon_function(note)

        self.assertEqual(collection.asserted_note_id, 42)
        self.assertEqual(taskman.callbacks, [])
        self.assertEqual(scheduled, [])

    def test_frequency_field_edit_still_schedules_reorder(self):
        stored_note = {"FreqSort": "123"}
        current_note = {"FreqSort": "456"}

        class FakeCollection:
            def get_note(self, note_id):
                return stored_note

        class FakeTaskManager:
            def __init__(self):
                self.callbacks = []

            def run_on_main(self, callback):
                self.callbacks.append(callback)

        class FakeNote(dict):
            id = 43

            def __init__(self, fields, collection):
                super().__init__(fields)
                self.col = collection

        collection = FakeCollection()
        note = FakeNote(current_note, collection)
        taskman = FakeTaskManager()
        scheduled = []

        addon_function = _load_addon_functions(
            "_on_note_will_flush"
        )["_on_note_will_flush"]
        addon_function.__globals__.update({
            "Any": Any,
            "_cached_frequency_field": "FreqSort",
            "_frequency_field_changed": self.frequency_comparator,
            "_schedule_note_update_if_enabled": lambda: scheduled.append(True),
            "mw": SimpleNamespace(taskman=taskman),
        })

        addon_function(note)

        self.assertEqual(len(taskman.callbacks), 1)
        taskman.callbacks[0]()
        self.assertEqual(scheduled, [True])


class CardEligibilityTests(unittest.TestCase):
    class FakeCard:
        def __init__(self, card_type, queue, odid=0):
            self.type = card_type
            self.queue = queue
            self.odid = odid

    def test_only_active_normal_new_cards_are_eligible(self):
        self.assertTrue(is_active_normal_new_card(self.FakeCard(0, 0)))
        self.assertFalse(is_active_normal_new_card(self.FakeCard(1, 1)))
        self.assertFalse(is_active_normal_new_card(self.FakeCard(2, 2)))
        self.assertFalse(is_active_normal_new_card(self.FakeCard(0, -1)))
        self.assertFalse(is_active_normal_new_card(self.FakeCard(0, -2)))
        self.assertFalse(is_active_normal_new_card(self.FakeCard(0, 0, odid=123)))

    def test_missing_scheduler_state_is_not_eligible(self):
        self.assertFalse(is_active_normal_new_card(object()))


class RepositionSafetyTests(unittest.TestCase):
    class FakeScheduler:
        def __init__(self, config):
            self.config = config
            self.received = None

        def reposition_defaults(self):
            return type("Defaults", (), {"random": self.config[23], "shift": self.config[24]})()

        def reposition_new_cards(self, **kwargs):
            self.received = kwargs
            self.config[23] = kwargs["randomize"]
            self.config[24] = kwargs["shift_existing"]
            return type("Changes", (), {"count": len(kwargs["card_ids"])})()

    class FakeCollection:
        def __init__(self):
            self.config = {23: True, 24: True}
            self.sched = RepositionSafetyTests.FakeScheduler(self.config)

        def set_config_bool(self, key, value):
            self.config[key] = value

    def test_reposition_does_not_shift_other_cards_or_change_user_defaults(self):
        col = self.FakeCollection()
        result = reposition_preserving_user_defaults(col, [11, 22, 33], 23, 24)
        self.assertEqual(result.count, 3)
        self.assertEqual(col.sched.received["card_ids"], [11, 22, 33])
        self.assertFalse(col.sched.received["shift_existing"])
        self.assertFalse(col.sched.received["randomize"])
        self.assertEqual(col.sched.received["starting_from"], 0)
        self.assertEqual(col.sched.received["step_size"], 1)
        self.assertEqual(col.config, {23: True, 24: True})


if __name__ == "__main__":
    unittest.main()
