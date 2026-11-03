# -*- coding: utf-8 -*-
"""
draft_lint.py -- mechanical pre-check for an English manuscript paragraph.

    python draft_lint.py --file paragraph.txt [--terms terms.json] [--corpus general]
    python draft_lint.py --file paragraphs/P05_v3.json      # uses its "en" list

Flags are prompts for a human decision, not automatic edits:
  LEN      sentence >= 35 words (with corpus percentile if a corpus is configured)
  PRON     it / its / they / them / their, or a bare This/That/These used as a pronoun
  COLON    a colon joining claim and evidence inside a body sentence
  VAGUE    abstract-noun subject + vague verb ("This approach enables ...")
  FIGTEXT  restating what a figure shows ("as shown in Fig.", "plotted in Fig.")
  SEE      "see Fig. / see Supplementary ..."
  FILLER   stock phrases ("it is worth noting", "plays a crucial role", ...)
  HEDGE    two or more hedges in one sentence
  ABBR     abbreviation defined but used fewer than 3 times in the text given
  TERM     a variant the term table says to avoid
"""
import argparse, json, os, re, sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), 'corpus-phrase-check'))
try:
    from corpus_lib import split_sentences, words, utf8_stdout, resolve_corpora, percentile_of
    HAVE_CORPUS_LIB = True
except ImportError:                         # standalone fallback
    HAVE_CORPUS_LIB = False

    def split_sentences(t, do_clean=False):
        return [s.strip() for s in re.split(r'(?<=[.!?])\s+(?=[A-Z(])', re.sub(r'\s+', ' ', t)) if s.strip()]

    def words(s):
        return re.findall(r"[A-Za-z][A-Za-z'\-]*", s)

    def utf8_stdout():
        try:
            sys.stdout.reconfigure(encoding='utf-8')
        except Exception:
            pass

PRON = re.compile(r'\b(it|its|they|them|their)\b', re.I)
EXPLETIVE = re.compile(r'\bit\s+(is|was|has been|should be|can be)\s+(?:\w+\s+){1,2}(that|to)\b', re.I)
_VERB = (r'(is|was|are|were|shows?|showed|indicates?|suggests?|means?|meant|leads?|led|allows?|'
         r'enables?|results?|implies|confirms?|demonstrates?|reflects?|explains?|gives?|makes?)\b')
# this/these/those + verb anywhere; 'that' + verb only where it cannot be a relative pronoun
BARE_DEMON = re.compile(r'\b(this|these|those)\s+' + _VERB +
                        r'|(?:^|[;,]\s+|\band\s+|\bbut\s+)(that)\s+' + _VERB +
                        r'|\b(this|these|those)\s*[.,;:)]', re.I)
COLON = re.compile(r'(?<!\d):(?!\d)')
VAGUE = re.compile(r'^\s*(this|the|our|such)\s+(approach|strategy|method|work|design|framework|'
                   r'platform|concept|control|study|finding|result)s?\s+(enables?|allows?|offers?|'
                   r'provides?|shapes?|governs?|underpins?|facilitates?|unlocks?|opens?|paves?)\b', re.I)
FIGTEXT = re.compile(r'\b(as shown in|as seen in|as depicted in|(drawn|plotted|depicted|displayed|'
                     r'illustrated|presented) in (fig|figure|supplementary))', re.I)
SEE = re.compile(r'\(?\bsee\s+(fig|figure|supplementary|table|methods|section|ref)', re.I)
FILLER = ['it is worth noting', 'it should be noted', 'it is important to note', 'plays a crucial role',
          'plays an important role', 'plays a key role', 'shed light on', 'pave the way',
          'to the best of our knowledge', 'holds great promise', 'in this regard', 'needless to say',
          'a wide range of', 'it is well known', 'as mentioned above', 'delve', 'leverage']
HEDGES = ['may', 'might', 'could', 'possibly', 'presumably', 'potentially', 'likely', 'probably',
          'appears', 'appear', 'seems', 'seem', 'relatively', 'somewhat', 'generally', 'typically']
ABBR_DEF = re.compile(r'\(([A-Z][A-Za-z0-9\-/]*[A-Z][A-Za-z0-9\-/]*)\)')


