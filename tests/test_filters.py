import copy

import pytest
import yaml

from jobscraper.filters import (
    DEFAULT_PATH,
    FilterConfig,
    classify_location,
    classify_title,
    evaluate,
    job_location_class,
    red_flags,
)
from jobscraper.models import Job

RAW = yaml.safe_load(DEFAULT_PATH.read_text())
CFG = FilterConfig.from_dict(RAW)


def cfg_with(**overrides):
    d = copy.deepcopy(RAW)
    d.update(overrides)
    return FilterConfig.from_dict(d)


@pytest.mark.parametrize(
    "title, tier, flags",
    [
        ("Frontend Engineer", 1, []),
        ("Front-End Developer", 1, []),
        ("Front End Engineer II", 1, []),
        ("Software Engineer, Front End", 1, []),
        ("UI Engineer", 1, []),
        ("Web Engineer", 1, []),
        ("Web Developer", 1, []),
        ("Design Systems Engineer", 1, []),
        ("Design Engineer", 1, []),
        ("Full Stack Engineer", 1, []),
        ("Full-Stack Software Engineer", 1, []),
        ("Fullstack Engineer", 1, []),
        ("Software Engineer", 1, []),
        ("Software Engineer II", 1, []),
        ("Product Engineer", 1, []),
        ("Senior Frontend Engineer", 1, ["senior"]),
        ("Sr. Software Engineer", 1, ["senior"]),
        ("Software Engineer, Frontend Infrastructure", 1, []),
        ("Mobile & Web Engineer", 1, []),
        ("QA Automation Engineer", 2, []),
        ("SDET", 2, []),
        ("Software Engineer in Test", 2, []),
        ("Software Engineer in Test (Playwright, TypeScript)", 1, []),
        ("Developer Advocate", 2, []),
        ("Developer Experience Engineer", 2, []),
        ("DevRel Engineer, Agentic Infrastructure", 2, []),
        # task 06: real promoted rows that must stay tier1
        ("Design Engineer, Notion.com", 1, []),
        ("Senior Design Engineer", 1, ["senior"]),
        ("T-Ads Software Engineer, React", 1, []),
        ("Software Engineer I (TypeScript, React, AWS, AI-Assisted Development)", 1, []),
        ("Software Engineer (JS/Node)", 1, []),
        ("Engineer II, Software", 1, []),
        ("Software Development Engineer II", 1, []),
        ("Senior Software Development Engineer", 1, ["senior"]),
        ("SW Development Engineer 2", 1, []),
        ("SDE II", 1, []),
        ("Developer Success Engineer", 2, []),
        ("Front end web designer/developer", 1, []),
        # task 06: frontend framework in an otherwise specialty title is tier1
        ("Software Engineer - Java/React", 1, []),
        ("Full-Stack Web Engineer (Vue.js + Python)", 1, []),
    ],
)
def test_title_keep(title, tier, flags):
    v = classify_title(title, CFG)
    assert v.keep, f"{title} dropped: {v.reason}"
    assert v.match_tier == tier
    assert v.flags == flags


@pytest.mark.parametrize(
    "title, reason_prefix",
    [
        ("Staff Frontend Engineer", "title-exclude"),
        ("Principal Software Engineer", "title-exclude"),
        ("Lead Frontend Developer", "title-exclude"),
        ("Tech Lead, Web", "title-exclude"),
        ("Engineering Manager, Dashboard", "title-exclude"),
        ("Director of Engineering", "title-exclude"),
        ("Head of Design Engineering", "title-exclude"),
        ("Software Engineer Intern", "title-exclude"),
        ("Frontend Engineering Internship", "title-exclude"),
        ("Senior / Staff Product Engineer", "title-exclude"),
        ("Embedded Software Engineer", "title-exclude"),
        ("Firmware Engineer", "title-exclude"),
        ("Data Scientist", "title-exclude"),
        ("Software Architect", "title-exclude"),
        ("iOS Engineer", "title-mobile-only"),
        ("Android Software Engineer", "title-mobile-only"),
        ("Senior Mobile Engineer", "title-mobile-only"),
        ("Software Engineer - Machine Learning", "title-swe-specialty"),
        ("Software Engineer, Infrastructure", "title-swe-specialty"),
        ("Account Executive, Commercial", "title-no-match"),
        ("Product Manager", "title-exclude"),
        ("Product Designer", "title-exclude"),
    ],
)
def test_title_drop(title, reason_prefix):
    v = classify_title(title, CFG)
    assert not v.keep, f"{title} unexpectedly kept"
    assert v.reason.startswith(reason_prefix), v.reason


