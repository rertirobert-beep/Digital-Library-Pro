import textwrap
from datetime import datetime, timedelta
from pathlib import Path

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone
from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from apps.annotations.models import Bookmark, Highlight, Note
from apps.bookshelf.models import Collection, CollectionBook, ShelfItem
from apps.catalog.models import Author, Book, Category, Review
from apps.circulation.models import BookCopy, Borrowing, Reservation
from apps.core.models import ActivityLog, LibrarySetting
from apps.notifications.models import Notification
from apps.reader.models import ReadingProgress, ReadingSession

User = get_user_model()

EDITORIAL_THEMES = [
    # (primary_bg, secondary_bg, accent, ink, muted_ink)
    ((244, 239, 230), (232, 224, 210), (180, 83, 9), (24, 24, 27), (92, 88, 82)),      # Warm Sand & Terracotta
    ((88, 24, 38), (64, 16, 28), (214, 173, 96), (252, 248, 240), (230, 205, 165)),    # Burgundy & Gold
    ((18, 48, 38), (12, 34, 27), (209, 178, 114), (248, 250, 246), (186, 216, 202)),   # Forest Green & Brass
    ((22, 34, 56), (15, 23, 42), (56, 189, 248), (248, 250, 252), (186, 206, 232)),    # Deep Navy & Sky
    ((39, 39, 46), (24, 24, 27), (234, 88, 12), (250, 250, 249), (185, 185, 192)),     # Charcoal & Burnt Orange
    ((58, 34, 66), (40, 22, 48), (232, 185, 116), (250, 247, 252), (212, 195, 222)),   # Deep Plum & Gold
    ((28, 56, 68), (18, 38, 48), (245, 158, 11), (248, 250, 252), (186, 214, 224)),    # Slate Teal & Amber
    ((66, 48, 28), (48, 34, 20), (217, 160, 91), (252, 249, 242), (218, 200, 174)),    # Espresso & Ochre
]

FONT_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
    "/Library/Fonts/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
]

FONT_BOLD_CANDIDATES = [
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/Library/Fonts/Arial Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]


def _find_font(candidates: list[str]) -> str | None:
    for path in candidates:
        if Path(path).is_file():
            return path
    return None


def _load_pil_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    font_path = _find_font(FONT_BOLD_CANDIDATES if bold else FONT_CANDIDATES)
    if font_path:
        try:
            return ImageFont.truetype(font_path, size=size)
        except OSError:
            pass
    return ImageFont.load_default()


def _register_pdf_fonts() -> tuple[str, str]:
    regular_path = _find_font(FONT_CANDIDATES)
    bold_path = _find_font(FONT_BOLD_CANDIDATES)
    regular_name = "Helvetica"
    bold_name = "Helvetica-Bold"

    if regular_path:
        try:
            if "LibroraRegular" not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont("LibroraRegular", regular_path))
            regular_name = "LibroraRegular"
        except Exception:
            pass
    if bold_path:
        try:
            if "LibroraBold" not in pdfmetrics.getRegisteredFontNames():
                pdfmetrics.registerFont(TTFont("LibroraBold", bold_path))
            bold_name = "LibroraBold"
        except Exception:
            bold_name = regular_name
    elif regular_name == "LibroraRegular":
        bold_name = regular_name

    return regular_name, bold_name


def _generate_cover_image(
    dest_path: Path,
    title: str,
    author_line: str,
    category_slug: str,
    category_name: str,
    source_type: str,
    language: str,
    style_idx: int = 0,
    force: bool = False,
) -> None:
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    if not force and dest_path.exists() and dest_path.stat().st_size > 0:
        return

    primary, secondary, accent, ink, muted = EDITORIAL_THEMES[style_idx % len(EDITORIAL_THEMES)]
    layout = style_idx % 5
    width, height = 600, 900
    img = Image.new("RGB", (width, height), primary)
    draw = ImageDraw.Draw(img)

    badge_font = _load_pil_font(17, bold=True)
    title_font = _load_pil_font(38, bold=True)
    author_font = _load_pil_font(22, bold=False)
    meta_font = _load_pil_font(16, bold=False)

    wrapped_title = textwrap.wrap(title, width=18)[:5]
    wrapped_author = textwrap.wrap(author_line, width=28)[:2]

    if layout == 0:
        # Style 0: Minimalist Swiss Typography Grid
        draw.rectangle([(0, 0), (width, 14)], fill=accent)
        draw.rectangle([(48, 56), (552, 58)], fill=ink)
        draw.text((48, 72), f"{source_type}  /  {language}", fill=accent, font=badge_font)
        draw.text((48, 102), category_name.upper(), fill=muted, font=meta_font)
        draw.rectangle([(48, 138), (552, 140)], fill=muted)

        y = 180
        for line in wrapped_title:
            draw.text((48, y), line, fill=ink, font=title_font)
            y += 50

        draw.rectangle([(48, 520), (160, 528)], fill=accent)
        y_a = 552
        for line in wrapped_author:
            draw.text((48, y_a), line, fill=ink, font=author_font)
            y_a += 32

        draw.rectangle([(0, 740), (width, height)], fill=secondary)
        draw.rectangle([(48, 764), (552, 766)], fill=accent)
        draw.text((48, 788), "LIBRORA ENTERPRISE", fill=ink, font=badge_font)
        draw.text((48, 818), "Academic Digital Collection", fill=muted, font=meta_font)

    elif layout == 1:
        # Style 1: Classic Literary Framed Spine
        draw.rectangle([(0, 0), (34, height)], fill=secondary)
        draw.line([(36, 0), (36, height)], fill=accent, width=2)
        draw.rectangle([(64, 52), (552, 848)], outline=accent, width=3)
        draw.rectangle([(76, 64), (540, 836)], outline=accent, width=1)

        draw.text((104, 102), category_name.upper(), fill=accent, font=meta_font)
        draw.line([(104, 134), (512, 134)], fill=accent, width=1)

        y = 210
        for line in wrapped_title:
            draw.text((104, y), line, fill=ink, font=title_font)
            y += 52

        draw.line([(210, 540), (410, 540)], fill=accent, width=2)
        y_a = 570
        for line in wrapped_author:
            draw.text((104, y_a), line, fill=muted, font=author_font)
            y_a += 32

        draw.text((104, 770), f"LIBRORA  |  {language}", fill=accent, font=badge_font)

    elif layout == 2:
        # Style 2: Modern Geometric Diagonal Split
        draw.polygon([(0, 0), (width, 0), (width, 430), (0, 590)], fill=secondary)
        draw.polygon([(0, 575), (width, 415), (width, 445), (0, 605)], fill=accent)
        draw.ellipse([(390, 640), (650, 900)], fill=accent)

        draw.text((52, 58), f"{source_type}  •  {language}", fill=accent, font=badge_font)
        draw.text((52, 92), category_name.upper(), fill=muted, font=meta_font)

        y = 165
        for line in wrapped_title:
            draw.text((52, y), line, fill=ink, font=title_font)
            y += 50

        y_a = 630
        for line in wrapped_author:
            draw.text((52, y_a), line, fill=ink, font=author_font)
            y_a += 32

        draw.text((52, 822), "LIBRORA ENTERPRISE", fill=muted, font=badge_font)

    elif layout == 3:
        # Style 3: Bold Academic Two-Tone Color-Block
        paper = (248, 246, 241)
        dark_ink = (24, 24, 27)
        draw.rectangle([(0, 380), (width, height)], fill=paper)
        for gx in range(44, 560, 44):
            for gy in range(44, 340, 44):
                draw.ellipse([(gx, gy), (gx + 5, gy + 5)], fill=secondary)
        draw.rectangle([(0, 366), (width, 382)], fill=accent)

        draw.text((50, 56), f"{source_type}  |  {language}", fill=accent, font=badge_font)
        draw.text((50, 298), category_name.upper(), fill=ink, font=badge_font)

        y = 424
        for line in wrapped_title:
            draw.text((50, y), line, fill=dark_ink, font=title_font)
            y += 48

        y_a = 710
        for line in wrapped_author:
            draw.text((50, y_a), line, fill=(82, 82, 91), font=author_font)
            y_a += 30

        draw.text((50, 826), "LIBRORA UNIVERSITY PRESS", fill=accent, font=meta_font)

    else:
        # Style 4: Editorial Arch & Emblem
        draw.rounded_rectangle([(54, 54), (546, 846)], radius=24, fill=secondary, outline=accent, width=2)
        draw.pieslice([(160, 110), (440, 390)], start=180, end=360, fill=accent)
        draw.rectangle([(160, 250), (440, 260)], fill=primary)

        draw.text((92, 90), f"{language}  •  {source_type}", fill=muted, font=meta_font)

        y = 320
        for line in wrapped_title:
            draw.text((88, y), line, fill=ink, font=title_font)
            y += 50

        draw.rectangle([(88, 610), (512, 613)], fill=accent)
        y_a = 636
        for line in wrapped_author:
            draw.text((88, y_a), line, fill=muted, font=author_font)
            y_a += 32

        draw.text((88, 780), category_name.upper(), fill=accent, font=meta_font)
        draw.text((88, 806), "LIBRORA ENTERPRISE", fill=ink, font=badge_font)

    img.save(dest_path, format="PNG")


