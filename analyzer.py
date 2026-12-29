import re

SKILL_MAP = {
    "Software Engineer": ["python", "javascript", "react", "html", "css", "node.js", "aws", "docker", "sql", "git", "agile", "c++", "java"],
    "Data Scientist": ["python", "r", "sql", "machine learning", "statistics", "data analysis", "tensorflow", "pytorch", "pandas", "tableau"],
    "Teacher": ["lesson planning", "classroom management", "curriculum design", "grading", "special education", "pedagogy", "communication", "student evaluation"],
    "Nurse": ["patient care", "cpr", "vitals", "emr", "medication administration", "triage", "infection control", "phlebotomy"],
    "Pathologist": ["pathology", "histology", "cytology", "lab research", "microbiology", "genetics", "diagnostics", "pcr", "microscopy", "biopsy"],
    "Biologist": ["lab research", "microbiology", "genetics", "data analysis", "pcr", "pipetting", "scientific writing", "field work"],
    "Accountant": ["bookkeeping", "tax preparation", "financial reporting", "excel", "auditing", "quickbooks", "gaap", "reconciliation"],
    "Graphic Designer": ["adobe creative suite", "illustrator", "photoshop", "typography", "branding", "ui/ux", "layout design", "figma"],
    "Marketing Manager": ["seo", "content strategy", "social media", "market research", "campaign management", "google analytics", "b2b", "copywriting"],
    "Sales Representative": ["crm", "lead generation", "cold calling", "negotiation", "b2b sales", "customer", "closing", "salesforce"],
    "HR Specialist": ["talent acquisition", "onboarding", "employee relations", "payroll", "benefits", "compliance", "hiring", "interviews"],
    "Mechanical Engineer": ["cad", "solidworks", "thermodynamics", "manufacturing", "prototyping", "matlab", "fluid mechanics", "project management"],
    "Lawyer": ["legal research", "litigation", "contract drafting", "negotiation", "case management", "legal writing", "client counseling", "compliance"],
    "Chef": ["food safety", "menu planning", "inventory management", "culinary techniques", "baking", "line cook", "sanitation", "catering"],
    "Electrician": ["wiring", "troubleshooting", "blueprints", "safety codes", "installation", "circuitry", "maintenance", "power tools"],
    "Civil Engineer": ["autocad", "structural design", "project management", "surveying", "construction methods", "estimation", "materials testing"],
    "Architect": ["revit", "sketchup", "autocad", "building codes", "3d modeling", "project management", "sustainability", "interior design"],
    "Pharmacist": ["prescription", "counseling", "pharmacology", "inventory", "compliance", "immunization", "medication safety"],
    "Plumber": ["pipe fitting", "blueprint reading", "water systems", "drainage", "soldering", "maintenance", "troubleshooting", "safety codes"],
    "Writer": ["copywriting", "proofreading", "seo", "content creation", "ap style", "research", "grammar", "storytelling"],
    "Psychologist": ["counseling", "assessment", "therapy", "diagnostics", "empathy", "crisis intervention", "record keeping", "treatment planning"],
    "Doctor": ["diagnosis", "treatment", "patient care", "clinical", "medical license", "board certified", "surgery", "internal medicine", "emr", "pharmacology"],
}

GENERAL_SKILLS = ["communication", "problem solving", "leadership", "teamwork", "time management", "project management", "attention to detail"]

DISPLAY_OVERRIDES = {
    "javascript": "JavaScript",
    "node.js": "Node.js",
    "html": "HTML",
    "css": "CSS",
    "aws": "AWS",
    "sql": "SQL",
    "c++": "C++",
    "r": "R",
    "cpr": "CPR",
    "emr": "EMR",
    "pcr": "PCR",
    "gaap": "GAAP",
    "quickbooks": "QuickBooks",
    "ui/ux": "UI/UX",
    "seo": "SEO",
    "b2b": "B2B",
    "b2b sales": "B2B Sales",
    "crm": "CRM",
    "hr": "HR",
    "cad": "CAD",
    "solidworks": "SolidWorks",
    "matlab": "MATLAB",
    "autocad": "AutoCAD",
    "sketchup": "SketchUp",
    "3d modeling": "3D Modeling",
    "ap style": "AP Style",
    "tensorflow": "TensorFlow",
    "pytorch": "PyTorch",
}


def format_skill(skill: str) -> str:
    """Format a normalized skill name cleanly for display."""
    return DISPLAY_OVERRIDES.get(skill.lower(), skill.title())


def skill_in_text(skill: str, text_lower: str) -> bool:
    """Match a skill using alphanumeric boundaries to avoid substring false positives."""
    parts = [re.escape(part) for part in skill.lower().split()]
    pattern = r'(?<![a-z0-9])' + r'\s+'.join(parts) + r'(?![a-z0-9])'
    return re.search(pattern, text_lower) is not None


