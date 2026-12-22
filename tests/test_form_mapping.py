import tempfile
import unittest
from pathlib import Path
from job_agent.form_mapping import contextual_label
from job_agent.validation import Field,check_fields,summarize
from job_agent.profile import Candidate,digest
from job_agent.matching import Job
from job_agent.portals import destination_allowed,entry_url
from job_agent.browser import reconcile

class FakeNode:
    def __init__(self,label,value="",kind="text",section="",name="",question="",options=(),required=False,checked=False):
        self.info={"connected":True,"label":label,"section":section,"question":question,"name":name,"kind":kind,
                   "value":value,"options":list(options),"required":required,"readonly":False,"disabled":False,
                   "checked":checked,"multiple":False}
        self.fills=[]
    def evaluate(self,_): return dict(self.info)
    def is_visible(self): return True
    def is_enabled(self): return True
    def fill(self,value,timeout): self.fills.append(value);self.info["value"]=value
    def select_option(self,label,timeout): self.fills.append(label);self.info["value"]=label
    def check(self,timeout): self.fills.append("checked");self.info["checked"]=True

class FakeLocator:
    def __init__(self,nodes): self.nodes=nodes
    def element_handles(self): return self.nodes

class FakeForm:
    def __init__(self,nodes): self.nodes=nodes
    def locator(self,_): return FakeLocator(self.nodes)

class Phase45Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        pdf=Path(self.temp.name)/"resume.pdf";pdf.write_bytes(b"%PDF-1.4\nfictional")
        self.candidate=Candidate({"first name":"Taylor","last name":"Example","email":"taylor@example.invalid",
                                    "employer 1":"Example Health","employer 2":"Example Software",
                                    "start date 1":"2024-08","university 1":"Example University",
                                    "degree 1":"Master's","years of business analysis experience":"5+"},
                                   {"will you require sponsorship?":"Yes"},pdf,digest(pdf.read_bytes()))
    def test_numbered_sections_only(self):
        self.assertEqual(contextual_label("Company name","Employment 2"),"employer 2")
        self.assertEqual(contextual_label("School name","Education 1"),"university 1")
        self.assertEqual(contextual_label("Company name","Employment"),"unindexed section: company name")
        self.assertEqual(contextual_label("Name","Employment 1"),"unmapped section: name")
        self.assertEqual(contextual_label("Name","Education"),"unindexed section: name")
    def test_correct_synthetic_parsed_data(self):
        a=FakeNode("Company name","Bad",section="Employment 1")
        b=FakeNode("Company name","Wrong",section="Employment 2")
        degree=FakeNode("Degree","Bachelor's","select",section="Education 1",options=("Bachelor's","Master's"))
        unknown=FakeNode("I certify the facts",kind="checkbox",required=True)
        before=reconcile(FakeForm([a,b,degree,unknown]),self.candidate,False)
        self.assertEqual(before[0]["status"],"mismatch")
        report=reconcile(FakeForm([a,b,degree,unknown]),self.candidate)
        self.assertEqual(a.info["value"],"Example Health")
        self.assertEqual(b.info["value"],"Example Software")
        self.assertEqual(degree.info["value"],"Master's")
        self.assertEqual(unknown.fills,[])
        self.assertEqual(summarize(report)["corrected"],3)
        self.assertEqual(summarize(report)["unresolved_required"],1)
    def test_radio_only_approved_question(self):
        yes=FakeNode("Yes",kind="radio",name="sponsor",question="Will you require sponsorship?",required=True)
        no=FakeNode("No",kind="radio",name="sponsor",question="Will you require sponsorship?")
        mystery=FakeNode("Yes",kind="radio",name="mystery",question="Can you start tomorrow?")
        results=reconcile(FakeForm([yes,no,mystery]),self.candidate)
        self.assertTrue(yes.info["checked"]);self.assertFalse(no.info["checked"])
        self.assertFalse(mystery.info["checked"])
        self.assertEqual(results[1]["status"],"manual review: unapproved answer")
    def test_repeat_unindexed_fields_not_written(self):
        a=FakeNode("Employer 1","Bad")
        b=FakeNode("Employer 1","Bad")
        results=reconcile(FakeForm([a,b]),self.candidate)
        self.assertTrue(all("ambiguous" in x["status"] for x in results))
        self.assertFalse(a.fills or b.fills)
    def test_ambiguous_name_not_written(self):
        nodes=[FakeNode("Name","Bad"),FakeNode("Name","Bad",section="Employment 1"),
               FakeNode("First name","Bad",section="Education")]
        report=reconcile(FakeForm(nodes),self.candidate)
        self.assertFalse(any(n.fills for n in nodes))
        self.assertTrue(all("manual review" in r["status"] for r in report))
    def test_no_invented_dates_or_numbers(self):
        fields=[Field("start date 1","date","",True),Field("years of business analysis experience","number","",True)]
        calls=[]
        report=check_fields(self.candidate,fields,lambda i,v:calls.append((i,v)))
        self.assertFalse(calls)
        self.assertTrue(all("incompatible" in r["status"] for r in report))
    def test_destination_restrictions(self):
        root="https://jobs.gainwelltechnologies.com/job/Some-city-Senior-Business-Analyst/1234/"
        job=Job("career-page","Gainwell Technologies","1234","BA","US","",""+root)
        self.assertEqual(entry_url(job),root)
        self.assertTrue(destination_allowed(job,"https://jobs.gainwelltechnologies.com/talentcommunity/apply/1234/"))
        self.assertFalse(destination_allowed(job,"https://jobs.gainwelltechnologies.com.evil.invalid/apply"))
        gh=Job("greenhouse","Example","1","BA","US","","https://job-boards.greenhouse.io/example/jobs/1")
        self.assertTrue(destination_allowed(gh,"https://job-boards.greenhouse.io/example/jobs/1"))
        self.assertFalse(destination_allowed(gh,"https://job-boards.greenhouse.io/other/jobs/2"))
    def test_guard_before_write(self):
        node=FakeNode("First name","Wrong")
        count=[0]
        def guard():
            count[0]+=1
            if count[0]>1: raise ValueError("page changed")
        report=reconcile(FakeForm([node]),self.candidate,guard=guard)
        self.assertEqual(node.fills,[])
        self.assertEqual(report[0]["status"],"manual review: fill failed")

if __name__=="__main__":
    unittest.main()
