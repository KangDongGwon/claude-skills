# -*- coding: utf-8 -*-
"""pdf-fetch-list: DOIs / citations -> a clickable "PDF fetch list" page -> file the downloaded PDFs by DOI.

  python fetch.py list    --name <topic> <inputs...> [--cite-file F] [--notes N.json] [--out DIR] [--auto] [--ignore-catalog]
  python fetch.py collect <job folder> [--src DIR] [--since "YYYY-MM-DD HH:MM"] [--rm-dup]
  python fetch.py ingest  <job folder>

Inputs are DOI strings or any file that contains DOIs (html, md, txt, json, bib ...).
--notes is a JSON object {"DOI": "what this paper is for"}. Its DOIs are added and the note is shown under the title.
Running `list` again with the same --name keeps existing items, their "downloaded" marks and the creation time,
and only adds new DOIs.

The job folder collects fetch_list.html, fetch_state.json and {DOI with / replaced by _}.pdf.
Settings come from config.json next to this skill (copy config.example.json). All keys are optional.
"""
import os, re, sys, io, json, time, html, argparse, shutil, datetime, urllib.request, urllib.parse, urllib.error, collections

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_cfg_path = os.path.join(ROOT, 'config.json')
CFG = json.load(open(_cfg_path, encoding='utf-8-sig')) if os.path.exists(_cfg_path) else {}
CFG.setdefault('downloads', os.path.join(os.path.expanduser('~'), 'Downloads'))
CFG['downloads'] = os.path.expanduser(CFG['downloads'])
LANG = CFG.get('lang', 'en') if CFG.get('lang', 'en') in ('en', 'ko') else 'en'
# Optional contact e-mail: Crossref/OpenAlex give steadier service to clients that send one ("polite pool"). Empty by default.
UA = {'User-Agent': 'pdf-fetch-list/1.0 (Claude Code skill%s)' % ('; mailto:' + CFG['contact_email'] if CFG.get('contact_email') else '')}
# Parentheses are allowed inside a DOI (e.g. 10.1016/S0140-6736(97)11096-0); an unbalanced trailing ")" is trimmed later.
DOI_RE = re.compile(r'10\.\d{4,9}/[^\s"<>\'\]}{,;|]+', re.I)
WHOLE_DOI_RE = re.compile(r'^10\.\d{4,9}/\S+$')   # a line / argument that is exactly one DOI is taken whole (old SICI DOIs contain ; < >)
# arXiv identifiers without a DOI ("arXiv:1706.03762", "arxiv.org/abs/1706.03762v5") -> 10.48550/arXiv.<id>
ARXIV_RE = re.compile(r'arxiv(?:\.org/(?:abs|pdf)/|:\s*)(\d{4}\.\d{4,5})(?:v\d+)?', re.I)

# DOI prefix -> publisher group. Prefixes not listed fall back to Crossref's publisher name, so any field works;
# this table only decides grouping and the publisher-specific PDF link.
PUB = {'10.1016': 'Elsevier', '10.1002': 'Wiley', '10.1111': 'Wiley', '10.1021': 'ACS', '10.1039': 'RSC', '10.1038': 'Nature',
       '10.1007': 'Springer', '10.1186': 'Springer', '10.1140': 'Springer', '10.1126': 'Science', '10.3390': 'MDPI',
       '10.1093': 'OUP', '10.1073': 'PNAS', '10.1080': 'Taylor & Francis', '10.1063': 'AIP', '10.1103': 'APS',
       '10.1088': 'IOP', '10.1149': 'IOP', '10.1017': 'Cambridge', '10.1146': 'Annual Reviews', '10.26434': 'ChemRxiv',
       '10.48550': 'arXiv', '10.1109': 'IEEE', '10.1145': 'ACM', '10.1371': 'PLOS', '10.3389': 'Frontiers',
       '10.1101': 'bioRxiv / CSHL', '10.1177': 'SAGE', '10.1155': 'Hindawi', '10.1364': 'Optica', '10.1515': 'De Gruyter'}
ORDER = ['Elsevier', 'ACS', 'Wiley', 'RSC', 'Science', 'Nature', 'Springer', 'MDPI', 'OUP']
# Publishers whose PDF link downloads with plain curl (checked on an institutional network; subscription papers still fail).
AUTO = {'Nature', 'Springer', 'arXiv'}
# Publishers whose direct PDF link errors out: the main button goes to the article page instead.
# Elsevier: ScienceDirect blocks the pdfft link; "View PDF" on the article page works.
PAGE_FIRST = {'Elsevier'}
# DOIs that are not the article itself (covers, errata, retractions). Caught from the start of the Crossref title.
# Journals such as Angewandte Chemie register "Back Cover: <article title>" records with their own DOI,
# and a title search can return that record instead of the article.
NONART_RE = re.compile(r'^\s*(back cover|front cover|inside (front |back )?cover|cover (picture|image|feature|profile|art)|'
                       r'frontispiece|r[üu]cktitelbild|titelbild|innentitelbild|correction|corrigendum|erratum|'
                       r'retraction( note)?|retracted( article)?|expression of concern|editorial( expression of concern)?|'
                       r'addendum)\s*(:|$|to\b|[\"“‘\'\(\[])', re.I)
# The word must be followed by ':', 'to', a quote or nothing, so real papers such as
# "Correction of motion artifacts in fMRI" or "Editorial bias in peer review" are not flagged.

