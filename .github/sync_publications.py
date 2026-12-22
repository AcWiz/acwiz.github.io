"""Refresh the bilingual publication list using public ORCID and Crossref records."""

import json
import os
import re
import struct
import time
from datetime import datetime, timedelta, timezone
from html import escape, unescape
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / '.github/publications.json'
CROSSREF = 'https://api.crossref.org/works'
ORCID = json.loads(CATALOG.read_text(encoding='utf-8'))['orcid']
OWNER = 'Longhan Feng'


def fetch(url, accept='application/json'):
    headers = {'Accept': accept, 'User-Agent': 'LonghanFengHomepage/1.0 (https://github.com/AcWiz)'}
    for attempt in range(3):
        try:
            with urlopen(Request(url, headers=headers), timeout=25) as response:
                data = response.read(12_000_001)
            if len(data) > 12_000_000:
                raise ValueError('Response too large')
            return json.loads(data) if accept == 'application/json' else data
        except (OSError, ValueError) as error:
            if isinstance(error, HTTPError) and error.code in (400, 401, 403, 404):
                raise
            if attempt == 2:
                raise
            time.sleep(3 * (attempt + 1))


def doi_key(value):
    value = re.sub(r'^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)', '', value.strip().lower())
    return value if re.fullmatch(r'10\.\d{4,9}/\S+', value) else ''


def orcid_dois():
    works = fetch(f'https://pub.orcid.org/v3.0/{ORCID}/works')
    dois = set()
    for group in works['group']:
        for work in group['work-summary']:
            if work['type'] not in ('conference-paper', 'journal-article'):
                continue
            for entry in (work.get('external-ids') or {}).get('external-id', []):
                if entry['external-id-type'] == 'doi' and entry.get('external-id-relationship') == 'self':
                    doi = doi_key(entry['external-id-value'])
                    if doi:
                        dois.add(doi)
    return dois


def crossref_records():
    fields = 'DOI,title,author,event,published,type,container-title,page,short-container-title'
    items = {}
    offset = 0
    while True:
        url = f'{CROSSREF}?filter=orcid:{ORCID}&rows=100&select={fields}&offset={offset}'
        result = fetch(url)['message']
        for work in result['items']:
            items[doi_key(work['DOI'])] = work
        offset += len(result['items'])
        if offset >= result['total-results'] or not result['items']:
            return items


def plain(text):
    return ' '.join(unescape(re.sub(r'<[^>]+>', '', text)).split())


def venue_name(work):
    container = (work.get('container-title') or [''])[0]
    if container.endswith('ACM International Conference on Multimedia'):
        return 'ACM MM'
    if 'ACM SIGKDD Conference on Knowledge Discovery' in container:
        return 'KDD'
    acronym = (work.get('event') or {}).get('acronym', '')
    short = (work.get('short-container-title') or [''])[0]
    return plain(re.sub(r"\s+(?:'\d{2}|20\d{2})$", '', acronym or short or container))


def metadata(work, in_orcid):
    if work.get('type') not in ('proceedings-article', 'journal-article'):
        return None
    authors = []
    for author in work.get('author', []):
        name = plain(author.get('name') or f"{author.get('given', '')} {author.get('family', '')}")
        identifier = author.get('ORCID', '').rstrip('/').split('/')[-1]
        if identifier == ORCID or (not identifier and in_orcid and name.casefold() == OWNER.casefold()):
            name = OWNER
        elif name == OWNER:
            return None
        if name:
            authors.append(name)
    title = plain((work.get('title') or [''])[0])
    date = work.get('published', {}).get('date-parts', [[]])[0]
    venue = venue_name(work)
    if not (OWNER in authors and title and date and venue):
        return None
    record = {'date': '-'.join(f'{value:02d}' for value in date), 'venue': venue,
              'title': title, 'authors': authors}
    if work.get('page'):
        record['pages'] = re.sub(r'(?<=\d)-+(?=\d)', '–', work['page'])
    return record


