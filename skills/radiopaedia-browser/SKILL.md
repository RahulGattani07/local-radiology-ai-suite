---
name: radiopaedia-browser
description: >-
  Search and read articles on radiopaedia.org in the local browser via
  Local Agent's built-in browser subagent (invoke_subagent with TypeName='browser').
  Use ONLY during Pass 2 escalation for Moderate or Low Confidence imaging cases
  (equivocal findings, artifact vs pathology, or formal RADS/grading criteria).
  NEVER use for High Confidence normal or classic studies.
---

# Radiopaedia Local Browser Lookup

## Overview

Perform targeted, zero-PHI clinical reference lookups on `https://radiopaedia.org` using the user's local browser via Local Agent's built-in `browser` subagent (`invoke_subagent` with `TypeName='browser'`). Strictly gated to **Moderate or Low Confidence** Pass 2 escalations so routine normal and textbook-classic cases stay fast.

## Dependencies

- **`key-slice-triage`** ([SKILL.md](../key-slice-triage/SKILL.md)): Defines Pass 1 triage and the Pass 2 confidence gate that controls whether this skill may be invoked.
- **`reporting-master.md`** ([reporting-master.md](../../rules/reporting-master.md)): Enforces zero-PHI queries, zero-retention workspace hygiene, and clean clinical report output (no URLs or citations inside report text or `.docx`).
- **`radiology-books` MCP**: Primary local textbook verification. Use `find_in_library` (index + full-text in one call, results already mapped to PDF pages) then `read_book_pages(page_kind="pdf")`; use `resolve_printed_page` when a book or article cites a printed page number. See `reference-lookup`.
- **Web lookups must quote**: the subagent must return the exact sentence(s) and the article title + URL (URL goes in the worksheet, never in the report). Read up to 3 articles when they disagree; prefer the book when book and web differ, and record the conflict in the worksheet.
- **`search_web`**: Immediate fallback if the local browser subagent encounters a CAPTCHA, login wall, network error, or timeout.

## Confidence Gate (When to Use vs. Skip)

| Confidence Level | Action |
| :--- | :--- |
| **Normal study, no size/grade/criterion stated** | Not needed. |
| **Any finding whose wording depends on a size cut-off, grade, classification or named criterion** (even if it looks classic) | **Required.** Run the `reference-lookup` skill: local books first (`find_in_library` → `read_book_pages`), then this skill for Radiopaedia, then `search_web`. Quote the exact sentence used. |
| **Moderate / Low Confidence** (subtle/equivocal lesion, artifact vs pathology, borderline RADS/grading threshold, or uncommon differential) | **Escalate (Pass 2).** Invoke `radiopaedia-browser` via `invoke_subagent(TypeName='browser', Role='Radiopaedia Reference Lookup', Model='flash', Prompt=...)` after Pass 2 ROI/orthogonal review (or alongside `radiology-books` MCP). |

## Quick Start

Invoke Local Agent's built-in `browser` subagent with a sanitized clinical query:

```text
invoke_subagent(
  TypeName="browser",
  Role="Radiopaedia Reference Lookup",
  Model="flash",
  Prompt=(
    "In the local browser, open "
    "https://radiopaedia.org/search?q=PI-RADS+v2.1+prostate+MRI&scope=articles&lang=us "
    "and open the top matching Radiopaedia article. Extract ONLY the concise grading "
    "criteria/thresholds and modality-specific imaging features (max 15 bullets) "
    "plus the canonical article title and URL. Stop immediately and report the "
    "blocker if a CAPTCHA, Cloudflare challenge, or login wall prevents reading."
  )
)
```

For indication-driven neuro/cranial-neuropathy Pass-2 escalations (e.g., right CN III ptosis on Contrast Brain), query canonical pathology differentials cleanly with zero PHI:
- `neurosarcoidosis+cavernous+sinus+pachymeningitis+MRI`
- `Tolosa+Hunt+syndrome+cavernous+sinus+MRI`

## Workflow

