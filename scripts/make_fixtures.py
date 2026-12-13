"""Generate the bundled offline fixtures (synthetic, Adzuna-shaped job postings).

These are NOT real postings. They reproduce the exact Adzuna response shape (id, title,
company.display_name, location.display_name/area, created, salary_min/max,
salary_is_predicted, contract_time, description truncated to ~500 chars, redirect_url)
so the whole agent, the tests and the offline demo run without API keys.

Once you have Adzuna keys, record real responses with ``scripts/record_fixtures.py``.

Run:  python scripts/make_fixtures.py
"""

from __future__ import annotations

import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "src" / "scout" / "data"
GENERATED_AT = datetime(2026, 12, 13, 6, 0, tzinfo=timezone.utc)
rng = random.Random(42)
_next_id = [5100000000]

SKILLS = {
    "data_analyst": ["SQL", "Excel", "MS Excel", "Power BI", "PowerBI", "Tableau", "Python", "Pandas", "Statistics",
                     "Looker", "Google Analytics", "R", "PostgreSQL", "Postgres", "MySQL", "ETL", "A/B testing",
                     "Data visualisation", "BigQuery", "Snowflake", "dashboarding", "VBA"],
    "business_analyst": ["Requirements gathering", "JIRA", "SQL", "Excel", "Agile", "Stakeholder management", "BPMN", "Power BI"],
    "data_scientist": ["Python", "Machine Learning", "TensorFlow", "PyTorch", "SQL", "Statistics", "scikit-learn", "NLP"],
    "data_engineer": ["Python", "Spark", "PySpark", "Airflow", "AWS", "SQL", "Kafka", "Snowflake", "dbt", "Databricks"],
    "software_engineer": ["Python", "Java", "JavaScript", "JS", "TypeScript", "React", "React.js", "Node.js", "NodeJS", "AWS",
                          "Docker", "Kubernetes", "k8s", "Go", "Golang", "C#", ".NET", "SQL", "PostgreSQL", "Postgres",
                          "microservices", "REST APIs", "CI/CD", "Git", "GCP", "Azure"],
    "civil_engineer": ["AutoCAD", "Civil 3D", "PE license", "EIT", "MicroStation", "stormwater design", "TxDOT standards", "project management"],
    "mechanical_engineer": ["SolidWorks", "AutoCAD", "GD&T", "FEA", "HVAC", "ANSYS", "PE license", "manufacturing processes"],
    "nurse": ["BLS", "ACLS", "RN license", "EMR", "Epic", "patient care", "IV therapy", "PALS", "telemetry", "BSN"],
    "actuary": ["Actuarial exams", "IFoA", "Excel", "VBA", "Prophet", "R", "SQL", "pricing", "reserving", "IRDAI regulations"],
    "manager": ["Team leadership", "Stakeholder management", "P&L", "Excel", "CRM", "Salesforce", "Budgeting", "Agile"],
}

IN_COMPANIES = ["Infosys", "Tata Consultancy Services", "Accenture", "Flipkart", "Swiggy", "Razorpay", "PhonePe", "Myntra",
                "Wipro", "Deloitte", "EY", "Fractal Analytics", "Mu Sigma", "Tiger Analytics", "Amazon", "Walmart Global Tech",
                "Capgemini", "HCLTech", "Zomato", "Meesho", "CRED", "Genpact", "KPMG", "Cognizant", "Target India",
                "Uber", "Ola", "Dunzo", "ZS Associates", "LatentView Analytics"]
US_COMPANIES = ["Dell Technologies", "Oracle", "Indeed", "Apple", "Tesla", "H-E-B", "USAA", "AT&T", "Texas Instruments",
                "ExxonMobil", "Chevron", "Southwest Airlines", "Charles Schwab", "Rackspace", "Atlassian", "IBM",
                "Kimley-Horn", "Jacobs", "AECOM", "Freese and Nichols", "Halff", "Lockheed Martin", "Bechtel",
                "Robert Half", "Insight Global", "TEKsystems", "Toyota North America", "Capital One", "JPMorgan Chase", "Google"]
