#!/usr/bin/env python3
"""Offline checks of capacity and the irreversible quota commit boundary."""
import importlib.util
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

spec = importlib.util.spec_from_file_location('activation', Path(__file__).with_name('activate-upload-storage.py'))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

class SafetyTests(unittest.TestCase):
    policy = {'primary': 'one', 'secondary': 'two'}
    previous = {'one': 5 * 1024**3, 'two': 5 * 1024**3}

    def test_six_hundred_decimal_with_partial_family_growth(self):
        plan = module.quota_plan(10**12, 734_470_000_000, {'one': 0, 'two': 0}, self.previous, self.policy)
        self.assertEqual(plan['quotas'], {'one': 600_000_000_000, 'two': 34_470_000_000})
        self.assertEqual(plan['reserve_bytes'], 100_000_000_000)

    def test_copied_managed_usage_not_double_counted(self):
        plan = module.quota_plan(10**12, 724_470_000_000, {'one': 8_000_000_000, 'two': 2_000_000_000}, self.previous, self.policy)
        self.assertEqual(plan['quotas']['two'], 34_470_000_000)

    def test_existing_secondary_ceiling_preserved(self):
        previous = {'one': 5*1024**3, 'two': 80_000_000_000}
        with self.assertRaises(module.Blocked):
            module.quota_plan(10**12, 750_000_000_000, {'one': 0, 'two': 0}, previous, self.policy)

    def test_minimum_plus_reserve_is_a_real_gate(self):
        with self.assertRaises(module.Blocked):
            module.quota_plan(10**12, 705_000_000_000, {'one': 0, 'two': 0}, self.previous, self.policy)

    def test_rollback_rejected_before_any_mutation_after_commit(self):
        c = module.Controller.__new__(module.Controller)
        c.state = {'committed': True}
        c.stop_readers = Mock()
        with self.assertRaises(module.Blocked):
            c.rollback()
        c.stop_readers.assert_not_called()

    def test_rollback_rejected_as_soon_as_new_store_is_published(self):
        c = module.Controller.__new__(module.Controller)
        c.state = {'committed': False, 'storage_switched': True}
        c.stop_readers = Mock()
        with self.assertRaises(module.Blocked):
            c.rollback()
        c.stop_readers.assert_not_called()

    def test_second_quota_failure_keeps_committed_state(self):
        with tempfile.TemporaryDirectory() as directory:
            compose = Path(directory) / 'compose'; compose.write_bytes(b'candidate')
            c = module.Controller.__new__(module.Controller)
            c.c = {'server_container': 'test', 'service': 'test'}
            c.compose_path = compose
            c.state_dir = Path(directory)
            c.state_path = Path(directory) / 'state.json'
            c.state = {'committed': True, 'candidate_sha256': module.digest(b'candidate'), 'plan': {'quotas': {'one': 600_000_000_000, 'two': 34_000_000_000}}, 'quotas_applied': []}
            c.wait_api = Mock(); c.command = Mock(); c.restart_companions = Mock(); c.ssd_guard = Mock(); c.remote = Mock(); c.compose = Mock()
            c.set_quota = Mock(side_effect=[None, module.Blocked('second quota failed')])
            with self.assertRaises(module.Blocked):
                c.finish_committed()
            self.assertTrue(c.state['committed'])
            self.assertEqual(c.state['quotas_applied'], ['one'])
            self.assertEqual(compose.read_bytes(), b'candidate')

    def test_quota_readback_failure_never_marks_active(self):
        with tempfile.TemporaryDirectory() as directory:
            compose = Path(directory) / 'compose'; compose.write_bytes(b'candidate')
            c = module.Controller.__new__(module.Controller)
            c.c = {'server_container': 'test', 'service': 'test'}; c.compose_path = compose
            c.state_dir = Path(directory); c.state_path = Path(directory) / 'state.json'
            c.state = {'committed': True, 'phase': 'committed', 'candidate_sha256': module.digest(b'candidate'), 'plan': {'quotas': {'one': 600_000_000_000, 'two': 34_000_000_000}}, 'quotas_applied': ['one', 'two']}
            c.wait_api = Mock(); c.command = Mock(); c.ssd_guard = Mock(); c.remote = Mock(); c.compose = Mock()
            c.users = Mock(return_value={'one': {'quotaSizeInBytes': 0}, 'two': {'quotaSizeInBytes': 34_000_000_000}})
            with self.assertRaises(module.Blocked):
                c.finish_committed()
            self.assertEqual(c.state['phase'], 'committed')
            self.assertTrue(c.state['committed'])

if __name__ == '__main__':
    unittest.main()
