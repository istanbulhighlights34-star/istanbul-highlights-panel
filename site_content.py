"""Only English place pages and same-site photos. Never search external media."""
from html.parser import HTMLParser
from urllib.parse import quote, urljoin, urlsplit
import hashlib
import io
import re
import unicodedata
import requests
from PIL import Image, ImageStat

ORIGIN = 'https://istanbulhighlights.com'
SKIP = {
    'guides', 'about', 'contact', 'privacy', 'terms', 'affiliate-disclosure',
    'photo-credits', 'istanbul-1-day-itinerary', 'istanbul-2-day-itinerary',
    'istanbul-3-day-itinerary', 'istanbul-5-day-itinerary',
    'istanbul-airport-transfer', 'istanbul-museum-pass-2026',
    'historic-peninsula', 'galata-beyoglu', 'bosphorus-besiktas',
    'destinations', 'discover-istanbul', 'emergency-consular',
}

ICONIC_SLUGS = (
    'ayasofya', 'galata-kulesi', 'sultanahmet-camii', 'topkapi-sarayi',
    'yerebatan-sarnici', 'dolmabahce-sarayi', 'ortakoy-camii', 'kiz-kulesi',
    'bosphorus-cruise', 'balat', 'suleymaniye-camii', 'kapalicarsi',
    'misir-carsisi', 'yoros-kalesi', 'rumeli-hisari', 'kuzguncuk',
    'pierre-loti', 'beylerbeyi-sarayi', 'galataport', 'emirgan-korusu',
    'karakoy', 'istiklal-caddesi',
)

PLACE_COORDS = {
    'ayasofya': (41.0086, 28.9802, 'Hagia Sophia'),
    'topkapi-sarayi': (41.0115, 28.9834, 'Topkapi Palace'),
    'sultanahmet-camii': (41.0054, 28.9768, 'Blue Mosque'),
    'yerebatan-sarnici': (41.0084, 28.9779, 'Basilica Cistern'),
    'galata-kulesi': (41.0256, 28.9742, 'Galata Tower'),
    'dolmabahce-sarayi': (41.0392, 29.0005, 'Dolmabahce Palace'),
    'ortakoy-camii': (41.0473, 29.0270, 'Ortakoy Mosque'),
    'kiz-kulesi': (41.0211, 29.0041, "Maiden's Tower"),
    'kapalicarsi': (41.0107, 28.9681, 'Grand Bazaar'),
    'misir-carsisi': (41.0165, 28.9705, 'Spice Bazaar'),
    'suleymaniye-camii': (41.0162, 28.9640, 'Suleymaniye Mosque'),
    'bosphorus-cruise': (41.0369, 29.0120, 'Bosphorus'),
    'balat': (41.0294, 28.9489, 'Balat'),
    'karakoy': (41.0225, 28.9766, 'Karakoy'),
    'istiklal-caddesi': (41.0336, 28.9778, 'Istiklal Avenue'),
    'galataport': (41.0268, 28.9839, 'Galataport'),
    'pierre-loti': (41.0544, 28.9336, 'Pierre Loti Hill'),
    'eyup-sultan': (41.0478, 28.9339, 'Eyup Sultan'),
    'rumeli-hisari': (41.0847, 29.0567, 'Rumeli Fortress'),
    'emirgan-korusu': (41.1086, 29.0539, 'Emirgan Park'),
    'beylerbeyi-sarayi': (41.0427, 29.0401, 'Beylerbeyi Palace'),
    'kuzguncuk': (41.0342, 29.0314, 'Kuzguncuk'),
    'yoros-kalesi': (41.1786, 29.0947, 'Yoros Castle'),
    'kucuksu-kasri': (41.0784, 29.0649, 'Kucuksu Pavilion'),
    'hidiv-kasri': (41.1056, 29.0734, 'Hidiv Pavilion'),
    'anadolu-hisari': (41.0819, 29.0664, 'Anadolu Hisari'),
    'moda': (40.9825, 29.0261, 'Moda Kadikoy'),
    'bagdat-caddesi': (40.9639, 29.0647, 'Bagdat Street'),
    'camlica-kulesi': (41.0166, 29.0655, 'Camlica Tower'),
    'nisantasi': (41.0507, 28.9927, 'Nisantasi'),
    'bebek': (41.0772, 29.0439, 'Bebek'),
    'arnavutkoy': (41.0672, 29.0433, 'Arnavutkoy'),
    'cihangir': (41.0317, 28.9839, 'Cihangir'),
    'sirkeci': (41.0151, 28.9765, 'Sirkeci'),
    'haydarpasa-gari': (40.9967, 29.0192, 'Haydarpasa'),
    'istanbul-modern': (41.0260, 28.9827, 'Istanbul Modern'),
    'pera-muzesi': (41.0319, 28.9749, 'Pera Museum'),
    'istanbul-arkeoloji': (41.0117, 28.9813, 'Istanbul Archaeology Museums'),
    'rahmi-koc-muzesi': (41.0422, 28.9491, 'Rahmi M. Koc Museum'),
    'deniz-muzesi': (41.0419, 29.0056, 'Istanbul Naval Museum'),
}

