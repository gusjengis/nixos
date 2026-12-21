"""Policy tests: no live input, compositor, MQTT or television."""
import unittest
from controller import Policy


class PolicyTests(unittest.TestCase):
    def context(self, policy, presence, night=False):
        policy.event("context", {"presence": presence, "night": night})
        return policy.state()

    def test_daytime_presence_blanks_without_standby(self):
        p = Policy()
        self.assertTrue(p.state()["blank"])
        self.assertFalse(self.context(p, "on")["blank"])
        self.assertTrue(self.context(p, "off")["blank"])
        self.assertEqual(p.state()["power"], "on")
        self.assertFalse(self.context(p, "on")["blank"])

    def test_idle_latch_survives_repeated_arrivals_and_night_changes(self):
        p = Policy()
        self.context(p, "on")
        p.event("idle")
        for _ in range(100):
            for presence in ("off", "on", "unknown", "unavailable", "on"):
                self.assertTrue(self.context(p, presence)["blank"])
                self.assertTrue(self.context(p, presence, True)["latched"])
        p.event("input")
        self.assertFalse(p.state()["blank"])
        self.assertFalse(p.state()["latched"])

    def test_input_can_wake_before_presence_sensor(self):
        p = Policy(latched=True, presence="off", night=True)
        p.event("input")
        self.assertFalse(p.state()["blank"])
        self.assertEqual(p.state()["power"], "on")
        self.assertFalse(self.context(p, "off", True)["blank"])
        self.context(p, "on", True)
        self.assertTrue(self.context(p, "off", True)["blank"])
        self.assertEqual(p.state()["power"], "off")

    def test_night_idle_sleeps_even_with_false_occupancy(self):
        p = Policy()
        self.context(p, "on", True)
        self.assertEqual(p.state()["power"], "on")
        p.event("idle")
        self.assertEqual(p.state()["power"], "off")
        self.assertEqual(self.context(p, "on", False)["power"], "on")
        self.assertTrue(p.state()["blank"])

    def test_idle_while_absent_never_gets_stuck_illuminated_on_arrival(self):
        p = Policy()
        self.context(p, "off")
        p.event("idle")
        self.assertTrue(self.context(p, "on")["blank"])
        p.event("input")
        self.assertFalse(p.state()["blank"])

    def test_no_invented_media_rules(self):
        # Only hypridle emits "idle"; context alone cannot invent an idle timeout.
        p = Policy()
        for _ in range(100):
            self.assertFalse(self.context(p, "on")["blank"])
        self.assertFalse(p.latched)

    def test_invalid_context_does_not_mutate_policy(self):
        p = Policy(presence="on")
        for bad in ({"presence": "bad", "night": False},
                    {"presence": "off", "night": "false"}):
            with self.assertRaises(ValueError):
                p.event("context", bad)
            self.assertEqual(p.presence, "on")


if __name__ == "__main__":
    unittest.main()