def load_text(path):
    with open(path, encoding='utf-8') as f:
        raw = f.read()
    if path.lower().endswith('.json'):
        d = json.loads(raw)
        en = d.get('en') or d.get('sentences') or []
        return ' '.join(en) if isinstance(en, list) else str(en)
    return raw


def corpus_lengths(names):
    if not HAVE_CORPUS_LIB:
        return None, None
    try:
        from corpus_query import corpus_lengths as cl
        corpora = resolve_corpora(names)
        if not corpora:
            return None, None
        name, path = corpora[0]
        return name, cl(path, 'main')['lengths']
    except SystemExit:
        return None, None
    except Exception:
        return None, None


def main():
    utf8_stdout()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--file', required=True)
    ap.add_argument('--terms', help='terms.json (term table)')
    ap.add_argument('--corpus', action='append', help='corpus name/folder for length percentiles')
    ap.add_argument('--long', type=int, default=35)
    a = ap.parse_args()

    text = load_text(a.file)
    sents = split_sentences(text, do_clean=False)
    cname, L = corpus_lengths(a.corpus)
    avoid = []
    if a.terms:
        with open(a.terms, encoding='utf-8') as f:
            for t in json.load(f).get('terms', []):
                for v in t.get('avoid', []):
                    avoid.append((re.compile(v, re.I), t.get('use', '?')))

    abbr_uses = {}
    for m in ABBR_DEF.finditer(text):
        ab = m.group(1)
        abbr_uses[ab] = len(re.findall(r'(?<![A-Za-z0-9])' + re.escape(ab) + r'(?![A-Za-z0-9])', text)) - 1

    print(f'{len(sents)} sentences' + (f' · length percentile vs corpus "{cname}"' if L else
                                      ' · (no corpus configured: lengths without percentile)'))
    n_flag = 0
    for i, s in enumerate(sents, 1):
        flags = []
        n = len(words(s))
        if n >= a.long:
            pc = f' · p{percentile_of(n, L):.0f}' if L else ''
            flags.append(f'LEN {n} words{pc} -> report percentile + split options')
        expl = [m.span() for m in EXPLETIVE.finditer(s)]
        prons = [m.group(0) for m in PRON.finditer(s)
                 if not any(a0 <= m.start() < a1 for a0, a1 in expl)]
        prons += [m.group(0).strip(' ;,') for m in BARE_DEMON.finditer(s)]
        if prons:
            flags.append('PRON ' + ', '.join(sorted(set(p.lower() for p in prons))) +
                         ' -> repeat the noun unless one antecedent sits right before it')
        if COLON.search(s):
            flags.append('COLON -> split into claim sentence + evidence sentence')
        if VAGUE.search(s):
            flags.append('VAGUE subject/verb -> name the real actor and a measurable action')
        if FIGTEXT.search(s):
            flags.append('FIGTEXT -> say what the data mean; the (Fig. x) tag already points to it')
        if SEE.search(s):
            flags.append('SEE -> cite the panel directly: (Fig. 2b)')
        low = s.lower()
        fl = [f for f in FILLER if f in low]
        if fl:
            flags.append('FILLER ' + ', '.join(fl))
        hd = [h for h in HEDGES if re.search(r'\b' + h + r'\b', low)]
        if len(hd) >= 2:
            flags.append('HEDGE stack ' + ', '.join(hd) + ' -> narrow the scope instead of hedging')
        for rx, use in avoid:
            m = rx.search(s)
            if m:
                flags.append(f'TERM "{m.group(0)}" -> use "{use}"')
        if flags:
            n_flag += 1
            print(f'\nS{i} ({n} w): {s[:200]}{"..." if len(s) > 200 else ""}')
            for f in flags:
                print('   - ' + f)
    rare = {k: v for k, v in abbr_uses.items() if v < 3}
    if rare:
        print('\nABBR used < 3 times after definition (spell out?): ' +
              ', '.join(f'{k} ({v})' for k, v in sorted(rare.items())))
    print(f'\n{n_flag} / {len(sents)} sentences flagged. Flags are prompts for a decision, not edits.')


if __name__ == '__main__':
    main()
