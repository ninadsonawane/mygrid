"""Protect the distinction between raw prediction, balance and capability."""
import sys,json,copy,unittest
import tempfile
from unittest.mock import patch
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
from research import snapshot,evaluate

SNAPSHOTS = ROOT / 'data' / 'research'

class EmptyResearchTests(unittest.TestCase):
    def test_missing_data_has_empty_catalog(self):
        from research import datasets
        with tempfile.TemporaryDirectory() as directory, patch('research.DATA', Path(directory)):
            self.assertEqual(datasets(), [])

class ResearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not all((SNAPSHOTS/name).is_file() for name in ('index.json','case300.json','case300x2.json')):
            raise unittest.SkipTest('Restore the optional case300 research snapshots to run these checks.')
        cls.enterClassContext(patch('research.DATA', SNAPSHOTS))
        cls.addClassCleanup(snapshot.cache_clear)
        snapshot.cache_clear()
        cls.raw=json.loads((SNAPSHOTS/'case300x2.json').read_text());cls.view=snapshot('case300x2')

    def test_reference_and_exact_report_reproduction(self):
        m=self.view['models'];self.assertTrue(m['ACOPF']['stats']['feasible'])
        self.assertAlmostEqual(m['V1 frozen']['stats']['max_q'],9376.44905210888,places=6)
        self.assertAlmostEqual(m['V2 frozen']['stats']['max_q'],9231.461,places=2)
        self.assertEqual(m['GENCO frozen']['stats']['qg_violations'],56)
        self.assertEqual(len(m['ACOPF']['buses']),600)
        self.assertEqual(len(m['ACOPF']['generators']),138)

    def test_physical_parallel_circuits_are_retained(self):
        b=self.view['models']['ACOPF']['branches'];self.assertEqual(len(b),824)
        self.assertEqual((b[-1]['f'],b[-1]['t']),(b[-2]['f'],b[-2]['t']))
        self.assertNotEqual(b[-1]['row'],b[-2]['row'])
        self.assertAlmostEqual(b[-1]['qf'],b[-2]['qf'])
        self.assertEqual(sum(x['rate'] is not None for x in b),2)

    def test_q_budget_closes_without_changing_predictions(self):
        before=copy.deepcopy(self.raw['states']['V1 frozen'])
        result=evaluate(self.raw['case'],before,self.raw['labels'])
        self.assertEqual(before,self.raw['states']['V1 frozen'])
        for b in result['buses']:
            self.assertAlmostEqual(b['qg']-b['qd']-b['outgoing_q']-b['shunt_q'],b['q_residual'],places=8)

    def test_generator_limit_violation_is_not_bus_imbalance(self):
        m=self.view['models'];i=self.raw['labels'].index('A:238')
        g=next(g for g in m['GENCO frozen']['generators'] if g['bus_index']==i)
        self.assertGreater(g['q_excess'],200)
        self.assertLess(abs(m['GENCO frozen']['buses'][i]['q_residual']),.1)
        self.assertGreater(abs(m['V1 frozen']['buses'][i]['q_residual']),3900)
        self.assertEqual(m['V1 frozen']['stats']['qg_violations'],0)

    def test_bad_state_and_path_are_rejected(self):
        s=copy.deepcopy(self.raw['states']['V1 frozen']);s['vm']=s['vm'][:-1]
        with self.assertRaises(ValueError):evaluate(self.raw['case'],s,self.raw['labels'])
        with self.assertRaises(KeyError):snapshot('../audit')

    def test_single_copy_is_distinct_and_missing_models_stay_missing(self):
        v=snapshot('case300');self.assertEqual(len(v['models']['ACOPF']['buses']),300)
        self.assertEqual(len(v['models']['ACOPF']['branches']),411)
        self.assertTrue(v['models']['ACOPF']['stats']['feasible'])
        self.assertEqual(set(v['models']),{'ACOPF','V1 frozen'})

if __name__=='__main__':unittest.main()
