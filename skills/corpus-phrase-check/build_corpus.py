# -*- coding: utf-8 -*-
"""
build_corpus.py -- turn a folder of paper PDFs into a body-text corpus.

    python build_corpus.py --pdf-dir "<folder with PDFs>" --out "<corpus folder>"

Each PDF -> <out>/<key>.json with {doi, journal, title, main, methods, ...}.
Body vs non-body is decided by the character-weighted modal font size plus a
prose test, so captions, references, affiliations and tables drop out.
A merged Supplementary section is cut off before the modal size is computed,
and the Methods heading is split off its first paragraph.

Requires: pymupdf  (pip install pymupdf)
"""
import argparse, collections, glob, json, os, re
import fitz

from corpus_lib import utf8_stdout

# DOI prefix -> journal label (extend as needed; unknown prefixes become the publisher label)
JOURNAL_BY_DOI = {
    '10.1038/s41586': 'Nature', '10.1038/s41929': 'Nat Catal', '10.1038/s41560': 'Nat Energy',
    '10.1038/s41563': 'Nat Mater', '10.1038/s41557': 'Nat Chem', '10.1038/s41565': 'Nat Nanotechnol',
    '10.1038/s44160': 'Nat Synth', '10.1038/s44286': 'Nat Chem Eng', '10.1038/s41467': 'Nat Commun',
    '10.1038/ncomms': 'Nat Commun', '10.1038/nmat': 'Nat Mater', '10.1038/nchem': 'Nat Chem',
    '10.1038/s42004': 'Commun Chem', '10.1038/s43246': 'Commun Mater', '10.1038/s41893': 'Nat Sustain',
    '10.1126/': 'Science',
}
PUBLISHER_BY_DOI = {'10.1038/': 'Nature Portfolio', '10.1021/': 'ACS', '10.1016/': 'Elsevier',
                    '10.1002/': 'Wiley', '10.1039/': 'RSC', '10.1007/': 'Springer'}

DOI_RE = re.compile(r'\b(10\.\d{4,9}/[^\s"<>,;]+)', re.I)
SI_FILE = re.compile(r'moesm|_esm|supp|_si[_.]|supporting', re.I)
SI_HEAD = re.compile(r'^\s*(supplementary|supporting)\s+'
                     r'(information|materials?|methods|data|text|notes?|figures?)\b', re.I)
STOP = re.compile(r'^\s*(references|acknowledg|author contribution|competing interest|'
                  r'data availability|code availability|additional information|'
                  r'conflict of interest|declaration of competing|credit author|'
                  r'abbreviations|nomenclature|appendix|bibliography|'
                  r'reprints and permission|publisher.s note|open access this article)\b', re.I)
METH = re.compile(r'^\s*(online methods|materials and methods|methods and materials|'
                  r'experimental section|experimental procedures?|computational (details|methods)|'
                  r'methods|methodology)\b[.:\s]', re.I)
CAP = re.compile(r'^\s*(fig\.?\s*\d|figure\s*\d|table\s*\d|scheme\s*\d|extended data|'
                 r'supplementary (fig|table|note|method)|chart\s*\d|eq\.?\s*\(?\d)', re.I)
JUNK = re.compile(r'^\s*(https?://|doi:|www\.|©|received\s|accepted\s|published\s|'
                  r'downloaded from|creative commons|this article is licensed|'
                  r'correspondence and requests|these authors contributed|'
                  r'a list of authors|e-?mail:|✉)', re.I)
MIN_BLOCK = 120


def journal_of(doi):
    d = doi.lower()
    for k, v in JOURNAL_BY_DOI.items():
        if d.startswith(k):
            return v
    for k, v in PUBLISHER_BY_DOI.items():
        if d.startswith(k):
            return v
    return 'unknown'


def find_doi(doc):
    meta = doc.metadata or {}
    for v in (meta.get('subject', ''), meta.get('keywords', ''), meta.get('title', '')):
        m = DOI_RE.search(v or '')
        if m:
            return m.group(1).rstrip('.)')
    for i in range(min(2, doc.page_count)):
        m = DOI_RE.search(doc[i].get_text())
        if m:
            return m.group(1).rstrip('.)')
    return ''


def dehyphen(lines):
    buf = ''
    for ln in lines:
        ln = ln.rstrip()
        if not ln:
            continue
        if re.search(r'[a-z]-$', buf) and re.match(r'^[a-z]', ln):
            buf = buf[:-1] + ln
        elif buf:
            buf += ' ' + ln
        else:
            buf = ln
    return buf


def page_blocks(page):
    out = []
    for b in page.get_text('dict').get('blocks', []):
        if b.get('type') != 0:
            continue
        sizes = collections.Counter()
        lines = []
        for ln in b.get('lines', []):
            lines.append(''.join(sp.get('text', '') for sp in ln.get('spans', [])))
            for sp in ln.get('spans', []):
                sizes[round(sp.get('size', 0) * 2) / 2] += len(sp.get('text', ''))
        if sizes:
            out.append((sizes.most_common(1)[0][0], dehyphen(lines)))
    return out


def is_prose(t):
    if not t:
        return False
    letters = sum(c.isalpha() or c.isspace() or c in ',.;:()-' for c in t)
    if letters / len(t) < 0.80:
        return False
    return bool(re.search(r'[.!?]\s+[A-Z(]', t)) or len(t) > 400


