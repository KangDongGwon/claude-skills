**English** · [한국어](README.md)

# Claude Code Skills & Agents

A collection of custom [Claude Code](https://claude.com/claude-code) skills and
subagents built and used in a real research workflow — scientific writing,
presentation QA, figure/document tooling, and media pipelines.

These are modular: each skill is self-contained in its own folder with a
`SKILL.md` (and an optional helper script). Take what is useful, ignore the
rest.

## Install

```
# copy into the Claude Code user directory
cp -r skills/*  ~/.claude/skills/
cp    agents/*  ~/.claude/agents/
```

Windows PowerShell:

```
Copy-Item skills\* "$HOME\.claude\skills\" -Recurse
Copy-Item agents\* "$HOME\.claude\agents\"
```

Restart Claude Code after copying so the skills and agents are picked up.

## Skills vs. Agents

This repo ships both **skills** and **agents**. They are different roles:

- **Skill** = reusable knowledge / rules. It defines *how* a task is done.
- **Agent** = an autonomous subagent that *executes* using a skill.

So some appear as pairs — `paper-sections` (skill) with
`paper-section-drafter` (agent), `paper-style` (skill) with
`paper-style-enforcer` (agent). This is not duplication: it is a
deliberate split between the "rules" and the "executor that runs them".
Use a skill on its own, or let the agent automate it.

## Catalog

### Scientific Writing & Citation

- **paper-sections** `skill` — Playbooks for drafting IMRAD sections
  (Introduction, Methods, Results, Discussion, Outlook) plus
  numeric-superscript citation formatting rules.
- **paper-style** `skill` — Load the author's STYLE_PROFILE, or run a
  light AI-ism cleanup (humanize) on a paragraph.
- **paper-section-drafter** `agent` — Draft a specific IMRAD section in the
  author's voice under STYLE_PROFILE, returning the draft plus assumptions
  and data gaps.
- **paper-scientific-critic** `agent` — Critique a paragraph or section for
  methodological rigor, claim–evidence alignment, logical gaps, and
  overclaims.
- **paper-style-enforcer** `agent` — Mechanical STYLE_PROFILE compliance
  check (banned words, sentence length, rhetorical questions, hedge stacks,
  figure-reference patterns).
- **paper-ref-hunter** `agent` — Reference resolver in two modes: HUNT (a
  specific citation → verified Crossref DOI) and DISCOVERY (a topic →
  ranked OpenAlex candidates). Never fabricates a DOI.
- **reference-crosscheck** `skill` — Citation ↔ reference cross-check for
  `.hwp` (binary), `.hwpx` (OWPML), and `.docx`. Detects phantom, orphan,
  numbering mismatch, duplicate, and multi-location references, plus
  optional Tier-2 Crossref existence verification (calls paper-ref-hunter).
  Source never modified; annotated copy + Markdown/JSON report. 757-line
  engine `refcheck.py`. (python-docx, lxml)
- **corpus-phrase-check** `skill` — Wording decisions from evidence, not
  intuition. Builds a body-text corpus from **your own PDF library**
  (folder, Zotero storage, or a path list / JSON catalog; optional DOI-prefix
  filter for a Nature-family style corpus), then reports for each candidate
  phrase or term how many papers use it plus real example sentences, places
  sentence length as a corpus percentile, and guides term choice (literal
  meaning, competing meanings, clashes). No corpus is shipped: article text
  stays on your machine. (pymupdf)
- **paper-sentence-loop** `skill` — Revise an existing draft, or draft from a
  figure set, 1–2 paragraphs per round, sentence by sentence with English next
  to a native-language (default Korean) rendering. "Feel" feedback is answered
  with corpus counts, primary-source pages and earlier versions in a proposal
  table; only the picked items are applied and versioned. 16 writing rules
  (explicit subject/verb, no pronoun references, fixed term table,
  claim–evidence pairs, no figure restatement, no defensive hedging) plus a
  lint script `draft_lint.py`. The author reads the text in one HTML hub that
  is rebuilt every round (`build_hub.py`: review-now box, sentence tables,
  proposal tables, whole-manuscript read-through, round log) and talks to
  Claude in chat. `import_draft.py` splits an existing .docx/.md/.txt draft
  into versioned paragraph files. Uses corpus-phrase-check.

  <details><summary>Hub example 1 · as first opened (earlier versions and rounds collapsed)</summary>
  <img src="docs/images/paper-sentence-loop_hub_closed.png" alt="paper-sentence-loop hub, collapsed" width="100%">
  </details>
  <details><summary>Hub example 2 · all toggles expanded (earlier version · R1/R2 proposal tables · whole-manuscript read-through)</summary>
  <img src="docs/images/paper-sentence-loop_hub_expanded.png" alt="paper-sentence-loop hub, expanded" width="100%">
  </details>
- **pdf-fetch-list** `skill` — Turns DOIs, citations or a reference list into
  one HTML page grouped by publisher: one click per paper to the PDF (or to the
  article page where the direct link is blocked, e.g. Elsevier), download marks,
  DOI copy, "open next 5". Downloads what plain curl can get (Nature, Springer,
  arXiv), flags cover/erratum DOIs, skips papers already in your catalog, then
  matches the PDFs you downloaded by DOI/PII/title and files them as
  `{DOI}.pdf`. Page in English or Korean. Publisher bot checks are never
  bypassed. (curl, pymupdf)
- **argument-lit** `skill` — Optional extension of pdf-fetch-list. While you
  discuss an argument or manuscript with Claude, it spots claims without
  literature support, lists them as evidence gaps (value, prior observation,
  mechanism, method, counter-example), finds candidates (your catalog first,
  then OpenAlex) and verifies every DOI against Crossref before opening the
  fetch page with a "used for" note per paper. After you download, it reads the
  PDFs and returns verdicts with verbatim quotes and pages. `find_refs.py`
  (`search` / `verify`) also works on its own.


### Data Analysis & Figures

- **analysis-protocol** `skill` — An evidence gate for spectroscopic
  peak-fitting. Validates an lmfit result with quant/visual (hard) and
  sanity (soft) checks so a bad fit never leaks into a figure or a written
  claim. Generic across NH3-TPD / Py-DRIFTS / TPO / XPS / XRD.
  (numpy, lmfit)
- **matplotlib-scientific** `skill` — Rules for publication-grade
  matplotlib figures (font stack, 300 DPI SVG export, explicit layout
  control). (matplotlib)

### Documents & Reports

- **docx-scientific-formatting** `skill` — Normalize chemistry/physics
  notation in `.docx` files (subscripts, superscripts, italic orbitals,
  chemical formulae). (python-docx, lxml)
- **html-minimal** `skill` — A minimal HTML document design system
  (restrained typography, line + whitespace structure) for reports and
  briefings.

### Presentation

- **layout-guard** `skill` — Universal guard against text/element overlap and
  overflow across HTML, PPTX, and matplotlib/PIL figures. Generation-time
  prevention rules + a deterministic pre-delivery measure gate + safe autofix.
  PPTX uses XML triage → authoritative LibreOffice/PowerPoint render. Generalizes
  slide-audit (HTML decks) to every medium. (Node.js, Playwright, python-pptx)
- **slide-audit** `skill` — Render an HTML slide deck to PNGs with
  Playwright, run a bounding-rect diagnostic, and dispatch subagents for
  visual review. Catches text overlap, clipping, and overflow.
  (Node.js, Playwright)

### Media

- **youtube** `skill` — Extract a YouTube transcript + metadata + smart
  frame captures (heatmap peaks / chapters / uniform interval) as
  timestamped Markdown. (yt-dlp, ffmpeg)
- **youtube2mp4** `skill` — Download a YouTube video as MP4 (resolution
  cap, audio-only, time-trim). (yt-dlp, ffmpeg)
- **transcript2html** `skill` — Convert a YouTube `transcript.md` into a
  cleaned Markdown + dark-mode HTML document with embedded frames and
  translated captions. Dark template included.

### 3D / Utility

- **blender-atom-render** `skill` — Render individual atom spheres from
  structure files (traj/xyz) with Blender and build a per-system legend.
  (Blender, ASE, Pillow)
- **smart-compact** `skill` — Save session state to
  `.claude/session-state.md` so work can be recovered after `/clear`.

## Dependencies

Per-skill — see the parentheses above. Python 3.9+ is assumed in general;
`slide-audit` and `layout-guard` need Node.js + Playwright. layout-guard's
PPTX checks use python-pptx (plus LibreOffice or PowerPoint for the
authoritative render).

## Notes

- The `paper-*` skills and agents reference a user-authored
  `~/.claude/paper-team/STYLE_PROFILE.md` (your own writing rules). That
  profile is **not** included here — supply your own.
- Some skills reference other skills/slash commands (e.g. `transcript2html`
  ← `youtube`). They work standalone but compose more smoothly together.

## License

MIT — see [LICENSE](LICENSE).