UI_NOISE_PREFIXES = (
    'listen to this page',
    'getyourguide',
    'explore options for this place',
    'follow us on instagram',
    'this is a self-guided route',
    'follow the stops in order',
    '2026 quick facts',
    'compare options',
    'practical clarity',
    'common myth',
    'verified fact',
)


class Page(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.lang = ''
        self.meta = {}
        self.links = []
        self.images = []
        self.heading = []
        self.paragraphs = []
        self.sections = []
        self.content_paragraphs = []
        self.h = 0
        self.p = None
        self.ignore = 0
        self._div_depth = 0
        self._content_depth = None
        self._sh = None
        self._cur_heading = None
        self._cur_paras = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'html':
            self.lang = a.get('lang', '')
        elif tag == 'meta':
            self.meta[a.get('property', a.get('name', ''))] = a.get('content', '')
        elif tag == 'a':
            self.links.append(a.get('href', ''))
        elif tag == 'img':
            self.images.append(a.get('src', ''))
        elif tag == 'div':
            self._div_depth += 1
            if a.get('id') == 'content-text' and self._content_depth is None:
                self._content_depth = self._div_depth
        elif tag == 'h1':
            self.h += 1
        elif tag in ('h2', 'h3') and self._content_depth is not None:
            self._sh = []
        elif tag == 'p':
            self.p = []
        if tag in ('script', 'style'):
            self.ignore += 1

    def handle_endtag(self, tag):
        if tag == 'div':
            if self._content_depth is not None and self._div_depth == self._content_depth:
                if self._cur_heading is not None or self._cur_paras:
                    self.sections.append((self._cur_heading or '', list(self._cur_paras)))
                self._cur_heading = None
                self._cur_paras = []
                self._content_depth = None
            self._div_depth = max(0, self._div_depth - 1)
        elif tag == 'h1':
            self.h = max(0, self.h - 1)
        elif tag in ('h2', 'h3') and self._sh is not None:
            text = ' '.join(''.join(self._sh).split())
            self._sh = None
            if text:
                if self._cur_heading is not None or self._cur_paras:
                    self.sections.append((self._cur_heading or '', list(self._cur_paras)))
                self._cur_heading = text
                self._cur_paras = []
        elif tag == 'p' and self.p is not None:
            text = ' '.join(''.join(self.p).split())
            self.p = None
            if text:
                self.paragraphs.append(text)
                if self._content_depth is not None:
                    low = text.lower()
                    if not any(low.startswith(prefix) for prefix in UI_NOISE_PREFIXES):
                        self.content_paragraphs.append(text)
                        self._cur_paras.append(text)
        if tag in ('script', 'style'):
            self.ignore = max(0, self.ignore - 1)

    def handle_data(self, data):
        if self.ignore:
            return
        if self.h:
            self.heading.append(data)
        if self._sh is not None:
            self._sh.append(data)
        if self.p is not None:
            self.p.append(data)


def site_url(url):
    u = urlsplit(urljoin(ORIGIN, url))
    if (
        u.scheme != 'https'
        or u.hostname != 'istanbulhighlights.com'
        or u.port not in (None, 443)
        or u.username
        or u.password
    ):
        raise ValueError('Only istanbulhighlights.com URLs are allowed.')
    return u._replace(path=quote(u.path, safe='/%-._~'), fragment='').geturl()


def fetch(url, limit=2 * 1024 * 1024):
    url = site_url(url)
    for _ in range(4):
        with requests.get(url, timeout=(10, 30), stream=True, allow_redirects=False) as r:
            if r.is_redirect:
                url = site_url(urljoin(url, r.headers['Location']))
                continue
            r.raise_for_status()
            data = bytearray()
            for chunk in r.iter_content(65536):
                data.extend(chunk)
                if len(data) > limit:
                    raise ValueError('Site file exceeds size limit.')
            return bytes(data)
    raise ValueError('Too many redirects.')


def parse(html):
    p = Page()
    p.feed(html)
    return p


def discover(html=None):
    p = parse(html if html is not None else fetch(ORIGIN + '/en').decode('utf-8'))
    links = []
    for link in p.links:
        try:
            url = site_url(link)
        except ValueError:
            continue
        path = urlsplit(url).path.rstrip('/')
        slug = path.split('/')[-1]
        if path.startswith('/en/') and path.count('/') == 2 and slug not in SKIP and url not in links:
            links.append(url)
    return links


def slug_of(url):
    return urlsplit(url).path.rstrip('/').split('/')[-1].lower()


def iconic_rank(url):
    slug = slug_of(url)
    try:
        return (0, ICONIC_SLUGS.index(slug))
    except ValueError:
        return (1, 999)


def place(url, html=None):
    url = site_url(url)
    if not urlsplit(url).path.startswith('/en/'):
        raise ValueError('English place page required.')
    p = parse(html if html is not None else fetch(url).decode('utf-8'))
    if p.lang.lower() not in ('en', 'en-us', 'en-gb') or p.meta.get('og:type') != 'article':
        raise ValueError('English article required.')
    title = ' '.join(''.join(p.heading).split())
    summary = next(
        (
            x for x in p.paragraphs
            if 50 <= len(x) <= 450 and not any(x.lower().startswith(pr) for pr in UI_NOISE_PREFIXES)
        ),
        p.meta.get('description', ''),
    )
    if not title or not summary or len(summary) > 500:
        raise ValueError('Usable title and short description required.')
    images = []
    for candidate in [p.meta.get('og:image', ''), *p.images]:
        if not candidate:
            continue
        try:
            image = site_url(candidate)
        except ValueError:
            continue
        path_lower = urlsplit(image).path.lower()
        if (
            urlsplit(image).path.startswith('/images/')
            and path_lower.endswith(('.jpg', '.jpeg', '.png', '.webp'))
            and image not in images
        ):
            images.append(image)
    if not images:
        raise ValueError('No site-hosted photo available.')
    return dict(
        title=title,
        summary=summary,
        source_url=url,
        slug=slug_of(url),
        images=images,
        sections=p.sections,
        content_paragraphs=p.content_paragraphs,
    )


def place_location(item):
    slug = item.get('slug') or slug_of(item.get('source_url', ''))
    return PLACE_COORDS.get(slug, (41.0082, 28.9784, item.get('title', 'Istanbul')))


def photo(url):
    data = fetch(url, 15 * 1024 * 1024)
    with Image.open(io.BytesIO(data)) as image:
        if image.width * image.height > 40000000 or min(image.size) < 320:
            raise ValueError('Photo dimensions unsuitable.')
        image.verify()
    return data


def photo_score(data):
    """Score visual quality so brighter, sharper, well-framed photos lead the carousel."""
    try:
        with Image.open(io.BytesIO(data)) as img:
            w, h = img.size
            rgb = img.convert('RGB')
            rgb.thumbnail((256, 256))
            luma_stat = ImageStat.Stat(rgb.convert('L'))
            mean_luma = luma_stat.mean[0]
            contrast = luma_stat.stddev[0]
            sat_stat = ImageStat.Stat(rgb.convert('HSV'))
            saturation = sat_stat.mean[1]
        res_score = min((w * h) / 2_000_000.0, 1.0) * 30.0
        # Penalize muddy/dark frames (<70) and blown-out highlights (>220).
        if mean_luma < 65:
            luma_score = (mean_luma / 65.0) * 14.0
        elif mean_luma > 220:
            luma_score = max(10.0, 30.0 - (mean_luma - 220) * 0.6)
        else:
            luma_score = 35.0 - abs(mean_luma - 135.0) * 0.16
        contrast_score = min(contrast / 65.0, 1.0) * 20.0
        sat_score = min(saturation / 110.0, 1.0) * 15.0
        return round(res_score + luma_score + contrast_score + sat_score, 2)
    except Exception:
        return 0.0


def _clip_sentences(text, max_chars=245):
    text = ' '.join((text or '').split())
    if not text:
        return ''
    sentences = [s.strip() for s in re.split(r'(?<=[.!?])\s+', text) if s.strip()]
    picked = []
    for s in sentences:
        if s.endswith(':'):
            if not picked:
                continue
            break
        candidate = ' '.join([*picked, s])
        if len(candidate) > max_chars:
            if not picked:
                # Prefer clean clause boundary (dash, semicolon, comma) over mid-phrase cutoff.
                window = s[:max_chars]
                clause_cut = max(window.rfind(' — '), window.rfind('; '), window.rfind(', '))
                if clause_cut >= int(max_chars * 0.55):
                    return window[:clause_cut].rstrip(' ,;:—-') + '.'
                cut = window.rsplit(' ', 1)[0].rstrip(',;:-—')
                return cut + '.'
            break
        picked.append(s)
    if not picked and sentences:
        picked = [sentences[0].rstrip(': ,;—-')]
    out = ' '.join(picked).rstrip(': ')
    if out and out[-1] not in '.!?…':
        out += '.'
    return out


def _category_info(item):
    slug = (item.get('slug') or slug_of(item.get('source_url', ''))).lower()
    if slug in ('bosphorus-cruise', 'ortakoy-camii', 'kiz-kulesi', 'bebek', 'arnavutkoy', 'kuzguncuk', 'rumeli-hisari', 'anadolu-hisari', 'yoros-kalesi', 'kucuksu-kasri', 'beylerbeyi-sarayi', 'galataport', 'kanlica'):
        return ('BOSPHORUS GUIDE · 2026', '#Bosphorus')
    if 'muzesi' in slug or 'museum' in slug or slug in ('istanbul-modern', 'pera-muzesi', 'minaturk', 'rahmi-koc-muzesi', 'istanbul-arkeoloji', 'deniz-muzesi'):
        return ('ART & MUSEUMS · 2026', '#IstanbulMuseums')
    if 'camii' in slug or 'ayasofya' in slug or slug in ('fener-rum', 'sultanahmet-meydani'):
        return ('HISTORIC PENINSULA · 2026', '#IstanbulArchitecture')
    if 'sarayi' in slug or 'kasri' in slug or 'hisari' in slug or slug in ('yerebatan-sarnici', 'galata-kulesi', 'kapalicarsi', 'misir-carsisi'):
        return ('IMPERIAL ISTANBUL · 2026', '#IstanbulHistory')
    return ('NEIGHBOURHOOD GUIDE · 2026', '#HiddenIstanbul')


def slide_copy(item):
    title = item.get('title', 'Istanbul')
    slug = item.get('slug') or slug_of(item.get('source_url', ''))
    kicker, _ = _category_info(item)

    h_idx = int(hashlib.sha256(slug.encode()).hexdigest(), 16)
    if len(title) <= 22:
        hooks = (
            f'{title}: Essential 2026 Guide',
            f'What to Know Before Visiting {title}',
            f'Why {title} Belongs on Your Route',
            f'Inside {title}: Quick Visitor Guide',
        )
        hook = hooks[h_idx % len(hooks)]
    elif len(title) <= 34:
        hooks = (
            f'{title} · 2026 Guide',
            f'Visiting {title}: Key Tips',
            f'{title}: Route & Insider Tips',
        )
        hook = hooks[h_idx % len(hooks)]
    else:
        hook = title

    content_paras = item.get('content_paragraphs') or []
    sections = item.get('sections') or []

    story_source = content_paras[0] if content_paras else item.get('summary', '')
    story_text = _clip_sentences(story_source, 245) or _clip_sentences(item.get('summary', ''), 245)

    tip_source = ''
    tip_heading = 'Plan Your Visit'
    tip_label = '02 · INSIDER VISIT TIP'
    for sec_head, sec_paras in sections:
        low_head = sec_head.lower()
        if any(kw in low_head for kw in ('plan', 'visit', 'getting', 'walk', 'notice', 'time', 'allow', 'route', 'practical', 'detail', 'architecture')):
            if sec_paras:
                tip_source = sec_paras[0]
                if any(kw in low_head for kw in ('detail', 'architecture', 'mystery')):
                    tip_heading = 'What to Notice Inside'
                    tip_label = '02 · CLOSER LOOK'
                break
    if not tip_source:
        for para in content_paras[1:]:
            if any(kw in para.lower() for kw in ('hour', 'morning', 'evening', 'ticket', 'enter', 'walk', 'ferry', 'tram', 'crowd', 'view', 'architecture', 'dome', 'mosaic')):
                tip_source = para
                tip_heading = 'What to Notice'
                tip_label = '02 · CLOSER LOOK'
                break
    if not tip_source:
        if len(content_paras) > 1:
            tip_source = content_paras[1]
            tip_heading = 'History & Character'
            tip_label = '02 · CLOSER LOOK'
        else:
            tip_source = 'Arrive early in the morning for softer light, smaller crowds, and easier nearby transfers.'
    tip_text = _clip_sentences(tip_source, 245)

    return {
        'kicker': kicker,
        'hook': hook,
        'subtitle': _clip_sentences(item.get('summary', ''), 145),
        'story_label': '01 · WHY VISIT',
        'story_text': story_text,
        'tip_label': tip_label,
        'tip_heading': tip_heading,
        'tip_text': tip_text,
        'cta_headline': 'Save This for Your Istanbul Trip',
        'cta_sub': '1–5 day itineraries, free audio guide & interactive map — link in bio.',
    }


def short_description(item):
    text = ' '.join(item['summary'].split())
    sentences = re.split(r'(?<=[.!?])\s+', text)
    selected = []
    for sentence in sentences[:2]:
        if len(' '.join([*selected, sentence])) > 450:
            break
        selected.append(sentence)
    result = ' '.join(selected)
    if not result:
        raise ValueError('A concise English description is required.')
    if result[-1] not in '.!?':
        result += '.'
    return result


def hashtags(item):
    title = unicodedata.normalize('NFKD', item['title']).encode('ascii', 'ignore').decode()
    place_tag = ''.join(re.findall(r'[A-Za-z0-9]+', title))
    if not place_tag:
        raise ValueError('A place hashtag is required.')
    _, category_tag = _category_info(item)
    return f'#VisitIstanbul #IstanbulItinerary #IstanbulTips #{place_tag} {category_tag}'


def caption(item, format_type='carousel'):
    title = item['title']
    slug = item.get('slug') or slug_of(item.get('source_url', ''))
    copy = slide_copy(item)
    idx = int(hashlib.sha256(('q:' + slug).encode()).hexdigest(), 16)
    questions = (
        f'Would you add {title} to Day 1 of your Istanbul trip? Comment YES or NO 👇',
        f'Planning a 2026 Istanbul trip? Drop a 📍 below and save {title} for later!',
        f'Have you visited {title} yet, or is it still on your bucket list? Let us know 👇',
    )
    action_word = 'Watch to the end & save' if format_type == 'reel' else 'Swipe through & save'
    return (
        f"{copy['hook']} ✨\n\n"
        f"📍 {copy['story_text']}\n"
        f"💡 Tip: {copy['tip_text']}\n\n"
        f"🎧 {action_word} — 1–5 day itineraries, free audio guide & interactive map in our bio (@istanbul.highlights).\n\n"
        f"{questions[idx % len(questions)]}\n\n"
        f"{hashtags(item)}"
    )
