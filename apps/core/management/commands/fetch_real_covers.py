import json
import re
import ssl
from concurrent.futures import ThreadPoolExecutor, as_completed
from io import BytesIO
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import quote_plus, urlencode
from urllib.request import Request, urlopen

import certifi
from django.conf import settings
from django.core.management.base import BaseCommand
from PIL import Image, ImageStat, UnidentifiedImageError

from apps.catalog.models import Book

USER_AGENT = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
TIMEOUT_SECONDS = 5
MIN_WIDTH = 300
MIN_HEIGHT = 420
MIN_VARIANCE = 220.0
SSL_CONTEXT = ssl.create_default_context(cafile=certifi.where())

STUDY_GUIDE_BLOCKLIST = (
    "sparknotes",
    "cliffsnotes",
    "cliff notes",
    "study guide",
    "summary",
    "analysis",
    "workbook",
    "companion",
    "litcharts",
    "shmoop",
    "barron's",
    "bright summaries",
    "bookcaps",
    "supersummary",
)

CANONICAL_LOOKUP: dict[str, dict[str, list[str]]] = {
    "intro-algorithms-data-structures": {
        "isbns": ["9780262046305", "9780262033848", "9780262533058"],
        "queries": ["Introduction to Algorithms Cormen"],
    },
    "designing-data-intensive-applications": {
        "isbns": ["9781449373320", "1449373321", "9781491903100", "9781491903094"],
        "queries": ["Designing Data-Intensive Applications Martin Kleppmann"],
    },
    "linear-algebra-and-applications": {
        "isbns": ["9780980232714", "9780980232776", "9780030105678", "9780534422004"],
        "queries": ["Linear Algebra and Its Applications Gilbert Strang"],
    },
    "abai-qara-sozder": {
        "isbns": ["9781906540050", "9785171183660"],
        "queries": ["Book of Words Abai", "Слова назидания Абай"],
    },
    "abai-zholy-path-of-abai": {
        "isbns": ["9785171072681", "9780828505161"],
        "queries": ["Путь Абая Мухтар Ауэзов", "The Path of Abai Mukhtar Auezov"],
    },
    "koshpendiler-the-nomads": {
        "isbns": ["9785171019310", "9789965479106"],
        "queries": ["Кочевники Ильяс Есенберлин", "The Nomads Ilyas Esenberlin"],
    },
    "crime-and-punishment": {
        "isbns": ["9780140449136", "9780486415871", "9780143058144"],
        "queries": ["Crime and Punishment Fyodor Dostoevsky"],
    },
    "war-and-peace-selected": {
        "isbns": ["9780307266934", "9780192833983", "9780140447934", "9781400079988"],
        "queries": ["War and Peace Leo Tolstoy"],
    },
    "nineteen-eighty-four": {
        "isbns": ["9780451524935", "9780141036144"],
        "queries": ["1984 George Orwell"],
    },
    "principles-of-macroeconomics": {
        "isbns": ["9780538453066", "9781305585126", "9781285165912", "9781305971509"],
        "queries": ["Principles of Macroeconomics N Gregory Mankiw"],
    },
    "feynman-lectures-mechanics": {
        "isbns": ["9780465024933", "9780465023820"],
        "queries": ["The Feynman Lectures on Physics Richard Feynman"],
    },
    "mineral-resources-geology-kazakhstan": {
        "isbns": ["9780128020418", "9780080970677", "9780415413527"],
        "queries": ["Principles of Engineering Geology"],
    },
    "atomic-habits": {
        "isbns": ["9780735211292", "9781847941831"],
        "queries": ["Atomic Habits James Clear"],
    },
    "thinking-fast-and-slow": {
        "isbns": ["9780374533557", "9780374275631"],
        "queries": ["Thinking Fast and Slow Daniel Kahneman"],
    },
    "sapiens-brief-history": {
        "isbns": ["9780062316097", "9780062316110"],
        "queries": ["Sapiens A Brief History of Humankind Yuval Noah Harari"],
    },
    "clean-code": {
        "isbns": ["9780132350884"],
        "queries": ["Clean Code Robert C Martin"],
    },
    "grokking-algorithms": {
        "isbns": ["9781617292231"],
        "queries": ["Grokking Algorithms Aditya Bhargava"],
    },
    "master-and-margarita": {
        "isbns": ["9780679760801", "9780141180144"],
        "queries": ["The Master and Margarita Mikhail Bulgakov"],
    },
    "the-little-prince": {
        "isbns": ["9780156012195", "9780156013987"],
        "queries": ["The Little Prince Antoine de Saint-Exupery"],
    },
    "the-great-gatsby": {
        "isbns": ["9780743273565", "9780141182636"],
        "queries": ["The Great Gatsby F Scott Fitzgerald"],
    },
    "qan-men-ter": {
        "isbns": [],
        "queries": ["Кровь и пот Абдижамил Нурпеисов", "Blood and Sweat Nurpeisov"],
    },
    "botagoz": {
        "isbns": [],
        "queries": ["Ботагоз Сабит Муканов"],
    },
    "zero-to-one": {
        "isbns": ["9780804139298", "9780753555194"],
        "queries": ["Zero to One Peter Thiel"],
    },
    "deep-learning-goodfellow": {
        "isbns": ["9780262035613"],
        "queries": ["Deep Learning Ian Goodfellow"],
    },
    # --- 36 Expanded Catalog Titles ---
    "sicp-abelson-sussman": {
        "isbns": ["9780262510875", "9780262011532"],
        "queries": ["Structure and Interpretation of Computer Programs Abelson"],
    },
    "computer-networking-kurose-ross": {
        "isbns": ["9780133594140", "9780136681557", "9780132856201"],
        "queries": ["Computer Networking A Top-Down Approach Kurose Ross"],
    },
    "operating-systems-ostep": {
        "isbns": ["9781985086593"],
        "queries": ["Operating Systems Three Easy Pieces Arpaci-Dusseau"],
    },
    "the-pragmatic-programmer": {
        "isbns": ["9780135957059", "9780201616224"],
        "queries": ["The Pragmatic Programmer Andrew Hunt David Thomas"],
    },
    "system-design-interview-alex-xu": {
        "isbns": ["9798664653403", "9781736049112"],
        "queries": ["System Design Interview Alex Xu"],
    },
    "python-crash-course": {
        "isbns": ["9781718502703", "9781593279288", "9781593276034"],
        "queries": ["Python Crash Course Eric Matthes"],
    },
    "fluent-python": {
        "isbns": ["9781492056355", "9781491946008"],
        "queries": ["Fluent Python Luciano Ramalho"],
    },
    "abai-zholy-vol-2": {
        "isbns": [],
        "queries": ["Путь Абая Мухтар Ауэзов том 2", "The Path of Abai Mukhtar Auezov"],
    },
    "aqbilek-aimauytov": {
        "isbns": [],
        "queries": ["Акбилек Жусипбек Аймауытов"],
    },
    "ulpan-musirepov": {
        "isbns": [],
        "queries": ["Улпан Габит Мусрепов"],
    },
    "menin-atym-qozha": {
        "isbns": [],
        "queries": ["Меня зовут Кожа Бердибек Сокпакбаев"],
    },
    "brave-new-world": {
        "isbns": ["9780060850524", "9780060929879"],
        "queries": ["Brave New World Aldous Huxley"],
    },
    "to-kill-a-mockingbird": {
        "isbns": ["9780060935467", "9780061120084"],
        "queries": ["To Kill a Mockingbird Harper Lee"],
    },
    "one-hundred-years-of-solitude": {
        "isbns": ["9780060883287", "9780060740450"],
        "queries": ["One Hundred Years of Solitude Gabriel Garcia Marquez"],
    },
    "the-lean-startup": {
        "isbns": ["9780307887894", "9780307887917"],
        "queries": ["The Lean Startup Eric Ries"],
    },
    "good-to-great": {
        "isbns": ["9780066620992"],
        "queries": ["Good to Great Jim Collins"],
    },
    "principles-ray-dalio": {
        "isbns": ["9781501124020"],
        "queries": ["Principles Life and Work Ray Dalio"],
    },
    "the-psychology-of-money": {
        "isbns": ["9780857197689"],
        "queries": ["The Psychology of Money Morgan Housel"],
    },
    "the-intelligent-investor": {
        "isbns": ["9780060555665"],
        "queries": ["The Intelligent Investor Benjamin Graham"],
    },
    "competitive-strategy-porter": {
        "isbns": ["9780684841489"],
        "queries": ["Competitive Strategy Michael E Porter"],
    },
    "a-brief-history-of-time": {
        "isbns": ["9780553380163", "9780553109535"],
        "queries": ["A Brief History of Time Stephen Hawking"],
    },
    "six-easy-pieces-feynman": {
        "isbns": ["9780465025275", "9780201408256"],
        "queries": ["Six Easy Pieces Richard Feynman"],
    },
    "astrophysics-for-people-in-a-hurry": {
        "isbns": ["9780393609394"],
        "queries": ["Astrophysics for People in a Hurry Neil deGrasse Tyson"],
    },
    "the-design-of-everyday-things": {
        "isbns": ["9780465050659", "9780465067107"],
        "queries": ["The Design of Everyday Things Don Norman"],
    },
    "cosmos-carl-sagan": {
        "isbns": ["9780345539434", "9780345331359"],
        "queries": ["Cosmos Carl Sagan"],
    },
    "the-art-of-electronics": {
        "isbns": ["9780521809269", "9780521370950"],
        "queries": ["The Art of Electronics Paul Horowitz Winfield Hill"],
    },
    "deep-work-cal-newport": {
        "isbns": ["9781455586691"],
        "queries": ["Deep Work Cal Newport"],
    },
    "mans-search-for-meaning": {
        "isbns": ["9780807014271", "9780807014295"],
        "queries": ["Man's Search for Meaning Viktor Frankl"],
    },
    "flow-csikszentmihalyi": {
        "isbns": ["9780061339202", "9780060920432"],
        "queries": ["Flow The Psychology of Optimal Experience Csikszentmihalyi"],
    },
    "emotional-intelligence-goleman": {
        "isbns": ["9780553383713", "9780553095036"],
        "queries": ["Emotional Intelligence Daniel Goleman"],
    },
    "mindset-carol-dweck": {
        "isbns": ["9780345472328", "9781400062751"],
        "queries": ["Mindset The New Psychology of Success Carol Dweck"],
    },
    "linear-algebra-done-right": {
        "isbns": ["9783319110790", "9783031410253", "9780387982588"],
        "queries": ["Linear Algebra Done Right Sheldon Axler"],
    },
    "concrete-mathematics-knuth": {
        "isbns": ["9780201558029"],
        "queries": ["Concrete Mathematics Graham Knuth Patashnik"],
    },
    "how-to-solve-it-polya": {
        "isbns": ["9780691164076", "9780691119663"],
        "queries": ["How to Solve It George Polya"],
    },
    "calculus-michael-spivak": {
        "isbns": ["9780914098911", "9780521867443"],
        "queries": ["Calculus Michael Spivak"],
    },
    "introduction-to-probability-blitzstein": {
        "isbns": ["9781138369917", "9781466575578"],
        "queries": ["Introduction to Probability Blitzstein Hwang"],
    },
}