def _generate_sample_pdf(
    dest_path: Path,
    title: str,
    author_line: str,
    category_name: str,
    subject: str,
    language: str,
    isbn: str,
    pages_count: int = 5,
) -> None:
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    if dest_path.exists() and dest_path.stat().st_size > 0:
        return

    regular_font, bold_font = _register_pdf_fonts()
    pdf = canvas.Canvas(str(dest_path), pagesize=A4)
    page_w, page_h = A4

    # Page 1: Title page
    pdf.setTitle(title)
    pdf.setAuthor(author_line)
    pdf.setSubject(subject)

    pdf.setFillColorRGB(0.08, 0.16, 0.30)
    pdf.rect(0, page_h - 40 * mm, page_w, 40 * mm, fill=1, stroke=0)

    pdf.setFillColorRGB(1, 1, 1)
    pdf.setFont(bold_font, 14)
    pdf.drawString(25 * mm, page_h - 20 * mm, "LIBRORA ENTERPRISE — DIGITAL LIBRARY EDITION")
    pdf.setFont(regular_font, 10)
    pdf.drawString(25 * mm, page_h - 28 * mm, f"Category: {category_name}  |  Language: {language}  |  ISBN: {isbn}")

    pdf.setFillColorRGB(0.10, 0.12, 0.16)
    pdf.setFont(bold_font, 22)
    y = page_h - 75 * mm
    for line in textwrap.wrap(title, width=38):
        pdf.drawString(25 * mm, y, line)
        y -= 10 * mm

    pdf.setFont(regular_font, 13)
    pdf.setFillColorRGB(0.25, 0.30, 0.38)
    pdf.drawString(25 * mm, y - 6 * mm, f"By {author_line}")

    pdf.setFont(regular_font, 11)
    pdf.setFillColorRGB(0.20, 0.22, 0.25)
    intro_lines = textwrap.wrap(
        (
            f"This sample academic edition of '{title}' is generated for the LIBRORA Enterprise "
            f"digital reading platform. It contains structured multi-page text designed for "
            f"PDF.js rendering, full-text search, bookmarking, note-taking, and text highlighting "
            f"across {pages_count} readable chapters in {subject}."
        ),
        width=82,
    )
    y_intro = y - 28 * mm
    for line in intro_lines:
        pdf.drawString(25 * mm, y_intro, line)
        y_intro -= 6.5 * mm

    # Table of Contents on Title Page
    y_toc = y_intro - 10 * mm
    pdf.setFont(bold_font, 12)
    pdf.setFillColorRGB(0.10, 0.20, 0.36)
    pdf.drawString(25 * mm, y_toc, "Table of Contents")
    y_toc -= 7 * mm
    pdf.setFont(regular_font, 10)
    pdf.setFillColorRGB(0.22, 0.25, 0.30)
    toc_entries = [
        "1. Foundations and Core Principles ........................................... p. 2",
        "2. Methodology and Key Models ............................................... p. 3",
        "3. Applied Analysis and Practice .............................................. p. 4",
        "4. Contemporary Perspectives and Synthesis .............................. p. 5",
        "5. Reference Summary and Further Reading ............................... p. 6",
    ]
    for entry in toc_entries[: max(1, pages_count - 1)]:
        pdf.drawString(25 * mm, y_toc, entry)
        y_toc -= 6 * mm

    pdf.setFont(regular_font, 9)
    pdf.setFillColorRGB(0.45, 0.48, 0.52)
    pdf.drawString(25 * mm, 18 * mm, "LIBRORA Enterprise Sample PDF — Page 1")
    pdf.showPage()

    # Subsequent chapter pages
    chapter_topics = [
        ("Chapter 1: Foundations and Core Principles", "foundational concepts, historical context, and analytical frameworks"),
        ("Chapter 2: Methodology and Key Models", "structured methodologies, formal notation, and comparative case studies"),
        ("Chapter 3: Applied Analysis and Practice", "real-world applications, critical evaluation, and problem-solving strategies"),
        ("Chapter 4: Contemporary Perspectives and Synthesis", "modern research directions, interdisciplinary links, and review exercises"),
        ("Chapter 5: Reference Summary and Further Reading", "consolidated key terms, bibliography notes, and seminar discussion prompts"),
    ]

    for page_idx in range(2, pages_count + 1):
        ch_title, ch_focus = chapter_topics[(page_idx - 2) % len(chapter_topics)]

        pdf.setFillColorRGB(0.10, 0.20, 0.36)
        pdf.setFont(bold_font, 16)
        pdf.drawString(25 * mm, page_h - 28 * mm, ch_title)

        pdf.setStrokeColorRGB(0.75, 0.80, 0.88)
        pdf.line(25 * mm, page_h - 32 * mm, page_w - 25 * mm, page_h - 32 * mm)

        paragraphs = [
            (
                f"In this section of {title}, we examine {ch_focus} within the broader discipline "
                f"of {subject}. Students and researchers rely on clear conceptual definitions to "
                f"connect theoretical models with empirical observations."
            ),
            (
                f"Section {page_idx - 1}.1 highlights primary arguments advanced by {author_line}. "
                f"Careful reading of primary sources encourages structured note-taking, cross-referencing "
                f"between chapters, and active synthesis during university seminars."
            ),
            (
                f"Section {page_idx - 1}.2 presents worked examples and practical checkpoints. "
                f"Consider how the principles introduced here interact with related materials in "
                f"{category_name}, and record key definitions using the LIBRORA annotation sidebar."
            ),
            (
                f"Key Takeaways for Page {page_idx}: (1) Verify core terminology and assumptions; "
                f"(2) Compare theoretical predictions against documented evidence; "
                f"(3) Bookmark critical passages for exam preparation and literature reviews."
            ),
        ]

        y_text = page_h - 46 * mm
        pdf.setFillColorRGB(0.15, 0.17, 0.20)
        pdf.setFont(regular_font, 11)
        for para in paragraphs:
            for line in textwrap.wrap(para, width=82):
                pdf.drawString(25 * mm, y_text, line)
                y_text -= 6.5 * mm
            y_text -= 5 * mm

        pdf.setFont(regular_font, 9)
        pdf.setFillColorRGB(0.45, 0.48, 0.52)
        pdf.drawString(25 * mm, 18 * mm, f"{title} — Page {page_idx} of {pages_count}")
        pdf.showPage()

    pdf.save()


