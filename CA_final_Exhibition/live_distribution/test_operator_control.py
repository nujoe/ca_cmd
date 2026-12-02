"""Exercise the TD callback sequence against local temporary event and receipt databases."""
from collections import deque
from contextlib import closing
import importlib.util
import json
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from core import Store
import operator_admin
import operator_settings
from pi_receiver import Spool
from protocol import bitmap_packet, digest


class Parameters:
    def __init__(self, **values):
        self.__dict__.update(values)

    def __getattribute__(self, name):
        value = object.__getattribute__(self, name)
        return value if name.startswith('_') else SimpleNamespace(eval=lambda: value)


class OperatorControlTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name).resolve()
        self.live = root / 'live_distribution'
        operator_settings.update(self.live, session='ca_depth_preview_fixture')
        self.db = operator_settings.database(self.live)
        self.store = Store(self.db)
        self.spool = Spool(root / 'printer' / 'usb.sqlite3')
        self.spool.set_position(0)
        spec = importlib.util.spec_from_file_location(
            'fixture_control', Path(__file__).with_name('operator_control.py'))
        self.c = importlib.util.module_from_spec(spec)
        self.c.project = SimpleNamespace(folder=str(root / 'TouchDesigner'))
        spec.loader.exec_module(self.c)
        self.addCleanup(self.c.sys.path.remove, str(self.live))
        self.ca = Mock(par=Parameters(Runrgbca=True))
        self.seg = Mock(par=Parameters(Enable=True, Collect=True))
        self.engine = Mock(active=None, last_event=None)
        self.engine.paths.return_value = (self.db, self.db)
        self.ca.op.return_value = Mock(text='operator_queue_hold', module=self.engine)
        self.input = SimpleNamespace(last_good=1, was_enabled=True)
        self.seg.op.return_value.module = self.input
        self.visual = Mock()
        self.pi = Mock()
        self.c.op = {'/project1/segmentation': self.seg,
                     '/project1/glyph_grid_system': self.ca,
                     '/project1/final_pipeline': self.visual,
                     '/project1/pi_glyph_display': self.pi,
                     '/project1/pi_glyph_display/display_runtime': self.pi.op('display_runtime')}.get
        self.notes = []
        self.c.note = self.notes.append
        self.pending = deque()
        self.c.later = lambda name, milliseconds=350: self.pending.append(name)
        self.calls = []
        self.running = True
        self.usb_state = 'usb_test_waiting'
        self.unresolved = 0
        self.failure = None
        self.now = 100.0
        self.c.time = SimpleNamespace(monotonic=lambda: self.now)
        self.c.begin = self.submit_helper

    def submit_helper(self, script, action, callback, extra=()):
        self.assertIsNone(self.c.job)
        self.calls.append((action, list(extra)))
        try:
            if self.failure and self.failure[0] == action:
                raise RuntimeError(self.failure[1])
            if script == 'operator_admin.py':
                current = extra[extra.index('--current')+1] if '--current' in extra else None
                with patch.object(operator_admin, 'ROOT', self.live):
                    result = operator_admin.execute(action, self.db, current)
            else:
                self.assertEqual(script, 'operator_services.py')
                was_running = self.running
                if action == 'stop':
                    if self.unresolved:
                        raise RuntimeError('USB has an unresolved transfer')
                    self.running = False
                    (self.live / '.runtime/stop_usb_stability').touch()
                elif action == 'print-start':
                    self.running = True
                    (self.live / '.runtime/stop_usb_stability').unlink(missing_ok=True)
                else:
                    self.assertEqual(action, 'status')
                usb = dict(running=self.running, matches_db=self.running,
                           unresolved=self.unresolved, state=self.usb_state,
                           boundary=not self.running and not self.unresolved,
                           writer_busy=self.running, position=0, after=0, attached=True)
                result = dict(usb=usb, pi=dict(connected=True, matches_db=True, url='fixture'))
                if action == 'stop':
                    result['was_running'] = was_running
            result['ok'] = True
        except (OSError, ValueError, RuntimeError, sqlite3.Error) as exc:
            result = dict(ok=False, message=str(exc))
        result_path = self.db.parent / f'result-{len(self.calls)}.json'
        result_path.write_text(json.dumps(result), encoding='utf8')
        child = SimpleNamespace(poll=lambda: 0, returncode=0)
        self.c.job = (child, result_path, callback)
        self.c.later('poll')

    def step(self):
        self.input.last_good += 1
        self.now += .4
        getattr(self.c, self.pending.popleft())()

    def advance(self, until=None):
        for _ in range(40):
            if until is not None and until():
                return
            if not self.pending:
                self.assertIsNone(until, self.notes)
                return
            self.step()
        self.fail(f'Unexpected callback loop {list(self.pending)}: {self.notes}')

    def add(self, ident, status):
        record = dict(observation_id=ident, pixels=1, channel_sums=[0,64,128], r_hist=[1]+[0]*255)
        self.assertTrue(self.store.accept(record))
        with closing(self.store.connect()) as db, db:
            db.execute('UPDATE events SET status=? WHERE id=?', (status, ident))
            return db.execute('SELECT rowid FROM events WHERE id=?', (ident,)).fetchone()[0]

    def confirm(self, action):
        self.c.action(action)
        self.assertFalse(self.calls)
        self.c.action(action)
        self.c.action(action)
        self.assertEqual(self.calls, [('stop', [])])
        self.assertFalse(self.seg.par.Collect.eval())

    def names(self):
        return [name for name, args in self.calls]

    def test_resume_collection_with_live_camera_leaves_printer_and_events_alone(self):
        self.seg.par.Inputsource = 'camera'
        self.seg.par.Collect = False
        self.ca.par.Runrgbca = False
        self.input.last_good = self.now
        self.seg.op('collection_status').text = 'PAUSED'
        self.running = False
        self.add('existing', 'print_ready')
        self.c.action('resume-collection')
        self.assertTrue(self.seg.par.Collect.eval())
        self.assertTrue(self.ca.par.Runrgbca.eval())
        self.assertEqual(self.store.get('existing')['status'], 'print_ready')
        self.assertEqual(self.names(), [])
        self.assertFalse(self.running)

    def test_resume_collection_waits_for_a_fresh_camera_frame(self):
        self.seg.par.Inputsource = 'camera'
        self.seg.par.Collect = False
        self.input.last_good = self.now - 10
        self.c.action('resume-collection')
        self.assertFalse(self.seg.par.Collect.eval())
        self.assertEqual(self.names(), [])
        self.assertIn('프레임', self.notes[-1])

    def test_camera_preview_uses_webcam_without_registering_or_starting_services(self):
        self.seg.par.Inputsource = 'external'
        self.seg.par.Enable = False
        self.c.same_queue = Mock(side_effect=AssertionError('preview must not need a queue'))
        for enabled in (True, False, True):
            self.c.action('camera-power')
            self.assertEqual(self.seg.par.Enable.eval(), enabled)
            self.assertEqual(self.seg.par.Inputsource.eval(), 'camera')
            self.assertFalse(self.seg.par.Collect.eval())
        self.assertEqual(len(self.pending),1)
        self.step()  # The last frame still belongs to the previous camera run.
        self.assertNotIn('수신 확인',self.notes[-1])
        self.input.last_good=self.now
        self.step()
        self.assertIn('프레임 수신 확인',self.notes[-1])
        self.assertIn('관객 접수 꺼짐',self.notes[-1])
        self.assertFalse(self.calls)
        self.assertFalse(self.pending)

    def test_camera_preview_timeout_reports_input_status(self):
        self.seg.par.Enable=False
        self.seg.op.return_value.text='Waiting for TD camera frame'
        self.c.action('camera-power')
        self.now+=36
        self.assertTrue(self.pending)
        self.step()
        self.assertIn('Waiting for TD camera frame',self.notes[-1])
        self.assertFalse(self.pending)
        self.assertFalse(self.calls)

    def test_preview_callback_does_not_overwrite_manual_camera_off(self):
        self.seg.par.Enable=False
        self.c.action('camera-power')
        self.c.action('camera-power')
        previous=list(self.notes)
        self.advance()
        self.assertEqual(self.notes,previous)

    def test_camera_toggle_resumes_collection_only_if_it_was_running(self):
        self.seg.par.Inputsource = 'camera'
        self.c.action('camera-power')
        self.assertFalse(self.seg.par.Enable.eval())
        self.assertFalse(self.seg.par.Collect.eval())
        self.c.action('camera-power')
        self.assertTrue(self.seg.par.Enable.eval())
        self.assertTrue(self.seg.par.Collect.eval())
        self.c.action('camera-power')
        self.ca.par.Runrgbca = False
        self.c.action('camera-power')
        self.assertFalse(self.seg.par.Collect.eval())
        self.assertFalse(self.ca.par.Runrgbca.eval())
        self.assertFalse(self.calls)

    def test_cold_start_collects_only_after_live_frame_and_preserves_existing_run(self):
        self.seg.par.Enable=False
        self.input.last_good=0
        window=Mock(isOpen=False)
        previous=self.c.op
        self.c.op=lambda name: window if name=='/perform' else previous(name)
        self.c.show_status=Mock()
        result={'ok':True}
        self.c.start_done(result)
        window.par.winopen.pulse.assert_called_once()
        self.assertFalse(self.seg.par.Collect.eval())
        self.assertEqual(list(self.pending),['check_start'])
        self.input.last_good=self.now
        getattr(self.c,self.pending.popleft())()
        self.assertTrue(self.seg.par.Collect.eval())
        self.c.show_status.assert_called_once_with(result)
        window.isOpen=True
        self.c.start_done(result)
        self.assertIsNone(self.c.startup)
        window.par.winopen.pulse.assert_called_once()

    def test_new_waits_for_transfer_then_archives_resets_and_resumes(self):
        self.add('completed', 'print_ready')
        self.add('current', 'displaying')
        self.add('waiting', 'queued')
        self.engine.active = self.store.get('current')
        self.confirm('new')
        self.advance(lambda: 'wait_receipt' in self.pending)
        self.assertEqual(self.names(), ['stop', 'clear', 'print-start'])
        self.assertEqual(self.store.get('completed')['status'], 'archived_preview')
        self.assertIsNone(self.store.get('waiting'))
        self.assertEqual(self.store.get('current')['status'], 'displaying')
        self.store.transition('current', 'displaying', 'print_ready')
        packet = bitmap_packet('current', bytes([0]), 1, 1)
        self.spool.submit(packet)
        self.step()
        self.assertNotIn('new', self.names())
        self.assertFalse(self.seg.par.Collect.eval())
        writer = Mock()
        self.spool.process(writer)
        writer.assert_called_once()
        receipt = self.spool.status('current')
        self.assertEqual((receipt['state'], receipt['hash']), ('transferred', digest(packet)))
        self.store.transition('current', 'print_ready', 'print_transferred')
        self.advance()
        self.assertEqual(self.names(), ['stop', 'clear', 'print-start', 'stop', 'new', 'print-start'])
        self.assertIn('--reset-cursor', self.calls[-1][1])
        self.assertTrue(self.seg.par.Collect.eval())
        with closing(self.store.connect()) as db:
            epoch, = db.execute("SELECT value FROM operator_meta WHERE name='epoch'").fetchone()
        self.pi.store.assert_called_once_with('operator_history_epoch', epoch)
        self.assertEqual(self.add('new-visitor', 'queued'), 1)
        backup, = (self.db.parent / 'archives').glob('*.sqlite3')
        with closing(sqlite3.connect(backup)) as db:
            self.assertEqual(db.execute('SELECT id,status FROM events ORDER BY rowid').fetchall(),
                             [('completed','archived_preview'), ('current','print_transferred')])
            self.assertEqual(db.execute('SELECT number,id FROM operator_skipped').fetchall(), [(3,'waiting')])
        self.assertEqual(self.spool.status('current'), receipt)

    def test_clear_with_stopped_printer_preserves_history_and_numbering(self):
        self.running = False
        self.add('past', 'print_transferred')
        self.add('waiting', 'queued')
        self.confirm('clear')
        self.advance()
        self.assertEqual(self.names(), ['stop', 'clear'])
        self.assertFalse(self.running)
        self.assertEqual(self.store.get('past')['status'], 'print_transferred')
        self.assertEqual(self.add('next', 'queued'), 3)
        self.assertFalse((self.db.parent / 'archives').exists())

    def test_preview_uses_stored_completed_glyph_with_legacy_optional_fields(self):
        from PIL import Image
        from print_preview import render_form_row
        from protocol import FORM95_WIDTH

        number = self.add('archived', 'archived_preview')
        self.add('unshown', 'queued')
        record = self.store.get('archived')
        for field in ('seed_number', 'g_hist', 'b_hist'):
            self.assertNotIn(field, record)
        with patch.object(operator_admin, 'ROOT', self.live):
            preview = operator_admin.execute('preview', self.db)
        self.assertEqual(preview['number'], number)
        with Image.open(preview['path']) as image:
            expected = render_form_row(record, number, FORM95_WIDTH)
            self.assertEqual(image.size, expected.size)
            self.assertEqual(image.tobytes(), expected.tobytes())
        self.assertEqual(self.store.get('archived')['status'], 'archived_preview')
        self.assertEqual(self.store.get('unshown')['status'], 'queued')
        self.assertEqual(self.spool.status()['jobs'], [])

    def test_current_final_frame_survives_missing_receipt_and_timeout(self):
        self.add('just-drawn', 'print_ready')
        self.engine.last_event = self.store.get('just-drawn')
        self.confirm('new')
        self.advance(lambda: 'wait_receipt' in self.pending)
        self.assertEqual(self.store.get('just-drawn')['status'], 'print_ready')
        self.now += 500
        self.advance()
        self.assertNotIn('new', self.names())
        self.assertEqual(self.store.get('just-drawn')['status'], 'print_ready')
        self.assertFalse((self.db.parent / 'archives').exists())

    def test_uncertain_sender_at_stop_prevents_any_database_change(self):
        self.add('waiting', 'queued')
        self.unresolved = 1
        self.usb_state = 'usb_test_sending'
        self.confirm('new')
        self.advance()
        self.assertEqual(self.names(), ['stop'])
        self.assertEqual(self.store.get('waiting')['status'], 'queued')
        self.assertIsNone(self.c.session_change)

    def test_paused_printer_with_unfinished_current_keeps_waiting_queue(self):
        self.running = False
        self.add('current', 'displaying')
        self.add('waiting', 'queued')
        self.confirm('new')
        self.advance()
        self.assertEqual(self.names(), ['stop'])
        self.assertEqual(self.store.get('waiting')['status'], 'queued')
        self.assertEqual(self.store.get('current')['status'], 'displaying')
        self.assertFalse(self.running)

    def test_sender_restart_failure_does_not_advance_or_reset_current(self):
        self.add('current', 'displaying')
        self.engine.active = self.store.get('current')
        self.failure = ('print-start', 'USB disconnected')
        self.confirm('new')
        self.advance()
        self.assertEqual(self.names(), ['stop', 'clear', 'print-start'])
        self.assertEqual(self.store.get('current')['status'], 'displaying')
        self.assertFalse((self.db.parent / 'archives').exists())
        self.assertIsNone(self.c.session_change)

    def test_reset_committed_then_resume_failure_keeps_capture_paused_and_identifies_backup(self):
        self.add('old', 'print_transferred')
        self.failure = ('print-start', 'USB disconnected')
        self.confirm('new')
        self.advance()
        self.assertEqual(self.names(), ['stop', 'clear', 'stop', 'new', 'print-start'])
        self.assertEqual(self.store.snapshot()['count'], 0)
        self.assertFalse(self.seg.par.Collect.eval())
        backup, = (self.db.parent / 'archives').glob('*.sqlite3')
        self.assertIn(backup.name, self.notes[-1])
        self.assertIn('USB disconnected', self.notes[-1])
        with closing(sqlite3.connect(backup)) as db:
            self.assertEqual(db.execute('SELECT id FROM events').fetchall(), [('old',)])

    def test_expired_and_cross_action_clicks_cannot_confirm(self):
        self.c.action('new')
        self.c.action('clear')
        self.c.action('new')
        self.now += 16
        self.c.action('new')
        self.assertFalse(self.calls)
        self.assertTrue(self.seg.par.Collect.eval())

    def test_held_ca_recovers_persisted_displaying_without_claiming_queued(self):
        self.add('still-waiting', 'queued')
        self.add('already-on-screen', 'displaying')
        spec = importlib.util.spec_from_file_location('fixture_ca', Path(__file__).with_name('td_ca.py'))
        ca = importlib.util.module_from_spec(spec)
        ca.project = self.c.project
        spec.loader.exec_module(ca)
        host = Mock(par=Parameters(Runrgbca=True, Glyphseconds=5))
        host.fetch.return_value = True
        ca.parent = lambda: host
        ca.op = lambda path: self.visual
        ca.store = self.store
        ca.upload = Mock()
        ca.onFrameStart(1)
        self.assertEqual(ca.active['observation_id'], 'already-on-screen')
        self.assertEqual(self.store.get('still-waiting')['status'], 'queued')
        self.store.transition('already-on-screen', 'displaying', 'print_ready')
        ca.active = None
        ca.last_poll = 0
        ca.onFrameStart(2)
        self.assertIsNone(ca.active)
        self.assertEqual(self.store.get('still-waiting')['status'], 'queued')


if __name__ == '__main__':
    unittest.main()