def _http_get(url: str) -> bytes | None:
    req = Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    try:
        with urlopen(req, timeout=TIMEOUT_SECONDS, context=SSL_CONTEXT) as resp:
            if getattr(resp, "status", 200) != 200:
                return None
            return resp.read()
    except (HTTPError, URLError, TimeoutError, OSError):
        return None


def _http_get_json(url: str) -> dict | None:
    raw = _http_get(url)
    if not raw:
        return None
    try:
        return json.loads(raw.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return None


def _is_study_guide(title: str = "", subtitle: str = "", publisher: str = "") -> bool:
    haystack = f"{title} {subtitle} {publisher}".lower()
    return any(term in haystack for term in STUDY_GUIDE_BLOCKLIST)


def _validate_hd_jpeg(raw_bytes: bytes) -> tuple[bytes, int, int] | None:
    if not raw_bytes or len(raw_bytes) < 9000:
        return None
    head = raw_bytes[:64].lstrip().lower()
    if head.startswith(b"<!doctype") or head.startswith(b"<html") or head.startswith(b"{"):
        return None
    try:
        img = Image.open(BytesIO(raw_bytes))
        img.load()
    except (UnidentifiedImageError, OSError, ValueError):
        return None

    width, height = img.size
    if width < MIN_WIDTH or height < MIN_HEIGHT:
        return None

    if img.mode != "RGB":
        img = img.convert("RGB")

    # Reject flat / blank "image not available" placeholder boxes
    stat = ImageStat.Stat(img)
    avg_variance = sum(stat.var) / max(1, len(stat.var))
    if avg_variance <= MIN_VARIANCE:
        return None

    # Reject Google Books' monochrome light-gray "image not available" placeholder (575x750)
    sample = img.resize((60, 80))
    px = list(sample.getdata())
    light_gray = sum(1 for r, g, b in px if abs(r - g) < 6 and abs(g - b) < 6 and r > 200) / len(px)
    chroma = sum(max(r, g, b) - min(r, g, b) for r, g, b in px) / len(px)
    if light_gray > 0.85 and chroma < 1.5:
        return None

    # Downscale ultra-large scans cleanly for crisp Retina rendering & fast page loads
    if width > 800 or height > 1200:
        img.thumbnail((800, 1200), Image.Resampling.LANCZOS)
        width, height = img.size

    out = BytesIO()
    img.save(out, format="JPEG", quality=92, optimize=True)
    return out.getvalue(), width, height


def _clean_isbn(isbn: str | None) -> str:
    if not isbn:
        return ""
    return re.sub(r"[^0-9Xx]", "", isbn)


def _fetch_google_direct_isbn(isbns: list[str]) -> tuple[bytes, int, int, str] | None:
    for isbn in isbns:
        clean = _clean_isbn(isbn)
        if not clean:
            continue
        for zoom in (0, 2):
            url = (
                f"https://books.google.com/books/content"
                f"?vid=ISBN:{clean}&printsec=frontcover&img=1&zoom={zoom}"
            )
            raw = _http_get(url)
            if not raw:
                continue
            validated = _validate_hd_jpeg(raw)
            if validated:
                jpg, w, h = validated
                return jpg, w, h, f"GoogleBooks-Direct-z{zoom}"
    return None


def _fetch_google_books_api(isbns: list[str], queries: list[str]) -> tuple[bytes, int, int, str] | None:
    gb_queries = [f"isbn:{isbn}" for isbn in isbns[:1] if isbn] + list(queries[:1])
    for q in gb_queries:
        params = urlencode({"q": q, "maxResults": 6, "printType": "books"})
        data = _http_get_json(f"https://www.googleapis.com/books/v1/volumes?{params}")
        if not data:
            continue
        for item in data.get("items") or []:
            info = item.get("volumeInfo") or {}
            if _is_study_guide(
                title=info.get("title", ""),
                subtitle=info.get("subtitle", ""),
                publisher=info.get("publisher", ""),
            ):
                continue
            vol_id = item.get("id")
            if not vol_id:
                continue
            raw = _http_get(
                f"https://books.google.com/books/publisher/content/images/frontcover/{vol_id}?fife=w600-h900"
            )
            if raw:
                validated = _validate_hd_jpeg(raw)
                if validated:
                    jpg, w, h = validated
                    return jpg, w, h, "GoogleBooks-HD"
    return None


def _fetch_openlibrary_large(queries: list[str]) -> tuple[bytes, int, int, str] | None:
    for q in queries:
        url = (
            f"https://openlibrary.org/search.json?q={quote_plus(q)}"
            f"&fields=cover_i,title,subtitle,publisher&limit=8"
        )
        data = _http_get_json(url)
        if not data:
            continue
        checked = 0
        for doc in data.get("docs") or []:
            cover_i = doc.get("cover_i")
            if not cover_i:
                continue
            pub_list = doc.get("publisher") or []
            pub_str = " ".join(pub_list[:3]) if isinstance(pub_list, list) else str(pub_list)
            if _is_study_guide(
                title=doc.get("title", ""),
                subtitle=doc.get("subtitle", ""),
                publisher=pub_str,
            ):
                continue
            checked += 1
            raw = _http_get(f"https://covers.openlibrary.org/b/id/{cover_i}-L.jpg?default=false")
            if raw:
                validated = _validate_hd_jpeg(raw)
                if validated:
                    jpg, w, h = validated
                    return jpg, w, h, "OpenLibrary-Search-L"
            if checked >= 3:
                break
    return None


class Command(BaseCommand):
    help = "Fetch and save verified HD (>=300x420) original book covers from Google Books & Open Library."

    def add_arguments(self, parser):
        parser.add_argument("--slug", type=str, help="Fetch cover for a single book slug.")
        parser.add_argument(
            "--force",
            action="store_true",
            help="Re-fetch covers even if an HD .jpg cover already exists.",
        )

    def handle(self, *args, **options):
        slug = options.get("slug")
        force = bool(options.get("force"))

        qs = Book.objects.prefetch_related("authors").order_by("id")
        if slug:
            qs = qs.filter(slug=slug)

        media_root = Path(settings.MEDIA_ROOT)
        covers_dir = media_root / "covers"
        covers_dir.mkdir(parents=True, exist_ok=True)

        fetched_count = 0
        fallback_count = 0
        to_fetch = []

        for book in qs:
            dest_rel = f"covers/{book.slug}.jpg"
            dest_path = media_root / dest_rel

            if not force and book.cover_image and book.cover_image.name == dest_rel and dest_path.exists():
                with Image.open(dest_path) as existing_img:
                    if existing_img.width >= MIN_WIDTH and existing_img.height >= MIN_HEIGHT:
                        self.stdout.write(
                            f"[SKIP] {book.title} (already HD {existing_img.width}x{existing_img.height})"
                        )
                        continue

            authors_str = " ".join(a.full_name for a in book.authors.all())
            canonical = CANONICAL_LOOKUP.get(book.slug, {})
            isbns = list(canonical.get("isbns", []))
            own_isbn = _clean_isbn(book.isbn)
            if own_isbn and own_isbn not in isbns:
                isbns.append(own_isbn)

            queries = list(canonical.get("queries", []))
            fallback_q = f"{book.title} {authors_str}".strip()
            if fallback_q not in queries:
                queries.append(fallback_q)

            to_fetch.append((book, isbns, queries))

        def _fetch_one(item):
            book, isbns, queries = item
            result = _fetch_google_direct_isbn(isbns)
            if result is None:
                result = _fetch_google_books_api(isbns, queries)
            if result is None:
                result = _fetch_openlibrary_large(queries)
            return book, result

        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = [pool.submit(_fetch_one, item) for item in to_fetch]
            for fut in as_completed(futures):
                book, result = fut.result()
                dest_rel = f"covers/{book.slug}.jpg"
                dest_path = media_root / dest_rel
                editorial_rel = f"covers/{book.slug}.png"
                editorial_path = media_root / editorial_rel

                if result is not None:
                    jpg_bytes, width, height, source = result
                    dest_path.write_bytes(jpg_bytes)
                    book.cover_image = dest_rel
                    book.save(update_fields=["cover_image", "updated_at"])
                    fetched_count += 1
                    self.stdout.write(
                        self.style.SUCCESS(f"[OK] {book.title} ({source}, {width}x{height})")
                    )
                else:
                    if editorial_path.exists():
                        book.cover_image = editorial_rel
                        book.save(update_fields=["cover_image", "updated_at"])
                        if dest_path.exists():
                            dest_path.unlink()
                    fallback_count += 1
                    self.stdout.write(
                        self.style.WARNING(f"[FALLBACK] {book.title} (editorial 600x900 PNG)")
                    )

        self.stdout.write(
            f"Summary: {fetched_count} HD covers fetched online, {fallback_count} editorial HD fallback."
        )