T = {
 'en': dict(
    doc='PDF fetch list', unit='', got='downloaded', paper='Paper', tdoi='Title · DOI', get='Get',
    pdf='Get PDF', page='Article page', copy='Copy DOI', copied='Copied', open5='Open next 5 not yet downloaded',
    why='Used for', guess='Guessed DOI, check', nometa='Not in Crossref or DataCite', nonart='Looks like a cover/erratum DOI, find the article DOI',
    retracted='RETRACTED', notice='Notice, not the paper. Paper:',
    notitle='(no title)', empty='Nothing left to download.', left='left', folder='Folder', how='How to download',
    lede='To download: <b>{ntodo}</b> papers (of {nall}; {nhave} already in your library and {ngot} collected are left out). '
         'Leave downloaded files in <span class="mono">{src}</span> with their original names. '
         'When you are done, tell Claude "downloaded" and it will match the files by DOI and move them into the folder below.',
    how_items=['In Chrome, go to <b>⋮ → Settings → Privacy and security → Site settings → Additional content settings → PDF documents</b> and choose <b>Download PDFs</b> so PDFs save instead of opening in the viewer (Firefox: Settings → General → Applications → PDF → Save File). Switch it back afterwards.',
               'Clicking the blue button (<b>Get PDF</b>; for Elsevier <b>Article page</b>) marks the row as downloaded. Marks are stored in this browser only.',
               '<b>Open next 5</b> needs pop-ups allowed for this file (pop-up icon at the right of the address bar).',
               'Downloading the same paper twice is fine; duplicates are detected when filing.'],
    hint={'Elsevier': 'Open "Article page", then View PDF → Download. The direct PDF link is blocked by ScienceDirect. Keep the file name 1-s2.0-…-main.pdf.',
          'ACS': 'If "Get PDF" stops at a check page, open "Article page" and use the PDF button. Needs institutional access.',
          'Wiley': '"Get PDF" saves the file directly.', 'RSC': '"Get PDF" saves the file directly.',
          'Science': '"Get PDF" saves the file directly.',
          'Nature': 'Most are collected by --auto. What is left is subscription content.',
          'Springer': 'Most are collected by --auto. What is left is subscription content.'},
    hint_other='If "Get PDF" is missing or fails, use "Article page".'),
 'ko': dict(
    doc='PDF 받을 목록', unit='편', got='받음', paper='논문', tdoi='제목 · DOI', get='받기',
    pdf='PDF 받기', page='논문 페이지', copy='DOI 복사', copied='복사됨', open5='안 받은 5편 한꺼번에 열기',
    why='어디에 쓰나', guess='DOI 추정, 확인 필요', nometa='Crossref·DataCite에 없음', nonart='표지·정정 DOI 의심, 본문 DOI 확인',
    retracted='철회된 논문', notice='정정·철회 공지, 본문 아님. 본문:',
    notitle='(제목 없음)', empty='받을 논문이 없다.', left='남음', folder='정리 폴더', how='받는 법',
    lede='받을 논문은 <b>{ntodo}편</b>이다. 전체 {nall}편 중 이미 가진 {nhave}편과 이번에 모은 {ngot}편은 뺐다. '
         '받은 파일은 이름을 바꾸지 말고 <span class="mono">{src}</span>에 그대로 두면 된다. '
         '다 받은 뒤 Claude에게 "받았어"라고 하면 DOI로 대조해 아래 폴더로 정리한다.',
    how_items=['Chrome 오른쪽 위 <b>⋮ → 설정 → 개인정보 보호 및 보안 → 사이트 설정 → 추가 콘텐츠 설정 → PDF 문서</b>에서 <b>PDF 다운로드</b>를 고르면 PDF가 뷰어로 열리지 않고 바로 저장된다(Firefox: 설정 → 일반 → 프로그램 → PDF → 파일 저장). 끝난 뒤 원래대로 돌린다.',
               '파란 버튼(<b>PDF 받기</b>, Elsevier는 <b>논문 페이지</b>)을 누르면 그 줄이 받음으로 표시된다. 표시는 이 브라우저에만 저장된다.',
               '<b>안 받은 5편 한꺼번에 열기</b>는 팝업 허용이 필요하다. 주소창 오른쪽의 팝업 차단 표시에서 이 파일을 허용한다.',
               '같은 논문을 두 번 받아도 된다. 정리할 때 사본으로 걸러 낸다.'],
    hint={'Elsevier': '"논문 페이지"를 열어 View PDF → Download를 누른다. PDF 직링크는 ScienceDirect가 막아 오류가 난다. 파일 이름은 1-s2.0-…-main.pdf 그대로 둔다.',
          'ACS': '"PDF 받기"에서 확인 화면이 뜨면 "논문 페이지"를 열어 PDF 단추를 누른다. 기관 접속이 필요하다.',
          'Wiley': '"PDF 받기"를 누르면 바로 저장된다.', 'RSC': '"PDF 받기"를 누르면 바로 저장된다.',
          'Science': '"PDF 받기"를 누르면 바로 저장된다.',
          'Nature': '대부분 --auto 로 자동 수집된다. 남은 것은 구독 논문이다.',
          'Springer': '대부분 --auto 로 자동 수집된다. 남은 것은 구독 논문이다.'},
    hint_other='"PDF 받기"가 없거나 안 되면 "논문 페이지"에서 받는다.'),
}[LANG]