def extract(doc):
    pages = [page_blocks(doc[i]) for i in range(doc.page_count)]
    si_page = None
    for i, bl in enumerate(pages):
        if i < 2:
            continue
        if any(SI_HEAD.match(t.strip()) and len(t.strip()) < 200 for _, t in bl):
            si_page = i
            break
    if si_page is not None:
        pages = pages[:si_page]
    blocks = [(s, t) for bl in pages for s, t in bl]
    if not blocks:
        return None
    w = collections.Counter()
    for s, t in blocks:
        if len(t) >= 200:
            w[s] += len(t)
    if not w:
        for s, t in blocks:
            w[s] += len(t)
    modal = w.most_common(1)[0][0]

    main, methods = [], []
    stopped = in_meth = False
    for s, t in blocks:
        t = t.strip()
        if not t:
            continue
        m = METH.match(t)
        if m and (len(t) < 200 or abs(s - modal) <= 0.3):
            in_meth, stopped = True, False
            t = t[m.end():].strip()
            if len(t) < MIN_BLOCK:
                continue
        elif STOP.match(t):
            stopped = True
            continue
        if stopped or abs(s - modal) > 0.3 or len(t) < MIN_BLOCK:
            continue
        if CAP.match(t) or JUNK.match(t) or t.count('|') > 3 or not is_prose(t):
            continue
        (methods if in_meth else main).append(t)
    return {'main': '\n\n'.join(main), 'methods': '\n\n'.join(methods),
            'modal_size': modal, 'si_cut_page': si_page, 'n_pages': len(pages)}


def main():
    utf8_stdout()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument('--pdf-dir', help='folder searched recursively for *.pdf (Zotero storage/ works too)')
    src.add_argument('--pdf-list', help='.txt with one PDF path per line, or a JSON list of '
                                        'paths / of objects with a "path" field (e.g. a literature catalog)')
    ap.add_argument('--doi-prefix', action='append',
                    help='keep only papers whose DOI starts with this (repeatable), '
                         'e.g. 10.1038/ 10.1126/ for a Nature-family + Science style corpus')
    ap.add_argument('--out', required=True, help='corpus folder to write JSON files into')
    ap.add_argument('--min-chars', type=int, default=8000, help='usable if main text >= this (default 8000)')
    a = ap.parse_args()

    if a.pdf_dir:
        pdfs = glob.glob(os.path.join(a.pdf_dir, '**', '*.pdf'), recursive=True)
    else:
        with open(a.pdf_list, encoding='utf-8') as f:
            raw = f.read()
        if a.pdf_list.lower().endswith('.json'):
            items = json.loads(raw)
            pdfs = [x if isinstance(x, str) else (x.get('path') or '') for x in items]
        else:
            pdfs = [ln.strip().strip('"') for ln in raw.splitlines()]
        pdfs = [p for p in pdfs if p.lower().endswith('.pdf') and os.path.exists(p)]
    pdfs = sorted(set(p for p in pdfs if not SI_FILE.search(os.path.basename(p))))
    os.makedirs(a.out, exist_ok=True)
    print('PDFs found (SI files skipped):', len(pdfs))
    seen, man = set(), []
    for p in sorted(pdfs):
        try:
            doc = fitz.open(p)
            doi = find_doi(doc)
            if a.doi_prefix and not any(doi.lower().startswith(x.lower()) for x in a.doi_prefix):
                doc.close()
                continue
            title = (doc.metadata or {}).get('title', '') or os.path.splitext(os.path.basename(p))[0]
            res = extract(doc)
            doc.close()
        except Exception as e:
            print('  FAIL', os.path.basename(p), type(e).__name__, e)
            continue
        key = re.sub(r'[^A-Za-z0-9]+', '_', doi or os.path.splitext(os.path.basename(p))[0])[:120]
        if key in seen or not res:
            continue
        seen.add(key)
        rec = {'doi': doi, 'journal': journal_of(doi) if doi else 'unknown', 'title': title,
               'source_file': os.path.basename(p), **res,
               'n_main': len(res['main']), 'n_methods': len(res['methods'])}
        with open(os.path.join(a.out, key + '.json'), 'w', encoding='utf-8') as f:
            json.dump(rec, f, ensure_ascii=False)
        man.append({k: v for k, v in rec.items() if k not in ('main', 'methods')})

    with open(os.path.join(a.out, '_manifest.json'), 'w', encoding='utf-8') as f:
        json.dump(man, f, ensure_ascii=False, indent=1)
    ok = [m for m in man if m['n_main'] >= a.min_chars]
    print(f'usable papers (main >= {a.min_chars} chars): {len(ok)} / {len(man)}')
    print('Methods split found:', sum(1 for m in ok if m['n_methods'] > 0))
    for j, n in collections.Counter(m['journal'] for m in ok).most_common():
        print(f'  {j:20s} {n}')
    short = [m for m in man if m['n_main'] < a.min_chars]
    if short:
        print('\nToo little body text (scanned PDF, unusual layout, or not a research article):')
        for m in short[:30]:
            print(f'  {m["n_main"]:6d}  {m["source_file"]}')


if __name__ == '__main__':
    main()
