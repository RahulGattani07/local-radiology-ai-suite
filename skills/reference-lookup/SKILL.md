---
name: reference-lookup
description: >-
  Find and quote the exact textbook or web sentence behind any size cut-off, grade,
  classification, named criterion or unfamiliar appearance used in a radiology report.
  Local books first (find_in_library -> read_book_pages on PDF pages), then Radiopaedia,
  then search_web. Use during Pass 2 whenever a report line depends on a criterion.
---

# Reference Lookup (books first, quoted, page-accurate)

Obey `reporting-master.md`: zero PHI in every query (anatomy + finding + criterion only),
nothing from this skill goes into `body.md` or the DOCX. Quotes, book/page and URLs go into
the radiologist worksheet.

## When it is required
- Any number that decides wording: node short axis, nodule follow-up size, stone size, canal diameter, midline shift, etc.
- Any grade/classification/score: Fleischner, Lung-RADS, LI-RADS, Bosniak, TI-RADS, Fazekas, Pfirrmann, Modic, Goutallier, AAST, AO-OTA, ASPECTS, Lund-Mackay, etc.
- Any appearance you are not sure how to name, or a differential you are about to rank.
- A MedGemma or checker flag you cannot settle from the images alone.
(TNM/AJCC staging is not required for now unless the user asks.)

## Steps
1. **Search the library in one call**: `find_in_library(query, book_filter="radiology books", limit=8)`.
   - Use the textbook term, not a sentence: `"Fleischner solid nodule follow-up"`, `"lymph node short axis neck level II"`.
   - Synonyms are expanded automatically (e.g. emphysema/bulla, node/lymphadenopathy).
   - For general medicine (scores, clinical grading) use `book_filter="reference medical text"`.
   - Results are already **PDF page numbers** (printed index pages are converted). Each hit shows the printed page too.
2. **Read the pages**: `read_book_pages(book_filename, start_page, end_page)` with the PDF pages from step 1 (max 5 pages; tables are kept). If a book, paper or website gives a *printed* page, use `resolve_printed_page(book, page)` or `read_book_pages(..., page_kind="printed")`.
3. **Confirm the page is right**: the text you read must actually contain the term. If not, try the neighbouring hit or the next result; never cite a page you did not read.
4. **Quote**: copy the exact sentence(s) that support the report line into the worksheet:
   `REF  <finding> | "<exact sentence>" | <book filename> PDF p.<n> (printed p.<m>)`.
5. **Not in the books?** Use `radiopaedia-browser` (browser subagent; read up to 3 articles if they disagree), then `search_web`. Record the exact sentence + article title + URL in the worksheet. If the library and web disagree, follow the book and note the conflict.
6. **Still not found**: write `NOT FOUND - [unverified]` in the worksheet and phrase the report descriptively (dimensions and appearance) without the grade/criterion.

## Tips
- `search_book_indexes` = headings + back-of-book index only; `search_textbooks` = full text. `find_in_library` runs both; use the single tools only to narrow down.
- Duplicate copies of a book are hidden automatically; split books (e.g. multi-part PDFs) are searched as one.
- If a result looks wrong for a whole book (pages consistently off), run `reindex_library()` once; it upgrades older index entries and rebuilds the page map.
- `medgemma_clinical_qa` can summarise, but any quote it returns must be checked with `read_book_pages` before use.
