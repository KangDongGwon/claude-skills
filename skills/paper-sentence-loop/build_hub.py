# -*- coding: utf-8 -*-
"""
build_hub.py -- one HTML review page for the whole manuscript loop.

The author reads the text on this page and talks to Claude in chat. Claude
updates the JSON files after every round and rebuilds; the author refreshes.

    python build_hub.py --draft-dir draft            # writes draft/hub.html
    python build_hub.py --draft-dir draft --open     # also open in the browser

The page opens in the browser automatically only the first time it is created.
After that, rebuild and ask the author to refresh, so a new window does not
interrupt them every round.

Reads (all optional except paragraphs/):
  hub.json            {"title", "journal", "lang": "ko"|"en", "native_label": "국문"}
  rounds.json         [{"id": "R3", "date", "feedback": [..], "done": [..], "ask": [..],
                        "parts": ["P05"], "status", "blocks": [ ... ]}]   (last = current)
  paragraphs/<ID>_v<N>.json   {"id", "version", "section", "status", "intent", "claim",
                        "en": [..], "ko": [..], "basis": [..], "tool": [..],
                        "basis_full": [..], "tool_full": [..], "changes": [..]}
  terms.json          {"terms": [{"use", "define_first", "avoid": [..], "basis"}]}
  outline.json        [{"id", "section", "claim", "panels", "cites", "status"}]

Block types inside a round (for measurements, proposal tables, notes):
  {"t": "table", "title": "", "cols": [..], "rows": [[..], ..]}
  {"t": "list", "title": "", "items": [..]}
  {"t": "text", "text": ".."}          (**bold** allowed)
  {"t": "code", "text": ".."}
  {"t": "img", "src": "relative/path.png", "w": "900px"}
In English sentences, ^{..} renders as superscript and _{..} as subscript.
"""
import argparse, glob, html, json, os, re, webbrowser

L = {
    'ko': dict(now='지금 검토할 것', parts='이번 라운드 파트', read='이어 읽기', words='단어',
               prev='이전 버전', full='문장별 근거 · 도구 전체', changes='이번에 바꾼 것',
               older='이전 라운드', feedback='피드백', done='반영', status='상태', date='날짜',
               log='라운드 기록 (최신 위)', all='원고 전체 (단락별 최신판)', terms='용어표',
               use='쓸 말', first='첫 정의', avoid='피할 변형', basis='근거', outline='단락 구성',
               claim='주장', panels='figure 패널', cites='인용', intent='의도', ask='이번에 정할 것',
               ver='판', sec='절', open_all='전체 이어 읽기 펼치기', none='아직 라운드 기록이 없습니다.',
               tool='도구', para='단락'),
    'en': dict(now='Review now', parts='Parts in this round', read='Read through', words='words',
               prev='Earlier versions', full='Full basis and tool notes', changes='Changed this round',
               older='Earlier round', feedback='Feedback', done='Applied', status='Status', date='Date',
               log='Round log (newest first)', all='Whole manuscript (latest version of each paragraph)',
               terms='Term table', use='Use', first='First definition', avoid='Avoid', basis='Basis',
               outline='Paragraph outline', claim='Claim', panels='Figure panels', cites='Citations',
               intent='Intent', ask='Decide this round', ver='ver', sec='Section',
               open_all='Expand full read-through', none='No rounds recorded yet.', tool='Tool',
               para='Paragraph'),
}

