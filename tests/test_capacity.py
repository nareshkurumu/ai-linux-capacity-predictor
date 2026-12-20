import json
import os
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path

from capacity import Point, HOUR, demo, predict, measure, history
from agent import collect, render

NOW = 1000000


def series(rate=1, n=25):
    return [Point(NOW - (n-1-i)*HOUR, 100, 50+i*rate, 48-i*rate) for i in range(n)]


class ModelTests(unittest.TestCase):
    def test_known_fill_time(self):
        f = predict(series(), NOW)
        self.assertEqual((f.hours, f.rate, f.mae), (24, 1, 0))

    def test_reserved_blocks(self):
        self.assertEqual(series()[-1].percent, 74)
        self.assertEqual(series()[-1].available, 24)

    def test_zero(self):
        self.assertEqual(predict([Point(NOW, 100, 98, 0)], NOW).hours, 0)

    def test_nonpositive_growth(self):
        for rate in [0, -1]:
            self.assertEqual(predict(series(rate), NOW).state, "steady")

    def test_outlier(self):
        data = series()
        data[4] = Point(data[4].ts, 100, 95, 3)
        self.assertEqual(predict(data, NOW).hours, 24)

    def test_noisy_validation(self):
        data = series()
        for i in range(20, 25):
            data[i] = Point(data[i].ts, 100, 22, 76)
        self.assertEqual(predict(data, NOW).state, "unstable")

    def test_invalid(self):
        for row in [(0,0,0,0), (0,100,90,20), (1,50,-1,1)]:
            with self.assertRaises(ValueError):
                Point(*row)

    def test_empty(self):
        self.assertEqual(predict([], NOW).state, "empty")

    def test_stale(self):
        self.assertEqual(predict(series(), NOW+HOUR).state, "stale")

    def test_future(self):
        self.assertEqual(predict(series(), NOW-1).state, "stale")

    def test_resize(self):
        self.assertEqual(predict(series()[:-1]+[Point(NOW,200,74,124)], NOW).state, "learning")

    def test_short(self):
        self.assertIsNone(predict(series(n=11), NOW).hours)

    def test_short_span(self):
        self.assertEqual(predict([Point(NOW-i,100,1,99) for i in reversed(range(20))], NOW).state, "learning")

    def test_gap(self):
        self.assertEqual(predict(series()[:12]+series()[-3:], NOW).state, "learning")

    def test_duplicate(self):
        with self.assertRaises(ValueError):
            predict(series()+series()[-1:], NOW)

    def test_horizon(self):
        points = [Point(p.ts,1000,p.used,p.available+900) for p in series()]
        self.assertEqual(predict(points, NOW).state, "beyond horizon")

    def test_demo(self):
        self.assertTrue(30 < predict(demo(NOW), NOW).hours < 48)

    def test_metrics(self):
        from prometheus_client.parser import text_string_to_metric_families
        payload = "\n".join(render('disk"1',series()[-1],predict(series(),NOW)))
        parsed = list(text_string_to_metric_families(payload))
        self.assertTrue(any(s.value == 24 and s.labels["volume"] == 'disk"1'
                            for m in parsed for s in m.samples))

    def test_real_mount(self):
        self.assertGreater(measure("/", NOW).total, 0)

    def test_retention_and_isolation(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp)/"data"
            history(db, "a", Point(1, 100, 0, 100))
            p = Point(4000000, 100, 10, 90)
            self.assertEqual(history(db,"a",p),[p])
            self.assertEqual(history(db,"a",p),[p])
            self.assertEqual(history(db,"b"),[])

    def test_partial_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            ok, msg = collect({"ok":"/","bad":tmp+"/missing"}, Path(tmp)/"data", NOW)
            self.assertFalse(ok)
            self.assertIn(b'collection_success{volume="bad"} 0',msg)
            self.assertIn(b'collection_success{volume="ok"} 1',msg)


class DashboardTests(unittest.TestCase):
    def test_app(self):
        from streamlit.testing.v1 import AppTest
        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp)/"data")
            with patch("agent.DB", db), patch("agent.PATHS", {"root":"/"}):
                app = AppTest.from_file("app.py",default_timeout=30).run()
                self.assertFalse(app.exception)
                self.assertIn("Waiting",app.info[0].value)
                import time
                history(db, "root", measure("/",int(time.time())))
                app.run()
                self.assertFalse(app.exception)
                self.assertEqual(len(app.metric),4)
                app.radio[0].set_value("Synthetic demo").run()
                self.assertFalse(app.exception)
                self.assertTrue(app.metric[3].value.endswith(" h"))
