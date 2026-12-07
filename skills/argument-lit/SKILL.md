---
name: argument-lit
description: While discussing an argument, a manuscript or a talk with the user, notice where a claim lacks literature support, then (1) list the evidence gaps in a table, (2) find candidate papers and verify their DOIs, and (3) open a pdf-fetch-list page so the user only has to click to download them. After the user downloads, read the PDFs and come back to the discussion with quotes and page numbers. Use it on your own initiative when the discussion needs literature, not only when asked. Optional extension of pdf-fetch-list. Triggers - 근거 문헌, 근거 비는 곳, 이 주장 근거 있어?, 문헌 찾아서 열어줘, 필요한 문헌 열어줘, 선행 보고 있어?, 문헌 값이랑 비교, 반례 있어?, evidence gap, is there a paper on this, find support for this claim, prior reports, literature values, counter-examples, /argument-lit.
allowed-tools: Read, Bash, Write, Edit, Glob, Grep, WebSearch
dependencies: pdf-fetch-list
---

# argument-lit

```
discussion → 1. evidence-gap table → 2. candidates + DOI check → 3. fetch page (pdf-fetch-list) → user downloads → 4. read, then back to the discussion
```

Step 3 is the pdf-fetch-list skill. This skill does what comes before (1, 2) and after (4).
Settings are in `config.json` (copy `config.example.json`; all keys optional). Without it, pdf-fetch-list is assumed at `~/.claude/skills/pdf-fetch-list` and there is no catalog. The script is `scripts/find_refs.py`.
If the file named in `local_rules` exists (default `refs/local.md`), read it first: it holds the user's own citation rules.
`refs/local.example.md` shows what such a file can contain. The skill works without it.

## When

- A claim in the discussion needs literature support and no checked PDF is at hand. Start without being asked. Show the step-1 table and say in one line what you are doing ("3 gaps, finding candidates and opening a fetch list").
- Not when a PDF the user already has answers it (read that PDF), for textbook facts, or when the user's own data answers it.

## 1. Find the evidence gaps

Take the claims one sentence at a time and make a table.

| Column | Content |
|---|---|
| G# | G1, G2 … used in every later step |
| Claim | one sentence, in the words used in the discussion |
| Evidence needed | one of the five kinds below |
| Current support | own data · a paper already read (page) · none |
| Status | none / weak / indirect |

Kinds of evidence:
- **Value**: a number to compare with literature (a rate, an effect size, a prevalence, a benchmark score, a material constant …)
- **Prior observation**: the same phenomenon reported in another system, population, dataset or setting
- **Mechanism / theory**: a model, calculation or theory that explains why
- **Method**: evidence that the measurement, design or analysis can support that conclusion
- **Counter-example / limit**: opposite results or the boundary where the claim stops holding

Rules:
- A claim the user's own data can answer is not a gap. Mark it "own data" and do not search.
- Drop claims that are already supported. Keep 3 to 6 gaps at a time.
- If one claim needs two kinds of evidence, split it into two G numbers.

## 2. Candidates and DOI check

1. **Papers the user already has** first: `find_refs.py local "<words>"`. If a paper is in the catalog, there is nothing to download: read it.
2. **Topic search**: `find_refs.py search "<words>" [--sort cited|recent] [--from YYYY]`
   - Spell out acronyms. Use 3 to 6 specific words (named systems, materials, populations, methods, phenomena); leave out generic nouns (study, effect, analysis).
   - If the hits are off-topic, change the words and search again. `--sort cited` for classics, `--sort recent` for the latest work. There is no year limit unless you give `--from` / `--to`. Start with the default relevance sort: `--sort cited` also pulls in famous papers that match the words only loosely.
   - WebSearch may help, but wherever a DOI comes from it must pass verify (step 4).
3. **1 to 3 papers per gap.** Prefer primary papers that contain that kind of evidence directly over reviews. If a result exists as preprint and journal article, take the journal article.
4. Write **gaps.json** and run `find_refs.py verify gaps.json`.
   ```json
   [{"gap": "G1", "claim": "Survival was estimated correctly although many subjects were lost to follow-up",
     "doi": "10.1080/01621459.1958.10501452",
     "why": "assumptions the product-limit estimator makes about censoring"}]
   ```
   - verify rejects DOIs neither Crossref nor DataCite knows, retracted papers, correction/retraction notices, cover/erratum DOIs, German-edition Angewandte DOIs and non-paper records. For covers and German editions it suggests the article DOI; for notices it names the paper. Check it, fix gaps.json, run verify again. A "note:" line under a passed DOI (correction, expression of concern, preprint) means: read that notice too, or look for the published version, before citing. "? … lookup failed" is a network problem, not a verdict: run verify again.
   - `why` says what you want to check in that paper: "what the estimator assumes about censoring" works; "related paper" does not. You have not read it yet, so write what to check, not what it shows.
   - Never write a DOI from memory. Only DOIs from search results or Crossref.

## 3. Open the fetch page

```
python <pdf_fetch_list>/scripts/fetch.py list --name "<topic>" --notes gaps_notes.json --auto
```

- Move gaps.json and gaps_notes.json into the job folder as a record.
- Open `fetch_list.html` only the first time. When more papers come up in the same discussion (also on a later day), run again with the same `--name`; it continues the same folder, and earlier items and download marks stay. Do not reopen the page; tell the user to refresh it.
- In the reply: the gap table with the papers under each G number, the counts (to download, already in library, collected automatically) and what is left per publisher.

## 4. After the download, back to the discussion

- When the user says "downloaded", run `fetch.py collect "<job folder>"` and read the PDFs for each G number, main text and supplementary material / appendices.
- Fill in the gap table:

| Column | Content |
|---|---|
| Verdict | supports / partly / against / unrelated |
| Source | 1 to 3 sentences quoted verbatim + page + PDF path |
| Condition gap | how the system, sample or population, conditions or setting, data and method differ from the user's case |

- Report "against" and "unrelated" too. Whether to change the claim is for the user to decide.
- Say "the paper does not report X" only after searching main text and supplementary material; if you did not find it, say where you searched.
- At the end offer `fetch.py ingest`, if the user keeps a catalog.

## Rules

- Only DOIs that passed verify go on the list.
- A paper on the list is not evidence yet. Before reading it, do not say it supports the claim. Do not judge from an abstract or a summary.
- When linking a paper to the user's work, say how it connects (borrowed method, same phenomenon, or input to follow-up work) and leave out weak links.
- Do not bypass publisher bot checks; follow pdf-fetch-list's rules.
