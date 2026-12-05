"""Offline tests for newcomers.py (email rendering). Run: python -m unittest test_newcomers"""

import unittest

import newcomers as nc


def person(name, where, pos, new, played_before=False):
    return {"name": name, "member_id": str(pos), "first_event": new, "list": where, "position": pos,
            "played_before": played_before, "profile_url": f"https://www.meetup.com/members/{pos}/",
            "new": new}


def result(going, waitlist, flag_available=True):
    everyone = going + waitlist
    return {"date": "2026-12-09", "date_label": "Wed 9 Dec", "event_url": "https://example.com/e/1",
            "target": 12, "going": going, "going_count": len(going), "waitlist": waitlist,
            "waitlist_count": len(waitlist), "newcomers": [p for p in everyone if p["new"]],
            "newcomer_count": sum(p["new"] for p in everyone), "flag_available": flag_available,
            "flag_error": None if flag_available else "no flag"}


class RenderTests(unittest.TestCase):
    def test_first_timers_listed_with_profile_and_spot(self):
        r = result([person("Ann", "going", 1, False), person("Bo <b>", "going", 2, True)],
                   [person("Cy", "waitlist", 1, True)])
        email = nc.render(r)
        self.assertEqual(email["subject"], "Futsal Wed 9 Dec: 2 first-timers to contact")
        self.assertIn("Bo &lt;b&gt;", email["html"])  # names are escaped
        self.assertIn("Open the Meetup event", email["html"])
        self.assertIn("- Cy: On the waitlist (#1)", email["text"])
        self.assertIn("- Bo <b>: Signed up (spot 2 of 12)", email["text"])

    def test_no_first_timers(self):
        email = nc.render(result([person("Ann", "going", 1, False)], []))
        self.assertEqual(email["subject"], "Futsal Wed 9 Dec: no first-timers")
        self.assertIn("Nothing to do", email["html"])
        self.assertIn("Waitlist (0):\nnobody", email["text"])

    def test_test_prefix_and_flag_fallback_note(self):
        email = nc.render(result([person("Ann", "going", 1, True)], [], flag_available=False), test=True)
        self.assertTrue(email["subject"].startswith("[TEST] Futsal Wed 9 Dec: 1 first-timer "))
        self.assertIn("did not return its First event flag", email["html"])
        self.assertNotIn("[TEST]", email["text"].splitlines()[0])


if __name__ == "__main__":
    unittest.main()
