"""08-F: every dashboard page renders without exceptions (Streamlit AppTest; skipped where Streamlit is absent)."""
import unittest

from _support import ROOT

try:
    from streamlit.testing.v1 import AppTest
except ImportError:  # the core suite runs without the dashboard extras; fresh_check installs them
    AppTest = None

PAGES = ('Overview', 'Cost and quality', 'Calibration', 'Latency', 'Coverage and failure slices', 'Operations')


@unittest.skipIf(AppTest is None, 'streamlit not installed (requirements-dashboard.txt)')
class AppTests(unittest.TestCase):

    def test_pages_render(self):
        at = AppTest.from_file(str(ROOT / 'app' / 'dashboard.py'), default_timeout=60).run()
        self.assertFalse(at.exception, at.exception)
        for page in PAGES:
            with self.subTest(page):
                at.sidebar.radio[0].set_value(page).run()
                self.assertFalse(at.exception, [e.value for e in at.exception])
                self.assertTrue(at.header)


if __name__ == '__main__':
    unittest.main()