def safe(doi):
    return re.sub(r'[^A-Za-z0-9._-]', '_', doi)


def norm(s):
    """Letters and digits only, any script (Cyrillic, CJK, accented letters are kept)."""
    return re.sub(r'[\W_]+', '', (s or '').casefold())


def tilde(p):
    """Show paths under the home folder as ~/... so pages and state files do not carry the user name."""
    h = os.path.realpath(os.path.expanduser('~'))
    p = os.path.realpath(str(p))   # realpath also expands Windows 8.3 short names (C:\Users\ABCDEF~1)
    return '~' + p[len(h):].replace('\\', '/') if p.lower().startswith(h.lower()) else p


def clean_doi(d):
    d = html.unescape(urllib.parse.unquote(d)).strip().rstrip('.').rstrip('/')
    d = re.sub(r'(</?[a-z]+.*|&[a-z]+$)', '', d, flags=re.I)
    while d.endswith(')') and d.count(')') > d.count('('):   # "(doi: 10.x/abc)" -> drop the closing ")"
        d = d[:-1].rstrip('.')
    return d


def find_dois(text):
    out, whole = [], []
    text = text.replace('﻿', '')
    for line in text.splitlines():
        s = re.sub(r'^(https?://(dx\.)?doi\.org/|doi:\s*)', '', line.strip(), flags=re.I)
        if WHOLE_DOI_RE.match(s):
            whole.append(s)
    # pattern matches that are only a cut-off piece of a whole-line DOI are dropped
    cands = whole + [d for d in DOI_RE.findall(text) if not any(w != d and w.startswith(d) for w in whole)]
    cands += ['10.48550/arXiv.' + x for x in ARXIV_RE.findall(text)]
    for d in cands:
        d = clean_doi(d)
        # skip licence / text-mining / supplementary-file URLs that look like DOIs (real supplement-issue DOIs are kept)
        if re.search(r'license|tdm_|/suppl_file/|\.pdf$', d, flags=re.I) or len(d) < 9:
            continue
        if d.lower() not in [x.lower() for x in out]:
            out.append(d)
    return out


def http_json(url, tries=3):
    for k in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
                return json.load(r)
        except urllib.error.HTTPError as ex:
            if ex.code == 404:
                return None
            time.sleep(2 + 3 * k)
        except Exception:
            time.sleep(2 + 3 * k)
    return None


def strip_tags(s):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', '', s or ''))).strip()


def meta_from(msg):
    y = None
    for k in ('published-print', 'published', 'issued', 'published-online', 'created'):
        dp = (msg.get(k) or {}).get('date-parts') or [[None]]
        if dp[0] and dp[0][0]:
            y = dp[0][0]; break
    au = msg.get('author') or []
    pii = next((a for a in (msg.get('alternative-id') or []) if re.match(r'^S[0-9X]{16}$', a)), None)
    cr_pdf = next((l.get('URL') for l in (msg.get('link') or [])
                   if l.get('content-type') == 'application/pdf' and 'api.elsevier' not in l.get('URL', '')
                   and 'api.wiley' not in l.get('URL', '')), None)
    # Crossref records retractions (incl. Retraction Watch data) in updated-by, and notices point to the paper in update-to.
    retracted = next((u.get('DOI') for u in (msg.get('updated-by') or [])
                      if (u.get('type') or '') in ('retraction', 'withdrawal', 'removal')), None)
    notice_of = next((u.get('DOI') for u in (msg.get('update-to') or [])), None)
    return dict(title=strip_tags((msg.get('title') or [''])[0]), journal=strip_tags((msg.get('container-title') or [''])[0]),
                jshort=strip_tags((msg.get('short-container-title') or [''])[0]), year=y,
                first=(au[0].get('family') or au[0].get('name') or '') if au else '', n_auth=len(au),
                publisher=msg.get('publisher') or '', pii=pii, cr_pdf=cr_pdf, retracted=retracted, notice_of=notice_of)


def datacite(doi):
    """arXiv (10.48550), Zenodo and other DataCite DOIs are not in Crossref."""
    j = http_json('https://api.datacite.org/dois/' + urllib.parse.quote(doi, safe=''))
    at = ((j or {}).get('data') or {}).get('attributes')
    if not at:
        return None
    cr = at.get('creators') or []
    first = (cr[0].get('familyName') or (cr[0].get('name') or '').split(',')[0]) if cr else ''
    pub = at.get('publisher')
    pub = pub.get('name') if isinstance(pub, dict) else pub
    return dict(title=strip_tags(((at.get('titles') or [{}])[0]).get('title')), journal=pub or '', jshort=pub or '',
                year=at.get('publicationYear'), first=first, n_auth=len(cr), publisher=pub or '', pii=None, cr_pdf=None,
                retracted=None, notice_of=None, registry='DataCite')


def crossref(doi):
    """Metadata from Crossref, falling back to DataCite."""
    j = http_json('https://api.crossref.org/works/' + urllib.parse.quote(doi, safe='/'))
    if j and j.get('message'):
        return meta_from(j['message'])
    return datacite(doi)