NURSE_COMPANIES = ["Cleveland Clinic", "OhioHealth", "Mercy Health", "University Hospitals", "Nationwide Children's Hospital",
                   "Cincinnati Children's", "TriHealth", "Kettering Health", "Aya Healthcare", "Premier Health", "ProMedica"]
GB_COMPANIES = ["Revolut", "Monzo", "Deliveroo", "Wise", "BBC", "Ocado Technology", "Sky", "Barclays", "HSBC", "Lloyds Banking Group",
                "ThoughtWorks", "Starling Bank", "Checkout.com", "Arm", "Hays", "Harnham", "Burns Sheehan", "Amazon", "Google",
                "Meta", "Bloomberg", "Palantir", "Marshall Wace", "Depop", "Bumble", "Cleo", "GoCardless", "Zopa", "Octopus Energy", "ASOS"]

PHRASES = [
    "We are looking for a {title} to join our growing team in {city}.",
    "{company} is hiring a {title} for its {city} office.",
    "Exciting opportunity for a {title} at {company}, {city}.",
    "Join {company} as a {title} and help shape data-driven decisions.",
]
DUTIES = [
    "You will work closely with product and business stakeholders.",
    "The role involves building reports and owning key metrics.",
    "You will collaborate with cross-functional teams in an agile setup.",
    "Responsibilities include end-to-end ownership of deliverables.",
    "This is a {mode} role with flexible hours.",
]


def _id() -> str:
    _next_id[0] += rng.randint(3, 977)
    return str(_next_id[0])


def _days_ago() -> int:
    # skewed recent: half within 2 weeks
    return min(int(rng.expovariate(1 / 13)), 75)


def make_posting(title, company, city, region, country_name, family, salary, extra_text="", contract_time="full_time", mode=None):
    mode = mode or rng.choice(["on-site", "on-site", "hybrid", "remote"])
    skills = rng.sample(SKILLS[family], k=min(len(SKILLS[family]), rng.randint(3, 6)))
    desc = " ".join([
        rng.choice(PHRASES).format(title=title, company=company, city=city),
        rng.choice(DUTIES).format(mode=mode),
        "Requirements: " + ", ".join(skills) + ".",
        extra_text,
        "Strong communication skills and attention to detail are essential. Apply now to be considered for this position and",
    ]).strip()
    if len(desc) > 480:
        desc = desc[:480]
    desc = desc.rstrip() + "…"
    created = GENERATED_AT - timedelta(days=_days_ago(), hours=rng.randint(0, 23))
    pid = _id()
    smin, smax, predicted = salary
    row = {
        "__CLASS__": "Adzuna::API::Response::Job",
        "id": pid,
        "adref": f"eyJhbGciOiJIUzI1NiJ9.{pid}",
        "title": title if rng.random() > 0.15 else title.replace(title.split()[-1], f"<strong>{title.split()[-1]}</strong>"),
        "description": desc,
        "created": created.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "company": {"__CLASS__": "Adzuna::API::Response::Company", "display_name": company},
        "location": {"__CLASS__": "Adzuna::API::Response::Location", "display_name": f"{city}, {region}",
                     "area": [country_name, region, city]},
        "category": {"__CLASS__": "Adzuna::API::Response::Category", "label": "IT Jobs" if family in {"software_engineer", "data_engineer"} else "Other/General Jobs", "tag": "it-jobs"},
        "contract_time": contract_time,
        "redirect_url": f"https://www.adzuna.example/details/{pid}",
        "salary_is_predicted": "1" if predicted else "0",
    }
    if smin is not None:
        row["salary_min"] = smin
    if smax is not None:
        row["salary_max"] = smax
    if rng.random() < 0.3:
        row["contract_type"] = "permanent"
    return row


def salary(low, high, p_disclosed, p_predicted, round_to=1000, period_scale=1.0):
    r = rng.random()
    if r < p_disclosed:
        a = rng.uniform(low, high)
        b = a * rng.uniform(1.05, 1.4)
        return round(a * period_scale / round_to) * round_to, round(b * period_scale / round_to) * round_to, False
    if r < p_disclosed + p_predicted:
        a = round(rng.uniform(low, high) / round_to) * round_to
        return a, a, True
    return None, None, False