def first_figure(article, arxiv):
    # Match the caption, not the first image on the page. Skip multi-image figures.
    for block in re.findall(r'<figure\b[^>]*>(.*?)</figure>', article, re.S):
        caption = re.search(r'<figcaption\b[^>]*>(.*?)</figcaption>', block, re.S)
        if not caption or not re.match(r'^Figure\s+1(?:\s|[.:]|$)', plain(caption[1])):
            continue
        images = re.findall(r'<img\b[^>]*\bsrc="([^"]+)"', block)
        if len(images) != 1 or not re.fullmatch(re.escape(arxiv) + r'v\d+/[\w./-]+\.png', images[0]):
            return None
        if '..' in images[0]:
            return None
        png = fetch('https://arxiv.org/html/' + images[0], 'image/png')
        if not png.startswith(b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR') or not png.endswith(b'IEND\xaeB`\x82'):
            return None
        width, height = struct.unpack('>II', png[16:24])
        if not (0 < width * height <= 40_000_000):
            return None
        path = f'assets/arxiv-{arxiv}-fig1.png'
        (ROOT / path).write_bytes(png)
        return {'file': path, 'width': width, 'height': height}


def enrich(doi, paper):
    if paper.get('figure'):
        return
    arxiv = paper.get('arxiv')
    if not arxiv:
        work = fetch('https://api.openalex.org/works/https://doi.org/' + quote(doi) + '?select=ids,title')
        if doi_key(work['ids'].get('doi', '')) != doi:
            return
        arxiv = work['ids'].get('arxiv', '').split('/')[-1]
    if not re.fullmatch(r'\d{4}\.\d{4,5}', arxiv):
        return
    article = fetch('https://arxiv.org/html/' + arxiv, 'text/html').decode('utf-8')
    title = re.search(r'<title>(.*?)</title>', article, re.S)
    if not title or plain(title[1]).casefold() != paper['title'].casefold():
        return
    paper['arxiv'] = arxiv
    repos = set(re.findall(r'href="(https://github\.com/AcWiz/[\w.-]+)/?"', article, re.I))
    if len(repos) == 1:
        paper.setdefault('code', repos.pop())
    figure = first_figure(article, arxiv)
    if figure:
        paper['figure'] = figure


def render_item(doi, paper, zh):
    venue = escape(paper['venue'] + ' ' + paper['date'][:4])
    pages = ''
    if paper.get('pages'):
        numbers = escape(paper['pages'])
        pages = f' <span>第 {numbers} 页</span>' if zh else f' <span>pp. {numbers}</span>'
    preview = ''
    figure = paper.get('figure')
    if figure:
        src = escape(figure['file'])
        if not (ROOT / src).is_file():
            raise FileNotFoundError(src)
        label = f'放大查看 {venue} 论文图 1' if zh else f'Enlarge Figure 1 from {venue}'
        alt = figure.get('alt_zh' if zh else 'alt') or ('图 1' if zh else 'Figure 1')
        preview = f'''
          <a class="figure-link" href="{src}" aria-label="{label}">
            <img src="{src}" width="{figure['width']}" height="{figure['height']}" alt="{escape(alt)}">
          </a>'''
    authors = ', '.join(f'<strong>{OWNER}</strong>' if name == OWNER else f'<span>{escape(name)}</span>'
                        for name in paper['authors'])
    url = 'https://doi.org/' + quote(doi)
    publisher = '论文原文' if zh else 'Paper'
    if doi.startswith('10.1145/'):
        publisher = 'ACM 原文' if zh else 'ACM DL'
    links = [(url, publisher)]
    if paper.get('arxiv'):
        links.append(('https://arxiv.org/pdf/' + paper['arxiv'], '预印本' if zh else 'Preprint'))
    if paper.get('code'):
        links.append((paper['code'], '代码' if zh else 'Code'))
    resources = '\n'.join(f'              <a href="{escape(href)}">{text}<span aria-hidden="true">↗</span></a>'
                          for href, text in links)
    return f'''        <li class="publication">{preview}
          <div>
            <p class="venue"><strong>{venue}</strong>{pages}</p>
            <h3 lang="en"><a href="{url}">{escape(paper['title'])}</a></h3>
            <p class="authors" lang="en">{authors}</p>
            <div class="paper-links">
{resources}
            </div>
          </div>
        </li>'''


def render_page(path, papers, zh):
    html = path.read_text(encoding='utf-8')
    opening = '<ol class="publication-list" role="list">'
    if html.count(opening) != 1:
        raise ValueError(f'Expected a single publication list in {path}')
    start = html.index(opening) + len(opening)
    end = html.index('</ol>', start)
    items = '\n'.join(render_item(doi, paper, zh) for doi, paper in papers.items())
    return html[:start] + '\n' + items + '\n      ' + html[end:]


def main():
    catalog = json.loads(CATALOG.read_text(encoding='utf-8'))
    papers = catalog['papers']
    previous = len(papers)
    try:
        dois = orcid_dois()
    except (OSError, ValueError, KeyError) as error:
        print(f'::warning::ORCID unavailable: {error}')
        dois = set()
    try:
        records = crossref_records()
    except (OSError, ValueError, KeyError) as error:
        print(f'::warning::Crossref search unavailable: {error}')
        records = {}
    for doi in sorted(dois - records.keys()):
        try:
            work = fetch(f'{CROSSREF}/{quote(doi)}')['message']
            if doi_key(work['DOI']) == doi:
                records[doi] = work
        except (OSError, ValueError, KeyError) as error:
            print(f'::warning::No Crossref record for {doi}: {error}')

    # Merge by DOI so partial results never remove papers, curated figures or code links.
    matched = 0
    for doi, work in records.items():
        record = metadata(work, doi in dois)
        if not doi or not record:
            continue
        matched += 1
        papers.setdefault(doi, {}).update(record)
        try:
            enrich(doi, papers[doi])
        except (OSError, ValueError, KeyError, TypeError) as error:
            print(f'::warning::Figure lookup deferred for {doi}: {error}')
    if not matched:
        raise RuntimeError('No verified publications returned. Keeping the previous catalog.')
    papers = dict(sorted(papers.items(), key=lambda item: item[1]['date'], reverse=True))
    catalog['papers'] = papers
    catalog['checked_month'] = datetime.now(timezone(timedelta(hours=8))).strftime('%Y-%m')
    pages = {ROOT / name: render_page(ROOT / name, papers, zh)
             for name, zh in [('index.html', False), ('zh.html', True)]}
    for path, content in pages.items():
        path.write_text(content, encoding='utf-8', newline='\n')
    CATALOG.write_text(json.dumps(catalog, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    summary = (f'{matched} verified, {len(papers) - previous} added, {len(papers)} total, '
               f'{sum(bool(p.get("figure")) for p in papers.values())} with Figure 1.')
    print(summary)
    if os.environ.get('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'], 'a', encoding='utf-8') as output:
            print(summary, file=output)


if __name__ == '__main__':
    main()
