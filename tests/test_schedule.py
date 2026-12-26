import unittest

from schedule import plan_schedule


def course(cid, place):
    return dict(teachingClassID=cid, courseName=cid, teachingPlace=place)


class PreviewTests(unittest.TestCase):
    def test_partial_overlap_and_removal(self):
        selected = [dict(teachingClassID="A", dayOfWeek=2, beginSection=2, endSection=4, week="01")]
        targets = {"A": course("A", "1-17周 星期二 第2节-第4节"),
                   "B": course("B", "1-17周 星期二 第4节-第5节 教室1；1-8周 星期五 第1节 教室2")}
        rows, warnings = plan_schedule(selected, targets)
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows[-1]["teachingPlace"], "教室2")
        self.assertEqual(set(warnings), {"B"})
        self.assertIn("第 2 周，周二 第 4–4 节", next(iter(warnings["B"])))
        self.assertEqual(plan_schedule(selected, {}), (selected, {}))

    def test_target_pair_and_alternating_weeks(self):
        targets = {"A": course("A", "1-17周(单) 星期二 第1节-第2节"),
                   "B": course("B", "1-17周(双) 星期二 第1节-第2节"),
                   "C": dict(teachingClassID="C", teachingTimeList=[
                       dict(dayOfWeek="2", beginSection="1", endSection="1", week="001")]),
                   "D": course("D", "待安排")}
        rows, warnings = plan_schedule([], targets)
        self.assertEqual(len(rows), 3)
        self.assertEqual(set(warnings), {"A", "C"})
