# -*- coding: utf-8 -*-
"""
corpus_query.py -- evidence from a paper corpus for wording decisions.

  phrase   : for each candidate phrase, how many papers use it + example sentences
  length   : word count of a sentence and its percentile among corpus sentences
  stats    : corpus bands (sentence length, connective / This-These openers)

Examples
  python corpus_query.py phrase "carried heat away" "heat was transferred to"
  python corpus_query.py phrase "kinetic regime" --contexts 5
  python corpus_query.py phrase "transfer(?:red|s)? heat to" --regex
  python corpus_query.py length "We heated the catalyst bed ..." "Second sentence ..."
  python corpus_query.py length --file paragraph.txt
  python corpus_query.py stats
Options: --corpus NAME_OR_PATH (repeatable; default = every corpus in config.json)
         --section main|methods|all (default main)
"""
import argparse, collections, json, os, re, statistics, sys

from corpus_lib import (load_papers, percentile_of, resolve_corpora, split_sentences,
                        utf8_stdout, words)

CONNECTIVE = ['however', 'moreover', 'furthermore', 'additionally', 'therefore', 'thus',
              'consequently', 'nevertheless', 'nonetheless', 'in addition', 'in contrast',
              'importantly', 'notably', 'interestingly', 'remarkably', 'specifically',
              'in particular', 'overall', 'indeed', 'meanwhile', 'accordingly', 'hence',
              'similarly', 'conversely', 'subsequently']
CONN_RE = re.compile(r'^\s*(' + '|'.join(CONNECTIVE) + r')\b[\s,]', re.I)
DEMON_RE = re.compile(r'^\s*(this|these|such)\s+[a-z]', re.I)


def compile_pattern(p, regex):
    body = p if regex else r'\s+'.join(re.escape(w) for w in p.split())
    return re.compile(r'(?<![A-Za-z])' + body + r'(?![A-Za-z])', re.I)


def cmd_phrase(a, corpora):
    pats = [(p, compile_pattern(p, a.regex)) for p in a.phrases]
    for cname, path in corpora:
        papers = list(load_papers(path, a.section))
        print(f'\n=== corpus: {cname}  ({len(papers)} papers, section={a.section}) ===')
        for label, rx in pats:
            hit_papers, n_hits, ctx = 0, 0, []
            journals = collections.Counter()
            for pp in papers:
                found = rx.findall(pp['text'])
                if not found:
                    continue
                hit_papers += 1
                n_hits += len(found)
                journals[pp['journal'] or '?'] += 1
                if len(ctx) < a.contexts:
                    for s in split_sentences(pp['text']):
                        if rx.search(s):
                            s2 = rx.sub(lambda m: '[' + m.group(0) + ']', s)
                            if len(s2) > a.width:
                                i = s2.find('[')
                                lo = max(0, i - a.width // 2)
                                s2 = ('...' if lo else '') + s2[lo:lo + a.width] + '...'
                            ctx.append(f'{s2}  ({pp["journal"]}, {pp["doi"] or pp["key"]})')
                            break
            share = 100.0 * hit_papers / max(len(papers), 1)
            print(f'\n"{label}" : {hit_papers} papers ({share:.1f} %), {n_hits} hits')
            if journals:
                print('   journals: ' + ', '.join(f'{j} {n}' for j, n in journals.most_common(6)))
            for c in ctx:
                print('   - ' + c)


def corpus_lengths(path, section):
    """Sorted sentence lengths for one corpus, cached in <corpus>/_stats_<section>.json."""
    cache = os.path.join(path, f'_stats_{section}.json')
    files = sorted(f for f in os.listdir(path) if f.endswith('.json') and not f.startswith('_'))
    sig = f'{len(files)}:{files[0] if files else ""}:{files[-1] if files else ""}'
    if os.path.exists(cache):
        with open(cache, encoding='utf-8') as f:
            c = json.load(f)
        if c.get('sig') == sig:
            return c
    lens, conn, demon, n_papers = [], 0, 0, 0
    for pp in load_papers(path, section):
        n_papers += 1
        for s in split_sentences(pp['text']):
            lens.append(len(words(s)))
            conn += bool(CONN_RE.match(s))
            demon += bool(DEMON_RE.match(s))
    lens.sort()
    c = {'sig': sig, 'n_papers': n_papers, 'lengths': lens,
         'conn_open_pct': 100.0 * conn / max(len(lens), 1),
         'demon_open_pct': 100.0 * demon / max(len(lens), 1)}
    try:
        with open(cache, 'w', encoding='utf-8') as f:
            json.dump(c, f)
    except OSError:
        pass
    return c


def q(lens, p):
    return lens[int(p / 100 * (len(lens) - 1))] if lens else None


def cmd_stats(a, corpora):
    for cname, path in corpora:
        c = corpus_lengths(path, a.section)
        L = c['lengths']
        print(f'\n=== {cname}: {c["n_papers"]} papers, {len(L)} sentences ({a.section}) ===')
        if not L:
            continue
        print(f'sentence words  median {q(L,50)} · p75 {q(L,75)} · p90 {q(L,90)} · p95 {q(L,95)}'
              f' · mean {statistics.mean(L):.1f}')
        print(f'> 35 words: {100*sum(x>35 for x in L)/len(L):.1f} %   < 15 words: {100*sum(x<15 for x in L)/len(L):.1f} %')
        print(f'opens on a connective (However, Thus, ...): {c["conn_open_pct"]:.1f} %')
        print(f'opens on This/These/Such + word: {c["demon_open_pct"]:.1f} %')


def cmd_length(a, corpora):
    if a.file:
        with open(a.file, encoding='utf-8') as f:
            sents = split_sentences(f.read(), do_clean=False)
    else:
        sents = a.sentences
    if not sents:
        sys.exit('give sentences or --file')
    cname, path = corpora[0]
    c = corpus_lengths(path, a.section)
    L = c['lengths']
    print(f'reference = {cname} ({len(L)} sentences): median {q(L,50)} · p75 {q(L,75)}'
          f' · p90 {q(L,90)} · p95 {q(L,95)} words\n')
    for i, s in enumerate(sents, 1):
        n = len(words(s))
        pc = percentile_of(n, L)
        flag = '  <- long: show split options' if n >= a.long else ''
        print(f'S{i}: {n:3d} words · p{pc:.0f}{flag}')
        print(f'     {s[:160]}{"..." if len(s) > 160 else ""}')


def main():
    utf8_stdout()
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--corpus', action='append', help='config name or folder (repeatable)')
    ap.add_argument('--section', default='main', choices=['main', 'methods', 'all'])
    sub = ap.add_subparsers(dest='cmd', required=True)
    p = sub.add_parser('phrase')
    p.add_argument('phrases', nargs='+')
    p.add_argument('--regex', action='store_true', help='treat phrases as regular expressions')
    p.add_argument('--contexts', type=int, default=3)
    p.add_argument('--width', type=int, default=260)
    s = sub.add_parser('length')
    s.add_argument('sentences', nargs='*')
    s.add_argument('--file')
    s.add_argument('--long', type=int, default=35, help='flag sentences at or above this many words')
    sub.add_parser('stats')
    a = ap.parse_args()
    corpora = resolve_corpora(a.corpus)
    if not corpora:
        sys.exit('no corpus configured: copy config.example.json to config.json and set "path", '
                 'or pass --corpus <folder>. Build one with build_corpus.py.')
    {'phrase': cmd_phrase, 'length': cmd_length, 'stats': cmd_stats}[a.cmd](a, corpora)


if __name__ == '__main__':
    main()