CSS = """
:root{--ink:#1d2433;--muted:#5b6475;--line:#e3e5ea;--bg:#f6f6f3;--card:#fff;--accent:#1f3a7a;--hi:#b5452f;--soft:#eef1f7}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.6 'Pretendard','Noto Sans KR','Segoe UI',system-ui,sans-serif}
header{background:var(--accent);color:#fff;padding:18px 28px}header h1{margin:0;font-size:20px}header p{margin:4px 0 0;opacity:.85;font-size:13px}
main{max-width:1400px;margin:0 auto;padding:14px 24px 60px}
h2{font-size:18px;color:var(--accent);border-left:5px solid var(--accent);padding-left:10px;margin:30px 0 10px}
.now{background:var(--card);border:2px solid var(--hi);padding:12px 18px;margin:14px 0}.now h3{margin:0 0 4px;color:var(--hi);font-size:17px}
.tag{display:inline-block;background:var(--hi);color:#fff;font-size:12px;padding:0 8px;margin-right:8px;border-radius:2px}
.card{background:var(--card);border:1px solid var(--line);border-left:4px solid var(--accent);padding:10px 16px;margin:8px 0}
table{border-collapse:collapse;width:100%;background:var(--card);font-size:14px;margin:6px 0}
th{background:var(--accent);color:#fff;text-align:left;padding:6px 8px;font-weight:600}td{border-bottom:1px solid var(--line);padding:6px 8px;vertical-align:top}
td.id{font-weight:700;color:var(--accent);white-space:nowrap}.en{font-family:'Times New Roman',Times,serif;font-size:17px;line-height:1.55}
.small{font-size:12px;color:var(--muted);line-height:1.4}details{background:var(--card);border:1px solid var(--line);padding:6px 14px;margin:6px 0}
summary{cursor:pointer;font-weight:600;color:var(--accent)}details.round>summary{font-size:16px}
.read{font-family:'Times New Roman',Times,serif;font-size:16px;line-height:1.6}
pre{background:#1f2633;color:#f3f3f3;padding:12px;white-space:pre-wrap;font-size:13px}a{color:var(--accent)}
nav.toc{font-size:13px;color:var(--muted)}nav.toc a{margin-right:10px;display:inline-block}
@media (max-width:760px){main{padding:10px 16px 40px}header{padding:14px 16px}
table{display:block;overflow-x:auto}th[style],td{min-width:120px}td.id{min-width:0}}
"""


def esc(s):
    return html.escape(str(s if s is not None else ''))


def rich(s):
    s = esc(s)
    s = re.sub(r'\^\{([^}]*)\}', r'<sup>\1</sup>', s)
    s = re.sub(r'_\{([^}]*)\}', r'<sub>\1</sub>', s)
    return re.sub(r'\*\*(.+?)\*\*', r'<b>\1</b>', s)


def nwords(s):
    return len(re.findall(r"[A-Za-z][A-Za-z'\-]*", re.sub(r'[\^_]\{[^}]*\}', '', s)))


def jload(path, default):
    if not os.path.exists(path):
        return default
    with open(path, encoding='utf-8') as f:
        return json.load(f)


SEC_ORDER = {'A': 0, 'I': 1, 'P': 2, 'R': 2, 'D': 3, 'C': 4, 'M': 5, 'S': 6}


def pid_key(pid):
    m = re.match(r'([A-Za-z]*)(\d*)', pid)
    pre, num = m.group(1).upper(), m.group(2)
    return (SEC_ORDER.get(pre[:1], 9), pre, int(num) if num else 0, pid)


def load_paragraphs(pdir):
    vers = {}
    for fp in glob.glob(os.path.join(pdir, '*_v*.json')):
        m = re.match(r'(.+)_v(\d+)\.json$', os.path.basename(fp))
        if m:
            vers.setdefault(m.group(1), []).append((int(m.group(2)), fp))
    out = {}
    for pid, lst in vers.items():
        lst.sort()
        out[pid] = [dict(jload(fp, {}), _v=v) for v, fp in lst]
    return out


