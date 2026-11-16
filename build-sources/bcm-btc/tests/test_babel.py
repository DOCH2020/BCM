import importlib.util
import sqlite3
import unittest
from pathlib import Path


class AutomaticAscentTests(unittest.TestCase):
    def test_observer_earns_without_browser_and_keeps_address_scopes(self):
        path=Path(__file__).resolve().parents[1]/'src/dashboard/server.py'
        spec=importlib.util.spec_from_file_location('babel_server',path)
        server=importlib.util.module_from_spec(spec);spec.loader.exec_module(server)
        db=sqlite3.connect(':memory:')
        db.executescript('CREATE TABLE shares(address TEXT,proof REAL,accepted INTEGER); CREATE TABLE babel_records(address TEXT PRIMARY KEY,proof REAL NOT NULL); CREATE TABLE babel_achievements(scope TEXT,level INTEGER,earned_at REAL,proof REAL,network_difficulty REAL,PRIMARY KEY(scope,level));')
        db.executemany('INSERT INTO shares VALUES(?,?,?)',[('A',100,1),('B',1,1),('B',99999999,0)])
        db.executemany('INSERT INTO babel_records VALUES(?,?)',[('A',100),('B',1)])
        server.award_ascent(db,1000,False,10)
        self.assertEqual(db.execute('SELECT count(*) FROM babel_achievements').fetchone()[0],0)
        server.award_ascent(db,1000,True,11)
        levels=lambda address:[r[0] for r in db.execute('SELECT level FROM babel_achievements WHERE scope=? ORDER BY level',(address,))]
        self.assertEqual(levels('A'),list(range(1,8)))
        self.assertEqual(levels('B'),[1])
        self.assertEqual(levels(''),list(range(1,8)))
        server.award_ascent(db,2000,True,12)
        self.assertEqual(levels('A'),list(range(1,8)))
        self.assertEqual(db.execute('SELECT min(earned_at),max(earned_at) FROM babel_achievements').fetchone(),(11,11))
        history=server.ascent_history(db,'A')
        self.assertEqual([entry['level'] for entry in history],list(range(7,0,-1)))
        self.assertTrue(all(entry['observed_at']==11 for entry in history))
        self.assertEqual(len(server.ascent_history(db,'B')),1)
        self.assertEqual(server.ascent_history(db,'unknown'),[])
        db.close()
