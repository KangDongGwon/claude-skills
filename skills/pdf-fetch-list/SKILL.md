---
name: pdf-fetch-list
description: Turn a list of DOIs, citations or a reference list into a "PDF fetch list" page (one click per paper to the PDF or article page, download marks, DOI copy), then match the PDFs the user downloads by DOI and file them in one folder named by DOI. Papers already in the user's library are left off. Flags cover/erratum DOIs. Use this instead of handing the user bare DOIs to search for themselves. Triggers - PDF 받을 목록, 받을 목록 만들어, 논문 받을 목록, 다운로드 목록, 논문 PDF 받아야, 이 논문들 받게 해줘, 받았어 정리해줘, PDF fetch list, download list, get these papers, I downloaded them, /pdf-fetch-list.
allowed-tools: Read, Bash, Write, Edit, Glob, Grep
---

# pdf-fetch-list

Use it when the user needs the PDFs of several papers. The flow has three steps:

```
DOIs / citations / files → fetch.py list → fetch_list.html (user clicks) → fetch.py collect → (optional) fetch.py ingest
```

The script is `scripts/fetch.py`. Settings are in `config.json` next to this file (copy `config.example.json`; every key is optional).
On Windows set `PYTHONUTF8=1`. Dependencies: `curl` (for `--auto`) and `pymupdf` (for `collect`).

## When

- The user needs PDFs of several papers (about 3 or more): after a literature search, from a reference list, from a review page, or "I'll read these".
- A paper has to be cited but its PDF is not at hand, so the claim cannot be checked against the source. Make the list instead of listing DOIs.
- The user says "downloaded" / "받았어": continue from step 2.

## 1. Make the list

```
python fetch.py list --name "<topic>" <inputs...> [--cite-file cites.txt] [--notes notes.json] --auto
```

- Inputs are DOI strings or files that contain DOIs (html, md, txt, json, bib; mix freely). arXiv IDs (`arXiv:1706.03762`, arxiv.org links) are turned into their DOIs. PubMed IDs (PMID/PMCID) and SSRN IDs are not resolved: convert them to DOIs first. Old Wiley "SICI" DOIs (with `<`, `>`, `;`) are read only when they stand alone on a line.
- Citations without a DOI go one per line in a txt file passed with `--cite-file`. Crossref resolves them; a weak title match, or a year or first author that disagrees with the citation, is marked "guessed DOI, check". Ask the user before treating those as right.
- `--notes notes.json` takes `{"DOI": "what this paper is for"}`. Those DOIs are added and the note is shown under each title. (argument-lit uses this.)
- `--auto` downloads what works without a browser (Nature, Springer, arXiv). Use it by default.
- The job folder is `<downloads>/papers_YYMMDD_<topic>`; `--out` sets another one.
- If `catalog_json` is set, DOIs already there with an existing file are left off as "already in library".
- Running again with the same `--name`, also on a later day, continues the newest `papers_*_<topic>` folder: existing items, their download marks and the creation time stay, and new DOIs are added. To remove an item, edit fetch_state.json.
- Metadata comes from Crossref, or from DataCite for arXiv/Zenodo DOIs. Paths under the home folder are shown as `~/…` on the page.

Then tell the user the counts (to download, already in library, collected automatically) and what is left per publisher, and open `fetch_list.html` once. Mention the Chrome setting (⋮ → Settings → Privacy and security → Site settings → Additional content settings → PDF documents → Download PDFs) in one line; it is also at the top of the page.

Check the output for **"RETRACTED"** and **"correction/retraction notice"** lines (from Crossref's retraction data, including Retraction Watch): tell the user before they download, and do not cite a retracted paper as support. For a notice, the line gives the DOI of the paper itself.

Check the output for **"cover/erratum DOI?"** lines. A DOI whose Crossref title starts with Back Cover, Frontispiece, Correction, Erratum and so on is not the article. Replace it with the article DOI before the user downloads (journals such as Angewandte Chemie register "Back Cover: <article title>" records with their own DOI). Replace German-edition Angewandte DOIs (`10.1002/ange.`) with the international edition (`anie.`).

## 2. File the downloaded PDFs

```
python fetch.py collect "<job folder>" [--rm-dup]
```

- Looks only at PDFs in the downloads folder that are newer than the list. Matches by DOI in the first two pages, then Elsevier PII in the file name, then title, and moves each match to `{DOI with / → _}.pdf` in the job folder.
- PDFs that are not on the list are not touched.
- Duplicates are left in place and reported. `--rm-dup` deletes only copies whose full text is identical (Elsevier files differ byte-wise on every download, so text is compared, not md5).
- `--src` for another source folder, `--since "YYYY-MM-DD HH:MM"` for another cut-off time.
- `fetch_list.html` is rebuilt with what is left. Report the remaining counts per publisher.

## 3. Add to the library catalog (optional)

```
python fetch.py ingest "<job folder>"
```

Only when `catalog_json` is set. Appends the collected papers (title, year, journal from Crossref, not guessed from the PDF) and writes a dated backup first.

## Rules

- Do not bypass publisher bot checks (Cloudflare, ScienceDirect check pages). For Elsevier and ACS the user downloading from the list is fastest (about 10 minutes for 40 papers).
- Elsevier's direct PDF link errors out, so Elsevier rows have **Article page** as the main button; the user clicks View PDF there. If another publisher starts blocking its direct link, add it to `PAGE_FIRST` in fetch.py.
- Drive a browser to download on the user's behalf only if the user asks.
- A DOI marked "guessed" does not count as found until the user confirms it.
- Having the PDF is not the same as having read it. Cite only after reading, with the page. This skill stops at collecting files.
