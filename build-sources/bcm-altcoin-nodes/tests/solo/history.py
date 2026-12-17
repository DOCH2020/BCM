"""Regression check for the mining dashboard's persistent counters and candidates."""

import json
from pathlib import Path
import tempfile
import unittest

from solo_status import SoloStatus


class HistoryTest(unittest.TestCase):
    def test_restart_retains_shares_and_assigned_work(self):
        with tempfile.TemporaryDirectory() as directory:
            history = Path(directory) / "solo-history.sqlite"
            status = Path(directory) / "solo-status.json"
            first = SoloStatus("public-test-address", 3393, "CHC Stratum", 4_000, history)
            first.share("rig-a", True, 2**75)
            first.share("rig-a", False)
            first.candidate(3, "a" * 64, None)
            first.candidate(3, "a" * 64, True)
            first.write(status, ready=True, workers=["rig-a"], network_work=2**80)
            first.db.close()

            second = SoloStatus("public-test-address", 3393, "CHC Stratum", 8_000, history)
            second.share("rig-b", True, 2**65)
            second.write(status, ready=True, workers=["rig-b"], network_work=2**80)
            result = json.loads(status.read_text(encoding="utf-8"))
            second.db.close()
            self.assertEqual(result["accepted"], 2)
            self.assertEqual(result["rejected"], 1)
            self.assertEqual(result["best_share"], 2**75)
            self.assertEqual(result["candidates"], [[3, "a" * 64, True]])
            self.assertEqual(result["workers"], ["rig-b"])
            self.assertAlmostEqual(result["hashrate"], 12_000 / 900)


if __name__ == "__main__":
    unittest.main()
