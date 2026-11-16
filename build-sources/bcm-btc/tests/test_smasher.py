import importlib.util
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
SRC = Path(__file__).resolve().parents[1] / 'src'
sys.path.insert(0, str(SRC/'runtime'))

class SmasherTests(unittest.TestCase):
    def test_verified_block_resets_persists_and_preserves_history(self):
        spec = importlib.util.spec_from_file_location('smasher_dashboard', SRC/'dashboard/server.py')
        app = importlib.util.module_from_spec(spec); spec.loader.exec_module(app)
        with tempfile.TemporaryDirectory() as folder:
            app.TELEMETRY = Path(folder)
            now = time.time()
            db = app.database()
            db.execute('INSERT INTO shares(ts,address,name,accepted,difficulty,proof) VALUES(?,?,?,?,?,?)', (now-1,'OwnerAddress12345','OwnerAddress12345.Rig',1,1000,42e6))
            db.commit(); db.close()
            app.CACHE = dict(generated_at=now,pool_fresh=True,candidates=[],candidate_history_complete=True)
            self.assertEqual(app.snapshot()['block_smasher']['best_proof'],42e6)
            candidate = dict(hash='block-one',height=100,ts=now-2,verified_active=False,address='OwnerAddress12345')
            app.CACHE['candidates'] = [candidate]
            self.assertEqual(app.snapshot()['block_smasher']['best_proof'],42e6)
            candidate['verified_active'] = True
            with patch.object(app.time, 'time', return_value=now+1): first = app.snapshot()
            self.assertEqual(first['block_smasher']['best_proof'],0)
            self.assertEqual(first['record_share']['proof_difficulty'],42e6)
            self.assertEqual(first['windows']['900']['accepted'],1)
            db=app.database(); db.execute('INSERT INTO shares(ts,address,name,accepted,difficulty,proof) VALUES(?,?,?,?,?,?)',(now+2,'OwnerAddress12345','OwnerAddress12345.Rig',1,1000,2e6));db.commit();db.close()
            with patch.object(app.time,'time',return_value=now+3): next_ = app.snapshot('OwnerAddress12345')
            self.assertEqual(next_['block_smasher']['best_proof'],2e6)
            self.assertEqual(next_['block_smasher']['reset_at'],first['block_smasher']['reset_at'])
            spec2=importlib.util.spec_from_file_location('smasher_restarted',SRC/'dashboard/server.py'); restarted=importlib.util.module_from_spec(spec2);spec2.loader.exec_module(restarted);restarted.TELEMETRY=Path(folder);restarted.CACHE=app.CACHE
            with patch.object(restarted.time,'time',return_value=now+4): after_restart=restarted.snapshot()
            self.assertEqual(after_restart['block_smasher']['best_proof'],2e6)
            app.CACHE['candidates'].append(dict(candidate,hash='block-two',height=101,ts=now+2))
            with patch.object(app.time,'time',return_value=now+5): second=app.snapshot()
            self.assertEqual(second['block_smasher']['best_proof'],0)
            self.assertNotEqual(second['block_smasher']['cycle'],first['block_smasher']['cycle'])
            self.assertEqual(second['windows']['900']['accepted'],2)

if __name__=='__main__': unittest.main()