def seniorise(base, p=0.35):
    r = rng.random()
    if r < p * 0.6:
        return "Senior " + base
    if r < p * 0.8:
        return "Junior " + base
    if r < p:
        return "Lead " + base
    return base


def build_in():
    rows = []
    blr = ("Bangalore", "Karnataka")
    for _ in range(150):
        t = rng.choice(["Data Analyst"] * 5 + ["Business Data Analyst", "Product Data Analyst", "Data Analyst - SQL", "Data Analyst II"])
        t = seniorise(t)
        s = salary(450000, 1600000, 0.32, 0.5)
        if rng.random() < 0.04 and s[0]:
            s = (rng.choice([30000, 35000, 40000, 45000]), rng.choice([50000, 55000, 60000]), False)  # monthly values
        rows.append(make_posting(t, rng.choice(IN_COMPANIES), *blr, "India", "data_analyst", s))
    # near-duplicates (same company + title + location, different id)
    for r in rng.sample(rows, 12):
        d = dict(r)
        d["id"] = _id()
        rows.append(d)
    for title, fam, n in [("Business Analyst", "business_analyst", 30), ("Data Scientist", "data_scientist", 20),
                          ("Data Engineer", "data_engineer", 25), ("Software Engineer", "software_engineer", 80)]:
        for _ in range(n):
            rows.append(make_posting(seniorise(title), rng.choice(IN_COMPANIES), *blr, "India", fam,
                                     salary(600000, 3000000, 0.3, 0.5)))
    for city, region in [("Mumbai", "Maharashtra"), ("Pune", "Maharashtra"), ("Hyderabad", "Telangana"), ("Gurgaon", "Haryana")]:
        for _ in range(18):
            rows.append(make_posting(seniorise("Data Analyst"), rng.choice(IN_COMPANIES), city, region, "India", "data_analyst",
                                     salary(400000, 1500000, 0.3, 0.5)))
        for _ in range(10):
            rows.append(make_posting(rng.choice(["Product Manager", "Sales Manager", "Operations Manager", "Project Manager"]),
                                     rng.choice(IN_COMPANIES), city, region, "India", "manager", salary(900000, 3500000, 0.3, 0.5)))
    # niche: actuaries. 3 in Kochi, 2 elsewhere in Kerala, ~24 across India
    for city, region, n in [("Kochi", "Kerala", 3), ("Thiruvananthapuram", "Kerala", 2), ("Mumbai", "Maharashtra", 9),
                            ("Gurgaon", "Haryana", 8), ("Bangalore", "Karnataka", 7)]:
        for _ in range(n):
            rows.append(make_posting(rng.choice(["Actuary", "Actuarial Analyst", "Senior Actuarial Analyst", "Pricing Actuary"]),
                                     rng.choice(["Swiss Re", "Munich Re", "WTW", "Milliman", "Aon", "HDFC Life", "ICICI Lombard", "EXL"]),
                                     city, region, "India", "actuary", salary(800000, 3000000, 0.25, 0.5)))
    return rows


