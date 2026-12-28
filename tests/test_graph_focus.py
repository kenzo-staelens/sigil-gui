"""Run with:  python3 -B -m unittest tests.test_graph_focus"""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sigil_ui.analysis.graph import build_graph, focus_graph  # noqa: E402


def summaries(**depends):
    return [{'name': name, 'depends': deps} for name, deps in depends.items()]


class FocusGraphTest(unittest.TestCase):
    def test_transitive_dependencies_and_dependants(self):
        # a -> b -> c (a depends on b, b on c); d -> a; e is unrelated
        graph = build_graph(summaries(a=['b'], b=['c'], c=[], d=['a'], e=[]))
        focus = focus_graph(graph, 'b')
        self.assertEqual(sorted(s['name'] for s in focus['nodes']), ['a', 'b', 'c', 'd'])
        self.assertEqual(sorted((e['from'], e['to']) for e in focus['edges']), [('a', 'b'), ('b', 'c'), ('d', 'a')])

    def test_isolated_node(self):
        graph = build_graph(summaries(x=[], y=['z'], z=[]))
        focus = focus_graph(graph, 'x')
        self.assertEqual([s['name'] for s in focus['nodes']], ['x'])
        self.assertEqual(focus['edges'], [])
        self.assertEqual(focus['missing'], [])
        self.assertIsNone(focus['cycle'])

    def test_missing_ghost_kept_only_in_subset(self):
        graph = build_graph(summaries(a=['ghost'], b=['other_ghost'], other_ghost=[]))
        self.assertEqual(focus_graph(graph, 'a')['missing'], ['ghost'])
        self.assertEqual(focus_graph(graph, 'other_ghost')['missing'], [])

    def test_cycle_kept_when_member_in_subset(self):
        graph = build_graph(summaries(a=['b'], b=['a'], c=[]))
        self.assertIsNotNone(graph['cycle'])
        self.assertEqual(focus_graph(graph, 'a')['cycle'], graph['cycle'])

    def test_cycle_dropped_when_no_member_in_subset(self):
        graph = build_graph(summaries(a=['b'], b=['a'], c=[]))
        self.assertIsNone(focus_graph(graph, 'c')['cycle'])

    def test_unknown_name_is_none(self):
        graph = build_graph(summaries(a=[]))
        self.assertIsNone(focus_graph(graph, 'nope'))

    def test_total_and_focus_keys(self):
        graph = build_graph(summaries(a=['ghost'], b=[], c=[]))
        self.assertEqual(graph['total'], 3)
        focus = focus_graph(graph, 'a')
        self.assertEqual(focus['total'], 3)
        self.assertEqual(focus['focus'], 'a')


if __name__ == '__main__':
    unittest.main()