def extract_file_text(file_storage) -> tuple[str, int, str, str | None]:
    """Extract text from an uploaded PDF or TXT file, returning (text, size_bytes, file_type, error)."""
    filename = (file_storage.filename or '').strip()
    if not filename:
        return '', 0, 'text', None

    lower_name = filename.lower()
    raw = file_storage.read()
    file_size = len(raw)
    file_storage.stream.seek(0)

    if lower_name.endswith('.pdf'):
        try:
            import PyPDF2
            reader = PyPDF2.PdfReader(file_storage)
            pages_text = [page.extract_text() or '' for page in reader.pages]
            return '\n'.join(pages_text), file_size, 'pdf', None
        except Exception as e:
            return '', file_size, 'pdf', f'Could not read PDF file ({e}).'

    if lower_name.endswith('.txt'):
        try:
            return raw.decode('utf-8', errors='replace'), file_size, 'txt', None
        except Exception as e:
            return '', file_size, 'txt', f'Could not read TXT file ({e}).'

    return '', file_size, 'unknown', 'Unsupported file format. Please upload a .pdf or .txt file.'


def analyze_resume_text(stripped_text: str, roles: list[str], candidate_name: str = 'Analyzed Profile') -> dict:
    """Analyze resume text against target roles and return ATS score, skills, and job matches."""
    text_lower = stripped_text.lower()
    target = roles[0]

    required_skills = []
    for role in roles:
        mapped = SKILL_MAP.get(role, GENERAL_SKILLS)
        for skill in mapped:
            if skill not in required_skills:
                required_skills.append(skill)

    if not required_skills:
        required_skills = list(GENERAL_SKILLS)

    present_keys = [s for s in required_skills if skill_in_text(s, text_lower)]
    present = [format_skill(s) for s in present_keys]

    job_matches = []
    best_role = target
    best_present = -1
    best_total = 1
    best_ratio = 0.0

    for role in roles:
        r_mapped = SKILL_MAP.get(role, GENERAL_SKILLS)
        r_present = sum(1 for s in r_mapped if skill_in_text(s, text_lower))
        r_total = max(len(r_mapped), 1)
        r_ratio = r_present / float(r_total)
        r_match = int(min(round(20 + (r_ratio * 80)), 100))
        if r_ratio > best_ratio or (r_ratio == best_ratio and r_present > best_present):
            best_ratio = r_ratio
            best_role = role
            best_present = r_present
            best_total = r_total
        job_matches.append({
            'role': role,
            'match': r_match,
            'reason': f'Matched {r_present} out of {len(r_mapped)} vital skills for {role}.',
            'level': 'Mid-level',
        })

    if best_present < 0:
        best_present = 0

    best_skills = SKILL_MAP.get(best_role, GENERAL_SKILLS)
    prioritized_missing = [s for s in best_skills if s not in present_keys]
    other_missing = [s for s in required_skills if s not in present_keys and s not in prioritized_missing]
    missing_keys = prioritized_missing + other_missing
    missing = [format_skill(s) for s in missing_keys[:3]]
    suggested = [format_skill(s) for s in missing_keys[3:6]]
    if not suggested:
        fallback_suggested = [s for s in ('leadership', 'time management', 'adaptability') if not skill_in_text(s, text_lower)]
        suggested = [format_skill(s) for s in fallback_suggested]

    if len(stripped_text) < 20:
        base_score = min(20 + int(round(best_ratio * 25)), 45)
    else:
        base_score = min(int(round(20 + best_ratio * 78)), 99)

    keyword_score = min(int(round(best_ratio * 100)), 100)
    length_bonus = 10 if len(stripped_text) >= 150 else 0
    summary_text = (
        f'Evaluated for {best_role}: matched {best_present} of {best_total} target skill keywords.'
        if len(roles) == 1
        else f'Best match is {best_role} ({best_present} of {best_total} keywords); matched {len(present)} of {len(required_skills)} total keywords across {len(roles)} roles.'
    )

    return {
        'candidateName': candidate_name,
        'roles': roles,
        'atsScore': base_score,
        'atsBreakdown': {
            'formatting': min(base_score + length_bonus, 100),
            'keywords': keyword_score,
            'experience': min(base_score + (5 if len(stripped_text) >= 80 else 0), 100),
            'education': min(base_score + (5 if any(w in text_lower for w in ('university', 'college', 'bachelor', 'master', 'phd', 'degree', 'md', 'diploma')) else 0), 100),
        },
        'presentSkills': present,
        'missingSkills': missing,
        'suggestedSkills': suggested,
        'jobMatches': job_matches,
        'improvements': [
            'Quantify your achievements with concrete metrics.',
            f'Add more keywords specifically related to {best_role}.',
            'Use clear, action-oriented verbs at the beginning of each bullet point.',
        ],
        'summary': summary_text,
        'extractedText': stripped_text[:600] + ('...' if len(stripped_text) > 600 else ''),
    }
