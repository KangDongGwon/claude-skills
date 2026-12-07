# -*- coding: utf-8 -*-
"""argument-lit step 2: find candidate papers for an evidence gap and verify their DOIs.

  python find_refs.py local  "<topic words>" [--n 10] [--min 0.5]
  python find_refs.py search "<topic words>" [--from 2010] [--to 2030] [--n 8] [--sort relevance|cited|recent]
  python find_refs.py verify <gaps.json> [--out notes.json]

local   Optional. Searches your own catalog (config.json "catalog_json": a JSON list with title/doi/year/path) by title words.
search  Topic search on OpenAlex (it indexes abstracts, so topic queries work far better than on Crossref). Returns a menu.
        No year limit unless --from / --to is given.
verify  Checks every DOI in gaps.json against Crossref (then DataCite) and writes only the ones that pass to notes.json,
        which is the --notes input of pdf-fetch-list (`fetch.py list --notes`).

gaps.json (a list; "title" is optional):
  [{"gap": "G1", "claim": "Survival was estimated correctly although many subjects were lost to follow-up",
    "doi": "10.1080/01621459.1958.10501452",
    "why": "assumptions the product-limit estimator makes about censoring",
    "title": "Nonparametric Estimation from Incomplete Observations"}]

verify rejects
  - DOIs neither Crossref nor DataCite knows (often made up; arXiv and Zenodo DOIs live in DataCite)
  - retracted papers, and correction/retraction notices instead of the paper (Crossref updated-by / update-to)
  - cover / erratum / retraction DOIs (Back Cover, Frontispiece, Erratum ...)   -> suggests the article DOI with the same title
  - German-edition Angewandte DOIs (10.1002/ange.)                             -> suggests the international edition (anie.)
  - a registered title that does not match the "title" you expected
  - records that are not papers (component, dataset, peer-review ...)
A network failure is reported as "lookup failed", never as "not found"; run verify again for those.
"""
import os, sys, io, re, json, argparse, urllib.request, urllib.parse, urllib.error, time

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
_cfg_p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'config.json')
CFG = json.load(open(_cfg_p, encoding='utf-8-sig')) if os.path.exists(_cfg_p) else {}
# Optional contact e-mail: Crossref/OpenAlex give steadier service to clients that send one ("polite pool"). Empty by default.
UA = {'User-Agent': 'argument-lit/1.0 (Claude Code skill%s)' % ('; mailto:' + CFG['contact_email'] if CFG.get('contact_email') else '')}
NONART_RE = re.compile(r'^\s*(back cover|front cover|inside (front |back )?cover|cover (picture|image|feature|profile|art)|'
                       r'frontispiece|r[üu]cktitelbild|titelbild|innentitelbild|correction|corrigendum|erratum|'
                       r'retraction( note)?|retracted( article)?|expression of concern|editorial( expression of concern)?|'
                       r'addendum)\s*(:|$|to\b|[\"“‘\'\(\[])', re.I)
# The word must be followed by ':', 'to', a quote or nothing, so real papers such as
# "Correction of motion artifacts in fMRI" or "Editorial bias in peer review" are not flagged.
OK_TYPES = {'journal-article', 'proceedings-article', 'book-chapter', 'posted-content', 'report', 'monograph', 'book'}
DC_OK = {'Text', 'Preprint', 'JournalArticle', 'ConferencePaper', 'ConferenceProceeding', 'Report', 'Book', 'BookChapter', 'Dissertation'}
FAILED = 'lookup-failed'


def get(url):
    """JSON from url. None if the record does not exist (HTTP 404); FAILED for any other error after 3 tries."""
    req = urllib.request.Request(url, headers=UA)
    for k in range(3):
        try:
            return json.load(urllib.request.urlopen(req, timeout=30))
        except urllib.error.HTTPError as ex:
            if ex.code == 404:
                return None
        except Exception:
            pass
        time.sleep(1.5 * (k + 1))
    return FAILED


def words(s):
    """Words of 3+ letters in any script (Cyrillic, CJK, accented letters are kept)."""
    return set(w for w in re.findall(r'\w+', (s or '').casefold()) if len(w) > 2 or not w.isascii())


def overlap(a, b):
    A, B = words(a), words(b)
    return len(A & B) / max(1, min(len(A), len(B)))


