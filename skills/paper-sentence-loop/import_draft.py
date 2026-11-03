# -*- coding: utf-8 -*-
"""
import_draft.py -- split an existing draft into paragraph files (version 0).

    python import_draft.py manuscript.docx --draft-dir draft
    python import_draft.py manuscript.md   --draft-dir draft --prefix P

Each body paragraph -> draft/paragraphs/<ID>_v0.json with "en" = its sentences and
empty "ko" / "basis" / "tool" lists for Claude to fill in round by round.
Headings (docx Heading styles, markdown '#', or short lines without a final period)
become the "section" of the paragraphs under them. IDs: A (abstract), I (introduction),
M (methods), P (everything else), numbered in order. Existing files are never overwritten.

.docx needs python-docx (pip install python-docx). .md / .txt need nothing.
"""
import argparse, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'corpus-phrase-check'))
try:
    from corpus_lib import split_sentences
except ImportError:
    def split_sentences(t, do_clean=False):
        return [s.strip() for s in re.split(r'(?<=[.!?])\s+(?=[A-Z(])', re.sub(r'\s+', ' ', t)) if s.strip()]

STOP = re.compile(r'^(references|acknowledg|author contributions?|competing interests?|data availability|'
                  r'code availability|funding|additional information|supplementary information)\b', re.I)


def read_blocks(path):
    """Yield (kind, text): kind = 'h' heading or 'p' paragraph."""
    if path.lower().endswith('.docx'):
        import docx
        for para in docx.Document(path).paragraphs:
            t = para.text.strip()
            if not t:
                continue
            style = (para.style.name or '').lower() if para.style is not None else ''
            yield ('h' if style.startswith('heading') or style == 'title' else 'p'), t
        return
    with open(path, encoding='utf-8') as f:
        raw = f.read()
    for blk in re.split(r'\n\s*\n', raw):
        t = ' '.join(ln.strip() for ln in blk.strip().splitlines())
        if not t:
            continue
        if t.startswith('#'):
            yield 'h', t.lstrip('#').strip()
        else:
            yield 'p', t


def looks_like_heading(t):
    return len(t) < 90 and not re.search(r'[.!?]["\')\]]?$', t)


def prefix_for(section):
    s = section.lower()
    if 'abstract' in s:
        return 'A'
    if 'introduction' in s:
        return 'I'
    if re.search(r'method|experimental', s):
        return 'M'
    return 'P'


def main():
    try:
        sys.stdout.reconfigure(encoding='utf-8')
    except Exception:
        pass
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('draft', help='.docx, .md or .txt')
    ap.add_argument('--draft-dir', default='draft')
    ap.add_argument('--prefix', help='force one ID prefix for every paragraph (e.g. P)')
    a = ap.parse_args()

    pdir = os.path.join(a.draft_dir, 'paragraphs')
    os.makedirs(pdir, exist_ok=True)
    section, counters, made, skipped = '', {}, [], 0
    stopped = False
    for kind, t in read_blocks(a.draft):
        if kind == 'h' or (kind == 'p' and looks_like_heading(t)):
            if STOP.match(t):
                stopped = True
                continue
            stopped = False
            section = t
            continue
        if stopped:
            continue
        sents = split_sentences(t, do_clean=False)
        if not sents:
            continue
        pre = a.prefix or prefix_for(section)
        counters[pre] = counters.get(pre, 0) + 1
        pid = f'{pre}{counters[pre]:02d}'
        fp = os.path.join(pdir, f'{pid}_v0.json')
        if os.path.exists(fp):
            skipped += 1
            continue
        rec = {'id': pid, 'version': 0, 'round': 'R0', 'section': section, 'status': 'imported',
               'en': sents, 'ko': [], 'basis': [], 'tool': [], 'changes': []}
        with open(fp, 'w', encoding='utf-8') as f:
            json.dump(rec, f, ensure_ascii=False, indent=1)
        made.append((pid, section, len(sents)))
    for pid, sec, n in made:
        print(f'{pid}  {n:2d} sentences  {sec[:60]}')
    print(f'\n{len(made)} paragraphs written to {pdir}' + (f', {skipped} existing files left untouched' if skipped else ''))


if __name__ == '__main__':
    main()
