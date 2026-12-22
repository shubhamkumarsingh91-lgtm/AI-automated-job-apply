import unittest
from job_agent.career_sites import canonical_url,extract_links,parse_posting,import_postings
from job_agent.matching import match

COMPANY="Gainwell Technologies"
URL="https://jobs.gainwelltechnologies.com/job/Some-city-Senior-Business-Analyst/1234/"
PREFS={"roles":["business analyst"],"keywords":["medicaid","mmis","claims"],"minimum_score":80,"requires_sponsorship":True,"work_arrangements":["remote","hybrid"]}

class CareerSitesTests(unittest.TestCase):
    def test_offsite_refused(self):
        with self.assertRaises(ValueError):
            canonical_url(COMPANY,"https://jobs.gainwelltechnologies.com.evil.invalid/job/test/1234/")
    def test_list_only_target_role_and_host(self):
        html=f'<a href="{URL}">Senior Business Analyst</a><a href="{URL}?utm_source=test">Senior Business Analyst</a><a href="https://evil.invalid/job/test/123/">Business Analyst</a>'
        self.assertEqual(list(extract_links(COMPANY,html,PREFS["roles"])),[URL])
    def test_structured_job_and_sponsorship_review(self):
        html='<script type="application/ld+json">{"@type":"JobPosting","title":"Senior Business Analyst","jobLocationType":"TELECOMMUTE","description":"Medicaid MMIS claims"}</script>'
        job=parse_posting(COMPANY,URL,html,"Business Analyst")
        result=match(job,PREFS)
        self.assertEqual(result["decision"],"review")
        self.assertIn("employer sponsorship unconfirmed",result["flags"])
    def test_no_sponsorship_excluded(self):
        jobs=import_postings([{"company":COMPANY,"url":URL,"title":"Business Analyst","location":"Remote US","description":"Medicaid MMIS claims. Sponsorship is not available"}])
        self.assertEqual(match(jobs[0],PREFS)["decision"],"excluded")
    def test_closed_posting_ignored(self):
        self.assertIsNone(parse_posting(COMPANY,URL,"<p>Sorry, this position has been filled.</p>","BA"))
    def test_unknown_work_arrangement_review(self):
        job=parse_posting(COMPANY,URL,"<h1>Business Analyst</h1>","Business Analyst")
        self.assertIn("work arrangement needs review",match(job,PREFS)["flags"])

if __name__ == "__main__":
    unittest.main()