class Command(BaseCommand):
    help = "Idempotently seed LIBRORA Enterprise with demo users, catalog books, media files, and activity data."

    def add_arguments(self, parser):
        parser.add_argument(
            "--refresh-covers",
            action="store_true",
            help="Force regeneration of all 12 editorial book cover PNGs and sync localized demo titles.",
        )

    @transaction.atomic
    def handle(self, *args, **options):
        refresh_covers = bool(options.get("refresh_covers"))
        self.stdout.write("Seeding LIBRORA Enterprise...")

        # 1. Users
        users_spec = [
            {
                "username": "student",
                "password": "Student123!",
                "email": "student@librora.edu.kz",
                "first_name": "Aruzhan",
                "last_name": "Nurlan",
                "role": User.Role.STUDENT,
                "student_id": "STU-2026-001",
                "department": "Computer Science",
                "reading_goal_books": 15,
                "is_staff": False,
                "is_superuser": False,
            },
            {
                "username": "librarian",
                "password": "Librarian123!",
                "email": "librarian@librora.edu.kz",
                "first_name": "Dana",
                "last_name": "Suleimenova",
                "role": User.Role.LIBRARIAN,
                "student_id": None,
                "department": "Central University Library",
                "reading_goal_books": 24,
                "is_staff": True,
                "is_superuser": False,
            },
            {
                "username": "admin",
                "password": "Admin123!",
                "email": "admin@librora.edu.kz",
                "first_name": "Arman",
                "last_name": "Kassymov",
                "role": User.Role.ADMIN,
                "student_id": None,
                "department": "Library Administration",
                "reading_goal_books": 20,
                "is_staff": True,
                "is_superuser": True,
            },
        ]

        users = {}
        for spec in users_spec:
            password = spec.pop("password")
            username = spec.pop("username")
            user, created = User.objects.get_or_create(username=username, defaults=spec)
            if created:
                user.set_password(password)
                user.save()
            else:
                changed = False
                for field, value in spec.items():
                    if getattr(user, field) != value:
                        setattr(user, field, value)
                        changed = True
                if changed:
                    user.save()
            users[username] = user

        student = users["student"]
        librarian = users["librarian"]
        admin_user = users["admin"]

        # 2. Categories
        categories_spec = [
            ("Computer Science", "computer-science", "Algorithms, software architecture, AI, and distributed systems.", "cpu"),
            ("Mathematics", "mathematics", "Linear algebra, calculus, probability, and discrete mathematics.", "sigma"),
            ("World Literature", "world-literature", "Classic and modern literary works from around the globe.", "book-open"),
            ("Kazakh Literature & History", "kazakh-literature-history", "Foundational works of Kazakh literature, philosophy, and steppe history.", "landmark"),
            ("Economics & Management", "economics-management", "Macroeconomics, corporate finance, and strategic management.", "trending-up"),
            ("Physics & Engineering", "physics-engineering", "Classical mechanics, electromagnetism, and modern engineering.", "atom"),
            ("Psychology & Self-Dev", "psychology-self-dev", "Cognitive psychology, decision science, and habit design.", "brain"),
        ]
        categories = {}
        for name, slug, desc, icon in categories_spec:
            cat, _ = Category.objects.get_or_create(
                slug=slug,
                defaults={"name": name, "description": desc, "icon": icon},
            )
            categories[slug] = cat

        # 3. Authors (12 authors)
        authors_spec = [
            ("Thomas H. Cormen", "thomas-h-cormen", "Professor of Computer Science and co-author of classic algorithms texts.", "United States"),
            ("Martin Kleppmann", "martin-kleppmann", "Researcher in distributed systems and data-intensive architectures.", "United Kingdom"),
            ("Gilbert Strang", "gilbert-strang", "Mathematician renowned for linear algebra pedagogy at MIT.", "United States"),
            ("Abai Kunanbaiuly", "abai-kunanbaiuly", "Great Kazakh poet, composer, and philosopher.", "Kazakhstan"),
            ("Mukhtar Auezov", "mukhtar-auezov", "Prominent Kazakh writer, scholar, and author of The Path of Abai.", "Kazakhstan"),
            ("Ilyas Yesenberlin", "ilyas-yesenberlin", "Celebrated Kazakh historical novelist.", "Kazakhstan"),
            ("Fyodor Dostoevsky", "fyodor-dostoevsky", "Master of psychological realism in Russian and world literature.", "Russia"),
            ("Leo Tolstoy", "leo-tolstoy", "Russian novelist and thinker known for epic realist works.", "Russia"),
            ("George Orwell", "george-orwell", "English novelist, essayist, and political critic.", "United Kingdom"),
            ("N. Gregory Mankiw", "n-gregory-mankiw", "Macroeconomist and author of foundational economics textbooks.", "United States"),
            ("Richard P. Feynman", "richard-p-feynman", "Nobel laureate in Physics and celebrated science educator.", "United States"),
            ("Kanysh Satpayev", "kanysh-satpayev", "Pioneer of Kazakh geology and first President of the Academy of Sciences of Kazakhstan.", "Kazakhstan"),
            ("James Clear", "james-clear", "Author and researcher focused on habit formation and continuous improvement.", "United States"),
            ("Daniel Kahneman", "daniel-kahneman", "Nobel laureate psychologist and pioneer of behavioral economics.", "Israel"),
            ("Yuval Noah Harari", "yuval-noah-harari", "Historian and author of global bestsellers on human history.", "Israel"),
            ("Robert C. Martin", "robert-c-martin", "Software engineer and author of Clean Code and software craftsmanship classics.", "United States"),
            ("Aditya Bhargava", "aditya-bhargava", "Software engineer and visual educator in algorithms.", "United States"),
            ("Михаил Булгаков", "mikhail-bulgakov", "Russian novelist and playwright celebrated for The Master and Margarita.", "Russia"),
            ("Антуан де Сент-Экзюпери", "antoine-de-saint-exupery", "French writer, poet, and aviator, author of The Little Prince.", "France"),
            ("F. Scott Fitzgerald", "f-scott-fitzgerald", "American novelist of the Jazz Age and author of The Great Gatsby.", "United States"),
            ("Әбдіжәміл Нұрпейісов", "abdizhamil-nurpeisov", "People's Writer of Kazakhstan and author of Blood and Sweat.", "Kazakhstan"),
            ("Сәбит Мұқанов", "sabit-mukanov", "Classic Kazakh writer, poet, and academician.", "Kazakhstan"),
            ("Peter Thiel", "peter-thiel", "Entrepreneur, investor, and author of Zero to One.", "United States"),
            ("Ian Goodfellow", "ian-goodfellow", "Machine learning researcher and lead author of Deep Learning.", "United States"),
            ("Harold Abelson & Gerald Jay Sussman", "abelson-sussman", "MIT professors and authors of SICP.", "United States"),
            ("James F. Kurose & Keith W. Ross", "kurose-ross", "Computer networking educators and textbook authors.", "United States"),
            ("Remzi Arpaci-Dusseau", "remzi-arpaci-dusseau", "Professor of Computer Science at UW-Madison.", "United States"),
            ("Andrew Hunt & David Thomas", "hunt-thomas", "Software craftsmanship pioneers and authors of The Pragmatic Programmer.", "United States"),
            ("Alex Xu", "alex-xu", "Distributed systems engineer and technical author.", "United States"),
            ("Eric Matthes", "eric-matthes", "Educator and author of Python Crash Course.", "United States"),
            ("Luciano Ramalho", "luciano-ramalho", "Python Software Foundation Fellow and author of Fluent Python.", "Brazil"),
            ("Жүсіпбек Аймауытов", "zhusipbek-aimauytov", "Classic Kazakh novelist, playwright, and educator.", "Kazakhstan"),
            ("Ғабит Мүсірепов", "gabit-musirepov", "People's Writer of Kazakhstan and master of Kazakh prose.", "Kazakhstan"),
            ("Бердібек Соқпақбаев", "berdibek-sokpakbayev", "Beloved Kazakh author of My Name is Kozha.", "Kazakhstan"),
            ("Aldous Huxley", "aldous-huxley", "English writer and philosopher known for Brave New World.", "United Kingdom"),
            ("Harper Lee", "harper-lee", "Pulitzer Prize-winning American novelist.", "United States"),
            ("Габриэль Гарсиа Маркес", "gabriel-garcia-marquez", "Nobel Prize-winning Colombian novelist.", "Colombia"),
            ("Eric Ries", "eric-ries", "Entrepreneur and creator of the Lean Startup movement.", "United States"),
            ("Jim Collins", "jim-collins", "Business researcher and author of Good to Great.", "United States"),
            ("Ray Dalio", "ray-dalio", "Investor, Bridgewater founder, and author of Principles.", "United States"),
            ("Morgan Housel", "morgan-housel", "Financial writer and author of The Psychology of Money.", "United States"),
            ("Benjamin Graham", "benjamin-graham", "Economist and father of value investing.", "United Kingdom"),
            ("Michael E. Porter", "michael-e-porter", "Harvard Business School professor and strategy theorist.", "United States"),
            ("Stephen Hawking", "stephen-hawking", "Theoretical physicist and cosmologist at Cambridge.", "United Kingdom"),
            ("Neil deGrasse Tyson", "neil-degrasse-tyson", "Astrophysicist and science communicator.", "United States"),
            ("Don Norman", "don-norman", "Design theorist and pioneer of human-centered design.", "United States"),
            ("Carl Sagan", "carl-sagan", "Astronomer, planetary scientist, and author of Cosmos.", "United States"),
            ("Paul Horowitz & Winfield Hill", "horowitz-hill", "Physicists and authors of The Art of Electronics.", "United States"),
            ("Cal Newport", "cal-newport", "Computer science professor at Georgetown and author of Deep Work.", "United States"),
            ("Viktor E. Frankl", "viktor-frankl", "Neurologist, psychiatrist, and founder of logotherapy.", "Austria"),
            ("Mihaly Csikszentmihalyi", "mihaly-csikszentmihalyi", "Psychologist known for research on flow and creativity.", "Hungary"),
            ("Daniel Goleman", "daniel-goleman", "Psychologist and science journalist known for Emotional Intelligence.", "United States"),
            ("Carol S. Dweck", "carol-dweck", "Stanford psychologist renowned for growth mindset research.", "United States"),
            ("Sheldon Axler", "sheldon-axler", "Mathematician and author of Linear Algebra Done Right.", "United States"),
            ("Ronald Graham, Donald Knuth & Oren Patashnik", "graham-knuth-patashnik", "Pioneers of discrete mathematics and computer science.", "United States"),
            ("George Pólya", "george-polya", "Hungarian mathematician famous for problem-solving heuristics.", "Hungary"),
            ("Michael Spivak", "michael-spivak", "Mathematician celebrated for rigorous calculus exposition.", "United States"),
            ("Joseph K. Blitzstein & Jessica Hwang", "blitzstein-hwang", "Harvard statisticians and authors of Introduction to Probability.", "United States"),
        ]
        authors = {}
        for full_name, slug, bio, country in authors_spec:
            author, _ = Author.objects.get_or_create(
                slug=slug,
                defaults={"full_name": full_name, "bio": bio, "country": country},
            )
            authors[slug] = author

        # 4. Books (12 demo books)
        books_spec = [
            {
                "title": "Алгоритмдер мен деректер құрылымы",
                "slug": "intro-algorithms-data-structures",
                "authors": ["thomas-h-cormen"],
                "category": "computer-science",
                "isbn": "978-0-262-04630-5",
                "publisher": "MIT / KazNU Academic Press",
                "publication_year": 2022,
                "subject": "Algorithms & Complexity",
                "language": Book.Language.KZ,
                "source_type": Book.SourceType.UNIVERSITY,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 342,
                "description": "[Sample Edition] Сұрыптау, граф алгоритмдері және динамикалық бағдарламалау бойынша іргелі университеттік оқулық.",
            },
            {
                "title": "Designing Data-Intensive Applications",
                "slug": "designing-data-intensive-applications",
                "authors": ["martin-kleppmann"],
                "category": "computer-science",
                "isbn": "978-1-449-37332-0",
                "publisher": "O'Reilly Academic",
                "publication_year": 2021,
                "subject": "Distributed Systems",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.UNIVERSITY,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 289,
                "description": "[Sample Edition] Architectural guide to reliable, scalable, and maintainable storage engines, replication, and stream processing.",
            },
            {
                "title": "Высшая математика и линейная алгебра",
                "slug": "linear-algebra-and-applications",
                "authors": ["gilbert-strang"],
                "category": "mathematics",
                "isbn": "978-0-980-23277-6",
                "publisher": "Университетское издательство",
                "publication_year": 2020,
                "subject": "Linear Algebra",
                "language": Book.Language.RU,
                "source_type": Book.SourceType.UNIVERSITY,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 215,
                "description": "[Sample Edition] Фундаментальный университетский курс по векторным пространствам, матрицам и собственным значениям.",
            },
            {
                "title": "Қара сөздер",
                "slug": "abai-qara-sozder",
                "authors": ["abai-kunanbaiuly"],
                "category": "kazakh-literature-history",
                "isbn": "978-6-010-12345-1",
                "publisher": "Almaty Academic Press",
                "publication_year": 2019,
                "subject": "Kazakh Philosophy & Literature",
                "language": Book.Language.KZ,
                "source_type": Book.SourceType.WORLD,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 412,
                "description": "[Sample Edition] Абай Құнанбайұлының білім, адамгершілік және қоғам туралы философиялық толғамдары.",
            },
            {
                "title": "Абай жолы",
                "slug": "abai-zholy-path-of-abai",
                "authors": ["mukhtar-auezov"],
                "category": "kazakh-literature-history",
                "isbn": "978-6-010-23456-2",
                "publisher": "Жазушы баспасы",
                "publication_year": 2018,
                "subject": "Kazakh Epic Novel",
                "language": Book.Language.KZ,
                "source_type": Book.SourceType.WORLD,
                "pages_count": 6,
                "format": Book.Format.BOTH,
                "views_count": 376,
                "description": "[Sample Edition] ХІХ ғасырдағы қазақ даласының өмірі мен ұлы Абайдың тағдырын бейнелейтін роман-эпопея.",
            },
            {
                "title": "Көшпенділер",
                "slug": "koshpendiler-the-nomads",
                "authors": ["ilyas-yesenberlin"],
                "category": "kazakh-literature-history",
                "isbn": "978-6-010-34567-3",
                "publisher": "Steppe Heritage Press",
                "publication_year": 2020,
                "subject": "History of the Kazakh Khanate",
                "language": Book.Language.KZ,
                "source_type": Book.SourceType.WORLD,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 298,
                "description": "[Sample Edition] Қазақ хандығының қалыптасуы мен тарихын баяндайтын тарихи трилогия.",
            },
            {
                "title": "Преступление и наказание",
                "slug": "crime-and-punishment",
                "authors": ["fyodor-dostoevsky"],
                "category": "world-literature",
                "isbn": "978-5-389-04926-0",
                "publisher": "Классическая библиотека",
                "publication_year": 2017,
                "subject": "Russian Classic Literature",
                "language": Book.Language.RU,
                "source_type": Book.SourceType.WORLD,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 264,
                "description": "[Sample Edition] Учебное издание знаменитого психологического романа Ф. М. Достоевского.",
            },
            {
                "title": "Война и мир (Избранные главы)",
                "slug": "war-and-peace-selected",
                "authors": ["leo-tolstoy"],
                "category": "world-literature",
                "isbn": "978-5-389-06256-6",
                "publisher": "Классическая библиотека",
                "publication_year": 2019,
                "subject": "Historical Fiction",
                "language": Book.Language.RU,
                "source_type": Book.SourceType.WORLD,
                "pages_count": 6,
                "format": Book.Format.BOTH,
                "views_count": 198,
                "description": "[Sample Edition] Комментированное собрание избранных глав романа-эпопеи Л. Н. Толстого.",
            },
            {
                "title": "Nineteen Eighty-Four (1984)",
                "slug": "nineteen-eighty-four",
                "authors": ["george-orwell"],
                "category": "world-literature",
                "isbn": "978-0-141-03614-4",
                "publisher": "Penguin Academic Classics",
                "publication_year": 2021,
                "subject": "Political Dystopian Fiction",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.WORLD,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 331,
                "description": "[Sample Edition] Critical academic edition examining surveillance, language, and civic freedom.",
            },
            {
                "title": "Principles of Macroeconomics",
                "slug": "principles-of-macroeconomics",
                "authors": ["n-gregory-mankiw"],
                "category": "economics-management",
                "isbn": "978-0-357-13349-1",
                "publisher": "Cengage University",
                "publication_year": 2023,
                "subject": "Macroeconomics",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.UNIVERSITY,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 184,
                "description": "[Sample Edition] Undergraduate textbook on GDP, monetary policy, inflation, and open-economy macroeconomics.",
            },
            {
                "title": "The Feynman Lectures on Physics: Mechanics",
                "slug": "feynman-lectures-mechanics",
                "authors": ["richard-p-feynman"],
                "category": "physics-engineering",
                "isbn": "978-0-465-02493-3",
                "publisher": "Caltech Basic Books",
                "publication_year": 2020,
                "subject": "Classical Mechanics & Radiation",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.UNIVERSITY,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 257,
                "description": "[Sample Edition] Celebrated university physics lectures introducing conservation laws, optics, and thermodynamics.",
            },
            {
                "title": "Минеральные ресурсы и геология Казахстана",
                "slug": "mineral-resources-geology-kazakhstan",
                "authors": ["kanysh-satpayev"],
                "category": "physics-engineering",
                "isbn": "978-6-010-45678-4",
                "publisher": "КазНТУ Пресс",
                "publication_year": 2021,
                "subject": "Geology & Earth Engineering",
                "language": Book.Language.RU,
                "source_type": Book.SourceType.UNIVERSITY,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 173,
                "description": "[Sample Edition] Академическая монография по металлогеническому прогнозированию и инженерной геологии Казахстана.",
            },
            {
                "title": "Атомные привычки",
                "slug": "atomic-habits",
                "authors": ["james-clear"],
                "category": "psychology-self-dev",
                "isbn": "978-0-735-21129-2",
                "publisher": "Avery / Питер",
                "publication_year": 2023,
                "subject": "Habit Formation & Productivity",
                "language": Book.Language.RU,
                "source_type": Book.SourceType.WORLD,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 468,
                "description": "[Sample Edition] Практическое руководство о том, как маленькие ежедневные изменения приводят к выдающимся результатам.",
            },
            {
                "title": "Думай медленно… решай быстро",
                "slug": "thinking-fast-and-slow",
                "authors": ["daniel-kahneman"],
                "category": "psychology-self-dev",
                "isbn": "978-0-374-53355-7",
                "publisher": "Farrar, Straus and Giroux / АСТ",
                "publication_year": 2022,
                "subject": "Cognitive Psychology & Behavioral Economics",
                "language": Book.Language.RU,
                "source_type": Book.SourceType.WORLD,
                "pages_count": 6,
                "format": Book.Format.BOTH,
                "views_count": 395,
                "description": "[Sample Edition] Классический труд нобелевского лауреата о двух системах мышления, когнитивных искажениях и принятии решений.",
            },
            {
                "title": "Sapiens: Краткая история человечества",
                "slug": "sapiens-brief-history",
                "authors": ["yuval-noah-harari"],
                "category": "world-literature",
                "isbn": "978-0-062-31609-7",
                "publisher": "Harper / Синдбад",
                "publication_year": 2021,
                "subject": "World History & Anthropology",
                "language": Book.Language.RU,
                "source_type": Book.SourceType.WORLD,
                "pages_count": 6,
                "format": Book.Format.BOTH,
                "views_count": 441,
                "description": "[Sample Edition] Увлекательная история эволюции человеческого общества от когнитивной революции до эпохи высоких технологий.",
            },
            {
                "title": "Чистый код",
                "slug": "clean-code",
                "authors": ["robert-c-martin"],
                "category": "computer-science",
                "isbn": "978-0-132-35088-4",
                "publisher": "Prentice Hall / Питер",
                "publication_year": 2022,
                "subject": "Software Engineering & Craftsmanship",
                "language": Book.Language.RU,
                "source_type": Book.SourceType.UNIVERSITY,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 428,
                "description": "[Sample Edition] Настольное руководство для программистов по написанию читаемого, тестируемого и поддерживаемого кода.",
            },
            {
                "title": "Грокаем алгоритмы",
                "slug": "grokking-algorithms",
                "authors": ["aditya-bhargava"],
                "category": "computer-science",
                "isbn": "978-1-617-29223-1",
                "publisher": "Manning / Питер",
                "publication_year": 2023,
                "subject": "Algorithms & Visual CS",
                "language": Book.Language.RU,
                "source_type": Book.SourceType.UNIVERSITY,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 405,
                "description": "[Sample Edition] Иллюстрированное пособие по бинарному поиску, графам, рекурсии и динамическому программированию.",
            },
            {
                "title": "Мастер и Маргарита",
                "slug": "master-and-margarita",
                "authors": ["mikhail-bulgakov"],
                "category": "world-literature",
                "isbn": "978-0-679-76080-1",
                "publisher": "Vintage / Азбука-Классика",
                "publication_year": 2020,
                "subject": "20th-Century Russian Literature",
                "language": Book.Language.RU,
                "source_type": Book.SourceType.WORLD,
                "pages_count": 6,
                "format": Book.Format.BOTH,
                "views_count": 389,
                "description": "[Sample Edition] Знаменитый философско-сатирический роман о добре и зле, творчестве, свободе и любви.",
            },
            {
                "title": "Маленький принц",
                "slug": "the-little-prince",
                "authors": ["antoine-de-saint-exupery"],
                "category": "world-literature",
                "isbn": "978-0-156-01219-5",
                "publisher": "Mariner Books / Эксмо",
                "publication_year": 2021,
                "subject": "World Classic Fiction",
                "language": Book.Language.RU,
                "source_type": Book.SourceType.WORLD,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 362,
                "description": "[Sample Edition] Поэтическая философская притча о дружбе, ответственности и умении видеть сердцем.",
            },
            {
                "title": "Великий Гэтсби",
                "slug": "the-great-gatsby",
                "authors": ["f-scott-fitzgerald"],
                "category": "world-literature",
                "isbn": "978-0-743-27356-5",
                "publisher": "Scribner / Азбука",
                "publication_year": 2020,
                "subject": "American Classic Literature",
                "language": Book.Language.RU,
                "source_type": Book.SourceType.WORLD,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 318,
                "description": "[Sample Edition] Классический роман эпохи джаза о мечте, амбициях и хрупкости иллюзий.",
            },
            {
                "title": "Қан мен тер",
                "slug": "qan-men-ter",
                "authors": ["abdizhamil-nurpeisov"],
                "category": "kazakh-literature-history",
                "isbn": "978-6-010-56789-5",
                "publisher": "Атамұра баспасы",
                "publication_year": 2021,
                "subject": "Kazakh Historical Trilogy",
                "language": Book.Language.KZ,
                "source_type": Book.SourceType.UNIVERSITY,
                "pages_count": 6,
                "format": Book.Format.BOTH,
                "views_count": 286,
                "description": "[Sample Edition] Арал өңірі балықшыларының тағдыры мен тарихи бетбұрыс кезеңін суреттейтін трилогия.",
            },
            {
                "title": "Ботагөз",
                "slug": "botagoz",
                "authors": ["sabit-mukanov"],
                "category": "kazakh-literature-history",
                "isbn": "978-6-010-67890-6",
                "publisher": "Жазушы баспасы",
                "publication_year": 2020,
                "subject": "Kazakh Classic Novel",
                "language": Book.Language.KZ,
                "source_type": Book.SourceType.UNIVERSITY,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 274,
                "description": "[Sample Edition] Қазақ әдебиетінің классикалық романы — білімге ұмтылған жастар мен дала тарихы туралы шығарма.",
            },
            {
                "title": "Zero to One",
                "slug": "zero-to-one",
                "authors": ["peter-thiel"],
                "category": "economics-management",
                "isbn": "978-0-804-13929-8",
                "publisher": "Crown Business",
                "publication_year": 2022,
                "subject": "Startups & Innovation Strategy",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.WORLD,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 354,
                "description": "[Sample Edition] Notes on startups, technological innovation, and building enduring value from scratch.",
            },
            {
                "title": "Deep Learning",
                "slug": "deep-learning-goodfellow",
                "authors": ["ian-goodfellow"],
                "category": "computer-science",
                "isbn": "978-0-262-03561-3",
                "publisher": "MIT Press",
                "publication_year": 2023,
                "subject": "Artificial Intelligence & Neural Networks",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.UNIVERSITY,
                "pages_count": 6,
                "format": Book.Format.BOTH,
                "views_count": 419,
                "description": "[Sample Edition] Authoritative graduate textbook covering deep feedforward networks, optimization, CNNs, and sequence models.",
            },
            # --- 36 New Real Books (Expanding Catalog to 60 Total) ---
            # Computer Science (+7)
            {
                "title": "Structure and Interpretation of Computer Programs (SICP)",
                "slug": "sicp-abelson-sussman",
                "authors": ["abelson-sussman"],
                "category": "computer-science",
                "isbn": "978-0-262-51087-5",
                "publisher": "MIT Press",
                "publication_year": 2024,
                "subject": "Programming Paradigms & Compilers",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.UNIVERSITY,
                "pages_count": 6,
                "format": Book.Format.BOTH,
                "views_count": 388,
                "description": "[Sample Edition] Foundational MIT textbook on abstraction, recursion, interpreters, and computational thinking.",
            },
            {
                "title": "Computer Networking: A Top-Down Approach",
                "slug": "computer-networking-kurose-ross",
                "authors": ["kurose-ross"],
                "category": "computer-science",
                "isbn": "978-0-136-68155-7",
                "publisher": "Pearson Academic",
                "publication_year": 2025,
                "subject": "Computer Networks & Protocols",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.UNIVERSITY,
                "pages_count": 6,
                "format": Book.Format.BOTH,
                "views_count": 364,
                "description": "[Sample Edition] Comprehensive university textbook exploring HTTP, TCP/IP, routing, and modern network security.",
            },
            {
                "title": "Operating Systems: Three Easy Pieces",
                "slug": "operating-systems-ostep",
                "authors": ["remzi-arpaci-dusseau"],
                "category": "computer-science",
                "isbn": "978-1-985-08659-3",
                "publisher": "Arpaci-Dusseau Books",
                "publication_year": 2024,
                "subject": "Operating Systems & Concurrency",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.UNIVERSITY,
                "pages_count": 6,
                "format": Book.Format.BOTH,
                "views_count": 371,
                "description": "[Sample Edition] Clear and practical guide to virtualization, concurrency, locks, and persistent file systems.",
            },
            {
                "title": "The Pragmatic Programmer",
                "slug": "the-pragmatic-programmer",
                "authors": ["hunt-thomas"],
                "category": "computer-science",
                "isbn": "978-0-135-95705-9",
                "publisher": "Addison-Wesley",
                "publication_year": 2025,
                "subject": "Software Engineering Craftsmanship",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.UNIVERSITY,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 436,
                "description": "[Sample Edition] Timeless engineering principles for writing adaptable, maintainable, and resilient software systems.",
            },
            {
                "title": "System Design Interview",
                "slug": "system-design-interview-alex-xu",
                "authors": ["alex-xu"],
                "category": "computer-science",
                "isbn": "978-1-736-04911-2",
                "publisher": "ByteByteGo Press",
                "publication_year": 2026,
                "subject": "Scalable Architecture & System Design",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.UNIVERSITY,
                "pages_count": 6,
                "format": Book.Format.BOTH,
                "views_count": 492,
                "description": "[Sample Edition] Step-by-step blueprints for scaling web services, rate limiters, news feeds, and distributed caches.",
            },
            {
                "title": "Python Crash Course",
                "slug": "python-crash-course",
                "authors": ["eric-matthes"],
                "category": "computer-science",
                "isbn": "978-1-718-50270-3",
                "publisher": "No Starch Press",
                "publication_year": 2025,
                "subject": "Python Programming",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.UNIVERSITY,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 451,
                "description": "[Sample Edition] Hands-on, project-based introduction to Python fundamentals, data visualization, and web apps.",
            },
            {
                "title": "Fluent Python",
                "slug": "fluent-python",
                "authors": ["luciano-ramalho"],
                "category": "computer-science",
                "isbn": "978-1-492-05635-5",
                "publisher": "O'Reilly Media",
                "publication_year": 2024,
                "subject": "Advanced Python & Concurrency",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.UNIVERSITY,
                "pages_count": 6,
                "format": Book.Format.BOTH,
                "views_count": 409,
                "description": "[Sample Edition] Deep dive into Python's data model, iterators, metaprogramming, typing, and asyncio.",
            },
            # Kazakh Literature & History (+4)
            {
                "title": "Абай жолы (2-том)",
                "slug": "abai-zholy-vol-2",
                "authors": ["mukhtar-auezov"],
                "category": "kazakh-literature-history",
                "isbn": "978-6-010-23457-9",
                "publisher": "Жазушы баспасы",
                "publication_year": 2024,
                "subject": "Kazakh Epic Novel",
                "language": Book.Language.KZ,
                "source_type": Book.SourceType.UNIVERSITY,
                "pages_count": 6,
                "format": Book.Format.BOTH,
                "views_count": 348,
                "description": "[Sample Edition] Мұхтар Әуезовтің «Абай жолы» роман-эпопеясының екінші томы — ақынның кемелдену кезеңі мен халық тағдыры.",
            },
            {
                "title": "Ақбілек",
                "slug": "aqbilek-aimauytov",
                "authors": ["zhusipbek-aimauytov"],
                "category": "kazakh-literature-history",
                "isbn": "978-6-010-78901-7",
                "publisher": "Атамұра баспасы",
                "publication_year": 2023,
                "subject": "Kazakh Classic Prose",
                "language": Book.Language.KZ,
                "source_type": Book.SourceType.UNIVERSITY,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 312,
                "description": "[Sample Edition] Жүсіпбек Аймауытовтың қазақ әдебиетіндегі алғашқы психологиялық романдарының бірі.",
            },
            {
                "title": "Ұлпан",
                "slug": "ulpan-musirepov",
                "authors": ["gabit-musirepov"],
                "category": "kazakh-literature-history",
                "isbn": "978-6-010-78902-4",
                "publisher": "Жазушы баспасы",
                "publication_year": 2024,
                "subject": "Kazakh Historical Novel",
                "language": Book.Language.KZ,
                "source_type": Book.SourceType.WORLD,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 329,
                "description": "[Sample Edition] Ғабит Мүсіреповтің қазақ әйелінің парасаты мен қайсарлығын бейнелейтін классикалық романы.",
            },
            {
                "title": "Менің атым Қожа",
                "slug": "menin-atym-qozha",
                "authors": ["berdibek-sokpakbayev"],
                "category": "kazakh-literature-history",
                "isbn": "978-6-010-78903-1",
                "publisher": "Балалар әдебиеті",
                "publication_year": 2025,
                "subject": "Kazakh Literature",
                "language": Book.Language.KZ,
                "source_type": Book.SourceType.WORLD,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 418,
                "description": "[Sample Edition] Бердібек Соқпақбаевтың балалық шақ, адалдық және арман туралы сүйікті хикаяты.",
            },
            # World Literature (+3)
            {
                "title": "Brave New World",
                "slug": "brave-new-world",
                "authors": ["aldous-huxley"],
                "category": "world-literature",
                "isbn": "978-0-060-85052-4",
                "publisher": "Harper Perennial",
                "publication_year": 2024,
                "subject": "Dystopian Fiction",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.WORLD,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 374,
                "description": "[Sample Edition] Aldous Huxley's visionary classic examining technology, conditioning, and human individuality.",
            },
            {
                "title": "To Kill a Mockingbird",
                "slug": "to-kill-a-mockingbird",
                "authors": ["harper-lee"],
                "category": "world-literature",
                "isbn": "978-0-060-93546-7",
                "publisher": "HarperCollins",
                "publication_year": 2023,
                "subject": "American Literature",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.WORLD,
                "pages_count": 6,
                "format": Book.Format.BOTH,
                "views_count": 391,
                "description": "[Sample Edition] Pulitzer Prize-winning novel exploring empathy, justice, and moral courage.",
            },
            {
                "title": "Сто лет одиночества",
                "slug": "one-hundred-years-of-solitude",
                "authors": ["gabriel-garcia-marquez"],
                "category": "world-literature",
                "isbn": "978-0-060-88328-7",
                "publisher": "АСТ / Harper",
                "publication_year": 2025,
                "subject": "Magical Realism",
                "language": Book.Language.RU,
                "source_type": Book.SourceType.WORLD,
                "pages_count": 6,
                "format": Book.Format.BOTH,
                "views_count": 382,
                "description": "[Sample Edition] Знаменитая семейная сага о городе Макондо и нескольких поколениях рода Буэндиа.",
            },
            # Economics & Management (+6)
            {
                "title": "The Lean Startup",
                "slug": "the-lean-startup",
                "authors": ["eric-ries"],
                "category": "economics-management",
                "isbn": "978-0-307-88789-4",
                "publisher": "Crown Business",
                "publication_year": 2024,
                "subject": "Entrepreneurship & Product Innovation",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.WORLD,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 367,
                "description": "[Sample Edition] How modern innovators use validated learning, rapid iteration, and MVP testing to build businesses.",
            },
            {
                "title": "Good to Great",
                "slug": "good-to-great",
                "authors": ["jim-collins"],
                "category": "economics-management",
                "isbn": "978-0-066-62099-2",
                "publisher": "HarperBusiness",
                "publication_year": 2023,
                "subject": "Corporate Strategy & Leadership",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.WORLD,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 344,
                "description": "[Sample Edition] Empirical management study examining why some organizations make the leap to enduring excellence.",
            },
            {
                "title": "Principles: Life and Work",
                "slug": "principles-ray-dalio",
                "authors": ["ray-dalio"],
                "category": "economics-management",
                "isbn": "978-1-501-12402-0",
                "publisher": "Simon & Schuster",
                "publication_year": 2025,
                "subject": "Decision Making & Management",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.WORLD,
                "pages_count": 6,
                "format": Book.Format.BOTH,
                "views_count": 412,
                "description": "[Sample Edition] Structured decision-making frameworks and radical transparency principles from Ray Dalio.",
            },
            {
                "title": "The Psychology of Money",
                "slug": "the-psychology-of-money",
                "authors": ["morgan-housel"],
                "category": "economics-management",
                "isbn": "978-0-857-19768-9",
                "publisher": "Harriman House",
                "publication_year": 2026,
                "subject": "Behavioral Finance & Wealth",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.WORLD,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 484,
                "description": "[Sample Edition] Timeless lessons on wealth, compounding, risk, and how human behavior shapes financial outcomes.",
            },
            {
                "title": "The Intelligent Investor",
                "slug": "the-intelligent-investor",
                "authors": ["benjamin-graham"],
                "category": "economics-management",
                "isbn": "978-0-060-55566-5",
                "publisher": "HarperBusiness",
                "publication_year": 2024,
                "subject": "Investment Analysis",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.UNIVERSITY,
                "pages_count": 6,
                "format": Book.Format.BOTH,
                "views_count": 359,
                "description": "[Sample Edition] Definitive guide to value investing, margin of safety, and long-term portfolio discipline.",
            },
            {
                "title": "Конкурентная стратегия",
                "slug": "competitive-strategy-porter",
                "authors": ["michael-e-porter"],
                "category": "economics-management",
                "isbn": "978-0-684-84148-9",
                "publisher": "Альпина Паблишер",
                "publication_year": 2025,
                "subject": "Strategic Management",
                "language": Book.Language.RU,
                "source_type": Book.SourceType.UNIVERSITY,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 321,
                "description": "[Sample Edition] Методика анализа отраслей и конкурентов: пять сил Портера и позиционирование компаний.",
            },
            # Physics & Engineering (+6)
            {
                "title": "A Brief History of Time",
                "slug": "a-brief-history-of-time",
                "authors": ["stephen-hawking"],
                "category": "physics-engineering",
                "isbn": "978-0-553-38016-3",
                "publisher": "Bantam Books",
                "publication_year": 2024,
                "subject": "Cosmology & Theoretical Physics",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.WORLD,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 463,
                "description": "[Sample Edition] Stephen Hawking's landmark exploration of black holes, spacetime, and the origin of the universe.",
            },
            {
                "title": "Six Easy Pieces",
                "slug": "six-easy-pieces-feynman",
                "authors": ["richard-p-feynman"],
                "category": "physics-engineering",
                "isbn": "978-0-465-02527-5",
                "publisher": "Basic Books",
                "publication_year": 2023,
                "subject": "Foundations of Physics",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.UNIVERSITY,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 339,
                "description": "[Sample Edition] Six accessible lectures introducing atoms, energy conservation, gravitation, and quantum behavior.",
            },
            {
                "title": "Astrophysics for People in a Hurry",
                "slug": "astrophysics-for-people-in-a-hurry",
                "authors": ["neil-degrasse-tyson"],
                "category": "physics-engineering",
                "isbn": "978-0-393-60939-4",
                "publisher": "W. W. Norton",
                "publication_year": 2025,
                "subject": "Astrophysics",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.WORLD,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 402,
                "description": "[Sample Edition] Crisp, engaging tour of dark matter, dark energy, exoplanets, and cosmic evolution.",
            },
            {
                "title": "The Design of Everyday Things",
                "slug": "the-design-of-everyday-things",
                "authors": ["don-norman"],
                "category": "physics-engineering",
                "isbn": "978-0-465-05065-9",
                "publisher": "Basic Books",
                "publication_year": 2025,
                "subject": "Industrial & Human-Centered Design",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.UNIVERSITY,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 427,
                "description": "[Sample Edition] Essential engineering and product design guide on affordances, signifiers, and usability.",
            },
            {
                "title": "Cosmos",
                "slug": "cosmos-carl-sagan",
                "authors": ["carl-sagan"],
                "category": "physics-engineering",
                "isbn": "978-0-345-53943-4",
                "publisher": "Ballantine Books",
                "publication_year": 2024,
                "subject": "Astronomy & History of Science",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.WORLD,
                "pages_count": 6,
                "format": Book.Format.BOTH,
                "views_count": 378,
                "description": "[Sample Edition] Sweeping celebration of scientific discovery, planetary exploration, and our place in the universe.",
            },
            {
                "title": "The Art of Electronics",
                "slug": "the-art-of-electronics",
                "authors": ["horowitz-hill"],
                "category": "physics-engineering",
                "isbn": "978-0-521-80926-9",
                "publisher": "Cambridge University Press",
                "publication_year": 2026,
                "subject": "Electrical Engineering & Circuits",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.UNIVERSITY,
                "pages_count": 6,
                "format": Book.Format.BOTH,
                "views_count": 352,
                "description": "[Sample Edition] Authoritative reference on analog and digital circuit design for university labs and engineers.",
            },
            # Psychology & Self-Dev (+5)
            {
                "title": "Deep Work",
                "slug": "deep-work-cal-newport",
                "authors": ["cal-newport"],
                "category": "psychology-self-dev",
                "isbn": "978-1-455-58669-1",
                "publisher": "Grand Central Publishing",
                "publication_year": 2025,
                "subject": "Focus & Cognitive Productivity",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.WORLD,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 476,
                "description": "[Sample Edition] Rules for focused success in a distracted world — mastering deliberate practice and concentration.",
            },
            {
                "title": "Man's Search for Meaning",
                "slug": "mans-search-for-meaning",
                "authors": ["viktor-frankl"],
                "category": "psychology-self-dev",
                "isbn": "978-0-807-01427-1",
                "publisher": "Beacon Press",
                "publication_year": 2024,
                "subject": "Existential Psychology",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.WORLD,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 445,
                "description": "[Sample Edition] Viktor Frankl's profound memoir and introduction to logotherapy and human resilience.",
            },
            {
                "title": "Flow: The Psychology of Optimal Experience",
                "slug": "flow-csikszentmihalyi",
                "authors": ["mihaly-csikszentmihalyi"],
                "category": "psychology-self-dev",
                "isbn": "978-0-061-33920-2",
                "publisher": "Harper Perennial",
                "publication_year": 2024,
                "subject": "Positive Psychology",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.WORLD,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 366,
                "description": "[Sample Edition] Landmark research into the state of optimal concentration, intrinsic motivation, and creativity.",
            },
            {
                "title": "Эмоциональный интеллект",
                "slug": "emotional-intelligence-goleman",
                "authors": ["daniel-goleman"],
                "category": "psychology-self-dev",
                "isbn": "978-0-553-38371-3",
                "publisher": "МИФ / Bantam",
                "publication_year": 2025,
                "subject": "Social & Emotional Psychology",
                "language": Book.Language.RU,
                "source_type": Book.SourceType.WORLD,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 389,
                "description": "[Sample Edition] Почему эмоциональный интеллект часто значит для успеха и лидерства больше, чем IQ.",
            },
            {
                "title": "Mindset: The New Psychology of Success",
                "slug": "mindset-carol-dweck",
                "authors": ["carol-dweck"],
                "category": "psychology-self-dev",
                "isbn": "978-0-345-47232-8",
                "publisher": "Ballantine Books",
                "publication_year": 2026,
                "subject": "Learning Psychology",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.WORLD,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 431,
                "description": "[Sample Edition] Research-backed guide on cultivating a growth mindset in academics, leadership, and life.",
            },
            # Mathematics (+5)
            {
                "title": "Linear Algebra Done Right",
                "slug": "linear-algebra-done-right",
                "authors": ["sheldon-axler"],
                "category": "mathematics",
                "isbn": "978-3-031-41025-3",
                "publisher": "Springer",
                "publication_year": 2024,
                "subject": "Linear Algebra",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.UNIVERSITY,
                "pages_count": 6,
                "format": Book.Format.BOTH,
                "views_count": 379,
                "description": "[Sample Edition] Modern determinant-free approach to vector spaces, linear maps, eigenvalues, and inner products.",
            },
            {
                "title": "Concrete Mathematics",
                "slug": "concrete-mathematics-knuth",
                "authors": ["graham-knuth-patashnik"],
                "category": "mathematics",
                "isbn": "978-0-201-55802-9",
                "publisher": "Addison-Wesley",
                "publication_year": 2023,
                "subject": "Discrete Mathematics for CS",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.UNIVERSITY,
                "pages_count": 6,
                "format": Book.Format.BOTH,
                "views_count": 356,
                "description": "[Sample Edition] Essential mathematical foundation for computer science covering sums, recurrences, and combinatorics.",
            },
            {
                "title": "How to Solve It",
                "slug": "how-to-solve-it-polya",
                "authors": ["george-polya"],
                "category": "mathematics",
                "isbn": "978-0-691-16407-6",
                "publisher": "Princeton University Press",
                "publication_year": 2024,
                "subject": "Mathematical Problem Solving",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.UNIVERSITY,
                "pages_count": 5,
                "format": Book.Format.BOTH,
                "views_count": 394,
                "description": "[Sample Edition] Classic four-step heuristic method for attacking complex mathematical and analytical problems.",
            },
            {
                "title": "Calculus",
                "slug": "calculus-michael-spivak",
                "authors": ["michael-spivak"],
                "category": "mathematics",
                "isbn": "978-0-914-09891-1",
                "publisher": "Publish or Perish",
                "publication_year": 2025,
                "subject": "Mathematical Analysis & Calculus",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.UNIVERSITY,
                "pages_count": 6,
                "format": Book.Format.BOTH,
                "views_count": 368,
                "description": "[Sample Edition] Rigorous, proof-oriented university introduction to single-variable calculus and real analysis.",
            },
            {
                "title": "Introduction to Probability",
                "slug": "introduction-to-probability-blitzstein",
                "authors": ["blitzstein-hwang"],
                "category": "mathematics",
                "isbn": "978-1-138-36991-7",
                "publisher": "CRC Press",
                "publication_year": 2025,
                "subject": "Probability & Statistics",
                "language": Book.Language.EN,
                "source_type": Book.SourceType.UNIVERSITY,
                "pages_count": 6,
                "format": Book.Format.BOTH,
                "views_count": 385,
                "description": "[Sample Edition] Intuitive Harvard Stat 110 textbook on conditional probability, random variables, and Markov chains.",
            },
        ]

        media_root = Path(settings.MEDIA_ROOT)
        pro_book_prices = {
            "deep-learning-goodfellow": 2900,
            "the-art-of-electronics": 2800,
            "system-design-interview-alex-xu": 2600,
            "fluent-python": 2500,
            "the-pragmatic-programmer": 2400,
            "computer-networking-kurose-ross": 2400,
            "sicp-abelson-sussman": 2300,
            "clean-code": 2200,
            "principles-ray-dalio": 2200,
            "operating-systems-ostep": 2100,
            "the-psychology-of-money": 1900,
            "python-crash-course": 1800,
            "zero-to-one": 1600,
            "deep-work-cal-newport": 1500,
            "the-lean-startup": 1200,
        }
        books = []
        copy_counter = 1
        shelf_wings = ["A-1", "A-2", "B-1", "B-2", "C-1", "C-2"]

        for idx, spec in enumerate(books_spec):
            author_objs = [authors[a_slug] for a_slug in spec["authors"]]
            category_obj = categories[spec["category"]]
            author_line = ", ".join(a.full_name for a in author_objs)

            cover_rel = f"covers/{spec['slug']}.png"
            pdf_rel = f"books/{spec['slug']}.pdf"

            _generate_cover_image(
                dest_path=media_root / cover_rel,
                title=spec["title"],
                author_line=author_line,
                category_slug=category_obj.slug,
                category_name=category_obj.name,
                source_type=spec["source_type"],
                language=spec["language"],
                style_idx=idx,
                force=refresh_covers,
            )
            _generate_sample_pdf(
                dest_path=media_root / pdf_rel,
                title=spec["title"],
                author_line=author_line,
                category_name=category_obj.name,
                subject=spec["subject"],
                language=spec["language"],
                isbn=spec["isbn"],
                pages_count=spec["pages_count"],
            )

            is_pro_book = spec["slug"] in pro_book_prices
            price_kzt = pro_book_prices.get(spec["slug"], 0)
            book, _ = Book.objects.get_or_create(
                slug=spec["slug"],
                defaults={
                    "title": spec["title"],
                    "category": category_obj,
                    "description": spec["description"],
                    "isbn": spec["isbn"],
                    "publisher": spec["publisher"],
                    "publication_year": spec["publication_year"],
                    "subject": spec["subject"],
                    "language": spec["language"],
                    "source_type": spec["source_type"],
                    "pages_count": spec["pages_count"],
                    "format": spec["format"],
                    "cover_image": cover_rel,
                    "pdf_file": pdf_rel,
                    "is_available": True,
                    "is_pro": is_pro_book,
                    "price_kzt": price_kzt,
                    "views_count": spec["views_count"],
                },
            )
            book.authors.set(author_objs)
            if book.is_pro != is_pro_book or book.price_kzt != price_kzt:
                book.is_pro = is_pro_book
                book.price_kzt = price_kzt
                book.save(update_fields=["is_pro", "price_kzt"])
            if refresh_covers:
                book.title = spec["title"]
                book.description = spec["description"]
                book.publisher = spec["publisher"]
                book.language = spec["language"]
                book.cover_image = cover_rel
                book.pdf_file = pdf_rel
                book.save(update_fields=["title", "description", "publisher", "language", "cover_image", "pdf_file"])
            elif not book.cover_image or not book.pdf_file:
                if not book.cover_image:
                    book.cover_image = cover_rel
                if not book.pdf_file:
                    book.pdf_file = pdf_rel
                book.save(update_fields=["cover_image", "pdf_file"])
            books.append(book)

            # 2-3 physical copies for initial 24 books (preserving inventory IDs), 3-5 for expanded catalog
            copies_for_book = (3 if idx % 2 == 0 else 2) if idx < 24 else (3 + (idx % 3))
            wing = shelf_wings[idx % len(shelf_wings)]
            for c_num in range(1, copies_for_book + 1):
                inv_number = f"LIB-2026-{copy_counter:04d}"
                copy_counter += 1
                BookCopy.objects.get_or_create(
                    inventory_number=inv_number,
                    defaults={
                        "book": book,
                        "shelf_location": f"Wing {wing} / Shelf {c_num}",
                        "status": BookCopy.Status.AVAILABLE,
                    },
                )

        # 5. ReadingProgress & ReadingSessions for student
        progress_specs = [
            (books[0], 3, books[0].pages_count, 60.0, False),
            (books[1], 4, books[1].pages_count, 80.0, False),
            (books[3], books[3].pages_count, books[3].pages_count, 100.0, True),
            (books[8], 2, books[8].pages_count, 40.0, False),
        ]
        for book, curr_page, total_pages, pct, completed in progress_specs:
            ReadingProgress.objects.get_or_create(
                user=student,
                book=book,
                defaults={
                    "current_page": curr_page,
                    "total_pages": total_pages,
                    "progress_percent": pct,
                    "is_completed": completed,
                },
            )

        # Fixed UTC timestamps for idempotent sessions
        base_dt = timezone.make_aware(datetime(2026, 12, 1, 10, 0, 0))
        session_specs = [
            (books[0], base_dt + timedelta(days=1), 45, 2),
            (books[0], base_dt + timedelta(days=3), 35, 1),
            (books[1], base_dt + timedelta(days=4), 50, 2),
            (books[1], base_dt + timedelta(days=6), 40, 2),
            (books[3], base_dt + timedelta(days=8), 60, 5),
            (books[8], base_dt + timedelta(days=10), 30, 2),
        ]
        for book, started_at, duration, pages_read in session_specs:
            ReadingSession.objects.get_or_create(
                user=student,
                book=book,
                started_at=started_at,
                defaults={"duration_minutes": duration, "pages_read": pages_read},
            )

        # 6. Bookshelf & Collections
        shelf_specs = [
            (books[0], ShelfItem.Status.READING),
            (books[0], ShelfItem.Status.FAVORITE),
            (books[1], ShelfItem.Status.READING),
            (books[3], ShelfItem.Status.COMPLETED),
            (books[3], ShelfItem.Status.FAVORITE),
            (books[8], ShelfItem.Status.READING),
            (books[10], ShelfItem.Status.WANT_TO_READ),
        ]
        for book, status in shelf_specs:
            ShelfItem.objects.get_or_create(user=student, book=book, status=status)

        cs_col, _ = Collection.objects.get_or_create(
            user=student,
            name="CS Core Semester",
            defaults={"description": "Essential computer science and math references for this semester."},
        )
        for book in (books[0], books[1], books[2]):
            CollectionBook.objects.get_or_create(collection=cs_col, book=book)

        lit_col, _ = Collection.objects.get_or_create(
            user=student,
            name="Kazakh & World Classics",
            defaults={"description": "Curated literary works for weekend reading."},
        )
        for book in (books[3], books[4], books[8]):
            CollectionBook.objects.get_or_create(collection=lit_col, book=book)

        # 7. Annotations (Bookmarks, Notes, Highlights)
        bookmark_specs = [
            (books[0], 2, "Dynamic Programming Foundations"),
            (books[0], 3, "Graph Traversal Summary"),
            (books[1], 4, "Replication Trade-offs"),
            (books[3], 2, "Key Philosophical Reflection"),
        ]
        for book, page_num, label in bookmark_specs:
            Bookmark.objects.get_or_create(
                user=student,
                book=book,
                page_number=page_num,
                defaults={"label": label},
            )

        note_specs = [
            (
                books[0],
                2,
                "Asymptotic Complexity Recap",
                "Compare Big-O, Big-Theta, and Big-Omega bounds before the midterm.",
            ),
            (
                books[1],
                3,
                "Partitioning & Replication Notes",
                "Review leader-based vs leaderless replication trade-offs for distributed systems lab.",
            ),
            (
                books[3],
                2,
                "Abai on Lifelong Learning",
                "Strong emphasis on critical thinking, diligence, and civic responsibility.",
            ),
        ]
        for book, page_num, title, content in note_specs:
            Note.objects.get_or_create(
                user=student,
                book=book,
                title=title,
                defaults={"page_number": page_num, "content": content},
            )

        highlight_specs = [
            (
                books[0],
                2,
                "Students and researchers rely on clear conceptual definitions to connect theoretical models with empirical observations.",
                "yellow",
                "Important framing for lab report.",
            ),
            (
                books[1],
                3,
                "Careful reading of primary sources encourages structured note-taking and cross-referencing between chapters.",
                "green",
                "Good seminar quote.",
            ),
            (
                books[3],
                2,
                "Verify core terminology and assumptions before comparing theoretical predictions.",
                "blue",
                "",
            ),
        ]
        for book, page_num, text, color, note_text in highlight_specs:
            Highlight.objects.get_or_create(
                user=student,
                book=book,
                page_number=page_num,
                selected_text=text,
                defaults={"color": color, "note_text": note_text},
            )

        # 8. Reviews
        review_specs = [
            (books[0], student, 5, "Crystal-clear structure and indispensable for algorithm design courses."),
            (books[1], student, 5, "Best modern overview of distributed storage systems and data pipelines."),
            (books[3], student, 5, "Timeless philosophical insights that remain deeply relevant today."),
            (books[12], librarian, 5, "Actionable framework for building sustainable daily study habits."),
            (books[28], librarian, 5, "Essential system design reference for modern backend architecture."),
            (books[38], admin_user, 5, "Clear, memorable lessons on long-term financial thinking."),
            (books[41], librarian, 5, "Makes complex cosmology accessible and inspiring for every reader."),
            (books[47], admin_user, 5, "Transformative guide to focused study and deep concentration."),
            (books[52], librarian, 5, "Elegant, modern presentation of linear algebra."),
        ]
        for book, reviewer, rating, comment in review_specs:
            Review.objects.get_or_create(
                book=book,
                user=reviewer,
                defaults={"rating": rating, "comment": comment},
            )

        # 9. Circulation (Borrowings & Reservations)
        active_copy = BookCopy.objects.filter(book=books[0]).order_by("inventory_number").first()
        returned_copy = BookCopy.objects.filter(book=books[2]).order_by("inventory_number").first()
        reserved_copy = BookCopy.objects.filter(book=books[10]).order_by("inventory_number").first()

        if active_copy:
            Borrowing.objects.get_or_create(
                user=student,
                copy=active_copy,
                status=Borrowing.Status.ACTIVE,
                defaults={
                    "issued_by": librarian,
                    "borrowed_at": base_dt + timedelta(days=5),
                    "due_date": base_dt + timedelta(days=19),
                    "returned_at": None,
                },
            )
            if active_copy.status != BookCopy.Status.BORROWED:
                active_copy.status = BookCopy.Status.BORROWED
                active_copy.save(update_fields=["status"])

        if returned_copy:
            Borrowing.objects.get_or_create(
                user=student,
                copy=returned_copy,
                status=Borrowing.Status.RETURNED,
                defaults={
                    "issued_by": librarian,
                    "borrowed_at": base_dt - timedelta(days=14),
                    "due_date": base_dt,
                    "returned_at": base_dt - timedelta(days=2),
                },
            )

        if reserved_copy:
            Reservation.objects.get_or_create(
                user=student,
                book=books[10],
                status=Reservation.Status.CONFIRMED,
                defaults={
                    "copy": reserved_copy,
                    "reserved_at": base_dt + timedelta(days=9),
                    "expires_at": base_dt + timedelta(days=12),
                },
            )
            if reserved_copy.status != BookCopy.Status.RESERVED:
                reserved_copy.status = BookCopy.Status.RESERVED
                reserved_copy.save(update_fields=["status"])

        # 10. Notifications
        notif_specs = [
            (
                "BORROWING",
                "Book Issued Successfully",
                f"You borrowed '{books[0].title}'. Please return it before the due date.",
                "/circulation/",
                False,
            ),
            (
                "RESERVATION",
                "Reservation Confirmed",
                f"Your physical copy of '{books[10].title}' is ready for pickup at the desk.",
                "/circulation/",
                False,
            ),
            (
                "SYSTEM",
                "Welcome to LIBRORA Enterprise",
                "Explore 12 digital and physical titles, build collections, and track your reading goal.",
                "/catalog/",
                True,
            ),
        ]
        for n_type, title, message, link, is_read in notif_specs:
            Notification.objects.get_or_create(
                user=student,
                notif_type=n_type,
                title=title,
                defaults={"message": message, "link": link, "is_read": is_read},
            )

        # 11. Activity Logs & Library Settings
        log_specs = [
            (student, "BOOK_OPENED", "Book", str(books[0].pk), "Opened digital PDF in reader."),
            (librarian, "BORROWING_ISSUED", "Borrowing", active_copy.inventory_number if active_copy else "", f"Issued {books[0].title} to {student.username}."),
            (student, "REVIEW_POSTED", "Review", str(books[3].pk), f"Rated '{books[3].title}' 5/5."),
            (admin_user, "SYSTEM_SEEDED", "LibrarySetting", "seed_librora", "Initial LIBRORA Enterprise dataset verified."),
        ]
        for actor, action, target_model, target_id, details in log_specs:
            ActivityLog.objects.get_or_create(
                user=actor,
                action=action,
                target_model=target_model,
                target_id=target_id,
                defaults={"details": details, "ip_address": "127.0.0.1"},
            )

        settings_specs = [
            ("institution_name", "LIBRORA Enterprise University Library", "Official library display name."),
            ("loan_period_days", "14", "Default physical borrowing duration in days."),
            ("max_active_borrowings", "5", "Maximum simultaneous active physical loans per student."),
            ("reservation_expiry_hours", "72", "Hours a confirmed physical reservation is held for pickup."),
        ]
        for key, value, desc in settings_specs:
            LibrarySetting.objects.get_or_create(
                key=key,
                defaults={"value": value, "description": desc},
            )

        self.stdout.write(
            self.style.SUCCESS(
                f"LIBRORA seed complete: {User.objects.count()} users, "
                f"{Category.objects.count()} categories, {Author.objects.count()} authors, "
                f"{Book.objects.count()} books, {BookCopy.objects.count()} copies."
            )
        )
