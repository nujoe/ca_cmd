import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from pipeline_status import PipelineStatus


class PipelineStatusTests(unittest.TestCase):
    def test_heartbeat_and_observation_lifetimes(self):
        with TemporaryDirectory() as temp:
            folder = Path(temp)
            publisher = PipelineStatus(folder)
            record = dict(observation_id='test-1', signature='a', status='displaying', states=[[[1]]])
            state = dict(current=record, active_id='test-1', camera_live=True, generation=0,
                         people=[], queue={'pending': 1}, printer={'state': 'dispatcher_offline'})
            with patch.object(publisher, 'write', wraps=publisher.write) as writes:
                for tick in range(31):
                    state.update(frame_id=tick, updated_at=tick/10)
                    publisher.publish(state,tick/10)
                self.assertEqual([call.args[0] for call in writes.call_args_list],
                                 ['state.json']+['heartbeat.json']*4)
                state['generation'] = 1
                publisher.publish(state,3.1)
                live = json.loads((folder/'heartbeat.json').read_text(encoding='utf8'))
                self.assertNotIn('current',live)
                self.assertEqual((live['current_id'],live['generation']),('test-1',1))
                self.assertEqual(json.loads((folder/'state.json').read_text(encoding='utf8'))['current'],record)
                state.update(current=dict(record,status='print_ready'),active_id=None)
                publisher.publish(state,3.2)
                self.assertEqual([c.args[0] for c in writes.call_args_list[-2:]],['state.json','heartbeat.json'])
                state.update(current=None,camera_live=False)
                publisher.publish(state,3.3)
                self.assertIsNone(json.loads((folder/'state.json').read_text(encoding='utf8'))['current'])

    def test_failed_publish_is_retried_on_the_next_frame(self):
        with TemporaryDirectory() as temp:
            publisher = PipelineStatus(Path(temp))
            state = dict(current=None, active_id=None, camera_live=False, generation=0,
                         people=[], queue={}, printer={})
            with patch.object(publisher,'write',side_effect=PermissionError):
                with self.assertRaises(PermissionError):
                    publisher.publish(state,0)
            publisher.publish(state,.1)
            self.assertTrue((Path(temp)/'heartbeat.json').is_file())