# Task 06 (Dec 2026): 3 weeks of Scraper rows vs what was promoted to Leads. Each case is a real title that reached
# the Scraper tab and was obviously wrong (or a tier2 family that was never promoted).
@pytest.mark.parametrize(
    "title, reason_prefix",
    [
        # tier2 families removed: ~230 rows, none promoted
        ("Solutions Engineer", "title-no-match"),
        ("Solutions Architect", "title-exclude"),
        ("Customer Support Engineer", "title-no-match"),
        ("Implementation Engineer", "title-no-match"),
        ("Implementation Specialist", "title-no-match"),
        ("Forward-Deployed Engineer", "title-no-match"),
        ("Senior Customer Engineer, Enterprise - NYC Metro", "title-no-match"),
        ("Quality Assurance Engineer", "title-no-match"),
        ("QA Analyst (Manual)", "title-no-match"),
        ("Coding Quality Analyst - Inpatient", "title-no-match"),
        # "engineer N" alone matched every engineering discipline
        ("Electrical Engineer III", "title-exclude"),
        ("Construction Engineer III", "title-no-match"),
        ("GRC Engineer II", "title-no-match"),
        ("Sales Engineer 3 (Customer Success)", "title-no-match"),
        ("Analytics Engineer 3", "title-no-match"),
        ("Engineer III, Downstream Pilot Development", "title-no-match"),
        # "design engineer" in hardware
        ("Hardware Design Engineer, AI for Chip Design", "title-exclude"),
        ("Frontend Chip Design Engineer", "title-exclude"),
        ("RTL Design Engineer – Interconnect & Network Datapath", "title-exclude"),
        ("Senior Mechanical Design Engineer", "title-exclude"),
        ("3D Electrical Design Engineer III", "title-exclude"),
        ("Harness / Interconnect Design Engineer (Flex)", "title-exclude"),
        ("Renewables Design Engineer", "title-exclude"),
        ("Senior Core Design Engineer", "title-exclude"),
        ("Physical Security System Design Engineer", "title-exclude"),
        # tier1 words in non-engineering titles
        ("Full Time Front End Supervisor", "title-exclude"),
        ("Senior Product Designer, Design Systems", "title-exclude"),
        # postings aimed outside the US
        ("Desenvolvedor Full Stack .NET (Angular)", "title-exclude"),
        ("Senior Software Engineer (m/f/d)", "title-exclude"),
        # generic SWE with a non-frontend specialty
        ("Software Engineer, Inference Services - Multicloud", "title-swe-specialty"),
        ("Senior Software Engineer, Compute (Temporal Cloud)", "title-swe-specialty"),
        ("Software Engineer- Routing/Forwarding Engineer", "title-swe-specialty"),
        ("Senior C++ Software Engineer", "title-swe-specialty"),
        ("Senior Software Engineer, Manufacturing Test", "title-swe-specialty"),
        ("Software Engineer, MLOps", "title-swe-specialty"),
        ("Senior Software Engineer - Account Authentication", "title-swe-specialty"),
        ("Sr. Software Engineer II, MacOS Sensor - CTIO (Hybrid)", "title-swe-specialty"),
    ],
)
def test_task06_title_drops(title, reason_prefix):
    v = classify_title(title, CFG)
    assert not v.keep, f"{title} unexpectedly kept (tier {v.match_tier})"
    assert v.reason.startswith(reason_prefix), v.reason


# Task 06 follow-up (Alex): web backend that connects to full-stack work is kept as tier2; systems-level backend is not.
@pytest.mark.parametrize(
    "title",
    [
        "Backend Engineer - Music",
        "Software Engineer, Backend",
        "Senior Backend Software Engineer - AI",
        "Backend Software Engineer II, Funds Management",
        "Senior Software Engineer (Backend, C#/.NET)",
        "REMOTE Senior Software Engineer - C#, .NET/.NET Core, Linux",
        "Software Engineer - Java/ Go, RestAPI - GNST",
        "Senior Software Engineer (Ruby/Rails), MVR",
        "NodeJS Services Developer",
        "PHP Software Developer",
        "Python Developer",
        "API Engineer",
    ],
)
def test_web_backend_is_tier2(title):
    v = classify_title(title, CFG)
    assert v.keep and v.match_tier == 2, f"{title}: {v.reason or v.match_tier}"