def crossref_cite(line):
    """Citation line without a DOI -> (doi, score). Score = title-word overlap, capped at 0.5 when the year or the
    first author in the line disagrees with the record (copies and look-alikes), so those are marked "guessed"."""
    j = http_json('https://api.crossref.org/works?rows=5&query.bibliographic=' + urllib.parse.quote(line[:400]))
    items = ((j or {}).get('message') or {}).get('items') or []
    low = line.casefold()
    words = lambda s: set(w for w in re.findall(r'\w{4,}', s.casefold()))
    years = set(re.findall(r'\b(1[89]\d\d|20\d\d)\b', line))
    best = (None, 0.0)
    for it in items:
        t = strip_tags((it.get('title') or [''])[0])
        a, b = words(t), words(line)
        sc = len(a & b) / len(a) if a else 0.0
        m = meta_from(it)
        if years and str(m['year']) not in years:
            sc = min(sc, 0.5)
        if m['first'] and m['first'].casefold() not in low:
            sc = min(sc, 0.5)
        if sc > best[1]:
            best = (it.get('DOI'), sc)
    return best


def pub_of(doi, meta):
    return PUB.get(doi.split('/')[0]) or (meta or {}).get('publisher') or 'Other'


def links(doi, meta, pub):
    q = urllib.parse.quote(doi, safe='/'); suffix = doi.split('/', 1)[1]
    page, pdf = 'https://doi.org/' + q, (meta or {}).get('cr_pdf')
    if pub == 'Elsevier' and (meta or {}).get('pii'):
        page = 'https://www.sciencedirect.com/science/article/pii/' + meta['pii']
        pdf = page + '/pdfft?isDTMRedir=true&download=true'
    elif pub == 'Wiley':
        pdf = 'https://onlinelibrary.wiley.com/doi/pdfdirect/%s?download=true' % q
    elif pub == 'ACS':
        page = 'https://pubs.acs.org/doi/' + q; pdf = 'https://pubs.acs.org/doi/pdf/%s?download=true' % q
    elif pub == 'Science':
        pdf = 'https://www.science.org/doi/pdf/%s?download=true' % q
    elif pub == 'Nature':
        pdf = 'https://www.nature.com/articles/%s.pdf' % suffix
    elif pub == 'Springer':
        pdf = 'https://link.springer.com/content/pdf/%s.pdf' % q
    elif pub == 'PNAS':
        pdf = 'https://www.pnas.org/doi/pdf/%s?download=true' % q
    elif pub == 'Taylor & Francis':
        pdf = 'https://www.tandfonline.com/doi/pdf/%s?download=true' % q
    elif pub == 'arXiv':
        pdf = 'https://arxiv.org/pdf/' + re.sub(r'^arxiv\.', '', suffix, flags=re.I)
        page = 'https://arxiv.org/abs/' + re.sub(r'^arxiv\.', '', suffix, flags=re.I)
    elif pub == 'ACM':
        pdf = 'https://dl.acm.org/doi/pdf/' + q
    return page, pdf


# ── optional library catalog: a JSON list of {"title", "doi", "year", "journal", "path"} ──
def catalog_file():
    p = CFG.get('catalog_json')
    return os.path.expanduser(p) if p else None


def catalog_paths():
    """DOIs already in the catalog whose file exists -> path."""
    p = catalog_file()
    if not p or not os.path.exists(p):
        return {}
    try:
        rows = json.load(open(p, encoding='utf-8-sig'))
    except Exception as ex:
        print('  (could not read catalog: %s)' % ex); return {}
    return {(r.get('doi') or '').lower(): r['path'] for r in rows
            if r.get('doi') and r.get('path') and os.path.exists(r['path'])}


def try_auto(it, job):
    """Plain curl only. If a check page comes back instead of a PDF, the paper stays on the list."""
    import subprocess
    p = os.path.join(job, safe(it['doi']) + '.pdf'); tmp = p + '.part'
    try:
        subprocess.run(['curl', '-sL', '--max-time', '120', '-o', tmp, it['pdf_url']], check=False, timeout=150)
        ok = os.path.exists(tmp) and open(tmp, 'rb').read(4) == b'%PDF'
    except Exception:
        ok = False
    if not ok:
        if os.path.exists(tmp):
            os.remove(tmp)
        return False
    os.replace(tmp, p); it['status'] = 'got'; it['path'] = p
    return True


