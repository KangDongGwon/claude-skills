# -*- coding: utf-8 -*-
"""
corpus_lib.py -- shared helpers for corpus-phrase-check and paper-sentence-loop.

A corpus is a folder of JSON files, one per paper:
    {"doi": ..., "journal": ..., "title": ..., "main": "<body text>", "methods": "<methods text>"}
build_corpus.py writes this format from a folder of PDFs.

Word = alphabetic token (numbers and units are not counted), so a number-dense
sentence counts shorter than it reads. Citation numerals glued to a word
("catalysts12,13") are stripped before splitting.
"""
import glob, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))


def utf8_stdout():
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding='utf-8')
        except Exception:
            pass


# ---------------------------------------------------------------- config
def load_config():
    """config.json next to this file (copy it from config.example.json)."""
    p = os.path.join(HERE, 'config.json')
    if not os.path.exists(p):
        return {'corpora': []}
    with open(p, encoding='utf-8') as f:
        cfg = json.load(f)
    for c in cfg.get('corpora', []):
        c['path'] = os.path.expanduser(c['path'])
    return cfg


def resolve_corpora(names_or_paths=None):
    """Return [(name, path)]. Accepts config names or raw folder paths; None = all in config."""
    cfg = load_config()
    known = {c['name']: c['path'] for c in cfg.get('corpora', [])}
    if not names_or_paths:
        missing = [n for n, p in known.items() if not os.path.isdir(p)]
        for n in missing:
            print(f'(config: corpus "{n}" folder not found, skipped: {known[n]})', file=sys.stderr)
        return [(n, p) for n, p in known.items() if os.path.isdir(p)]
    out = []
    for x in names_or_paths:
        if x in known:
            out.append((x, known[x]))
        elif os.path.isdir(os.path.expanduser(x)):
            p = os.path.expanduser(x)
            out.append((os.path.basename(os.path.normpath(p)), p))
        else:
            sys.exit(f'corpus not found: {x} (not a config name, not a folder)')
    return out


def load_papers(path, section='main', min_chars=8000):
    """Yield dicts {key, doi, journal, title, text} for one corpus folder."""
    files = sorted(glob.glob(os.path.join(path, '*.json')))
    for fp in files:
        if os.path.basename(fp).startswith('_'):
            continue
        try:
            with open(fp, encoding='utf-8') as f:
                d = json.load(f)
        except Exception:
            continue
        if not isinstance(d, dict) or 'main' not in d:
            continue
        if len(d.get('main') or '') < min_chars:
            continue
        if section == 'all':
            text = (d.get('main') or '') + '\n\n' + (d.get('methods') or '')
        else:
            text = d.get(section) or ''
        if not text.strip():
            continue
        yield {'key': os.path.splitext(os.path.basename(fp))[0],
               'doi': d.get('doi', ''), 'journal': d.get('journal') or '',
               'title': d.get('title', ''), 'year': d.get('year', ''), 'text': text}


# ---------------------------------------------------------------- sentences
ABBR_NEVER = set("""Fig Figs Eq Eqs Ref Refs Tab Dr Prof Mr Ms Mrs St vs cf ca approx
No no Suppl Supp Chap Sec Vol pp Eqn Sect""".split())
ABBR_MAYBE = set("""al etc Inc Ltd Co Corp Univ Dept wt at vol mol min sec hr h cm mm nm um
deg temp max avg std conc calc obs exp rpm sccm nom ppm ppb""".split())
SENT_END = re.compile(r'([.!?])(["”’)\]]*)\s+(?=[A-Z(“"\[])')
CITE_NUM = re.compile(r'(?<=[a-z])\d{1,3}(?:[,–−-]\d{1,3}){0,6}(?=[\s.,;:)\]]|$)')


def clean_text(text):
    text = text.replace('­', '')
    text = CITE_NUM.sub('', text)
    return re.sub(r'\s+', ' ', text).strip()


def split_sentences(text, do_clean=True):
    text = clean_text(text) if do_clean else re.sub(r'\s+', ' ', text).strip()
    text = re.sub(r'(\d)\.(\d)', r'\1<DOT>\2', text)

    def _abbr(m):
        w, tail = m.group(1), m.group(2)
        if w in ABBR_NEVER:
            return w + '<DOT>' + tail
        if w in ABBR_MAYBE and not re.match(r'\s+[A-Z]', tail):
            return w + '<DOT>' + tail
        return m.group(0)
    text = re.sub(r'\b([A-Za-z]{1,6})\.(\s*.?)', _abbr, text)

    parts = SENT_END.split(text)
    sents, buf, i = [], '', 0
    while i < len(parts):
        buf += parts[i]
        if i + 2 < len(parts):
            buf += parts[i + 1] + parts[i + 2]
            sents.append(buf); buf = ''
            i += 3
        else:
            i += 1
    if buf.strip():
        sents.append(buf)
    out = []
    for s in sents:
        s = s.replace('<DOT>', '.').strip()
        if len(s) >= 12 and re.search(r'[a-z]{3}', s):
            out.append(s)
    return out


def words(s):
    return re.findall(r"[A-Za-z][A-Za-z'\-]*", s)


def percentile_of(value, sorted_vals):
    """Share of corpus sentences with length <= value, in %."""
    if not sorted_vals:
        return None
    import bisect
    return 100.0 * bisect.bisect_right(sorted_vals, value) / len(sorted_vals)