@pytest.mark.parametrize(
    "title",
    [
        "Backend Engineer, Infrastructure",
        "Senior Software Engineer, Backend (Lakehouse Infra)",
        "Senior Software Engineer - Storage Engine, Database Internals",
        "Senior Software Engineer - Java & ETL Talend",
        "Software Engineer - Low Level (C++)",
        "Senior C++ Software Engineer",
        "Backend Engineer, Machine Learning",
        "Senior Software Engineer - SRE",
        "API Support Engineer",
        "Python Solutions Engineer",
        "Go-to-Market Engineer",
        "Salesforce Developer",
    ],
)
def test_systems_backend_still_dropped(title):
    assert not classify_title(title, CFG).keep


def test_frontend_still_beats_backend():
    assert classify_title("Full Stack Engineer (Node.js, React)", CFG).match_tier == 1


def test_react_native_is_not_a_web_framework_match():
    assert not classify_title("React Native Engineer", CFG).keep


@pytest.mark.parametrize(
    "title, location, expected",
    [
        ("Senior Customer Engineer (based in New Zealand)", "Distributed", "non_us"),
        ("Senior Customer Engineer, Japan", "Hybrid", "non_us"),
        ("Golang + React Fullstack Developer - Latin America, Remote", "Remote - Anguilla, United States", "non_us"),
        ("Full Stack Engineer (China)", "Remote - Australia, United States", "non_us"),
        ("Full Stack Developer - UX (Europe)", "Remote - Afghanistan, United States", "non_us"),
        # a US place in the title wins
        ("Frontend Engineer (US or Canada)", "Remote", "remote_unspecified"),
        ("Full Stack Engineer - San Francisco or Melbourne", "San Francisco", "us_onsite"),
        ("Software Engineer, New Mexico Office", "Remote", "remote_unspecified"),
        # MA / NC locations are never overridden
        ("Frontend Engineer, EMEA Products", "Boston, MA", "MA"),
        # ordinary titles are untouched
        ("Frontend Engineer", "Remote - United States", "us_remote"),
    ],
)
def test_title_names_non_us_place(title, location, expected):
    assert job_location_class(_job(title=title, location=location, remote=None), CFG) == expected


def test_title_non_us_can_be_turned_off():
    d = copy.deepcopy(RAW)
    d["location"]["title_non_us"] = False
    cfg = FilterConfig.from_dict(d)
    assert job_location_class(_job(title="Customer Engineer, Japan", location="Hybrid"), cfg) == "unknown"


def test_evaluate_drops_title_named_non_us():
    assert evaluate(_job(title="Frontend Engineer (Singapore)", location="Hybrid"), CFG).reason == "location:non_us"


def test_senior_drop_mode():
    cfg = cfg_with(senior_mode="drop")
    assert classify_title("Senior Frontend Engineer", cfg).reason == "title-senior"
    assert classify_title("Frontend Engineer", cfg).keep


def test_bad_senior_mode_rejected():
    with pytest.raises(ValueError):
        cfg_with(senior_mode="maybe")