# ── HTML ─────────────────────────────────────────────────────────────────
CSS = """
:root{--ink:#1f2328;--ink2:#57606a;--line:#d0d7de;--bg:#fff;--bg2:#f6f8fa;--acc:#0969da;--accbg:#ddf4ff;
 --red:#cf222e;--redbg:#ffebe9;--yel:#9a6700;--yelbg:#fff8c5;color-scheme:light}
:root[data-theme=dark]{--ink:#e6edf3;--ink2:#9da7b3;--line:#30363d;--bg:#0d1117;--bg2:#161b22;--acc:#4493f8;--accbg:#122d4f;
 --red:#ff7b72;--redbg:#3c1618;--yel:#d29922;--yelbg:#3a2d0c;color-scheme:dark}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.6 -apple-system,"Segoe UI","Malgun Gothic","Apple SD Gothic Neo",Roboto,sans-serif;word-break:keep-all}
.wrap{max-width:1100px;margin:0 auto;padding:32px 20px 80px}
h1{font-size:30px;margin:4px 0 12px;line-height:1.2}h2{font-size:20px;margin:36px 0 6px}
.eyebrow{font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:var(--ink2);margin:0}
.lede{font-size:16px;color:var(--ink2);max-width:75ch}.meta{font-size:13px;color:var(--ink2);display:flex;gap:18px;flex-wrap:wrap}
.toc{display:flex;gap:14px;flex-wrap:wrap;font-size:13px;margin:18px 0 0}.toc a{color:var(--acc);text-decoration:none}
.mono{font-family:ui-monospace,Consolas,monospace;font-size:.9em}
.note{background:var(--accbg);border-left:3px solid var(--acc);border-radius:8px;padding:8px 18px;margin:12px 0}
.sub{color:var(--ink2);font-size:14px;margin:0 0 10px}
.card{border:1px solid var(--line);border-radius:10px;overflow:hidden}
.tools{padding:8px 12px;border-bottom:1px solid var(--line);background:var(--bg2)}.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:14px}
th{text-align:left;font-size:12px;color:var(--ink2);padding:8px 12px;border-bottom:1px solid var(--line);white-space:nowrap}
td{padding:10px 12px;border-bottom:1px solid var(--line);vertical-align:middle}tr:last-child td{border-bottom:0}
.who{font-weight:600;white-space:nowrap}.jr,.doi{display:block;font-size:12px;color:var(--ink2)}
.why{display:block;margin-top:4px;font-size:13px}
.btn{display:inline-block;font:inherit;font-size:13px;padding:5px 14px;border-radius:999px;border:1px solid var(--acc);
 background:var(--acc);color:#fff;text-decoration:none;cursor:pointer}
.btn.ghost{background:transparent;color:var(--acc);border-color:var(--line)}
.link{font-size:13px;margin:0 6px;color:var(--acc)}
.tag{display:inline-block;font-size:11px;padding:1px 8px;border-radius:999px;margin-left:6px}
.tag.r{background:var(--redbg);color:var(--red)}.tag.y{background:var(--yelbg);color:var(--yel)}
.got{width:17px;height:17px;accent-color:var(--acc)}
.foot{margin-top:40px;font-size:12px;color:var(--ink2)}
.fab{position:fixed;right:16px;bottom:16px}
.fab button{width:40px;height:40px;border-radius:50%;border:1px solid var(--line);background:var(--bg2);color:var(--ink);cursor:pointer}
"""

JS = """
(function () {
  var root = document.documentElement, TK = 'pdf-fetch-list-theme', saved = null;
  try { saved = localStorage.getItem(TK); } catch (e) {}
  root.setAttribute('data-theme', saved || (matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'));
  document.querySelector('[data-theme-toggle]').addEventListener('click', function () {
    var n = root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
    root.setAttribute('data-theme', n); try { localStorage.setItem(TK, n); } catch (e) {}
  });
  var KEY = 'pdf-fetch:' + JOBKEY, st = {};
  try { st = JSON.parse(localStorage.getItem(KEY) || '{}'); } catch (e) {}
  var rows = [].slice.call(document.querySelectorAll('tr[data-doi]'));
  function save() { try { localStorage.setItem(KEY, JSON.stringify(st)); } catch (e) {} }
  function upd() {
    var n = 0;
    rows.forEach(function (r) {
      var on = !!st[r.dataset.doi]; r.querySelector('.got').checked = on; r.style.opacity = on ? 0.45 : 1; if (!on) n++;
    });
    document.getElementById('left').textContent = n;
  }
  rows.forEach(function (r) {
    r.querySelector('.got').addEventListener('change', function () { st[r.dataset.doi] = this.checked; save(); upd(); });
    var a = r.querySelector('[data-pdf]');
    if (a) a.addEventListener('click', function () { st[r.dataset.doi] = true; save(); upd(); });
    r.querySelector('[data-doi-copy]').addEventListener('click', function () {
      var b = this, t = b.textContent;
      navigator.clipboard.writeText(r.dataset.doi).then(function () { b.textContent = COPIED; setTimeout(function () { b.textContent = t; }, 1200); });
    });
  });
  [].forEach.call(document.querySelectorAll('[data-open5]'), function (b) {
    b.addEventListener('click', function () {
      var k = 0;
      [].forEach.call(document.querySelectorAll('#' + b.dataset.open5 + ' tr[data-doi]'), function (r) {
        if (k >= 5 || st[r.dataset.doi]) return;
        var a = r.querySelector('[data-pdf]') || r.querySelector('a.link');
        window.open(a.href, '_blank'); st[r.dataset.doi] = true; k++;
      });
      save(); upd();
    });
  });
  document.querySelector('[data-top]').addEventListener('click', function () { scrollTo({top: 0, behavior: 'smooth'}); });
  upd();
})();
"""


def who(it):
    return ('%s %s' % (it.get('first') or '', it.get('year') or '')).strip() or it['doi']


def esc(s):
    return html.escape(str(s if s is not None else ''))


