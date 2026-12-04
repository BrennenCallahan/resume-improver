"""Word lists: stop words, section-heading aliases and the skills lexicon."""

from __future__ import annotations

import re

STOPWORDS = set("""a about above after again all also am an and any are as at be because been before being below
between both but by can could did do does doing down during each few for from further had has have having he her
here hers him his how i if in into is it its just me more most my no nor not now of off on once only or other our
out over own same she should so some such than that the their them then there these they this those through to too
under until up very was we were what when where which while who whom why will with would you your
experience ability skills skill team work strong years year role position job company candidate including etc
preferred required requirements requirement responsibilities qualifications qualification must able new using
working knowledge understanding good excellent environment opportunity benefits join looking seeking across
within based related plus well need needs help ensure support applicants apply equal employer employment
degree bachelor bachelors master masters minimum relevant demonstrated proven display responsible
across strong""".split())

SECTION_ALIASES = {
    "summary": ["summary", "professional summary", "executive summary", "career summary", "profile",
                "professional profile", "about me", "about", "objective", "career objective",
                "professional objective", "personal statement", "overview",
                "summary of qualifications", "qualifications summary"],
    "experience": ["experience", "work experience", "professional experience", "employment history",
                   "work history", "employment", "career history", "relevant experience",
                   "professional background", "employment experience"],
    "education": ["education", "academic background", "education and training",
                  "academic qualifications", "education and certifications", "educational background",
                  "academics", "academic history"],
    "skills": ["skills", "technical skills", "core competencies", "key skills", "skills and tools",
               "technologies", "areas of expertise", "competencies", "skills and abilities",
               "tools and technologies", "technical proficiencies", "core skills",
               "skills and technologies", "technical expertise", "expertise", "tools",
               "technical skills and tools", "skills summary"],
    "projects": ["projects", "selected projects", "personal projects", "key projects",
                 "academic projects", "relevant projects", "side projects"],
    "certifications": ["certifications", "licenses and certifications", "certificates",
                       "certifications and licenses", "professional certifications", "licenses",
                       "training and certifications", "certifications and training"],
    "awards": ["awards", "honors", "honors and awards", "awards and honors",
               "awards and achievements", "recognition"],
    "publications": ["publications", "presentations", "publications and presentations"],
    "volunteer": ["volunteer", "volunteering", "volunteer experience", "community involvement",
                  "volunteer work"],
    "languages": ["languages"],
    "interests": ["interests", "hobbies", "hobbies and interests", "personal interests",
                  "activities", "extracurricular activities"],
}

ALIAS_MAP = {a: k for k, v in SECTION_ALIASES.items() for a in v}

CANON_TITLE = {"summary": "Professional Summary", "experience": "Work Experience",
               "education": "Education", "skills": "Skills", "projects": "Projects",
               "certifications": "Certifications", "awards": "Awards",
               "publications": "Publications", "volunteer": "Volunteer Experience",
               "languages": "Languages", "interests": "Interests"}


# Creative headings ATS parsers often fail to map -> best guess of what they are.
CREATIVE_HEADINGS = {
    "my journey": "experience", "where ive worked": "experience", "where i have worked": "experience",
    "what ive done": "experience", "career journey": "experience", "my experience": "experience",
    "expertise and impact": "experience", "toolbox": "skills", "my toolbox": "skills",
    "superpowers": "skills", "my superpowers": "skills", "what i do": "summary",
    "what i bring": "summary", "my story": "summary", "hire me": "summary",
    "why hire me": "summary", "fun facts": "interests", "things i do": "summary",
}

SECTION_ORDER_OUT = ["summary", "skills", "experience", "education", "projects", "certifications",
                     "awards", "publications", "volunteer", "languages", "interests"]

LEXICON_RAW = """python,java,javascript,typescript,c++,c#,golang,rust,ruby,php,swift,kotlin,scala,matlab,sql,nosql,
mysql,postgresql,postgres,mongodb,redis,elasticsearch,oracle,sqlite,snowflake,bigquery,redshift,spark,hadoop,kafka,
airflow,dbt,etl,pandas,numpy,scikit-learn,tensorflow,pytorch,keras,machine learning,deep learning,nlp,
computer vision,data science,data analysis,data engineering,data visualization,statistics,a/b testing,tableau,
power bi,looker,excel,vba,react,angular,vue,node.js,next.js,django,flask,fastapi,spring,.net,html,css,sass,graphql,
rest api,rest apis,microservices,aws,azure,gcp,docker,kubernetes,terraform,ansible,jenkins,ci/cd,github actions,
git,linux,bash,unix,devops,sre,monitoring,grafana,prometheus,datadog,splunk,agile,scrum,kanban,jira,confluence,
figma,sketch,ux,ui,user research,wireframing,prototyping,cybersecurity,penetration testing,siem,iam,encryption,
networking,tcp/ip,vpn,cisco,itil,servicenow,salesforce,hubspot,sap,erp,crm,sharepoint,power automate,zapier,
project management,program management,product management,stakeholder management,budgeting,forecasting,
financial analysis,financial modeling,accounting,gaap,reconciliation,accounts payable,accounts receivable,payroll,
audit,compliance,risk management,contract negotiation,negotiation,procurement,vendor management,supply chain,
logistics,inventory management,operations management,process improvement,lean,six sigma,strategic planning,
business development,sales,lead generation,account management,customer success,customer service,b2b,saas,
market research,seo,sem,google analytics,content marketing,social media,email marketing,copywriting,
brand management,public relations,event planning,recruiting,talent acquisition,onboarding,employee relations,hris,
performance management,training,leadership,coaching,mentoring,change management,cross-functional collaboration,
communication,public speaking,patient care,emr,epic,clinical research,hipaa,cpr,phlebotomy,nursing,triage,
pharmacy,medical coding,teaching,curriculum development,classroom management,lesson planning,autocad,solidworks,
quality assurance,test automation,selenium,cypress,unit testing,manual testing,sdlc,tdd,oop,mlops,llm,
generative ai,power query,data modeling,data warehousing,business intelligence,kpi,okr,roi"""

LEXICON = [t.strip() for t in LEXICON_RAW.replace("\n", "").split(",") if t.strip()]


def term_regex(term, plural=False):
    """Whole-term regex that does not match inside longer words (so 'C' is not found in 'Cisco')."""
    body = re.escape(term) + (r"(?:s|es)?" if plural else "")
    return re.compile(r"(?<![A-Za-z0-9+#.])" + body + r"(?![A-Za-z0-9+#])", re.I)


_LEX_RX = [(t, term_regex(t)) for t in LEXICON]


def find_lexicon_terms(text):
    """term -> (count, surface form as written in the resume)"""
    found = {}
    for term, rx in _LEX_RX:
        ms = list(rx.finditer(text))
        if ms:
            found[term] = (len(ms), ms[0].group(0))
    return found
