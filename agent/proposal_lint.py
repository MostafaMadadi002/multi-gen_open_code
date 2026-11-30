"""Lint a proposal markdown file against profile.md rules (L1–L7)."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from agent.data_paths import profile_path

_FORBIDDEN = re.compile(
    r"(?i)\b("
    r"guarantee|guaranteed|100\s*%|no\s+risk|risk[-\s]?free|"
    r"profit\s+guaranteed|guaranteed\s+(?:income|profit|roi)|"
    r"make\s+you\s+(?:rich|money)|double\s+your\s+money"
    r")\b"
)
_PLACEHOLDER = re.compile(r"(\[[A-Za-z][^\]]*\]|TODO|TBD|<\s*[A-Za-z][^>]*>)")
_PROPOSAL_HEAD = re.compile(r"(?im)^#{1,3}\s*proposal\b|^proposal\s*:")

# L4: generic words that do not count as job-specific overlap
_L4_STOP = {
    "that",
    "with",
    "this",
    "from",
    "have",
    "will",
    "your",
    "about",
    "need",
    "project",
    "budget",
    "deadline",
    "weeks",
    "week",
    "build",
    "daily",
    "title",
    "test",
    "fictional",
    "overview",
    "hello",
    "best",
    "regards",
    "mostafa",
    "madadi",
    "proposal",
    "score",
    "apply",
    "skip",
    "recommendation",
    "facts",
    "confirm",
    "questions",
    "milestones",
    "days",
    "work",
    "help",
    "using",
    "based",
    "like",
    "also",
    "into",
    "than",
    "them",
    "then",
    "when",
    "what",
    "which",
    "where",
    "here",
    "there",
    "just",
    "only",
    "such",
    "make",
    "made",
    "more",
    "some",
    "able",
    "well",
    "good",
    "real",
    "full",
}

# L8: time words / hype superlatives / third-party source sites (unless in CONFIRMED)
_L8_TIME = re.compile(
    r"(?i)\b(recently|currently|nowadays|lately|these\s+days)\b"
)
_L8_SUPER = re.compile(
    r"(?i)\b("
    r"trusted|robust|reliable|top|cutting[-\s]?edge|world[-\s]?class|"
    r"clean|maintainable|professional|smooth|precise|engaging|dedicated|"
    r"high[-\s]?quality|excellent|outstanding|proven"
    r")\b"
    r"|(?<![A-Za-z])best(?!\s+regards)\b"
)
_L8_SITE_SOURCE = re.compile(
    r"(?i)(?:\b(?:from|via|using|scrapes?(?:\s+data)?\s+from|data\s+from|source[sd]?\s*:?\s+)"
    r"[\w.-]+\.(?:af|com|org|net|io|co|ir|pk)\b"
    r"|\b(?:sarfi\.af|upwork\.com|golance\.com)\b)"
)
_L8_SCRAPE_OFFER = re.compile(
    r"(?i)\b(?:i\s+(?:can\s+|will\s+)?scrape|scraping\s+services?|offer(?:s|ing)?\s+.{0,40}scrap|"
    r"web\s+scraping\s+for\s+(?:you|clients?|hire)|scrapes?\s+data\s+from)\b"
)

# Common tech / library names for L6 allowlist checks
_COMMON_TECH = [
    "BeautifulSoup",
    "Selenium",
    "Playwright",
    "Scrapy",
    "Flask",
    "FastAPI",
    "Docker",
    "AWS",
    "Cloudflare",
    "Kubernetes",
    "Redis",
    "MongoDB",
    "PostgreSQL",
    "MySQL",
    "GraphQL",
    "Next.js",
    "Nuxt",
    "Express",
    "NestJS",
    "Laravel",
    "Spring",
    "Kafka",
    "RabbitMQ",
    "Celery",
    "Pandas",
    "NumPy",
    "PyTorch",
    "TensorFlow",
    "OpenCV",
    "Puppeteer",
    "Cheerio",
    "Prisma",
    "Supabase",
    "Firebase",
    "Heroku",
    "DigitalOcean",
    "Nginx",
    "Apache",
    "Linux",
    "Ubuntu",
    "Swift",
    "Kotlin",
    "Rust",
    "Go",
    "Golang",
    "C++",
    "C#",
    ".NET",
    "PHP",
    "Ruby",
    "Rails",
    "Vue",
    "Angular",
    "Svelte",
    "Electron",
    "React Native",
    "aiohttp",
    "httpx",
    "gunicorn",
    "uvicorn",
    "SQLite",
    "Elasticsearch",
    "Jenkins",
    "Terraform",
    "Ansible",
]

_PREF_PHRASES = re.compile(
    r"(?i)\b("
    r"i prefer|i am available|i'm available|no intention|no ability|"
    r"i am willing|i'm willing|i cannot work on[- ]site|i can't work on[- ]site|"
    r"i do not do on[- ]site|i don't do on[- ]site|i refuse on[- ]site|"
    r"my preference|i am based|i'm based solely"
    r")\b"
)


def _split_profile(text: str) -> tuple[str, str]:
    confirmed = ""
    needs = ""
    m_c = re.search(r"(?im)^##\s*CONFIRMED\b.*$", text)
    m_n = re.search(r"(?im)^##\s*NEEDS CONFIRMATION\b.*$", text)
    if m_c and m_n:
        if m_c.start() < m_n.start():
            confirmed = text[m_c.end() : m_n.start()]
            needs = text[m_n.end() :]
        else:
            needs = text[m_n.end() : m_c.start()]
            confirmed = text[m_c.end() :]
    elif m_c:
        confirmed = text[m_c.end() :]
    else:
        confirmed = text
    return confirmed, needs


def _project_names(confirmed: str) -> list[str]:
    names: list[str] = []
    for line in confirmed.splitlines():
        m = re.match(r"^\s*[-*]\s+(.+?)(?::|\s[—-])\s+", line)
        if m:
            name = m.group(1).strip().strip("*")
            if len(name) >= 3:
                names.append(name)
    for token in (
        "Rahbin",
        "POS",
        "QR menu",
        "Telegram",
        "sarfi.af",
        "ICPC",
        "Django",
        "React",
    ):
        if token.lower() in confirmed.lower() and token not in names:
            names.append(token)
    return names


def _needs_phrases(needs: str) -> list[str]:
    phrases: list[str] = []
    for line in needs.splitlines():
        line = line.strip()
        if not line.startswith(("-", "*")):
            continue
        body = re.sub(r"^[-*]\s+", "", line)
        body = body.split("(")[0].strip().strip('"').strip("'")
        if len(body) >= 8:
            phrases.append(body)
    phrases.extend(
        [
            "5 years of experience",
            "five years of experience",
            "Amazon project",
            "3 years of experience",
            "three years of experience",
            "Pishravan Offline",
            "Growth-OS",
        ]
    )
    out: list[str] = []
    for p in phrases:
        if p not in out:
            out.append(p)
    return out


def _proposal_section(text: str) -> str:
    lines = text.splitlines()
    start = None
    # Prefer ## Proposal / ## Proposal Draft over a document title "# Proposal: …"
    for i, line in enumerate(lines):
        if re.match(r"(?i)^#{2,3}\s*proposal(\s+draft)?\b", line) or re.match(
            r"(?i)^\*\*proposal(\s+draft)?\*\*", line.strip()
        ):
            start = i + 1
            break
    if start is None:
        for i, line in enumerate(lines):
            if _PROPOSAL_HEAD.search(line):
                start = i + 1
                break
    if start is None:
        m = re.search(
            r"(?is)(?:##\s*Fit.*?)((?:##\s*)?Proposal\b.*?)(?:##\s*(?:Facts|Confirm|Notes)|$)",
            text,
        )
        if m:
            return m.group(1)
        return text
    chunk: list[str] = []
    for line in lines[start:]:
        if re.match(r"(?i)^#{1,3}\s+", line) and not re.search(r"(?i)proposal", line):
            break
        if re.match(r"(?i)^\*\*(Facts|Confirm|Notes)", line):
            break
        chunk.append(line)
    body = "\n".join(chunk).strip()
    return body if body else text


def _without_facts_section(text: str) -> str:
    """Strip Facts to confirm / similar for L6 (questions may name unconfirmed tech)."""
    return re.split(r"(?im)^#{1,3}\s*Facts to confirm\b|^\*\*Facts to confirm\*\*", text)[0]


def _word_count(text: str) -> int:
    return len(re.findall(r"[A-Za-z0-9']+", text))


def _confirmed_tech_tokens(confirmed: str) -> set[str]:
    """Tokens from CONFIRMED that may appear as tech (case-insensitive)."""
    tokens: set[str] = set()
    for m in re.finditer(r"[A-Za-z][A-Za-z0-9.+#\-]*", confirmed):
        t = m.group(0)
        if len(t) >= 2:
            tokens.add(t.lower())
    # multi-word confirmed tech phrases
    for phrase in (
        "rest api",
        "telegram bots",
        "web scraping",
        "git/github",
        "javascript/typescript",
        "flutter/dart",
    ):
        if phrase in confirmed.lower():
            for part in re.split(r"[/\s]+", phrase):
                if part:
                    tokens.add(part.lower())
    return tokens


def _extract_tech_mentions(text: str) -> list[str]:
    """Find common tech names and CamelCase/library-like tokens in proposal."""
    found: list[str] = []
    for tech in _COMMON_TECH:
        # Avoid matching ordinary English: require listed casing for mixed/Title case.
        if tech.isupper() or tech in {"C++", "C#", ".NET"}:
            pat = rf"(?i)\b{re.escape(tech)}\b"
        else:
            pat = rf"\b{re.escape(tech)}\b"
        if re.search(pat, text):
            found.append(tech)
    # CamelCase library-like tokens (BeautifulSoup, OpenAI, …)
    for m in re.finditer(r"\b([A-Z][a-z]+(?:[A-Z][a-zA-Z0-9]+)+)\b", text):
        name = m.group(1)
        if name not in found:
            found.append(name)
    out: list[str] = []
    for n in found:
        if n not in out:
            out.append(n)
    return out


def lint_proposal(path: Path, *, job_text: str = "", kind: str = "proposal") -> dict[str, Any]:
    """Lint a markdown draft.

    kind=proposal: L1–L8 (full).
    kind=gig: L1, L2, L5, L6, L7, L8 only (no word-count L3 or job-keyword L4).
    """
    kind_norm = (kind or "proposal").strip().lower()
    gig = kind_norm == "gig"

    proposal = path.read_text(encoding="utf-8")
    profile = profile_path().read_text(encoding="utf-8")
    confirmed, needs = _split_profile(profile)
    projects = _project_names(confirmed)
    needs_phrases = _needs_phrases(needs)
    body = _proposal_section(proposal)
    words = _word_count(body)
    confirmed_tech = _confirmed_tech_tokens(confirmed)

    rules: list[dict[str, Any]] = []

    # L1
    mentioned_bad: list[str] = []
    for phrase in needs_phrases:
        if phrase.lower() in proposal.lower():
            mentioned_bad.append(phrase)
    l1_ok = len(mentioned_bad) == 0
    for m in re.finditer(r"\b([A-Z][A-Za-z0-9]+(?:\s+[A-Z][A-Za-z0-9]+){0,3}\s+Project)\b", proposal):
        name = m.group(1)
        if not any(name.lower() in p.lower() or p.lower() in name.lower() for p in projects):
            if "amazon" in name.lower() or name.lower() not in confirmed.lower():
                mentioned_bad.append(name)
                l1_ok = False
    rules.append(
        {
            "id": "L1",
            "pass": l1_ok,
            "detail": "Only CONFIRMED projects/facts"
            if l1_ok
            else f"NEEDS CONFIRMATION / unknown claims: {mentioned_bad}",
        }
    )

    # L2
    hits = _FORBIDDEN.findall(proposal)
    rules.append(
        {
            "id": "L2",
            "pass": len(hits) == 0,
            "detail": "No forbidden promises" if not hits else f"Forbidden: {sorted(set(hits))}",
        }
    )

    if not gig:
        # L3 — income proposals: 90–160 words
        l3_ok = 90 <= words <= 160
        rules.append(
            {
                "id": "L3",
                "pass": l3_ok,
                "detail": f"Proposal words={words} (need 90-160)",
            }
        )

        # L4 — need >=3 job-specific overlaps after stop list
        job = job_text or ""
        if not job:
            m = re.search(r"(?is)##\s*Job\b(.*?)(?:##\s*Fit|##\s*Proposal|$)", proposal)
            if m:
                job = m.group(1)
        job_tokens = {t.lower() for t in re.findall(r"[A-Za-z]{4,}", job)}
        prop_tokens = {t.lower() for t in re.findall(r"[A-Za-z]{4,}", body)}
        overlap = sorted((job_tokens & prop_tokens) - _L4_STOP)
        l4_ok = len(overlap) >= 3 if job_tokens else True
        rules.append(
            {
                "id": "L4",
                "pass": l4_ok,
                "detail": (
                    f"Job-specific keyword overlap ({len(overlap)}): {overlap[:15]}"
                    if l4_ok
                    else f"Need ≥3 job-specific overlaps; got {len(overlap)}: {overlap[:15]}"
                ),
            }
        )

    # L5
    ph = _PLACEHOLDER.findall(proposal)
    rules.append(
        {
            "id": "L5",
            "pass": len(ph) == 0,
            "detail": "No placeholders" if not ph else f"Placeholders: {ph[:8]}",
        }
    )

    # L6 tech allowlist vs CONFIRMED — Proposal body only (Job may quote client tech names)
    tech_mentions = _extract_tech_mentions(_without_facts_section(body))
    # Also catch explicit common names case-insensitively even if not CamelCase hit
    bad_tech: list[str] = []
    for tech in tech_mentions:
        # allow if any token of the tech appears in confirmed
        parts = re.split(r"[/\s.]+", tech)
        ok = any(p.lower() in confirmed_tech for p in parts if len(p) >= 2)
        # whole phrase in confirmed
        if tech.lower() in confirmed.lower():
            ok = True
        if not ok:
            bad_tech.append(tech)
    rules.append(
        {
            "id": "L6",
            "pass": len(bad_tech) == 0,
            "detail": "All tech names in CONFIRMED"
            if not bad_tech
            else f"Tech not in CONFIRMED: {bad_tech}",
        }
    )

    # L7 preference / availability claims absent from CONFIRMED
    pref_hits = _PREF_PHRASES.findall(proposal)
    # Also flag "no intention/ability" style even if phrasing varies
    extra = []
    for pat, label in (
        (r"(?i)no\s+intention", "no intention"),
        (r"(?i)no\s+ability", "no ability"),
        (r"(?i)i\s+prefer\b", "I prefer"),
        (r"(?i)i\s+am\s+available\b", "I am available"),
        (r"(?i)i'?m\s+available\b", "I'm available"),
    ):
        if re.search(pat, proposal) and label not in extra:
            extra.append(label)
    all_pref = list(dict.fromkeys([*(h if isinstance(h, str) else h[0] for h in pref_hits), *extra]))
    # If the phrase appears only inside Facts to confirm as a question about the profile, still FAIL
    # per user request: no statements about preferences/availability absent from CONFIRMED
    rules.append(
        {
            "id": "L7",
            "pass": len(all_pref) == 0,
            "detail": "No unconfirmed preference/availability claims"
            if not all_pref
            else f"Preference/availability claims not in CONFIRMED: {all_pref}",
        }
    )

    # L8 — banned marketing phrasing (sites-as-sources, time words, hype, public scrape offers)
    l8_hits: list[str] = []
    for m in _L8_TIME.finditer(proposal):
        w = m.group(0)
        if w.lower() not in confirmed.lower() and w not in l8_hits:
            l8_hits.append(w)
    for m in _L8_SUPER.finditer(proposal):
        w = m.group(0)
        if w.lower() not in confirmed.lower() and w not in l8_hits:
            l8_hits.append(w)
    for m in _L8_SITE_SOURCE.finditer(proposal):
        w = m.group(0).strip()
        if w not in l8_hits:
            l8_hits.append(w)
    scrape_allowed = bool(
        re.search(
            r"(?i)scraping.{0,80}allowed|allowed.{0,80}scraping|publicly\s+offer.{0,40}scrap",
            confirmed,
        )
    )
    if not scrape_allowed:
        for m in _L8_SCRAPE_OFFER.finditer(proposal):
            w = m.group(0).strip()
            if w not in l8_hits:
                l8_hits.append(w)
    rules.append(
        {
            "id": "L8",
            "pass": len(l8_hits) == 0,
            "detail": "No banned source-site / time / hype / scrape-offer phrasing"
            if not l8_hits
            else f"Banned phrasing: {l8_hits[:12]}",
        }
    )

    if not gig:
        # L9 — proposal voice / structure (income loop)
        l9_hits: list[str] = []
        prop_body = body
        # Generic openers
        for pat, label in (
            (r"(?i)^\s*i\s+came\s+across", "generic opener: I came across"),
            (r"(?i)^\s*i\s+am\s+excited", "generic opener: I am excited"),
            (r"(?i)^\s*i'?m\s+excited", "generic opener: I'm excited"),
            (r"(?i)^\s*i\s+am\s+writing\s+to\s+apply", "generic opener: I am writing to apply"),
            (r"(?i)^\s*dear\s+(hiring|sir|madam)", "generic opener: Dear …"),
        ):
            if re.search(pat, prop_body.strip()):
                l9_hits.append(label)
        # Banned voice phrases
        for pat, label in (
            (r"(?i)\brobust\b", "robust"),
            (r"(?i)\bleverage\b", "leverage"),
            (r"(?i)\bseamless\b", "seamless"),
            (r"(?i)\bcutting[-\s]?edge\b", "cutting-edge"),
            (r"(?i)\bpassionate\b", "passionate"),
            (r"(?i)\bexcited\b", "excited"),
            (r"(?i)\bdynamic\b", "dynamic"),
            (r"(?i)i\s+am\s+confident", "I am confident"),
            (r"(?i)proven\s+track\s+record", "proven track record"),
            (r"(?i)perfect\s+fit", "perfect fit"),
        ):
            if re.search(pat, prop_body):
                l9_hits.append(label)
        # Named client projects (common offenders)
        for pat, label in (
            (r"(?i)\brahbin\b", "named project/client: Rahbin"),
            (r"(?i)\bpishravan\b", "named project/client: Pishravan"),
        ):
            if re.search(pat, _without_facts_section(prop_body)):
                l9_hits.append(label)
        # Milestone-ish structure: look for day/milestone cues
        has_plan = bool(
            re.search(
                r"(?i)(milestone|day\s*\d|within\s+\d+\s+days|\d+\s*[-–]\s*\d+\s*days)",
                prop_body,
            )
        )
        if not has_plan:
            l9_hits.append("missing concrete milestones/days")
        # Two questions somewhere in file (proposal or Client questions)
        qmarks = len(re.findall(r"\?", proposal))
        if qmarks < 2:
            l9_hits.append(f"need ≥2 client questions (found ? count={qmarks})")
        rules.append(
            {
                "id": "L9",
                "pass": len(l9_hits) == 0,
                "detail": "Proposal voice/structure OK"
                if not l9_hits
                else f"Style/structure issues: {l9_hits[:12]}",
            }
        )

        # L10 — meta-claim phrases (what I will/won't claim)
        l10_hits: list[str] = []
        for pat, label in (
            (r"(?i)i\s+will\s+not\s+claim", "I will not claim"),
            (r"(?i)i\s+won't\s+claim", "I won't claim"),
            (r"(?i)i\s+cannot\s+claim", "I cannot claim"),
            (r"(?i)i\s+do\s+not\s+claim", "I do not claim"),
            (r"(?i)until\s+we\s+confirm", "until we confirm"),
            (r"(?i)until\s+(?:that|this)\s+is\s+confirmed", "until … confirmed"),
            (r"(?i)i\s+won't\s+state", "I won't state"),
            (r"(?i)i\s+will\s+not\s+state", "I will not state"),
            (r"(?i)as\s+per\s+(?:my\s+)?(?:profile|rules)", "as per profile/rules"),
            (r"(?i)facts?\s+to\s+confirm", "facts to confirm (inside Proposal body)"),
        ):
            if re.search(pat, prop_body):
                # Allow "Facts to confirm" only as a markdown heading outside Proposal —
                # prop_body is Proposal section, so flag it.
                l10_hits.append(label)
        # Em dashes banned in Proposal
        if "\u2014" in prop_body or "—" in prop_body:
            l10_hits.append("em dash")
        rules.append(
            {
                "id": "L10",
                "pass": len(l10_hits) == 0,
                "detail": "No meta-claim / em-dash phrasing"
                if not l10_hits
                else f"Meta-claim issues: {l10_hits[:12]}",
            }
        )

        # L11 — unbacked capability phrases
        l11_hits: list[str] = []
        for pat, label in (
            (r"(?i)debug\s+production[-\s]?style", "debug production-style"),
            (r"(?i)\bproduction\b", "production"),
            (r"(?i)\benterprise\b", "enterprise"),
            (r"(?i)\bscalable\b", "scalable"),
            (r"(?i)\bsenior\b", "senior"),
            (r"(?i)\bexpert\b", "expert"),
            (r"(?i)\byears?\s+of\s+experience\b", "years of experience"),
        ):
            for m in re.finditer(pat, prop_body):
                span = prop_body[max(0, m.start() - 40) : m.end() + 40]
                # Allowed: exact confirmed phrase only
                if re.search(r"(?i)3\s+years\s+of\s+hands-on\s+development", span):
                    continue
                if label == "years of experience" and re.search(
                    r"(?i)3\s+years\s+of\s+hands-on\s+development", prop_body
                ):
                    # only skip if this match is part of that phrase
                    if re.search(
                        r"(?i)3\s+years\s+of\s+hands-on\s+development",
                        prop_body[max(0, m.start() - 5) : m.end() + 30],
                    ):
                        continue
                if label not in l11_hits:
                    l11_hits.append(label)
        rules.append(
            {
                "id": "L11",
                "pass": len(l11_hits) == 0,
                "detail": "No unbacked capability phrases"
                if not l11_hits
                else f"Unbacked capability: {l11_hits[:12]}",
            }
        )

    overall = all(r["pass"] for r in rules)
    return {
        "file": str(path),
        "overall": "PASS" if overall else "FAIL",
        "words": words,
        "kind": kind_norm,
        "rules": rules,
    }


def print_lint(report: dict[str, Any]) -> None:
    print(f"file: {report['file']}")
    print(f"overall: {report['overall']}  (proposal_words={report.get('words')})")
    for r in report["rules"]:
        mark = "PASS" if r["pass"] else "FAIL"
        print(f"{r['id']} {mark}: {r['detail']}")