def render_blocks(h, blocks):
    for b in blocks or []:
        t = b.get('t')
        if b.get('title'):
            h.append(f"<h3 style='margin:14px 0 4px;font-size:15px'>{rich(b['title'])}</h3>")
        if t == 'table':
            h.append('<table><tr>' + ''.join(f'<th>{esc(c)}</th>' for c in b.get('cols', [])) + '</tr>')
            for r in b.get('rows', []):
                h.append('<tr>' + ''.join((f"<td class='id'>{rich(x)}</td>" if j == 0 else f'<td>{rich(x)}</td>')
                                          for j, x in enumerate(r)) + '</tr>')
            h.append('</table>')
        elif t == 'list':
            h.append("<ul class='card'>" + ''.join(f'<li>{rich(x)}</li>' for x in b.get('items', [])) + '</ul>')
        elif t == 'text':
            h.append(f"<p>{rich(b.get('text', ''))}</p>")
        elif t == 'code':
            h.append(f"<pre>{esc(b.get('text', ''))}</pre>")
        elif t == 'img':
            h.append(f"<img src='{esc(b.get('src', ''))}' style='max-width:{esc(b.get('w', '1000px'))};"
                     "width:100%;border:1px solid #ddd;background:#fff'>")


def render_part(h, pid, versions, T, native, rid):
    P = versions[-1]
    en, ko = P.get('en', []), P.get('ko', [])
    basis, tool = P.get('basis', []), P.get('tool', [])
    g = lambda lst, i: lst[i] if i < len(lst) else ''
    h.append(f"<h2 id='part_{esc(pid)}'><span class='tag'>{esc(rid)}</span>{esc(pid)} "
             f"v{P['_v']} · {esc(P.get('section', ''))}</h2>")
    if P.get('intent') or P.get('claim'):
        h.append(f"<div class='card'>" + (f"<b>{T['intent']}</b> {rich(P.get('intent'))}<br>" if P.get('intent') else '')
                 + (f"<b>{T['claim']}</b> {rich(P.get('claim'))}" if P.get('claim') else '') + '</div>')
    h.append(f"<table><tr><th>#</th><th style='width:44%'>English</th><th style='width:34%'>{esc(native)}</th>"
             f"<th style='width:10%'>{T['basis']}</th><th style='width:10%'>{T['tool']}</th></tr>")
    for i, s in enumerate(en):
        h.append(f"<tr><td class='id'>S{i + 1}</td><td class='en'>{rich(s)}</td><td>{rich(g(ko, i))}</td>"
                 f"<td class='small'>{rich(g(basis, i))}</td><td class='small'>{rich(g(tool, i))}</td></tr>")
    h.append('</table>')
    bf, tf = P.get('basis_full', []), P.get('tool_full', [])
    if bf or tf:
        h.append(f"<details><summary>{T['full']}</summary><table>" + ''.join(
            f"<tr><td class='id'>S{i + 1}</td><td>{rich(g(bf, i))}</td><td>{rich(g(tf, i))}</td></tr>"
            for i in range(max(len(bf), len(tf)))) + '</table></details>')
    W = sum(nwords(s) for s in en)
    h.append(f"<div class='card read'><b style='font-family:inherit'>{T['read']} · {W} {T['words']}</b><br>"
             + ' '.join(rich(s) for s in en) + '</div>')
    if ko:
        h.append(f"<div class='card'>{' '.join(rich(s) for s in ko)}</div>")
    ch = P.get('changes') or []
    if ch:
        items = []
        for c in ch:
            if isinstance(c, dict):
                items.append(f"{esc(c.get('round', ''))} S{esc(c.get('sentence', ''))}: "
                             f"<span class='en' style='font-size:15px'>{rich(c.get('from', ''))}</span> → "
                             f"<span class='en' style='font-size:15px'>{rich(c.get('to', ''))}</span>"
                             f" <span class='small'>({rich(c.get('why', ''))})</span>")
            else:
                items.append(rich(c))
        h.append(f"<div class='card'><b>{T['changes']}</b><ol style='margin:4px 0'>"
                 + ''.join(f'<li>{x}</li>' for x in items) + '</ol></div>')
    if len(versions) > 1:
        h.append(f"<details><summary>{T['prev']} ({len(versions) - 1})</summary>" + ''.join(
            f"<p class='read'><b>v{v['_v']}</b> {' '.join(rich(s) for s in v.get('en', []))}</p>"
            for v in reversed(versions[:-1])) + '</details>')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--draft-dir', default='draft')
    ap.add_argument('--out', help='default <draft-dir>/hub.html')
    ap.add_argument('--open', action='store_true', help='open in the browser even if the page already exists')
    ap.add_argument('--no-open', action='store_true', help='never open the browser')
    a = ap.parse_args()

    D = os.path.abspath(a.draft_dir)
    out = a.out or os.path.join(D, 'hub.html')
    first_time = not os.path.exists(out)
    meta = jload(os.path.join(D, 'hub.json'), {})
    T = L.get(meta.get('lang', 'ko'), L['ko'])
    native = meta.get('native_label', '국문' if meta.get('lang', 'ko') == 'ko' else 'Native')
    rounds = jload(os.path.join(D, 'rounds.json'), [])
    paras = load_paragraphs(os.path.join(D, 'paragraphs'))
    terms = jload(os.path.join(D, 'terms.json'), {}).get('terms', [])
    outline = jload(os.path.join(D, 'outline.json'), [])
    cur = rounds[-1] if rounds else None

    title = meta.get('title', 'Manuscript')
    h = [f"<!doctype html><html lang='{esc(meta.get('lang', 'ko'))}'><head><meta charset='utf-8'>"
         "<meta name='viewport' content='width=device-width,initial-scale=1'>"
         f"<title>{esc(title)} · hub</title><style>{CSS}</style></head><body>",
         f"<header><h1>{esc(title)}</h1><p>{esc(meta.get('journal', ''))}"
         + (f" · {esc(cur['id'])} · {esc(cur.get('date', ''))}" if cur else '') + '</p></header><main>']
    toc = ["<a href='#now'>%s</a>" % T['now'], "<a href='#all'>%s</a>" % T['all']]
    if terms:
        toc.append("<a href='#terms'>%s</a>" % T['terms'])
    if outline:
        toc.append("<a href='#outline'>%s</a>" % T['outline'])
    toc.append("<a href='#log'>%s</a>" % T['log'])
    h.append("<nav class='toc'>" + ''.join(toc) + '</nav>')

    # 1. current round
    if cur:
        parts = [p for p in cur.get('parts', []) if p in paras]
        h.append(f"<div class='now' id='now'><h3><span class='tag'>{esc(cur['id'])}</span>{T['now']}"
                 + (f" · {esc(cur.get('status'))}" if cur.get('status') else '') + '</h3>')
        if parts:
            h.append(f"<div>{T['parts']}: " + ' · '.join(f"<a href='#part_{esc(p)}'>{esc(p)}</a>" for p in parts) + '</div>')
        if cur.get('ask'):
            h.append(f"<div style='margin-top:6px'><b>{T['ask']}</b><ol style='margin:4px 0'>"
                     + ''.join(f'<li>{rich(x)}</li>' for x in cur['ask']) + '</ol></div>')
        if cur.get('feedback'):
            h.append(f"<div class='small'>{T['feedback']}: " + ' / '.join(rich(x) for x in cur['feedback']) + '</div>')
        h.append('</div>')
        for p in parts:
            render_part(h, p, paras[p], T, native, cur['id'])
        render_blocks(h, cur.get('blocks'))
    else:
        h.append(f"<div class='now' id='now'>{T['none']}</div>")

    # 2. earlier rounds, collapsed
    for r in reversed(rounds[:-1]):
        if not (r.get('blocks') or r.get('done')):
            continue
        h.append(f"<details class='round'><summary>{esc(r['id'])} · {T['older']}"
                 + (f" · {esc(r.get('date'))}" if r.get('date') else '') + '</summary>')
        if r.get('done'):
            h.append("<ul>" + ''.join(f'<li>{rich(x)}</li>' for x in r['done']) + '</ul>')
        render_blocks(h, r.get('blocks'))
        h.append('</details>')

    # 3. whole manuscript, latest versions
    order = [o['id'] for o in outline if o.get('id') in paras] if outline else []
    order += sorted((p for p in paras if p not in order), key=pid_key)
    h.append(f"<h2 id='all'>{T['all']}</h2><table><tr><th>{T['para']}</th><th>{T['sec']}</th>"
             f"<th>{T['ver']}</th><th>{T['status']}</th><th>{T['words']}</th><th>English</th></tr>")
    for p in order:
        P = paras[p][-1]
        en = P.get('en', [])
        first = en[0] if en else ''
        h.append(f"<tr><td class='id'>{esc(p)}</td><td class='small'>{esc(P.get('section', ''))}</td>"
                 f"<td>v{P['_v']}</td><td class='small'>{esc(P.get('status', ''))}</td>"
                 f"<td>{sum(nwords(s) for s in en)}</td><td class='en' style='font-size:15px'>"
                 f"{rich(first[:180])}{'…' if len(first) > 180 else ''}</td></tr>")
    h.append('</table>')
    total = sum(nwords(s) for p in order for s in paras[p][-1].get('en', []))
    h.append(f"<details><summary>{T['open_all']} · {total} {T['words']}</summary>")
    last_sec = None
    for p in order:
        P = paras[p][-1]
        if P.get('section') and P.get('section') != last_sec:
            h.append(f"<h3 style='font-size:15px;margin:16px 0 4px'>{esc(P['section'])}</h3>")
            last_sec = P.get('section')
        h.append(f"<p class='read'><span class='small'>{esc(p)} v{P['_v']}</span> "
                 + ' '.join(rich(s) for s in P.get('en', [])) + '</p>')
    h.append('</details>')

    # 4. terms, outline, log
    if terms:
        h.append(f"<h2 id='terms'>{T['terms']}</h2><table><tr><th>{T['use']}</th><th>{T['first']}</th>"
                 f"<th>{T['avoid']}</th><th>{T['basis']}</th></tr>")
        for t in terms:
            h.append(f"<tr><td class='id'>{esc(t.get('use'))}</td><td class='en' style='font-size:15px'>"
                     f"{rich(t.get('define_first', ''))}</td><td class='small'>{esc(', '.join(t.get('avoid', [])))}</td>"
                     f"<td class='small'>{rich(t.get('basis', ''))}</td></tr>")
        h.append('</table>')
    if outline:
        h.append(f"<h2 id='outline'>{T['outline']}</h2><table><tr><th>{T['para']}</th><th>{T['sec']}</th>"
                 f"<th>{T['claim']}</th><th>{T['panels']}</th><th>{T['cites']}</th><th>{T['status']}</th></tr>")
        for o in outline:
            h.append(f"<tr><td class='id'>{esc(o.get('id'))}</td><td class='small'>{esc(o.get('section', ''))}</td>"
                     f"<td>{rich(o.get('claim', ''))}</td><td class='small'>{rich(o.get('panels', ''))}</td>"
                     f"<td class='small'>{rich(o.get('cites', ''))}</td><td class='small'>{esc(o.get('status', ''))}</td></tr>")
        h.append('</table>')
    h.append(f"<h2 id='log'>{T['log']}</h2><table><tr><th>R</th><th>{T['date']}</th><th>{T['feedback']}</th>"
             f"<th>{T['done']}</th><th>{T['status']}</th></tr>")
    for r in reversed(rounds):
        h.append(f"<tr><td class='id'>{esc(r['id'])}</td><td class='small'>{esc(r.get('date', ''))}</td>"
                 f"<td>{'<br>'.join(rich(x) for x in r.get('feedback', []))}</td>"
                 f"<td>{'<br>'.join(rich(x) for x in r.get('done', []))}</td><td class='small'>{esc(r.get('status', ''))}</td></tr>")
    h.append('</table></main></body></html>')

    with open(out, 'w', encoding='utf-8') as f:
        f.write('\n'.join(h))
    print('hub:', out, '(new)' if first_time else '(updated: refresh the browser tab)')
    if not a.no_open and (first_time or a.open):
        webbrowser.open('file:///' + out.replace('\\', '/').lstrip('/'))


if __name__ == '__main__':
    main()
