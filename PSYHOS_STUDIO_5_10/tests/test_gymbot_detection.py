import sys
import types
import unittest

# These modules are available in the Windows build; stubs keep unit tests importable
# in minimal source-analysis environments.
sys.modules.setdefault("mss", types.SimpleNamespace(mss=lambda: None))
sys.modules.setdefault("keyboard", types.SimpleNamespace())
sys.modules.setdefault("pyautogui", types.SimpleNamespace())

import cv2
import numpy as np
from gym_bot import GymBotPanel


class GymBotDetectionTests(unittest.TestCase):
    def test_radius_match_triggers(self):
        self.assertTrue(GymBotPanel.can_press_space(80.0, 78.0, 0.0))

    def test_far_apart_radii_do_not_trigger(self):
        self.assertFalse(GymBotPanel.can_press_space(80.0, 65.0, 0.0))

    def test_missing_circle_does_not_trigger(self):
        self.assertFalse(GymBotPanel.can_press_space(0.0, 70.0, 0.0))

    def test_synthetic_concentric_rings_detect(self):
        frame = np.zeros((360, 360, 3), dtype=np.uint8)
        cv2.circle(frame, (180, 180), 76, (0, 255, 0), 7)
        cv2.circle(frame, (180, 180), 76, (255, 255, 255), 2)
        hsv = cv2.cvtColor(frame, cv2.COLOR_BGR2HSV)
        green, white = GymBotPanel.get_radii(hsv)
        self.assertGreater(green, 0)
        self.assertGreater(white, 0)
        self.assertLess(abs(green - white), 8)


if __name__ == "__main__":
    unittest.main()
