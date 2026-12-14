"""Keyword rules that tag each job with a function and seniority for the board's filters."""
import re

FUNCTIONS = [
    ("Engineering", r"engineer|developer|devops|\bsre\b|architect|software|firmware|qa\b|android|ios\b|full[- ]?stack|back[- ]?end|front[- ]?end|circuit|photonics|cmos|hardware|systems integration"),
    ("Clinical", r"dietitian|clinician|doula|nurse|\brn\b|therapist|lactation|physician|medical|clinical|counselor|psychologist"),
    ("Legal", r"counsel|paralegal|legal|attorney|compliance"),
    ("Data", r"\bdata\b|analytics|analyst|machine learning|\bml\b|scientist|\brisk\b"),
    ("Design", r"design|\bux\b|\bui\b|creative|photographer|video editor|editor"),
    ("Product", r"product manager|product owner|\bproduct\b"),
    ("Sales", r"sales|account executive|account manager|\bsdr\b|\bbdr\b|business development|partnerships|enrollment"),
    ("Marketing", r"marketing|growth|brand|content|social media|communications|\bseo\b|creator|writer"),
    ("Customer Success", r"customer|support|success|client|onboarding|implementation"),
    ("Finance", r"finance|accountant|accounting|accounts payable|controller|\bcfo\b|fp&a|payroll|underwrit|originations"),
    ("HR", r"talent|recruit|people|\bhr\b|human resources"),
    ("Operations", r"operations|\bops\b|logistics|fleet|driver|supply|warehouse|coordinator|\bcoo\b|chief of staff|strategy|strategist|program"),
]

SENIORITY = [
    ("Executive", r"\bchief\b|\bc[etofp]o\b|vice president|\bvp\b|founder|head of"),
    ("Director", r"director"),
    ("Lead / Manager", r"manager|\blead\b|principal|supervisor"),
    ("Senior", r"senior|\bsr\.?\b|staff"),
    ("Intern", r"intern\b|internship|co-op"),
    ("Entry", r"junior|\bjr\.?\b|associate|entry|new grad|\bi\b$"),
]


def _match(rules, text):
    for label, pattern in rules:
        if re.search(pattern, text, re.I):
            return label
    return None


def job_function(title, department=""):
    return _match(FUNCTIONS, title) or _match(FUNCTIONS, department or "") or "Other"


def seniority(title):
    return _match(SENIORITY, title) or "Mid"


def remote_from_location(location):
    loc = (location or "").lower()
    if "remote" in loc:
        return "Remote"
    if "hybrid" in loc:
        return "Hybrid"
    return None