def build_us():
    rows = []
    tx = [("Austin", "Texas", 70), ("Houston", "Texas", 40), ("Dallas", "Texas", 50), ("San Antonio", "Texas", 15)]
    for city, region, n in tx:
        for _ in range(n):
            t = rng.choice(["Software Engineer"] * 4 + ["Software Developer", "Backend Software Engineer", "Full Stack Engineer", "Software Engineer II"])
            rows.append(make_posting(seniorise(t), rng.choice(US_COMPANIES), city, region, "US", "software_engineer",
                                     salary(95000, 175000, 0.45, 0.4)))
        for _ in range(n // 3):
            rows.append(make_posting(seniorise("Civil Engineer"), rng.choice(US_COMPANIES[16:23]), city, region, "US", "civil_engineer",
                                     salary(70000, 130000, 0.4, 0.4)))
            rows.append(make_posting(seniorise("Mechanical Engineer"), rng.choice(US_COMPANIES), city, region, "US", "mechanical_engineer",
                                     salary(72000, 135000, 0.4, 0.4)))
    for _ in range(40):
        rows.append(make_posting(seniorise("Software Engineer"), rng.choice(US_COMPANIES), rng.choice(["San Francisco", "San Jose", "Los Angeles"]),
                                 "California", "US", "software_engineer", salary(130000, 220000, 0.6, 0.3)))
    oh = [("Columbus", 30), ("Cleveland", 25), ("Cincinnati", 20), ("Dayton", 8)]
    for city, n in oh:
        for _ in range(n):
            t = rng.choice(["Registered Nurse", "Registered Nurse - ICU", "RN - Med Surg", "Travel Registered Nurse", "Registered Nurse (Night Shift)"])
            if rng.random() < 0.6:  # hourly pay, disclosed
                a = round(rng.uniform(31, 52), 2)
                s = (a, round(a * rng.uniform(1.05, 1.3), 2), False)
                extra = "Pay: ${:.2f} per hour.".format(a)
            else:
                s = salary(68000, 98000, 0.3, 0.5)
                extra = ""
            rows.append(make_posting(t, rng.choice(NURSE_COMPANIES), city, "Ohio", "US", "nurse", s, extra_text=extra,
                                     contract_time=rng.choice(["full_time", "full_time", "part_time"]), mode="on-site"))
    for _ in range(40):
        rows.append(make_posting(seniorise("Data Analyst"), rng.choice(US_COMPANIES), rng.choice(["Austin", "Dallas", "Houston"]),
                                 "Texas", "US", "data_analyst", salary(60000, 110000, 0.45, 0.4)))
    return rows


def build_gb():
    rows = []
    for _ in range(270):
        t = rng.choice(["Software Engineer"] * 5 + ["Backend Software Engineer", "Software Developer", "Full Stack Software Engineer", "Platform Engineer"])
        if rng.random() < 0.07:  # contractor day rates
            a = rng.choice([400, 450, 500, 550, 600])
            s, extra, ct = (a, a + rng.choice([50, 100, 150]), False), "Outside IR35, £{}-{} per day.".format(a, a + 100), "contract"
        else:
            s, extra, ct = salary(45000, 105000, 0.55, 0.35), "", "full_time"
        team = rng.choice(["Payments", "Platform", "Data", "Mobile", "Growth", "Identity", "Search", "Infrastructure",
                           "Risk", "Checkout", "Core Banking", "Developer Experience", "Trading", "Ads", "ML Platform"])
        t = f"{seniorise(t)} - {team}" if rng.random() < 0.85 else seniorise(t)
        rows.append(make_posting(t, rng.choice(GB_COMPANIES), "London", "UK", "UK", "software_engineer", s, extra_text=extra,
                                 contract_time="full_time" if ct == "full_time" else "contract"))
    for _ in range(40):
        rows.append(make_posting(seniorise("Data Analyst"), rng.choice(GB_COMPANIES), "London", "UK", "UK", "data_analyst",
                                 salary(32000, 65000, 0.5, 0.35)))
    # fix GB area shape: ["UK", "London"]
    for r in rows:
        r["location"]["area"] = ["UK", "London"]
        r["location"]["display_name"] = rng.choice(["London", "Central London", "City Of London, London"])
    return rows


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    for cc, builder in [("in", build_in), ("us", build_us), ("gb", build_gb)]:
        rows = builder()
        rng.shuffle(rows)
        blob = {"_note": "SYNTHETIC Adzuna-shaped fixtures for tests/offline demo. Not real postings.",
                "generated_at": GENERATED_AT.isoformat(), "country": cc, "count": len(rows), "results": rows}
        (OUT / f"adzuna_{cc}.json").write_text(json.dumps(blob, indent=1))
        print(f"adzuna_{cc}.json: {len(rows)} postings")


if __name__ == "__main__":
    main()