# ── local (your own catalog, optional) ───────────────────────────────────
def cmd_local(a):
    cat = CFG.get('catalog_json')
    cat = os.path.expanduser(cat) if cat else None
    if not cat or not os.path.exists(cat):
        print('No catalog (config.json "catalog_json"). Skipping this step.'); return
    rows = json.load(open(cat, encoding='utf-8-sig'))
    q = words(a.query)
    hits = [(len(q & words(r.get('title'))) / max(1, len(q)), r) for r in rows]
    hits = sorted([h for h in hits if h[0] >= a.min], key=lambda x: (-x[0], -(x[1].get('year') or 0)))
    print('%d of %d papers in the catalog (word overlap >= %.2f)' % (len(hits), len(rows), a.min))
    for s, r in hits[:a.n]:
        print('  %.2f  %s · %s · %s\n        %s' % (s, r.get('year'), r.get('doi') or '-', (r.get('title') or '')[:110], r.get('path') or ''))


# ── search (OpenAlex) ────────────────────────────────────────────────────
def cmd_search(a):
    q = {'search': a.query, 'per-page': a.n,
         'select': 'doi,title,authorships,primary_location,publication_year,cited_by_count,type'}
    flt = (['from_publication_date:%d-01-01' % a.frm] if a.frm else []) + (['to_publication_date:%d-12-31' % a.to] if a.to else [])
    if flt:   # no year limit by default: classic method papers must stay findable
        q['filter'] = ','.join(flt)
    if a.sort == 'cited':
        q['sort'] = 'cited_by_count:desc'
    elif a.sort == 'recent':
        q['sort'] = 'publication_year:desc'
    j = get('https://api.openalex.org/works?' + urllib.parse.urlencode(q))
    if j in (None, FAILED):
        print('OpenAlex search failed (network or service). Try again in a minute.'); return
    res = j.get('results', [])
    print('query: %s | %s-%s | sort %s | %d hits' % (a.query, a.frm or 'any', a.to or 'now', a.sort, len(res)))
    for n, r in enumerate(res, 1):
        doi = (r.get('doi') or '').replace('https://doi.org/', '')
        au = r.get('authorships') or []
        first = ((au[0].get('author') or {}).get('display_name') or '?').split()[-1] if au else '?'
        src = ((r.get('primary_location') or {}).get('source') or {}).get('display_name') or ''
        t = r.get('title') or ''
        flag = (' [cover/erratum]' if NONART_RE.match(t) else ' [German ed. -> anie]' if '/ange.' in doi.lower()
                else ' [no DOI]' if not doi else ' [preprint]' if r.get('type') == 'preprint' else '')
        print('%2d. %s %s · %s · cited %s · %s%s\n    %s' % (n, first, r.get('publication_year'), src[:45],
                                                       r.get('cited_by_count'), doi or '-', flag, t[:150]))


# ── verify (Crossref, then DataCite) ─────────────────────────────────────
def crossref(doi):
    j = get('https://api.crossref.org/works/' + urllib.parse.quote(doi))
    return j if j in (None, FAILED) else j.get('message')


def datacite(doi):
    """arXiv (10.48550), Zenodo and other DataCite DOIs are not in Crossref."""
    j = get('https://api.datacite.org/dois/' + urllib.parse.quote(doi, safe=''))
    return j if j in (None, FAILED) else ((j.get('data') or {}).get('attributes'))


def find_article(title, journal):
    """Find the article DOI with the same title, in place of a cover or German-edition DOI."""
    j = get('https://api.crossref.org/works?' + urllib.parse.urlencode({'query.bibliographic': title, 'rows': 10}))
    if j in (None, FAILED):
        return None
    best = None
    for it in j['message']['items']:
        t = (it.get('title') or [''])[0]
        if NONART_RE.match(t) or '/ange.' in it['DOI'].lower() or it.get('type') not in OK_TYPES or overlap(t, title) < 0.8:
            continue
        jr = (it.get('container-title') or [''])[0]
        score = overlap(t, title) + (0.5 if journal and jr == journal else 0)
        if not best or score > best[0]:
            best = (score, it['DOI'], t, jr)
    return best


def note_for(g):
    return (('%s · ' % g['gap']) if g.get('gap') else '') + (g.get('why') or g.get('claim') or '')


