"""Offline tests for newcomers.py (email rendering). Run: python -m unittest test_newcomers"""

import unittest

import newcomers as nc


def person(name, where, pos, new, played_before=False, phone=None):
    p = {"name": name, "member_id": str(pos), "first_event": new, "list": where, "position": pos,
         "played_before": played_before, "profile_url": f"https://www.meetup.com/members/{pos}/",
         "new": new, "phone": phone}
    if new:
        p["message"] = nc.invite_text(p, "2026-12-09")
        p["whatsapp_link"] = nc.whatsapp_to(phone, p["message"])
    return p


def result(going, waitlist, flag_available=True):
    everyone = going + waitlist
    return {"date": "2026-12-09", "date_label": "Wed 9 Dec", "event_url": "https://example.com/e/1",
            "target": 12, "going": going, "going_count": len(going), "waitlist": waitlist,
            "waitlist_count": len(waitlist), "newcomers": [p for p in everyone if p["new"]],
            "newcomer_count": sum(p["new"] for p in everyone), "flag_available": flag_available,
            "flag_error": None if flag_available else "no flag"}


class ContactTests(unittest.TestCase):
    def test_phone_digits(self):
        self.assertEqual(nc.phone_digits("my number is 06-12 34 56 78"), "31612345678")
        self.assertEqual(nc.phone_digits("+44 7700 900123"), "447700900123")
        self.assertEqual(nc.phone_digits("0031 6 12345678"), "31612345678")
        self.assertEqual(nc.phone_digits(None, "+31612345678"), "31612345678")
        self.assertIsNone(nc.phone_digits("I play every week since 2019"))
        self.assertIsNone(nc.phone_digits(None, ""))

    def test_invite_text_going_and_waitlist(self):
        going = nc.invite_text({"name": "Dominic Gomez", "list": "going"}, "2026-12-09")
        self.assertTrue(going.startswith("Hi Dominic, welcome to Futsal IJburg!"))
        self.assertIn("this Wednesday (9 December)", going)
        self.assertIn("Can you confirm you're coming?", going)
        self.assertIn("level", going)
        wait = nc.invite_text({"name": "Cy", "list": "waitlist"}, "2026-12-09")
        self.assertIn("waitlist", wait)

    def test_whatsapp_link(self):
        self.assertEqual(nc.whatsapp_to("31612345678", "Hi & bye"), "https://wa.me/31612345678?text=Hi%20%26%20bye")
        self.assertEqual(nc.whatsapp_to(None, "Hi"), "https://wa.me/?text=Hi")


class RenderTests(unittest.TestCase):
    def test_whatsapp_button_per_first_timer(self):
        r = result([person("Ann Lee", "going", 1, True, phone="31612345678"), person("Bo", "going", 2, True)], [])
        email = nc.render(r)
        self.assertIn('href="https://wa.me/31612345678?text=Hi%20Ann', email["html"])
        self.assertIn("WhatsApp Ann", email["html"])
        self.assertIn('href="https://wa.me/?text=Hi%20Bo', email["html"])
        self.assertIn("Send to Bo on WhatsApp", email["html"])
        self.assertIn("Phone: +31612345678", email["text"])
        self.assertIn('href="tel:+31612345678"', email["html"])
        self.assertIn("No phone number found", email["html"])  # for Bo
        self.assertIn("Phone: not found", email["text"])
        for p in r["newcomers"]:
            self.assertNotIn("3161234", p["message"])  # the number is never in the message itself
        self.assertIn("WhatsApp: https://wa.me/?text=Hi%20Bo", email["text"])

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
