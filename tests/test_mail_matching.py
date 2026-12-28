"""Email → application matching. Run: python -m unittest discover tests"""
import unittest

from jobbot.mail import company_key, pick_match, title_similarity


def row(company, title="", outcome=None):
    return {"company": company, "title": title, "outcome": outcome}


class Matching(unittest.TestCase):
    def test_company_name_variants_are_equal(self):
        self.assertEqual(company_key("Acme Group SE"), company_key("acme"))
        self.assertEqual(company_key("Gate (north GmbH)"), company_key("Gate by north GmbH"))
        self.assertEqual(company_key("Vento GmbH (via Portal)"), ("vento",))

    def test_generic_words_and_tlds_never_merge_companies(self):
        rows = [row("window.com"), row("Alpha Group SE"), row("Beta Software GmbH"), row("Gamma Analytics")]
        for other in ("Delta Group", "Epsilon Software SE", "Zeta Analytics", "somewhere.com"):
            self.assertIsNone(pick_match(rows, other, "", "rejection"), other)

    def test_unknown_company_is_never_guessed(self):
        self.assertIsNone(pick_match([row("Acme"), row("Unknown (applied via Portal)")], "Unknown (applied via Portal)", "Dev", "confirmation"))
        self.assertIsNone(pick_match([row("Acme")], "", "Dev", "rejection"))

    def test_role_separates_applications_at_one_company(self):
        rows = [row("Acme", "Frontend Developer (m/w/d)"), row("Acme", "AI Engineer")]
        self.assertEqual(pick_match(rows, "Acme GmbH", "Frontend-Entwickler:in", "rejection"), rows[0])
        self.assertIsNone(pick_match(rows, "Acme", "Java Backend Engineer", "confirmation"))

    def test_longer_name_needs_a_matching_role(self):
        rows = [row("Acme Energy", "Frontend Developer")]
        self.assertIsNone(pick_match(rows, "Acme", "Data Scientist", "confirmation"))
        self.assertEqual(pick_match(rows, "Acme", "Frontend Engineer", "rejection"), rows[0])

    def test_reapplying_after_rejection_is_a_new_application(self):
        rows = [row("Acme", "Frontend Developer", "rejected")]
        self.assertIsNone(pick_match(rows, "Acme", "Frontend Developer", "confirmation"))
        self.assertEqual(pick_match(rows, "Acme", "Frontend Developer", "rejection"), rows[0])

    def test_titles_across_languages(self):
        self.assertEqual(title_similarity("Senior Full-Stack Engineer (m/f/d)", "Fullstack Entwickler (m/w/d)"), 1.0)
        self.assertIsNone(title_similarity("", "Frontend Developer"))


if __name__ == "__main__":
    unittest.main()