@pytest.mark.parametrize(
    "location, remote, country, expected",
    [
        ("Boston, MA", None, None, "MA"),
        ("Cambridge, Massachusetts", None, None, "MA"),
        ("Worcester, MA", None, None, "MA"),
        ("Hybrid - Waltham", None, None, "MA"),
        ("Raleigh, NC", None, None, "NC"),
        ("Durham, North Carolina", None, None, "NC"),
        ("Research Triangle Park", None, None, "NC"),
        ("Remote - US", True, None, "us_remote"),
        ("Remote (United States)", None, None, "us_remote"),
        ("US Remote", None, None, "us_remote"),
        ("United States", True, None, "us_remote"),
        ("North America", True, "United States", "us_remote"),
        ("Hybrid - San Francisco, New York City", None, None, "us_onsite"),
        ("Austin, TX", None, None, "us_onsite"),
        ("New York, NY; Toronto", None, "US", "us_onsite"),
        ("London; Boston, MA", None, None, "MA"),
        ("Remote - Germany", True, None, "non_us"),
        ("Remote - Australia", True, None, "non_us"),
        ("Toronto, Canada", None, None, "non_us"),
        ("Hybrid - London, Berlin", None, None, "non_us"),
        ("Cambridge, UK", None, None, "non_us"),
        ("Europe", True, "European Union", "non_us"),
        ("Stockholm", False, "SE", "non_us"),
        ("Remote", True, None, "remote_unspecified"),
        ("Remote", True, "US", "us_remote"),
        ("HQ", None, None, "unknown"),
        ("HQ", None, "United States", "us_onsite"),
    ],
)
def test_location(location, remote, country, expected):
    assert classify_location(location, remote, country) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Requires 8+ years of professional experience.", ["8+yrs"]),
        ("You have 10 years of experience building web apps.", ["8+yrs"]),
        ("Minimum of 12 years software experience", ["8+yrs"]),
        ("3-5 years of experience with React", []),
        ("5-8 years of experience", []),
        ("Founded 10 years ago, we serve millions.", []),
        ("Must hold an active Secret clearance", ["clearance"]),
        ("TS/SCI with polygraph required", ["clearance"]),
        ("Must be a US citizen and able to obtain a security clearance", ["clearance", "citizen+clearance"]),
        ("US citizens and green card holders welcome", []),
    ],
)
def test_red_flags(text, expected):
    assert red_flags(text, CFG) == expected


def _job(**kw):
    base = dict(
        id="x:y:1",
        source="greenhouse",
        company="Acme",
        title="Frontend Engineer",
        location="Boston, MA",
        url="https://example.com/1",
        description="React and TypeScript.",
    )
    base.update(kw)
    return Job(**base)


def test_evaluate_keeps_and_sets_tier():
    j = _job()
    v = evaluate(j, CFG)
    assert v.keep and v.location_class == "MA" and j.match_tier == 1


def test_evaluate_drops_non_us():
    assert evaluate(_job(location="London, UK"), CFG).reason == "location:non_us"


def test_evaluate_flags_ambiguous_location():
    v = evaluate(_job(location="Remote"), CFG)
    assert v.keep and "loc?" in v.flags


def test_evaluate_red_flag_drop_vs_flag():
    j = _job(description="We need 9+ years of experience in JavaScript.")
    assert evaluate(j, CFG).reason == "red-flag:8+yrs"
    d = copy.deepcopy(RAW)
    d["red_flags"]["mode"] = "flag"
    v = evaluate(_job(description="We need 9+ years of experience in JavaScript."), FilterConfig.from_dict(d))
    assert v.keep and "8+yrs" in v.flags


@pytest.mark.parametrize(
    "title",
    [
        "Software Engineer, Vulnerability Management",
        "Software Engineer, Runtimes",
        "Software Engineer, Fraud Detection",
    ],
)
def test_more_swe_specialties_dropped(title):
    assert classify_title(title, CFG).reason == "title-swe-specialty"


@pytest.mark.parametrize(
    "location, expected",
    [
        ("Remote - Asia Only", "non_us"),
        ("Remote - Anywhere in the World", "remote_unspecified"),
        ("Remote - Worldwide", "remote_unspecified"),
        ("Remote - India, United States", "us_remote"),
        ("Remote - USA Only", "us_remote"),
        ("Remote - US Only", "us_remote"),
        ("Bratislava, Slovakia", "non_us"),
        ("Aveiro", "non_us"),
        ("Kraków", "non_us"),
    ],
)
def test_remote_board_locations(location, expected):
    assert classify_location(location, True, None) == expected


def test_quantum_applications_engineer_not_generic_swe():
    assert not classify_title("Senior Quantum Applications Engineer", CFG).keep


@pytest.mark.parametrize(
    "title, keep",
    [
        ("Test Automation Engineer", True),
        ("QA Automation Engineer", True),
        ("Automation Test Engineer", True),
        ("Senior Process Automation Engineer (Power Apps, Power Automate)", False),
        ("Marketing Automation Engineer", False),
    ],
)
def test_automation_means_test_automation(title, keep):
    assert classify_title(title, CFG).keep is keep
