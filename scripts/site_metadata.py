"""Shared deterministic image, sharing and PWA markup. Used by sync_layout."""
from pathlib import Path
import json, re, html
from urllib.parse import urljoin
from bs4 import BeautifulSoup
ROOT = Path(__file__).resolve().parents[1]
BASE = 'https://imadtbn.github.io/ri3aya/'

def finish(source, path):
    from sync_layout import replace
    root = '../' * (len(path.relative_to(ROOT).parts) - 1)
    canonical = BASE if path.name == 'index.html' else BASE + path.relative_to(ROOT).as_posix()
    catalog = json.loads((ROOT/'images/optimized/catalog.json').read_text())
    reverse = {v['src']: original for original, entry in catalog.items() for v in entry['variants']}
    soup = BeautifulSoup(source, 'html.parser')
    for img in reversed(soup.find_all('img')):
        rel = (path.parent/img.get('src', '')).resolve().relative_to(ROOT).as_posix()
        original = reverse.get(rel, rel)
        if original in catalog:
            variants = catalog[original]['variants']
            img['src'] = root + variants[-1]['src']
            img['srcset'] = ', '.join(f"{root}{v['src']} {v['width']}w" for v in variants)
            img['sizes'] = '(max-width: 600px) calc(100vw - 32px), 480px' if 'site-hero-image' in img.get('class', []) else '(max-width: 600px) calc(100vw - 32px), 720px'
        img['decoding'] = 'async'
        img['loading'] = 'eager' if 'site-hero-image' in img.get('class', []) else 'lazy'
        start = sum(len(line) for line in source.splitlines(keepends=True)[:img.sourceline - 1]) + img.sourcepos
        end = start + re.match(r'<img\b[^>]*>', source[start:], re.I).end()
        source = source[:start] + str(img) + source[end:]
    # Consistent small icons; never use the 1.2 MB source as a favicon.
    source = re.sub(r'<link\b[^>]*rel=["\'](?:icon|apple-touch-icon)["\'][^>]*>\s*', '', source, flags=re.I)
    source = re.sub(r'<meta\b[^>]*(?:name|property)=["\'](?:og:image(?::[a-z]+)?|og:locale|og:site_name|twitter:image|twitter:card|theme-color)["\'][^>]*>\s*', '', source, flags=re.I)
    source = re.sub(r'<script\b[^>]*id="site-seo"[^>]*>.*?</script>\s*', '', source, flags=re.S)
    # Supersede legacy page/breadcrumb graphs; retain catalog-backed Article/CollectionPage blocks.
    def discard_graph(match):
        data = json.loads(re.sub(r'^.*?>|</script>\s*$', '', match[0], flags=re.S))
        return '' if isinstance(data, dict) and '@graph' in data else match[0]
    source = re.sub(r'<script\b[^>]*type="application/ld\+json"[^>]*>.*?</script>\s*', discard_graph, source, flags=re.S)
    if path.name == 'index.html':
        source = re.sub(r'<script\b[^>]*type="application/ld\+json"[^>]*>.*?</script>\s*', '', source, flags=re.S)
    soup = BeautifulSoup(source, 'html.parser')
    title = soup.h1.get_text(' ',strip=True)
    description = soup.find('meta',attrs={'name':'description'})['content']

    # SEO terms are maintained in the editorial discovery catalogs, not in generated HTML.
    relative_path = path.relative_to(ROOT).as_posix()
    discovery = json.loads((ROOT/'content/search/catalog.json').read_text(encoding='utf-8'))
    page_record = discovery.get('pages', {}).get(relative_path, {})
    seo_catalog = json.loads((ROOT/'content/seo/keywords.json').read_text(encoding='utf-8'))
    seo_entry = seo_catalog.get('pages', {}).get(relative_path, {})
    keywords = list(dict.fromkeys(page_record.get('keywords', [])))
    excluded_language_pages = {
        'pages/contact.html', 'pages/disclaimer.html', 'pages/editorial-policy.html',
        'pages/privacy.html', 'pages/terms.html', 'pages/search.html'
    }
    if seo_entry and relative_path not in excluded_language_pages:
        keywords = list(dict.fromkeys([*keywords, seo_entry.get('primary_ar', ''), *seo_entry.get('secondary_ar', []), seo_entry.get('primary_fr', ''), *seo_entry.get('secondary_fr', [])]))
    if path.parent.name == 'articles':
        article_catalog = json.loads((ROOT/'content/articles/catalog.json').read_text(encoding='utf-8'))
        article_record = next((item for item in article_catalog['articles'] if item['slug'] == path.stem and item['publication_status'] == 'published'), None)
        seo_entry = seo_catalog.get('articles', {}).get(relative_path, {})
        if article_record:
            keywords = list(dict.fromkeys([*article_record.get('keywords', []), seo_entry.get('primary_fr', ''), *seo_entry.get('secondary_fr', [])]))
    keywords = [keyword for keyword in keywords if keyword]

    # French search phrases are shown as concise, visible terminology aids,
    # never hidden text or repeated keyword lists. Section terms are attached
    # only to the matching authored heading; list items inherit that context.
    if seo_entry and seo_entry.get('primary_fr') and relative_path not in excluded_language_pages:
        from sync_layout import replace
        soup = BeautifulSoup(source, 'html.parser')
        hero_paragraph = soup.select_one('.site-hero p')
        if hero_paragraph and not soup.select_one('.seo-language-note'):
            note = '<p class="seo-language-note"><span>المصطلح الفرنسي المرتبط:</span> <span lang="fr" dir="ltr">' + html.escape(seo_entry['primary_fr']) + '</span></p>'
            source = replace(source, hero_paragraph, str(hero_paragraph) + note)
        soup = BeautifulSoup(source, 'html.parser')
        if path.parent.name == 'articles':
            for section_data in reversed(seo_entry.get('sections', [])):
                section = soup.find('section', id=section_data.get('id'))
                heading = section.find('h2') if section else None
                if heading and section_data.get('primary_fr') and not heading.select_one('.seo-fr-term'):
                    label = '<span class="seo-fr-term" lang="fr" dir="ltr">' + html.escape(section_data['primary_fr']) + '</span>'
                    source = replace(source, heading, str(heading).replace('</h2>', label + '</h2>'))
                    soup = BeautifulSoup(source, 'html.parser')
        else:
            section_terms = {item['heading_ar']: item['primary_fr'] for item in seo_catalog.get('sections', {}).get(relative_path, [])}
            for heading in reversed(soup.select('main h2')):
                heading_text = heading.get_text(' ', strip=True)
                term = section_terms.get(heading_text)
                if term and not heading.select_one('.seo-fr-term'):
                    label = '<span class="seo-fr-term" lang="fr" dir="ltr">' + html.escape(term) + '</span>'
                    source = replace(source, heading, str(heading).replace('</h2>', label + '</h2>'))
                    soup = BeautifulSoup(source, 'html.parser')
    webpage = { '@type':'WebPage', '@id':canonical+'#webpage', 'url':canonical, 'name':title, 'description':description, 'inLanguage':'ar', 'isPartOf':{'@id':BASE+'#website'} }
    if keywords:
        webpage['keywords'] = keywords
    common = [
        {'@type':'Organization','@id':BASE+'#organization','name':'رعاية الرضع','url':BASE,'logo':BASE+'images/icons/app-512.png'},
        {'@type':'WebSite','@id':BASE+'#website','name':'رعاية الرضع','url':BASE,'inLanguage':'ar','publisher':{'@id':BASE+'#organization'}},
        webpage
    ]
    crumbs=[]
    page_directory = BASE if path.parent == ROOT else BASE + path.parent.relative_to(ROOT).as_posix().strip('/') + '/'
    for li in soup.select('.site-breadcrumb li'):
        link=li.find('a')
        item_url = urljoin(page_directory, link['href']) if link else canonical
        if item_url == BASE + 'index.html':
            item_url = BASE
        crumbs.append({'@type':'ListItem','position':len(crumbs)+1,'name':li.get_text(' ',strip=True),'item':item_url})
    if crumbs:
        common.append({'@type':'BreadcrumbList','itemListElement':crumbs})
    metadata=f'''<link rel="icon" href="{root}images/icons/favicon.png" type="image/png" sizes="32x32">
<link rel="apple-touch-icon" href="{root}images/icons/apple-touch-icon.png" sizes="180x180">
<meta name="theme-color" content="#126b70"><meta property="og:site_name" content="رعاية الرضع"><meta property="og:locale" content="ar_DZ">
<meta property="og:image" content="{BASE}images/icons/app-512.png"><meta property="og:image:width" content="512"><meta property="og:image:height" content="512"><meta property="og:image:alt" content="أيقونة موقع رعاية الرضع">
<meta name="twitter:card" content="summary"><meta name="twitter:image" content="{BASE}images/icons/app-512.png">
<script type="application/ld+json" id="site-seo">{json.dumps({'@context':'https://schema.org','@graph':common},ensure_ascii=False,separators=(',',':')).replace('<', chr(92)+'u003c')}</script>'''
    if path.stem=='search':
        source=re.sub(r'<meta\b[^>]*name="robots"[^>]*>\s*','',source)
        metadata+='<meta name="robots" content="noindex, follow">'
    source=source.replace('</head>',metadata+'\n</head>')
    source=re.sub(r'<script\b[^>]*src=["\'][^"\']*js/pwa\.js["\'][^>]*></script>\s*','',source)
    source=source.replace('</head>',f'<script defer src="{root}js/pwa.js"></script>\n</head>')
    source=re.sub(r'<!-- pwa:start -->.*?<!-- pwa:end -->\s*','',source,flags=re.S)
    controls='''<!-- pwa:start --><div class="pwa-controls" aria-label="تثبيت الموقع والعمل دون اتصال"><p id="pwa-status" role="status" aria-live="polite">جارٍ التحقق من نسخة العمل دون اتصال…</p><div class="pwa-actions"><button type="button" class="btn btn-secondary" id="pwa-install">تثبيت الموقع</button><button type="button" class="btn btn-secondary" id="pwa-check">فحص التحديث</button><button type="button" class="btn btn-primary" id="pwa-update" hidden>تحديث النسخة</button></div><p class="pwa-note">تُتاح الأدلة والأدوات المحلية بعد اكتمال حفظ النسخة. قد تكون النسخة المحفوظة أقدم من الموقع؛ تحققي من التحديث عند عودة الاتصال. التثبيت لا يضمن بقاء سجلاتك؛ صدّري نسخة منها.</p></div><dialog id="pwa-help" aria-labelledby="pwa-help-title"><h2 id="pwa-help-title">إضافة رعاية الرضع إلى جهازك</h2><p>إذا ظهر طلب التثبيت، اتبعي تعليمات المتصفح. على iPhone وiPad افتحي الموقع في Safari ثم المشاركة ← إضافة إلى الشاشة الرئيسية. في المتصفحات الأخرى ابحثي عن تثبيت التطبيق أو إضافة إلى الشاشة الرئيسية في قائمة المتصفح.</p><p>الأدوات تثقيفية، والنسخة دون اتصال قد لا تشمل الخدمات والخطوط الخارجية. تحققي من اكتمال حفظ النسخة قبل فصل الاتصال.</p><button class="btn btn-primary" type="button" id="pwa-help-close">إغلاق</button></dialog><!-- pwa:end -->\n'''
    source=source.replace('<div class="site-footer-bottom">',controls+'<div class="site-footer-bottom">',1)
    source = re.sub(r'<script\b([^>]*\bsrc=[\"\'][^\"\']+[\"\'][^>]*)>', lambda m: m[0] if re.search(r'\b(?:defer|async)\b', m[1]) else '<script defer' + m[1] + '>', source)
    return source
