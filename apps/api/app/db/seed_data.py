"""Starter data for local dev / early launch. Domain-agnostic per BRD §3.3 —
this is not a software-only taxonomy, since the platform explicitly targets
commerce, design, management, healthcare, and teaching candidates too.
"""

STARTER_SKILLS: list[dict] = [
    # Software / Engineering
    {"canonical_name": "Python", "aliases": ["python3", "py"], "domain": "software"},
    {"canonical_name": "JavaScript", "aliases": ["js", "ecmascript"], "domain": "software"},
    {"canonical_name": "TypeScript", "aliases": ["ts"], "domain": "software"},
    {"canonical_name": "React", "aliases": ["react.js", "reactjs"], "domain": "software"},
    {"canonical_name": "Node.js", "aliases": ["nodejs", "node"], "domain": "software"},
    {"canonical_name": "Java", "aliases": [], "domain": "software"},
    {"canonical_name": "C++", "aliases": ["cpp"], "domain": "software"},
    {"canonical_name": "C#", "aliases": ["csharp", "c sharp"], "domain": "software"},
    {"canonical_name": "Go", "aliases": ["golang"], "domain": "software", "match_case": True},
    {"canonical_name": "Django", "aliases": [], "domain": "software"},
    {"canonical_name": "FastAPI", "aliases": [], "domain": "software"},
    {"canonical_name": "Spring Boot", "aliases": ["spring"], "domain": "software"},
    {"canonical_name": "SQL", "aliases": [], "domain": "software"},
    {"canonical_name": "PostgreSQL", "aliases": ["postgres"], "domain": "software"},
    {"canonical_name": "MongoDB", "aliases": ["mongo"], "domain": "software"},
    {"canonical_name": "Docker", "aliases": [], "domain": "software"},
    {"canonical_name": "Kubernetes", "aliases": ["k8s"], "domain": "software"},
    {"canonical_name": "AWS", "aliases": ["amazon web services"], "domain": "software"},
    {"canonical_name": "Git", "aliases": [], "domain": "software"},
    {"canonical_name": "REST API", "aliases": ["rest apis", "restful api"], "domain": "software"},
    {"canonical_name": "Android Development", "aliases": ["android"], "domain": "software"},
    {"canonical_name": "iOS Development", "aliases": ["ios", "swift"], "domain": "software"},
    {"canonical_name": "Machine Learning", "aliases": ["ml"], "domain": "software"},
    {"canonical_name": "Deep Learning", "aliases": [], "domain": "software"},
    # Data
    {"canonical_name": "Data Analysis", "aliases": ["data analytics"], "domain": "data"},
    {"canonical_name": "Excel", "aliases": ["microsoft excel", "ms excel"], "domain": "data", "match_case": True},
    {"canonical_name": "Power BI", "aliases": ["powerbi"], "domain": "data"},
    {"canonical_name": "Tableau", "aliases": [], "domain": "data"},
    {"canonical_name": "R", "aliases": [], "domain": "data", "match_case": True},
    {"canonical_name": "Statistics", "aliases": ["statistical analysis"], "domain": "data"},
    {"canonical_name": "Data Visualization", "aliases": [], "domain": "data"},
    {"canonical_name": "ETL", "aliases": ["extract transform load"], "domain": "data"},
    # Design
    {"canonical_name": "Figma", "aliases": [], "domain": "design"},
    {"canonical_name": "Adobe Photoshop", "aliases": ["photoshop"], "domain": "design"},
    {"canonical_name": "Adobe Illustrator", "aliases": ["illustrator"], "domain": "design"},
    {"canonical_name": "UI Design", "aliases": ["user interface design"], "domain": "design"},
    {"canonical_name": "UX Design", "aliases": ["user experience design"], "domain": "design"},
    {"canonical_name": "Wireframing", "aliases": [], "domain": "design"},
    {"canonical_name": "Graphic Design", "aliases": [], "domain": "design"},
    # Marketing
    {"canonical_name": "SEO", "aliases": ["search engine optimization"], "domain": "marketing"},
    {"canonical_name": "Content Marketing", "aliases": [], "domain": "marketing"},
    {"canonical_name": "Social Media Marketing", "aliases": ["smm"], "domain": "marketing"},
    {"canonical_name": "Google Ads", "aliases": ["adwords"], "domain": "marketing"},
    {"canonical_name": "Email Marketing", "aliases": [], "domain": "marketing"},
    {"canonical_name": "Copywriting", "aliases": [], "domain": "marketing"},
    {"canonical_name": "Market Research", "aliases": [], "domain": "marketing"},
    # Finance
    {"canonical_name": "Financial Modeling", "aliases": [], "domain": "finance"},
    {"canonical_name": "Financial Analysis", "aliases": [], "domain": "finance"},
    {"canonical_name": "Accounting", "aliases": [], "domain": "finance"},
    {"canonical_name": "Tally", "aliases": ["tally erp"], "domain": "finance"},
    {"canonical_name": "Bookkeeping", "aliases": [], "domain": "finance"},
    {"canonical_name": "Taxation", "aliases": ["tax filing"], "domain": "finance"},
    {"canonical_name": "Auditing", "aliases": [], "domain": "finance"},
    {"canonical_name": "Investment Banking", "aliases": [], "domain": "finance"},
    # Sales / Business
    {"canonical_name": "Sales", "aliases": ["business development"], "domain": "sales"},
    {"canonical_name": "Negotiation", "aliases": [], "domain": "sales"},
    {"canonical_name": "CRM", "aliases": ["customer relationship management"], "domain": "sales"},
    {"canonical_name": "Salesforce", "aliases": [], "domain": "sales"},
    {"canonical_name": "Account Management", "aliases": [], "domain": "sales"},
    # Operations / Management
    {"canonical_name": "Project Management", "aliases": [], "domain": "operations"},
    {"canonical_name": "Agile", "aliases": ["scrum"], "domain": "operations"},
    {"canonical_name": "Supply Chain Management", "aliases": ["scm"], "domain": "operations"},
    {"canonical_name": "Logistics", "aliases": [], "domain": "operations"},
    {"canonical_name": "Inventory Management", "aliases": [], "domain": "operations"},
    {"canonical_name": "Six Sigma", "aliases": [], "domain": "operations"},
    # Healthcare
    {"canonical_name": "Patient Care", "aliases": [], "domain": "healthcare"},
    {"canonical_name": "Clinical Research", "aliases": [], "domain": "healthcare"},
    {"canonical_name": "Nursing", "aliases": [], "domain": "healthcare"},
    {"canonical_name": "Medical Coding", "aliases": [], "domain": "healthcare"},
    {"canonical_name": "Pharmacology", "aliases": [], "domain": "healthcare"},
    # Teaching / Education
    {"canonical_name": "Curriculum Development", "aliases": [], "domain": "education"},
    {"canonical_name": "Classroom Management", "aliases": [], "domain": "education"},
    {"canonical_name": "Lesson Planning", "aliases": [], "domain": "education"},
    {"canonical_name": "Academic Counseling", "aliases": [], "domain": "education"},
    # HR / Legal
    {"canonical_name": "Recruitment", "aliases": ["talent acquisition"], "domain": "hr"},
    {"canonical_name": "Employee Onboarding", "aliases": ["onboarding"], "domain": "hr"},
    {"canonical_name": "Payroll Management", "aliases": ["payroll"], "domain": "hr"},
    {"canonical_name": "Contract Drafting", "aliases": [], "domain": "legal"},
    {"canonical_name": "Legal Research", "aliases": [], "domain": "legal"},
    {"canonical_name": "Compliance", "aliases": ["regulatory compliance"], "domain": "legal"},
    # Cross-cutting soft skills
    {"canonical_name": "Communication", "aliases": [], "domain": "general"},
    {"canonical_name": "Leadership", "aliases": [], "domain": "general"},
    {"canonical_name": "Problem Solving", "aliases": [], "domain": "general"},
    {"canonical_name": "Teamwork", "aliases": ["collaboration"], "domain": "general"},
    {"canonical_name": "Time Management", "aliases": [], "domain": "general"},
    {"canonical_name": "Public Speaking", "aliases": ["presentation skills"], "domain": "general"},
]

# Candidate Greenhouse company board tokens (BRD Tier A #1). Validated live
# during P1 build verification (2026-08-05): 17/20 confirmed reachable,
# ingesting 3,090 real live jobs — past the BRD §8.2 2,000-job launch bar.
# "doordash", "notion", "snap" 404'd (wrong/not-public board tokens) and
# were dropped rather than kept as silently-broken candidates.
GREENHOUSE_COMPANY_CANDIDATES: list[str] = [
    "stripe",
    "airbnb",
    "robinhood",
    "coinbase",
    "figma",
    "asana",
    "gitlab",
    "elastic",
    "cloudflare",
    "affirm",
    "instacart",
    "discord",
    "pinterest",
    "reddit",
    "twitch",
    "dropbox",
    "lyft",
]