### 1. Confirm Pass 2 Gate & Sanitize Query (Zero PHI)
- Verify the study failed High Confidence Pass 1 acceptance (e.g., borderline **TI-RADS / BI-RADS / PI-RADS / O-RADS / LI-RADS / Lung-RADS / Bosniak / Fleischner / Fazekas / Modic / Pfirrmann / Schizas / Ellman / Goutallier / Koos / Knosp / AO-OTA / AAST / Parks**).
- Build a concise, modality-aware search query (e.g., `Bosniak 2019 classification CT`, `Schizas lumbar spinal stenosis MRI`, `magic angle artifact supraspinatus MRI`).
- **NEVER** include patient names, UHID/MRN, DOB, study dates, accession numbers, or institution names in any query or URL.

### 2. Prioritize Local Textbooks When Sufficient
- When local textbooks in `radiology-books` MCP (`search_book_indexes` -> `read_book_pages`, or `search_textbooks`) already cover the needed diagnostic criteria cleanly, prefer or run them first; use `radiopaedia-browser` when Radiopaedia's updated RADS tables, concise imaging differentiators, or specific sign criteria are needed.

### 3. Search `radiopaedia.org` via the Local `browser` Subagent
- Always delegate to Local Agent's built-in `browser` subagent (`invoke_subagent` with `TypeName='browser'`, required `Role='Radiopaedia Reference Lookup'`, and `Model='flash'` by default unless the user specifies another model). Never use `chrome-devtools` MCP or write/run Python HTTP scrapers (`httpx`/`requests`/`curl`) against `radiopaedia.org`.
- Direct the `browser` subagent to:
  1. Navigate directly to `https://radiopaedia.org/search?q=<url_encoded_query>&scope=articles&lang=us` (or `https://radiopaedia.org/articles/<slug>?lang=us` if the exact article slug is already known). Dismiss a standard cookie/consent banner if shown.
  2. Cap navigation to **at most 1 search** (plus at most 1 broadened retry without `scope=articles` if 0 article hits return) and open only the top **1–2** relevant article links (ignore ads, sidebars, and case carousels unless verifying a named imaging sign).
  3. Return a concise structured summary (`Canonical Title`, `Canonical URL`, `Extracted Criteria / Differentials` in `<=15` bullets, or `Blocker/Empty` reason).
  4. Never download files or save browser screenshots inside `<REPORTING_ROOT>\`.

### 4. Fail Fast on Bot Challenges or Errors
- Instruct the `browser` subagent to stop immediately if `radiopaedia.org` presents an anti-bot challenge, CAPTCHA, login wall, or HTTP/network error.
- **Do NOT** retry in a loop or attempt to bypass anti-bot protections.
- Immediately fall back to `radiology-books` MCP and/or `search_web` if blocked or if 0 relevant hits return.

### 5. Apply Criteria Without Polluting the Report
- Incorporate verified staging/grading into `FINDINGS` and `IMPRESSION` (**bolding** only positive/abnormal findings and keeping normal exclusions non-bold).
- Keep all Radiopaedia article URLs, grading definition notes, textbook citations, and `[Console verify]` flags **strictly in chat outside the clinical report block** — never inside the report body or exported `.docx`.

## Common Mistakes

- **Running on High Confidence studies**: Never launch the browser subagent for routine normal scans or classic unambiguous findings; Pass 1 fast path must skip all external lookups.
- **Leaking PHI into search queries**: Never paste raw clinical referral text containing patient or hospital identifiers into `radiopaedia.org` searches.
- **Retrying challenges, switching to `chrome-devtools`, or scraping with Python**: Never build custom scripts, invoke `chrome-devtools`, or run retry loops against Radiopaedia; use `invoke_subagent(TypeName='browser', Role='Radiopaedia Reference Lookup', Model='flash', Prompt=...)` once and fall back to `radiology-books` / `search_web` if blocked or empty.
- **Polluting the clinical report / `.docx`**: Never insert `radiopaedia.org` URLs, criteria tables, or AI verification commentary into the report text or exported Word document.