def cmd_verify(a):
    gaps = json.load(open(a.gaps, encoding='utf-8-sig'))
    if isinstance(gaps, dict):
        gaps = [{'doi': k, 'why': v} for k, v in gaps.items()]
    notes, bad, failed = {}, 0, 0
    for g in gaps:
        doi = g['doi'].strip()
        m = crossref(doi); time.sleep(0.12)
        if m is None:
            dc = datacite(doi)
            if dc == FAILED:
                print('? %s  DataCite lookup failed (network); run verify again' % doi); failed += 1; continue
            if not dc:
                print('✗ %s  not in Crossref or DataCite (possibly made up)' % doi); bad += 1; continue
            t = ((dc.get('titles') or [{}])[0]).get('title') or ''
            kind = (dc.get('types') or {}).get('resourceTypeGeneral')
            if kind not in DC_OK or (g.get('title') and overlap(g['title'], t) < 0.6):
                print('✗ %s  DataCite record: %s | %s' % (doi, 'not a paper (type=%s)' % kind if kind not in DC_OK
                                                       else 'title differs from expected', t[:100])); bad += 1; continue
            pub = dc.get('publisher'); pub = pub.get('name') if isinstance(pub, dict) else pub
            print('✓ %s  %s · %s | %s' % (doi, dc.get('publicationYear'), pub, t[:90]))
            if kind == 'Preprint' or doi.lower().startswith('10.48550/'):
                print('    note: preprint; check whether a peer-reviewed version exists and cite that if so')
            notes[doi] = note_for(g)
            continue
        if m == FAILED:
            print('? %s  Crossref lookup failed (network); run verify again' % doi); failed += 1; continue
        t = (m.get('title') or [''])[0]
        j = (m.get('container-title') or [''])[0]
        y = ((m.get('issued') or {}).get('date-parts') or [[None]])[0][0]
        fa = ((m.get('author') or [{}])[0]).get('family', '?')
        prob, info = [], []
        # Retractions and corrections as registered in Crossref (includes Retraction Watch data).
        for u in m.get('updated-by') or []:
            ty = (u.get('type') or '').replace('_', '-')
            if ty in ('retraction', 'withdrawal', 'removal'):
                prob.append('RETRACTED (notice %s)' % u.get('DOI'))
            elif ty == 'expression-of-concern':
                info.append('expression of concern %s: read it before citing' % u.get('DOI'))
            elif ty in ('correction', 'erratum', 'corrigendum'):
                info.append('has a correction %s: check whether it touches what you cite' % u.get('DOI'))
        upd = m.get('update-to') or []
        if upd:
            prob.append('%s notice, not the paper itself (the paper is %s)' % (upd[0].get('type') or 'update', upd[0].get('DOI')))
        if NONART_RE.match(t) and not upd and not any(p.startswith('RETRACTED') for p in prob):
            prob.append('cover/erratum DOI')
        if '/ange.' in doi.lower():
            prob.append('German-edition Angewandte')
        if m.get('type') not in OK_TYPES:
            prob.append('not a paper (type=%s)' % m.get('type'))
        if g.get('title') and overlap(g['title'], t) < 0.6:
            prob.append('title differs from expected')
        if m.get('type') == 'posted-content':
            info.append('preprint; check whether a peer-reviewed version exists and cite that if so')
        if prob:
            bad += 1
            print('✗ %s  %s | %s' % (doi, ', '.join(prob), t[:100]))
            if 'cover/erratum DOI' in prob or 'German-edition Angewandte' in prob:
                jj = j.replace('Angewandte Chemie', 'Angewandte Chemie International Edition') if '/ange.' in doi.lower() else j
                best = find_article(NONART_RE.sub('', t), jj)
                print('    -> article DOI candidate: %s | %s | %s  (check, then fix gaps.json)' % (best[1], best[3], best[2][:90])
                      if best else '    -> no article DOI found; check on the publisher site')
            continue
        print('✓ %s  %s %s · %s | %s' % (doi, fa, y, j[:40], t[:90]))
        for x in info:
            print('    note: ' + x)
        notes[doi] = note_for(g)
    out = a.out or re.sub(r'\.json$', '', a.gaps) + '_notes.json'
    json.dump(notes, open(out, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('passed %d · rejected %d · lookup failed %d -> %s' % (len(notes), bad, failed, out))
    if bad or failed:
        print('Rejected and failed DOIs are not in notes.json. Fix or drop rejected ones; rerun verify for failed ones.')


if __name__ == '__main__':
    ap = argparse.ArgumentParser(); sp = ap.add_subparsers(dest='cmd', required=True)
    p = sp.add_parser('local'); p.add_argument('query'); p.add_argument('--n', type=int, default=10)
    p.add_argument('--min', type=float, default=0.5); p.set_defaults(f=cmd_local)
    p = sp.add_parser('search'); p.add_argument('query')
    p.add_argument('--from', dest='frm', type=int); p.add_argument('--to', type=int)
    p.add_argument('--n', type=int, default=8); p.add_argument('--sort', default='relevance', choices=['relevance', 'cited', 'recent'])
    p.set_defaults(f=cmd_search)
    p = sp.add_parser('verify'); p.add_argument('gaps'); p.add_argument('--out'); p.set_defaults(f=cmd_verify)
    a = ap.parse_args(); a.f(a)
