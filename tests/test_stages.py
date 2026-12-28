"""Interview dates: the invitation's arrival time must never be used as the interview time."""
import datetime as dt
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from jobbot import common, stages
from jobbot.common import now_utc


class RealDatabaseGuard(unittest.TestCase):
    def test_tests_cannot_open_the_real_database(self):
        with mock.patch.object(common, "DB_PATH", common.DATA / "jobbot.db"), self.assertRaises(RuntimeError):
            common.db()


class InterviewDates(unittest.TestCase):
    def setUp(self):
        # a fresh temporary database per test: never clear tables in an existing one
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patch = mock.patch.object(common, "DB_PATH", Path(tmp.name) / "test.db")
        patch.start()
        self.addCleanup(patch.stop)
        self.con = common.db()
        self.addCleanup(self.con.close)
        self.app = stages.record_application(self.con, None, "email", company="Acme", at=self.day(-30))
        self.n = 0

    @staticmethod
    def day(offset):
        return (now_utc() + dt.timedelta(days=offset)).isoformat()

    def mail(self, event, offset, interview_at=""):
        self.n += 1
        self.con.execute("INSERT INTO email_events(msg_id,received_at,event,interview_at,app_id) VALUES(?,?,?,?,?)",
                         (str(self.n), self.day(offset), event, interview_at, self.app))

    def rounds(self):
        stages.rebuild(self.con, self.app)
        return [(r["round"], r["at"], r["interview_at"]) for r in self.con.execute(
            "SELECT * FROM stages WHERE app_id=? AND kind='interview' ORDER BY round", (self.app,))]

    def test_time_from_a_later_confirmation_goes_on_the_right_round(self):
        first, second = self.day(-10), self.day(10)
        self.mail("interview_invite", -20)
        self.mail("interview_update", -19, first)
        self.mail("interview_invite", -5)
        self.mail("interview_update", -4, second)
        r1, r2 = self.rounds()
        self.assertEqual((r1[2], r2[2]), (first, second))
        self.assertEqual(r2[1][:10], self.day(-5)[:10])  # `at` stays the invitation date

    def test_reschedule_wins_and_unknown_time_stays_empty(self):
        self.mail("interview_invite", -8)
        self.assertIsNone(self.rounds()[0][2])
        self.mail("interview_update", -7, self.day(1))
        self.mail("interview_update", -6, self.day(3))
        rounds = self.rounds()
        self.assertEqual(len(rounds), 1)
        self.assertEqual(rounds[0][2][:10], self.day(3)[:10])

    def test_editing_the_path_keeps_the_interview_time(self):
        self.mail("interview_invite", -8, self.day(2))
        self.rounds()
        stages.manual_edit(self.con, self.app, [{"kind": "interview", "round": 1, "at": self.day(-8)}])
        self.assertEqual(self.rounds()[0][2][:10], self.day(2)[:10])


if __name__ == "__main__":
    unittest.main()