def build_html(st, job):
    todo = [i for i in st['items'] if i['status'] == 'todo']
    have = [i for i in st['items'] if i['status'] == 'have']
    got = [i for i in st['items'] if i['status'] == 'got']
    groups = collections.OrderedDict()
    for p in ORDER + sorted({i['pub'] for i in todo} - set(ORDER)):
        g = [i for i in todo if i['pub'] == p]
        if g:
            groups[p] = sorted(g, key=lambda i: (i.get('journal') or '', i.get('year') or 0))
    toc, secs = [], []
    for n, (p, g) in enumerate(groups.items()):
        sid = 'p%d' % n
        toc.append('<a href="#%s">%s %d</a>' % (sid, esc(p), len(g)))
        rows = []
        for i in g:
            if p in PAGE_FIRST:
                btn = '<a class="btn" href="%s" target="_blank" rel="noopener" data-pdf>%s</a>' % (esc(i['page_url']), T['page'])
                link = ''
            else:
                btn = ('<a class="btn" href="%s" target="_blank" rel="noopener" data-pdf>%s</a>' % (esc(i['pdf_url']), T['pdf'])
                       if i.get('pdf_url') else '')
                link = '<a class="link" href="%s" target="_blank" rel="noopener">%s</a>' % (esc(i['page_url']), T['page'])
            tags = ''
            if i.get('guess'):
                tags += '<span class="tag r">%s</span>' % T['guess']
            if i.get('nometa'):
                tags += '<span class="tag y">%s</span>' % T['nometa']
            if i.get('retracted'):
                tags += '<span class="tag r">%s</span>' % T['retracted']
            elif i.get('notice_of'):
                tags += '<span class="tag r">%s %s</span>' % (T['notice'], esc(i['notice_of']))
            elif NONART_RE.match(i.get('title') or ''):
                tags += '<span class="tag r">%s</span>' % T['nonart']
            why ='<span class="why"><b>%s</b> · %s</span>' % (T['why'], esc(i['why'])) if i.get('why') else ''
            rows.append(
                '<tr data-doi="%s"><td style="width:36px"><input type="checkbox" class="got" aria-label="%s"></td>'
                '<td style="min-width:130px"><span class="who">%s</span><span class="jr">%s</span></td>'
                '<td style="min-width:260px">%s%s<span class="doi mono">%s</span>%s</td>'
                '<td style="min-width:240px;white-space:nowrap">%s%s<button class="btn ghost" data-doi-copy>%s</button></td></tr>'
                % (esc(i['doi']), T['got'], esc(who(i)), esc(i.get('jshort') or i.get('journal')),
                   esc(i.get('title') or T['notitle']), tags, esc(i['doi']), why, btn, link, T['copy']))
        secs.append(
            '<section id="%s"><h2>%s · %d%s</h2><p class="sub">%s</p><div class="card"><div class="tools">'
            '<button class="btn ghost" data-open5="%s">%s</button></div><div class="scroll"><table>'
            '<thead><tr><th></th><th>%s</th><th>%s</th><th>%s</th></tr></thead><tbody>%s</tbody></table></div></div></section>'
            % (sid, esc(p), len(g), T['unit'], T['hint'].get(p, T['hint_other']), sid, T['open5'],
               T['paper'], T['tdoi'], T['get'], '\n'.join(rows)))
    src = tilde(os.path.expanduser(st.get('src') or CFG['downloads']))
    lede = T['lede'].format(ntodo=len(todo), nall=len(st['items']), nhave=len(have), ngot=len(got), src=esc(src))
    how = ''.join('<li>%s</li>' % x for x in T['how_items'])
    js = (JS.replace('JOBKEY', json.dumps(st['name'] + '|' + st['created']))
            .replace('COPIED', json.dumps(T['copied'])))
    doc = (
        '<!DOCTYPE html>\n<html lang="%s">\n<head>\n<meta charset="UTF-8">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '<title>%s · %s</title>\n<style>%s</style>\n</head>\n<body>\n<div class="wrap">\n'
        '<header><p class="eyebrow">%s · %s</p><h1>%s</h1><p class="lede">%s</p>'
        '<div class="meta"><span><b id="left">%d</b> %s</span><span>%s <span class="mono">%s</span></span></div>'
        '<nav class="toc"><a href="#how">%s</a>%s</nav></header>\n<main>\n'
        '<section id="how"><h2>%s</h2><div class="note"><ul>%s</ul></div></section>\n%s\n</main>\n'
        '<footer class="foot">pdf-fetch-list · <span class="mono">fetch_state.json</span></footer>\n</div>\n'
        '<div class="fab"><button data-theme-toggle title="light / dark">◐</button> <button data-top title="top">↑</button></div>\n'
        '<script>%s</script>\n</body>\n</html>\n'
        % (LANG, T['doc'], esc(st['name']), CSS, T['doc'], st['created'][:10], esc(st['name']), lede,
           len(todo), T['left'], T['folder'], esc(tilde(os.path.abspath(job))), T['how'], ''.join(toc), T['how'], how,
           '\n'.join(secs) or '<p>%s</p>' % T['empty'], js))
    out = os.path.join(job, 'fetch_list.html')
    open(out, 'w', encoding='utf-8').write(doc)
    return out


def load(job):
    return json.load(open(os.path.join(job, 'fetch_state.json'), encoding='utf-8-sig'))


def dump(st, job):
    json.dump(st, open(os.path.join(job, 'fetch_state.json'), 'w', encoding='utf-8'), ensure_ascii=False, indent=1)


def report(st):
    c = collections.Counter(i['status'] for i in st['items'])
    print('total %d · to download %d · already in library %d · collected %d' % (len(st['items']), c['todo'], c['have'], c['got']))
    left = collections.Counter(i['pub'] for i in st['items'] if i['status'] == 'todo')
    if left:
        print('left by publisher:', ', '.join('%s %d' % kv for kv in left.most_common()))


