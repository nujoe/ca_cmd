"""Operator service regressions with an isolated queue, spool and memory USB writer."""
from contextlib import closing, ExitStack, nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase, main
from unittest.mock import Mock, patch
from uuid import uuid4

import numpy as np

import operator_services as ops
import windows_usb_row_test as device
import windows_usb_stability as sender
from core import measure, Store
from pi_receiver import Spool
from protocol import encode, feed_packet


class OperatorServiceTests(TestCase):
    def setUp(self):
        stack = self.enterContext(ExitStack())
        root = Path(stack.enter_context(TemporaryDirectory())).resolve()
        self.runtime = root / 'live/.runtime'
        self.db = self.runtime / 'ca_depth_preview_testing/events.sqlite3'
        self.store = Store(self.db)
        self.printer = root / 'printer'
        self.stop = self.runtime / 'stop_usb_stability'
        for obj, attr, value in (
            (ops, 'RUNTIME', self.runtime), (ops, 'LIVE', self.runtime.parent),
            (ops, 'PRINTER', self.printer), (sender, 'ROOT', self.printer),
            (sender, 'STOP', self.stop), (sender, 'STATUS', self.runtime / 'printing.json'),
        ):
            stack.enter_context(patch.object(obj, attr, value))
        self.processes = stack.enter_context(patch.object(ops, 'processes', return_value=[]))
        stack.enter_context(patch.object(ops, 'printer_attached', return_value=True))
        self.printer_handle = stack.enter_context(patch.object(sender, 'open_printer', side_effect=lambda: nullcontext('MOCK')))
        self.spool = Spool(self.printer / 'usb_test.sqlite3')
        self.spool.set_position(100)

    def add(self, ident, status='print_ready'):
        rgb = np.full((3, 3, 3), 120, np.uint8)
        self.store.accept(dict(observation_id=ident, source='TD camera', stable_seconds=4.5,
                               **measure(rgb, np.ones((3, 3), bool))))
        self.store.transition(ident, 'queued', 'displaying')
        self.store.transition(ident, 'displaying', 'print_ready')
        if status != 'print_ready':
            self.store.transition(ident, 'print_ready', status)

    def test_session_path_excludes_unrelated_db(self):
        self.assertEqual(ops.session_db(self.db), self.db)
        other = self.runtime.parent / 'data/events.sqlite3'
        Store(other)
        with self.assertRaisesRegex(ValueError, 'session'):
            ops.session_db(other)

    def test_resume_skips_archived_transferred_and_legacy_floor(self):
        self.add('prior-floor')
        self.add('cancelled', 'archived_preview')
        self.add('past', 'print_transferred')
        self.add('new')
        self.add('next')
        sends = []
        def write(_, data):
            sends.append(data)
            self.stop.touch()  # request inside write: finish this row and record its receipt
        with patch.object(sender, 'ready'), patch.object(sender, 'write_row', side_effect=write):
            sender.monitor(self.db, 1)
        self.assertEqual(len(sends), 1)
        self.assertEqual(self.store.get('new')['status'], 'print_transferred')
        self.assertEqual(self.store.get('next')['status'], 'print_ready')
        for ident in ('prior-floor', 'cancelled', 'past', 'next'):
            self.assertEqual(self.spool.status(ident)['state'], 'missing')
        # Model a crash between the durable USB receipt and the event transition.
        with closing(self.store.connect()) as con, con:
            con.execute("UPDATE events SET status='print_ready' WHERE id='new'")
        self.stop.unlink()
        with patch.object(sender, 'ready'), patch.object(sender, 'write_row', side_effect=write):
            sender.monitor(self.db, 1)
        self.assertEqual(self.store.get('new')['status'], 'print_transferred')
        self.assertEqual(self.store.get('next')['status'], 'print_transferred')
        self.assertEqual(len(sends), 2)

    def test_unknown_position_and_unresolved_prevent_test_row(self):
        with self.assertRaisesRegex(ValueError, 'confirmation'):
            ops.manual('test-row', False, str(uuid4()))
        self.spool.set_position(None)
        with self.assertRaisesRegex(RuntimeError, 'Unknown paper position'):
            ops.manual('test-row', True, str(uuid4()))
        self.spool.submit(feed_packet('partial', 4))
        with self.assertRaisesRegex(RuntimeError, 'Unresolved'):
            ops.manual('align', True, str(uuid4()))
        self.printer_handle.assert_not_called()
        self.assertEqual(ops.usb_status(self.db)['unresolved'], 1)
        self.assertFalse(ops.usb_status(self.db)['boundary'])

    def test_manual_output_uses_one_row_current_position_and_deduplicates(self):
        key = str(uuid4())
        with patch.object(device, 'write_row') as write:
            receipt = ops.manual('test-row', True, key)
            self.assertEqual(ops.manual('test-row', True, key), receipt)
            expected, end = encode(ops.test_packet(receipt['id']), 100)
            write.assert_called_once_with('MOCK', expected)
            self.assertEqual(self.spool.position(), end)
        self.assertEqual(self.store.snapshot()['count'], 0)
        with patch.object(device, 'write_row') as write:
            request = str(uuid4())
            first = ops.manual('align', True, request)
            self.assertEqual(ops.manual('align', True, request), first)
            self.assertEqual(self.spool.position(), 0)
            self.assertEqual(write.call_count, 1)

    def test_partial_manual_write_requires_review_and_cannot_be_retried(self):
        key = str(uuid4())
        with patch.object(device, 'write_row', side_effect=OSError('mock partial USB write')) as write:
            with self.assertRaisesRegex(RuntimeError, 'needs_review'):
                ops.manual('test-row', True, key)
            with self.assertRaisesRegex(RuntimeError, 'Unresolved'):
                ops.manual('test-row', True, key)
            self.assertEqual(write.call_count, 1)
        self.assertIsNone(self.spool.position())
        self.assertEqual(self.spool.status('operator-test-row:' + key)['state'], 'needs_review')

    def test_idle_stop_sets_interlock_and_start_failure_restores_it(self):
        ops.stop_usb(self.db)
        self.assertTrue(self.stop.exists())
        with patch.object(ops, 'launch', side_effect=OSError('mock unavailable')):
            with self.assertRaisesRegex(OSError, 'unavailable'):
                ops.ensure_usb(self.db)
        self.assertTrue(self.stop.exists())

    def test_save_legacy_cursor_when_stopping_and_reset_to_zero(self):
        self.add('first')
        proc = Mock()
        self.processes.return_value = [(proc, ['worker', '--test-db', str(self.db), '--after', '12'])]
        def ready_after_stop():
            self.assertTrue(self.stop.exists())
            return dict(boundary=True)
        with patch.object(ops.psutil, 'wait_procs', return_value=([proc], [])) as wait:
            with patch.object(ops, 'usb_status', side_effect=lambda db:ready_after_stop()) as status:
                with patch.object(ops, 'pi_status', side_effect=lambda db:ready_after_stop()):
                    result = ops.run('stop', self.db)
        self.assertTrue(result['ok'])
        self.assertTrue(result['was_running'])
        self.processes.assert_called_once_with(ops.SENDER)
        wait.assert_called_once_with([proc], timeout=190)
        status.assert_called_once_with(self.db)
        self.assertTrue(self.stop.exists())
        self.assertEqual(ops.resume_floor(self.db), 12)
        self.assertEqual(ops.resume_floor(self.db, reset=True), 0)

    def test_old_floor_does_not_skip_first_arrival_after_committed_reset(self):
        from operator_queue import reset_database
        cursor = self.db.parent / 'operator_usb_cursor.json'
        self.add('old', 'archived_preview')
        # An existing pre-panel cursor belongs only to the legacy DB.
        ops.write_json(cursor, {'after': 17})
        self.assertEqual(ops.resume_floor(self.db), 17)
        self.assertEqual(ops.read_json(cursor), {'after': 17, 'epoch': ''})
        ops.write_json(cursor, {'after': 17})
        for previous, arrival in (('old', 'new-1'), ('new-1', 'new-2')):
            reset = reset_database(self.db, backup_path=self.db.parent / (previous + '.sqlite3'))
            self.add(arrival)
            self.assertEqual(ops.resume_floor(self.db), 0)
            self.assertEqual(ops.read_json(cursor), {'after': 0, 'epoch': reset['epoch']})
            # A real sender's explicit floor is retained within this new epoch.
            ops.resume_floor(self.db, sender_after=6)
            self.assertEqual(ops.resume_floor(self.db), 6)
            self.store.transition(arrival, 'print_ready', 'archived_preview')

    def test_reusing_live_sender_and_renderer_does_not_launch_duplicates(self):
        previous = dict(running=True, matches_db=True, stopping=False, after=5, state='usb_test_waiting', attached=True)
        with patch.object(ops, 'usb_status', return_value=previous), patch.object(ops, 'launch') as launch:
            ops.ensure_usb(self.db)
            launch.assert_not_called()
        with patch.object(ops, 'pi_status', return_value=dict(healthy=True, matches_db=True)):
            with patch.object(ops, 'launch') as launch:
                ops.ensure_pi(self.db)
                launch.assert_not_called()

    def test_foreign_port_and_other_queue_are_never_replaced(self):
        with patch.object(ops, 'pi_status', return_value=dict(healthy=False, occupied=True, pid=None)):
            with self.assertRaisesRegex(RuntimeError, 'already in use'):
                ops.ensure_pi(self.db)
        self.processes.return_value = [(Mock(), ['python', '--test-db', str(self.db.parent / 'other.sqlite3')])]
        with self.assertRaisesRegex(RuntimeError, 'another queue'):
            ops.stop_usb(self.db)
        self.assertFalse(self.stop.exists())

    def test_stop_without_sender_preserves_unresolved_receipt_and_reports_previous_state(self):
        self.spool.submit(feed_packet('check-this', 2))
        with patch.object(ops, 'pi_status', return_value={}):
            result = ops.run('stop', self.db)
        self.assertTrue(self.stop.exists())
        self.assertFalse(result['ok'])
        self.assertFalse(result['was_running'])
        self.assertFalse(result['usb']['boundary'])
        self.assertEqual(result['usb']['unresolved'], 1)
        self.printer_handle.assert_not_called()

    def test_print_lock_can_be_observed_without_claiming_it(self):
        self.assertFalse(ops.writer_busy())
        with device.single_writer(self.printer / 'row-test.lock'):
            self.assertTrue(ops.writer_busy())
        self.assertFalse(ops.writer_busy())

    def test_pi_connection_is_an_established_peer_on_selected_display_process(self):
        args = ['python.exe', str(ops.DISPLAY), '--display-only', '--port', str(ops.PORT), '--history-db', str(self.db)]
        self.processes.return_value = [(SimpleNamespace(pid=41), args)]
        local = SimpleNamespace(port=ops.PORT)
        listener = SimpleNamespace(pid=41, status='LISTEN', laddr=local, raddr=())
        pi_socket = SimpleNamespace(pid=41, status='ESTABLISHED', laddr=local, raddr=SimpleNamespace(ip=ops.PI_IP))
        wrong_owner = SimpleNamespace(pid=42, status='ESTABLISHED', laddr=local, raddr=SimpleNamespace(ip=ops.PI_IP))
        response = Mock(status=200)
        response.read.return_value = b'{"service":"ca-pi-display","ok":true}'
        with patch.object(ops, 'HTTPConnection') as http, patch.object(ops.psutil, 'net_connections') as sockets:
            http.return_value.getresponse.return_value = response
            sockets.return_value = [listener, wrong_owner]
            status = ops.pi_status(self.db)
            self.assertTrue(status['healthy'])
            self.assertFalse(status['connected'])
            sockets.return_value = [listener, pi_socket]
            self.assertTrue(ops.pi_status(self.db)['connected'])
            self.assertFalse(ops.pi_status(self.db.with_name('other.sqlite3'))['connected'])
            response.status = 503
            self.assertFalse(ops.pi_status(self.db)['connected'])


if __name__ == '__main__':
    main()
