"""Store-level races: concurrent self-deletes of admins, team delete vs owner move, avatar cleanup on delete.
Outcomes vary run to run; only the invariants are asserted. Run with:  python3 -B -m unittest discover -s tests -p test_concurrency.py
"""

import sys
import tempfile
import threading
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from sigil_ui.auth.models import SigilMeta  # noqa: E402
from sigil_ui.auth.store import AuthStore  # noqa: E402
from sigil_ui.errors import AppError  # noqa: E402

ROUNDS = 50
PNG = b'\x89PNG\r\n\x1a\nfake'


def race(*calls):
    """Runs each call in its own thread, all released together. Returns the exceptions raised."""
    barrier = threading.Barrier(len(calls))
    errors = []

    def run(call):
        barrier.wait()
        try:
            call()
        except Exception as e:  # judged by the caller
            errors.append(e)

    threads = [threading.Thread(target=run, args=(c,)) for c in calls]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    return errors


class ConcurrencyTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.store = AuthStore(Path(tmp.name) / '.auth.sqlite')

    def enabled_admins(self):
        return {u.name for u in self.store.users() if u.role == 'admin' and not u.disabled}

    def test_two_admins_self_delete_keeps_one_admin(self):
        for i in range(ROUNDS):
            a, b = f'ann{i}', f'ben{i}'  # names are retired on delete, so each round gets its own
            self.store.add_user(a, 'x', 'admin')
            self.store.add_user(b, 'x', 'admin')
            self.store.set_avatar(a, PNG)
            self.store.set_avatar(b, PNG)
            errors = race(lambda: self.store.delete_user(a, keep_an_admin=True),
                          lambda: self.store.delete_user(b, keep_an_admin=True))
            # invariant: never zero enabled admins; at most one loser, refused with a 409
            self.assertTrue(all(isinstance(e, AppError) and e.status == 409 for e in errors), (i, errors))
            self.assertLessEqual(len(errors), 1)
            self.assertGreaterEqual(len(self.enabled_admins()), 1, f'round {i}: no admin left')
            # invariant: a deleted account takes its avatar with it, in the same transaction
            for name in (a, b):
                if self.store.user(name) is None:
                    self.assertIsNone(self.store.avatar(name), f'round {i}: avatar of {name} survived')
                else:
                    self.assertEqual(self.store.avatar(name), PNG)

    def test_team_delete_vs_owner_move_leaves_no_dangling_owner(self):
        self.store.add_user('olga', 'x', 'user')
        for i in range(ROUNDS):
            team = self.store.add_team(f'ops{i}', 'olga')
            self.store.save_meta(SigilMeta(f'sig{i}', 'olga'))
            race(lambda: self.store.move_owner(f'sig{i}', 'olga', team),
                 lambda: self.store.delete_team(team, transfer_to='olga'))
            # invariant: no sigil is owned by a team that does not exist
            owner_team = self.store.meta(f'sig{i}').owner_team
            self.assertTrue(owner_team is None or self.store.team_names([owner_team]),
                            f'round {i}: sigil owned by deleted team {owner_team}')
            self.assertEqual(self.store.team_names([team]), {})

    def test_avatar_upload_vs_account_delete_leaves_no_orphan(self):
        for i in range(ROUNDS):
            name = f'pia{i}'
            self.store.add_user(name, 'x', 'user')
            errors = race(lambda: self.store.set_avatar(name, PNG),
                          lambda: self.store.delete_user(name))
            # invariant: a deleted account has no avatar row; an upload that lost the race is refused with a 404
            self.assertTrue(all(isinstance(e, AppError) and e.status == 404 for e in errors), (i, errors))
            if self.store.user(name) is None:
                self.assertIsNone(self.store.avatar(name), f'round {i}: avatar of deleted {name} survived')


if __name__ == '__main__':
    unittest.main()
