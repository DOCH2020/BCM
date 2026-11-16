"""Exercise actual ZMQ notification delivery with a private IPC socket."""
import asyncio
import importlib.util
from pathlib import Path
import tempfile
import unittest

@unittest.skipUnless(importlib.util.find_spec('zmq'),'pyzmq is included in the Linux image')
class TipNotificationTests(unittest.IsolatedAsyncioTestCase):
    async def test_real_notification_closes_gate_and_wakes_refresh(self):
        import zmq
        import zmq.asyncio
        from bcm.btc_solo_runtime import Runtime
        with tempfile.TemporaryDirectory() as folder:
            context=zmq.asyncio.Context()
            publisher=context.socket(zmq.PUB)
            endpoint='ipc://'+str(Path(folder)/'tip.sock')
            publisher.bind(endpoint)
            runtime=Runtime({'state_dir':folder,'ports':{},'fees':{}},lambda *a:None)
            runtime.ready=True;runtime.last_sync_check=100
            task=asyncio.create_task(runtime.watch_tip(endpoint))
            try:
                for _ in range(30):
                    await publisher.send_multipart([b'hashblock',bytes(32),bytes(4)])
                    try:await asyncio.wait_for(runtime.tip_changed.wait(),.1);break
                    except asyncio.TimeoutError:pass
                self.assertTrue(runtime.tip_changed.is_set())
                self.assertFalse(runtime.ready)
                self.assertEqual(runtime.last_sync_check,0)
            finally:
                task.cancel();await asyncio.gather(task,return_exceptions=True)
                publisher.close(linger=0);context.term();runtime.db.close()