# ── list ─────────────────────────────────────────────────────────────────
def cmd_list(a):
    now = datetime.datetime.now()
    job = a.out
    if not job:
        # Same --name on a later day continues the newest existing papers_YYMMDD_<name> folder instead of starting over.
        base = re.sub(r'[\\/:*?"<>|\s]+', '_', a.name)
        prev = sorted(d for d in (os.listdir(CFG['downloads']) if os.path.isdir(CFG['downloads']) else [])
                      if re.fullmatch(r'papers_\d{6}_' + re.escape(base), d)
                      and os.path.exists(os.path.join(CFG['downloads'], d, 'fetch_state.json')))
        job = os.path.join(CFG['downloads'], prev[-1] if prev else 'papers_%s_%s' % (now.strftime('%y%m%d'), base))
    dois, guess = [], {}

    def add(d):
        if d.lower() not in [y.lower() for y in dois]:
            dois.append(d)
    for x in a.inputs:
        if os.path.isfile(x):
            found = find_dois(open(x, encoding='utf-8-sig', errors='replace').read())
            print('%s -> %d DOIs' % (os.path.basename(x), len(found)))
        else:
            found = find_dois(x)
            if not found:
                print('  no DOI found in input:', x[:80])
        for d in found:
            add(d)
    if a.cite_file:
        for line in open(a.cite_file, encoding='utf-8-sig', errors='replace'):
            line = line.strip()
            if len(line) < 15:
                continue
            got = find_dois(line)
            if got:
                d = got[0]
            else:
                d, sc = crossref_cite(line); time.sleep(0.15)
                if not d or sc < 0.35:
                    print('  not found:', line[:90]); continue
                if sc < 0.7:
                    guess[d.lower()] = line
                print('  %s <- %s%s' % (d, line[:70], '  [check, overlap %.2f]' % sc if sc < 0.7 else ''))
            add(d)
    notes = {}
    if a.notes:
        raw = json.load(open(a.notes, encoding='utf-8-sig'))
        notes = {k.strip().lower(): v for k, v in raw.items()}
        for k in raw:
            for d in find_dois(k):
                add(d)
    old, old_st = {}, None
    if os.path.exists(os.path.join(job, 'fetch_state.json')):
        old_st = load(job)
        old = {i['doi'].lower(): i for i in old_st['items']}
        for i in old_st['items']:          # adding papers mid-discussion: keep the earlier ones
            add(i['doi'])
    if not dois:
        print('No DOI at all.'); return
    os.makedirs(job, exist_ok=True)
    cat = {} if a.ignore_catalog else catalog_paths()
    items = []
    for n, d in enumerate(dois):
        it = old.get(d.lower())
        if not it or it.get('nometa'):
            m = crossref(d); time.sleep(0.12)
            it = dict(doi=d, status='todo', nometa=not m, **(m or {}))
            it['pub'] = pub_of(d, m); it['page_url'], it['pdf_url'] = links(d, m, it['pub'])
        if d.lower() in guess:
            it['guess'] = guess[d.lower()]
        if d.lower() in notes:
            it['why'] = notes[d.lower()]
        f = os.path.join(job, safe(d) + '.pdf')
        if os.path.exists(f):
            it['status'], it['path'] = ('got' if it.get('status') != 'have' else 'have'), f
        elif d.lower() in cat:
            it['status'], it['path'] = 'have', cat[d.lower()]
        else:
            it['status'] = 'todo'; it.pop('path', None)
        items.append(it)
        if (n + 1) % 20 == 0:
            print('  Crossref lookups %d / %d' % (n + 1, len(dois)))
    # Keep the first creation time: collect only looks at PDFs downloaded after it, and the page's marks are keyed on it.
    created = old_st['created'] if old_st else now.strftime('%Y-%m-%d %H:%M')
    st = dict(name=a.name, created=created, src=tilde(CFG['downloads']), items=items)
    if a.auto:
        ok = sum(try_auto(i, job) for i in items if i['status'] == 'todo' and i['pub'] in AUTO and i.get('pdf_url'))
        print('collected automatically: %d (%s)' % (ok, ', '.join(sorted(AUTO))))
    dump(st, job); out = build_html(st, job)
    report(st)
    for i in items:
        if i.get('nometa'):
            print('  not in Crossref or DataCite:', i['doi'])
        if i.get('retracted'):
            print('  RETRACTED:', i['doi'], '| notice', i['retracted'])
        elif i.get('notice_of'):
            print('  correction/retraction notice, not the paper:', i['doi'], '-> paper', i['notice_of'])
        elif NONART_RE.match(i.get('title') or ''):
            print('  cover/erratum DOI?', i['doi'], '|', (i.get('title') or '')[:80])
    print('job folder:', job); print('page:', out)


# ── collect ──────────────────────────────────────────────────────────────
def pdf_text(p, pages=2):
    import fitz
    d = fitz.open(p); t = ' '.join(d[i].get_text() for i in range(min(pages, len(d)))); d.close()
    return t


def full_text(p):
    import fitz
    d = fitz.open(p); t = [pg.get_text() for pg in d]; d.close()
    return t


