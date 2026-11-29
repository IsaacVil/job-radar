import re

# Every job belongs to a tier, and it is announced wrapped in that tier's emoji.
# The "Superespeciales" are internships at the companies the radar was built for most (Microsoft and
# Amazon), the "Especiales" are the companies the radar was built for, the "Semiespeciales" come
# right after, and every other one is a "normal" job.
SUPER_SPECIAL_COMPANIES = {"microsoft", "amazon"}
SPECIAL_COMPANIES = {"intel", "microsoft", "p&g", "amazon"}
SEMI_SPECIAL_COMPANIES = {"konrad", "cisco", "hp", "moody's", "hpe", "boston scientific", "stryker"}

# Whole words only, so "intern" never matches "internal" or "international"
INTERN_PATTERN = re.compile(
    r"\b(intern|interns|internship|internships|pasant[ií]a|pasante|practicante|co-op)\b",
    re.IGNORECASE
)

SUPER_SPECIAL_EMOJI = "🌟"
SPECIAL_EMOJI = "😛"
SEMI_SPECIAL_EMOJI = "🧛‍♀️"
NORMAL_EMOJI = "🦨"


def _company(job_or_company):
    company = job_or_company.get("company") if isinstance(job_or_company, dict) else job_or_company
    return (company or "").strip().lower()


def is_intern(title):
    return bool(INTERN_PATTERN.search(title or ""))


def is_super_special(job):
    """An internship at Microsoft or Amazon."""
    return _company(job) in SUPER_SPECIAL_COMPANIES and is_intern(job.get("title"))


def is_special(company):
    return _company(company) in SPECIAL_COMPANIES


def tier_emoji(job):
    if is_super_special(job):
        return SUPER_SPECIAL_EMOJI
    name = _company(job)
    if name in SPECIAL_COMPANIES:
        return SPECIAL_EMOJI
    if name in SEMI_SPECIAL_COMPANIES:
        return SEMI_SPECIAL_EMOJI
    return NORMAL_EMOJI


def label_title(job):
    """Wrap the title in the emoji of its tier: "🌟 Software Engineer Intern 🌟", "😛 ... 😛", "🧛‍♀️ ... 🧛‍♀️" or "🦨 ... 🦨"."""
    emoji = tier_emoji(job)
    return f"{emoji} {job['title']} {emoji}"


def sort_by_tier(jobs):
    """Super special jobs first, so they lead the notification."""
    return sorted(jobs, key=lambda job: not is_super_special(job))


def label_batch(jobs, text):
    """Header for a batch of jobs from one company: super special if any job in it is."""
    company = jobs[0]["company"]
    if any(is_super_special(job) for job in jobs):
        return f"{SUPER_SPECIAL_EMOJI} {text} (INTERN) {SUPER_SPECIAL_EMOJI}"
    emoji = tier_emoji({"company": company, "title": ""})
    return f"{emoji} {text} {emoji}"
