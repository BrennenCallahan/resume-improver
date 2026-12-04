"""Skill display names and skills mined from the resume's own text."""

from __future__ import annotations

from ..language.vocab import find_lexicon_terms

ACRONYMS = {"sql", "nlp", "etl", "aws", "gcp", "kpi", "okr", "roi", "crm", "erp", "hris", "iam", "siem", "sre",
            "css", "html", "php", "vba", "sdlc", "tdd", "oop", "llm", "itil", "gaap", "emr", "hipaa", "cpr",
            "b2b", "saas", "seo", "sem", "vpn", "tcp/ip", "ci/cd", "mlops", "dbt", "api", "apis", "sap",
            "ux", "ui"}

SPECIAL_CASE = {"power bi": "Power BI", "a/b testing": "A/B testing", "node.js": "Node.js",
                "next.js": "Next.js", "postgresql": "PostgreSQL", "mysql": "MySQL", "mongodb": "MongoDB",
                "tensorflow": "TensorFlow", "pytorch": "PyTorch", "javascript": "JavaScript",
                "typescript": "TypeScript", "github actions": "GitHub Actions", "nosql": "NoSQL",
                "rest api": "REST API", "rest apis": "REST APIs", "bigquery": "BigQuery",
                "sharepoint": "SharePoint", "servicenow": "ServiceNow", "hubspot": "HubSpot",
                "graphql": "GraphQL", "fastapi": "FastAPI", "power query": "Power Query",
                "power automate": "Power Automate", "google analytics": "Google Analytics", ".net": ".NET",
                "c++": "C++", "c#": "C#", "golang": "Golang", "scikit-learn": "scikit-learn"}


# Lexicon words that also have ordinary meanings; never auto-added to Skills.
AMBIGUOUS = {"lean", "epic", "spring", "swift", "sketch", "rust", "communication", "training", "sales",
             "audit", "tools", "triage"}


def display_skill(surface):
    """Display capitalization for a skill as written in the resume."""
    s = surface.strip()
    low = s.lower()
    if low in SPECIAL_CASE:
        return SPECIAL_CASE[low]
    if low in ACRONYMS:
        return s.upper()
    return (s[:1].upper() + s[1:]) if s == low else s


def mine_skills(P, existing):
    """Skills the person already wrote in their experience/summary but left out of the Skills list."""
    text = " ".join([P.summary] + [b for e in P.entries for b in e.bullets]
                    + [p for e in P.entries for p in e.paragraphs])
    have = {s.lower() for s in existing}
    out = []
    for term, (_count, surf) in sorted(find_lexicon_terms(text).items(), key=lambda kv: (-kv[1][0], kv[0])):
        if term in AMBIGUOUS or term in have or surf.lower() in have:
            continue
        out.append(display_skill(surf))
    return out