def cmd_collect(a):
    try:
        import fitz  # noqa: F401
    except ImportError:
        print('collect needs pymupdf: pip install pymupdf'); return
    if not os.path.exists(os.path.join(a.job, 'fetch_state.json')):
        print('No fetch_state.json in %s. Run `list` first.' % a.job); return
    job = a.job; st = load(job); src = os.path.expanduser(a.src or st.get('src') or CFG['downloads'])
    if not os.path.isdir(src):
        print('Source folder not found: %s (use --src)' % src); return
    when = a.since or st['created']
    try:
        since = time.mktime(time.strptime(when, '%Y-%m-%d %H:%M' if ':' in when else '%Y-%m-%d')) - 60
    except ValueError:
        print('--since must look like "2026-01-31 14:00" or "2026-01-31"'); return
    items = st['items']; by_doi = {i['doi'].lower(): i for i in items}
    by_pii = {i['pii'].lower(): i for i in items if i.get('pii')}
    by_arxiv = {re.sub(r'^10\.48550/arxiv\.', '', i['doi'].lower()): i for i in items if i['doi'].lower().startswith('10.48550/arxiv.')}
    by_title = {norm(i.get('title'))[:60]: i for i in items if len(norm(i.get('title'))) >= 20}
    moved = dup = other = 0
    for fn in sorted(os.listdir(src)):
        p = os.path.join(src, fn)
        if not fn.lower().endswith('.pdf') or not os.path.isfile(p) or os.path.getmtime(p) < since:
            continue
        try:
            txt = pdf_text(p)
        except Exception as ex:
            print('  could not read:', fn, ex); continue
        low = txt.lower().replace('\n', '')
        # The paper's own DOI is usually printed before any DOI it cites, so take the earliest one in the text.
        hits = sorted((low.find(d), i) for d, i in by_doi.items() if d in low)
        it = hits[0][1] if hits else None
        if not it:
            m = re.search(r'1-s2\.0-(s[0-9x]{16})', fn.lower())
            it = by_pii.get(m.group(1)) if m else None
        if not it:   # arXiv PDFs print "arXiv:1706.03762v7", not the DOI; the file name is often the id too
            m = re.search(r'(\d{4}\.\d{4,5})(v\d+)?', fn) or re.search(r'arxiv:\s*(\d{4}\.\d{4,5})', low)
            it = by_arxiv.get(m.group(1)) if m else None
        if not it:
            nt = norm(txt); it = next((i for t, i in by_title.items() if t in nt), None)
        if not it:
            other += 1; print('  (not on the list, left alone)', fn[:70]); continue
        target = os.path.join(job, safe(it['doi']) + '.pdf')
        cur = it.get('path') if it.get('path') and os.path.exists(it['path']) else (target if os.path.exists(target) else None)
        if cur:
            same = full_text(cur) == full_text(p)
            if same and a.rm_dup:
                os.remove(p); print('  duplicate removed (same text):', fn[:60])
            else:
                print('  duplicate%s, left alone: %s' % (' (same text)' if same else ' (different text, check)', fn[:60]))
            dup += 1; continue
        shutil.move(p, target); it['status'], it['path'] = 'got', target; moved += 1
        print('OK %s <- %s' % (it['doi'], fn[:60]))
    dump(st, job); build_html(st, job)
    print('moved %d · duplicates %d · not on list %d' % (moved, dup, other)); report(st)


# ── ingest (optional) ────────────────────────────────────────────────────
def cmd_ingest(a):
    p = catalog_file()
    if not p:
        print('No catalog_json in config.json; nothing to do.'); return
    job = a.job; st = load(job)
    rows = json.load(open(p, encoding='utf-8-sig')) if os.path.exists(p) else []
    if os.path.exists(p):
        bak = re.sub(r'\.json$', '', p) + '.bak_%s.json' % datetime.datetime.now().strftime('%y%m%d')
        if not os.path.exists(bak):
            shutil.copy2(p, bak)
    have = {(r.get('doi') or '').lower() for r in rows}
    new = 0
    for i in st['items']:
        if i['status'] != 'got' or not i.get('path') or not os.path.exists(i['path']) or i['doi'].lower() in have:
            continue
        # Title, year and journal come from Crossref, not from the PDF (file names are DOIs, so guessing from the file is unreliable).
        rows.append(dict(title=i.get('title'), doi=i['doi'], year=i.get('year'), journal=i.get('jshort') or i.get('journal'),
                         path=i['path'], topic=st['name'], added=datetime.date.today().isoformat()))
        have.add(i['doi'].lower()); new += 1
    os.makedirs(os.path.dirname(os.path.abspath(p)), exist_ok=True)
    json.dump(rows, open(p, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('catalog: %d new · %d total -> %s' % (new, len(rows), p))


if __name__ == '__main__':
    ap = argparse.ArgumentParser(); sp = ap.add_subparsers(dest='cmd', required=True)
    p = sp.add_parser('list'); p.add_argument('inputs', nargs='*'); p.add_argument('--name', required=True)
    p.add_argument('--cite-file'); p.add_argument('--notes'); p.add_argument('--out'); p.add_argument('--auto', action='store_true')
    p.add_argument('--ignore-catalog', action='store_true'); p.set_defaults(f=cmd_list)
    p = sp.add_parser('collect'); p.add_argument('job'); p.add_argument('--src'); p.add_argument('--since')
    p.add_argument('--rm-dup', action='store_true'); p.set_defaults(f=cmd_collect)
    p = sp.add_parser('ingest'); p.add_argument('job'); p.set_defaults(f=cmd_ingest)
    a = ap.parse_args(); a.f(a)
