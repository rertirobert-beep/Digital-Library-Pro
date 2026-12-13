import json
import tempfile

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse

from apps.annotations.models import Bookmark, Highlight, Note
from apps.bookshelf.models import Collection, CollectionBook, ShelfItem
from apps.catalog.models import Author, Book, Category, Review
from apps.circulation.models import BookCopy, Borrowing, Reservation
from apps.core.models import ActivityLog, LibrarySetting
from apps.notifications.models import Notification
from apps.reader.models import ReadingProgress, ReadingSession
from apps.recommendations.engine import get_recommendations_for_user, get_similar_books

User = get_user_model()

VALID_PDF_BYTES = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"


class LibroraBaseTestCase(TestCase):
    """Base TestCase isolating MEDIA_ROOT into a temporary directory."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._temp_media = tempfile.TemporaryDirectory()
        cls._media_override = override_settings(MEDIA_ROOT=cls._temp_media.name)
        cls._media_override.enable()

    @classmethod
    def tearDownClass(cls):
        cls._media_override.disable()
        cls._temp_media.cleanup()
        super().tearDownClass()

    def setUp(self):
        self.student = User.objects.create_user(
            username="student_t",
            email="student_t@librora.edu.kz",
            password="Password123!",
            role=User.Role.STUDENT,
            first_name="Aruzhan",
            last_name="Student",
            reading_goal_books=10,
        )
        self.librarian = User.objects.create_user(
            username="librarian_t",
            email="librarian_t@librora.edu.kz",
            password="Password123!",
            role=User.Role.LIBRARIAN,
            is_staff=True,
        )
        self.admin = User.objects.create_user(
            username="admin_t",
            email="admin_t@librora.edu.kz",
            password="Password123!",
            role=User.Role.ADMIN,
            is_staff=True,
            is_superuser=True,
        )

        self.cat_cs = Category.objects.create(name="Computer Science", slug="computer-science")
        self.cat_lit = Category.objects.create(name="World Literature", slug="world-literature")

        self.author_1 = Author.objects.create(full_name="Thomas Cormen", slug="thomas-cormen")
        self.author_2 = Author.objects.create(full_name="Charles Leiserson", slug="charles-leiserson")
        self.author_3 = Author.objects.create(full_name="George Orwell", slug="george-orwell")

        self.book_1 = Book.objects.create(
            title="Algorithms Mastery",
            slug="algorithms-mastery",
            category=self.cat_cs,
            isbn="978-0-000-00001-1",
            publisher="MIT Press",
            publication_year=2023,
            subject="Algorithms",
            language=Book.Language.EN,
            source_type=Book.SourceType.UNIVERSITY,
            pages_count=5,
            format=Book.Format.BOTH,
            pdf_file=SimpleUploadedFile("algo.pdf", VALID_PDF_BYTES, content_type="application/pdf"),
            views_count=120,
        )
        self.book_1.authors.set([self.author_1, self.author_2])

        self.book_2 = Book.objects.create(
            title="Nineteen Eighty-Four",
            slug="nineteen-eighty-four-t",
            category=self.cat_lit,
            isbn="978-0-000-00002-2",
            publisher="Penguin",
            publication_year=2020,
            subject="Dystopian Fiction",
            language=Book.Language.EN,
            source_type=Book.SourceType.WORLD,
            pages_count=5,
            format=Book.Format.BOTH,
            pdf_file=SimpleUploadedFile("1984.pdf", VALID_PDF_BYTES, content_type="application/pdf"),
            views_count=200,
        )
        self.book_2.authors.set([self.author_3])

        self.copy_1 = BookCopy.objects.create(
            book=self.book_1,
            inventory_number="TEST-INV-0001",
            shelf_location="Wing A / 1",
            status=BookCopy.Status.AVAILABLE,
        )
        LibrarySetting.objects.create(key="loan_period_days", value="14")


class AuthAndRBACTests(LibroraBaseTestCase):
    def test_anonymous_redirect_and_post_only_logout(self):
        self.assertRedirects(
            self.client.get(reverse("dashboard:home")),
            f"{reverse('accounts:login')}?next=/",
        )
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(reverse("accounts:logout")).status_code, 405)
        resp = self.client.post(reverse("accounts:logout"))
        self.assertRedirects(resp, reverse("accounts:login"))

    def test_tampered_registration_enforces_student_role(self):
        resp = self.client.post(
            reverse("accounts:register"),
            {
                "username": "new_reader",
                "email": "new_reader@librora.edu.kz",
                "first_name": "New",
                "last_name": "Reader",
                "department": "Physics",
                "role": "ADMIN",
                "password1": "SafePass987!",
                "password2": "SafePass987!",
            },
        )
        self.assertRedirects(resp, reverse("dashboard:home"))
        u = User.objects.get(username="new_reader")
        self.assertEqual(u.role, User.Role.STUDENT)
        self.assertFalse(u.is_staff)
        self.assertFalse(u.is_superuser)
        self.assertTrue(ActivityLog.objects.filter(user=u, action="USER_REGISTERED").exists())

    def test_rbac_enforcement_across_roles(self):
        self.client.force_login(self.student)
        for name in (
            "dashboard:librarian",
            "dashboard:librarian_books",
            "dashboard:librarian_circulation",
            "dashboard:admin_zone",
            "dashboard:admin_users",
            "dashboard:admin_logs",
            "dashboard:admin_settings",
            "analytics:system",
        ):
            self.assertEqual(self.client.get(reverse(name)).status_code, 403)

        self.client.force_login(self.librarian)
        for name in ("dashboard:librarian", "dashboard:librarian_books", "analytics:system"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)
        for name in ("dashboard:admin_zone", "dashboard:admin_users", "dashboard:admin_logs", "dashboard:admin_settings"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 403)

        self.client.force_login(self.admin)
        for name in ("dashboard:admin_zone", "dashboard:admin_users", "dashboard:admin_logs", "dashboard:admin_settings", "analytics:system"):
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)


class CatalogAndReviewTests(LibroraBaseTestCase):
    def test_search_no_m2m_duplicates_filters_sort_and_pagination(self):
        self.client.force_login(self.student)
        # Search matching both authors via common letter should not duplicate book_1
        resp = self.client.get(reverse("catalog:list"), {"q": "e"})
        self.assertEqual(resp.status_code, 200)
        pks = [b.pk for b in resp.context["books"]]
        self.assertEqual(len(pks), len(set(pks)))

        # Filters & sorting
        r_cat = self.client.get(
            reverse("catalog:list"),
            {"category": "computer-science", "source_type": "UNIVERSITY", "sort": "popular"},
        )
        self.assertEqual(r_cat.status_code, 200)
        self.assertEqual([b.pk for b in r_cat.context["books"]], [self.book_1.pk])

        # Pagination
        r_page = self.client.get(reverse("catalog:list"), {"page": 1})
        self.assertEqual(r_page.status_code, 200)

    def test_review_create_update_and_invalid_rating_rejected(self):
        self.client.force_login(self.student)
        url = reverse("catalog:submit_review", kwargs={"slug": self.book_1.slug})

        self.assertEqual(self.client.post(url, {"rating": 4, "comment": "Great"}).status_code, 302)
        self.assertEqual(self.client.post(url, {"rating": 5, "comment": "Updated"}).status_code, 302)
        self.assertEqual(Review.objects.filter(book=self.book_1, user=self.student).count(), 1)
        self.assertEqual(Review.objects.get(book=self.book_1, user=self.student).rating, 5)

        bad = self.client.post(url, {"rating": 99, "comment": "Invalid"})
        self.assertEqual(bad.status_code, 400)


class ReaderAndAnnotationsTests(LibroraBaseTestCase):
    def test_pdf_stream_protection_progress_and_idor(self):
        pdf_url = reverse("reader:stream_pdf", kwargs={"slug": self.book_1.slug})
        read_url = reverse("reader:read", kwargs={"slug": self.book_1.slug})

        # Anonymous blocked
        self.assertEqual(self.client.get(read_url).status_code, 302)
        self.assertEqual(self.client.get(pdf_url).status_code, 302)

        # Student authenticated
        self.client.force_login(self.student)
        self.assertEqual(self.client.get(read_url).status_code, 200)
        pdf_resp = self.client.get(pdf_url)
        self.assertEqual(pdf_resp.status_code, 200)
        self.assertEqual(pdf_resp["Content-Type"], "application/pdf")
        self.assertTrue(b"".join(pdf_resp.streaming_content).startswith(b"%PDF-"))

        # Progress persistence
        prog_resp = self.client.post(
            reverse("reader:save_progress", kwargs={"slug": self.book_1.slug}),
            data=json.dumps({"current_page": 3, "total_pages": 5, "duration_seconds": 60}),
            content_type="application/json",
        )
        self.assertEqual(prog_resp.status_code, 200)
        self.assertEqual(ReadingProgress.objects.get(user=self.student, book=self.book_1).current_page, 3)
        self.assertTrue(ReadingSession.objects.filter(user=self.student, book=self.book_1).exists())

        # Annotations CRUD
        bm_resp = self.client.post(
            reverse("annotations:bookmark_toggle"),
            data=json.dumps({"book_slug": self.book_1.slug, "page_number": 3, "label": "Ch 3"}),
            content_type="application/json",
        )
        self.assertEqual(bm_resp.status_code, 201)
        self.assertTrue(Bookmark.objects.filter(user=self.student, book=self.book_1, page_number=3).exists())

        note_resp = self.client.post(
            reverse("annotations:note_create"),
            data=json.dumps({"book_slug": self.book_1.slug, "page_number": 3, "title": "Private", "content": "Secret note"}),
            content_type="application/json",
        )
        self.assertEqual(note_resp.status_code, 201)
        note_id = note_resp.json()["note"]["id"]

        hl_resp = self.client.post(
            reverse("annotations:highlight_create"),
            data=json.dumps({"book_slug": self.book_1.slug, "page_number": 3, "selected_text": "Key theorem", "color": "yellow"}),
            content_type="application/json",
        )
        self.assertEqual(hl_resp.status_code, 201)
        hl_id = hl_resp.json()["highlight"]["id"]

        # IDOR check: librarian cannot modify or delete student's note or highlight
        self.client.force_login(self.librarian)
        self.assertEqual(
            self.client.post(
                reverse("annotations:note_update", kwargs={"pk": note_id}),
                data=json.dumps({"title": "Hacked", "content": "Hacked"}),
                content_type="application/json",
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(reverse("annotations:note_delete", kwargs={"pk": note_id})).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(reverse("annotations:highlight_delete", kwargs={"pk": hl_id})).status_code,
            404,
        )
        self.assertEqual(Note.objects.get(pk=note_id).title, "Private")
        self.assertTrue(Highlight.objects.filter(pk=hl_id).exists())


class BookshelfAndCirculationTests(LibroraBaseTestCase):
    def test_bookshelf_collections_and_idor(self):
        self.client.force_login(self.student)
        self.client.post(reverse("bookshelf:toggle_favorite", kwargs={"slug": self.book_1.slug}))
        self.client.post(reverse("bookshelf:set_status", kwargs={"slug": self.book_1.slug}), {"status": "READING"})
        statuses = set(ShelfItem.objects.filter(user=self.student, book=self.book_1).values_list("status", flat=True))
        self.assertEqual(statuses, {"FAVORITE", "READING"})

        self.client.post(reverse("bookshelf:collection_create"), {"name": "Exam Prep"})
        col = Collection.objects.get(user=self.student, name="Exam Prep")
        self.client.post(
            reverse("bookshelf:collection_add_book"),
            {"collection_id": col.pk, "book_slug": self.book_1.slug},
        )
        self.assertTrue(CollectionBook.objects.filter(collection=col, book=self.book_1).exists())

        # IDOR check
        self.client.force_login(self.librarian)
        self.assertEqual(self.client.get(reverse("bookshelf:collection_detail", kwargs={"pk": col.pk})).status_code, 404)
        self.assertEqual(self.client.post(reverse("bookshelf:collection_delete", kwargs={"pk": col.pk})).status_code, 404)

    def test_atomic_reservation_cancel_and_librarian_circulation(self):
        self.client.force_login(self.student)
        # Reserve
        self.client.post(reverse("circulation:reserve_book", kwargs={"slug": self.book_1.slug}))
        self.copy_1.refresh_from_db()
        self.assertEqual(self.copy_1.status, BookCopy.Status.RESERVED)
        res = Reservation.objects.get(user=self.student, book=self.book_1, status=Reservation.Status.PENDING)

        # Duplicate reservation rejected
        self.client.post(reverse("circulation:reserve_book", kwargs={"slug": self.book_1.slug}))
        self.assertEqual(Reservation.objects.filter(user=self.student, book=self.book_1).count(), 1)

        # Cancel restores copy
        self.client.post(reverse("circulation:cancel_reservation", kwargs={"pk": res.pk}))
        res.refresh_from_db()
        self.copy_1.refresh_from_db()
        self.assertEqual(res.status, Reservation.Status.CANCELLED)
        self.assertEqual(self.copy_1.status, BookCopy.Status.AVAILABLE)

        # Librarian issue, double-issue block, return
        self.client.force_login(self.librarian)
        self.client.post(
            reverse("dashboard:librarian_issue_book"),
            {"user_id": self.student.pk, "copy_id": self.copy_1.pk, "loan_days": 14},
        )
        self.copy_1.refresh_from_db()
        self.assertEqual(self.copy_1.status, BookCopy.Status.BORROWED)
        borrowing = Borrowing.objects.get(copy=self.copy_1, status=Borrowing.Status.ACTIVE)

        # Double issue rejected
        self.client.post(
            reverse("dashboard:librarian_issue_book"),
            {"user_id": self.student.pk, "copy_id": self.copy_1.pk, "loan_days": 14},
        )
        self.assertEqual(Borrowing.objects.filter(copy=self.copy_1).count(), 1)

        # Return restores copy and notifies student
        self.client.post(reverse("dashboard:librarian_return_book", kwargs={"pk": borrowing.pk}))
        borrowing.refresh_from_db()
        self.copy_1.refresh_from_db()
        self.assertEqual(borrowing.status, Borrowing.Status.RETURNED)
        self.assertEqual(self.copy_1.status, BookCopy.Status.AVAILABLE)
        self.assertTrue(Notification.objects.filter(user=self.student, title="Book Returned").exists())


class SecurityAnalyticsAndRecommendationsTests(LibroraBaseTestCase):
    def test_fake_pdf_rejected_and_admin_self_protection(self):
        self.client.force_login(self.librarian)
        fake_pdf = SimpleUploadedFile("spoof.pdf", b"NOT_A_PDF", content_type="application/pdf")
        resp = self.client.post(
            reverse("dashboard:librarian_book_create"),
            {
                "title": "Spoof Book",
                "category": self.cat_cs.pk,
                "authors": [self.author_1.pk],
                "language": "EN",
                "source_type": "UNIVERSITY",
                "pages_count": 5,
                "format": "PDF",
                "is_available": "on",
                "pdf_file": fake_pdf,
            },
        )
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(Book.objects.filter(title="Spoof Book").exists())

        self.client.force_login(self.admin)
        self.client.post(reverse("dashboard:admin_user_role", kwargs={"pk": self.admin.pk}), {"role": "STUDENT"})
        self.client.post(reverse("dashboard:admin_user_toggle_active", kwargs={"pk": self.admin.pk}))
        self.admin.refresh_from_db()
        self.assertEqual(self.admin.role, User.Role.ADMIN)
        self.assertTrue(self.admin.is_active)

    def test_recommendations_cold_start_and_analytics_json_scripts(self):
        # Cold-start for fresh student with zero history
        recs = get_recommendations_for_user(self.student, limit=4)
        self.assertGreaterEqual(len(recs), 2)
        self.assertIn("reason", recs[0])

        similar = get_similar_books(self.book_1, limit=4)
        self.assertTrue(all(b.pk != self.book_1.pk for b in similar))

        # Student analytics returns 200 with valid json_script ids
        self.client.force_login(self.student)
        r_stu = self.client.get(reverse("analytics:student"))
        self.assertEqual(r_stu.status_code, 200)
        html_stu = r_stu.content.decode()
        self.assertIn('id="student-activity-data"', html_stu)
        self.assertIn('id="student-category-data"', html_stu)

        # System analytics returns 200 for librarian with valid json_script ids
        self.client.force_login(self.librarian)
        r_sys = self.client.get(reverse("analytics:system"))
        self.assertEqual(r_sys.status_code, 200)
        html_sys = r_sys.content.decode()
        self.assertIn('id="system-popular-data"', html_sys)
        self.assertIn('id="system-category-data"', html_sys)
        self.assertIn('id="system-monthly-data"', html_sys)


class TrilingualLocalizationTests(LibroraBaseTestCase):
    def test_language_switching_kk_ru_en_renders_localized_ui(self):
        self.client.force_login(self.student)

        # Default language is Russian (ru)
        r_default = self.client.get(reverse("dashboard:home"))
        self.assertEqual(r_default.status_code, 200)
        self.assertIn("Электронная библиотека университета", r_default.content.decode())

        # Switch to Kazakh (kk)
        r_set_kk = self.client.get(reverse("core:set_language", kwargs={"lang": "kk"}))
        self.assertEqual(r_set_kk.status_code, 302)
        self.assertEqual(self.client.session.get("librora_lang"), "kk")
        r_home_kk = self.client.get(reverse("dashboard:home"))
        r_cat_kk = self.client.get(reverse("catalog:list"))
        self.assertIn("Университеттің Электронды кітапханасы", r_home_kk.content.decode())
        self.assertIn("Университет қоры", r_home_kk.content.decode())
        self.assertIn("Кітаптар каталогы", r_cat_kk.content.decode())

        # Switch to English (en)
        r_set_en = self.client.get(reverse("core:set_language", kwargs={"lang": "en"}))
        self.assertEqual(r_set_en.status_code, 302)
        self.assertEqual(self.client.session.get("librora_lang"), "en")
        r_home_en = self.client.get(reverse("dashboard:home"))
        r_cat_en = self.client.get(reverse("catalog:list"))
        self.assertIn("University Digital Library", r_home_en.content.decode())
        self.assertIn("World Literature &amp; Classics", r_home_en.content.decode())
        self.assertIn("Library Catalog", r_cat_en.content.decode())

        # Switch back to Russian (ru)
        r_set_ru = self.client.get(reverse("core:set_language", kwargs={"lang": "ru"}))
        self.assertEqual(r_set_ru.status_code, 302)
        self.assertEqual(self.client.session.get("librora_lang"), "ru")
        r_cat_ru = self.client.get(reverse("catalog:list"))
        self.assertIn("Каталог библиотеки", r_cat_ru.content.decode())


class BillingAndProTierTests(LibroraBaseTestCase):
    def test_pro_paywall_blocks_reader_and_sandbox_checkout_unlocks(self):
        from apps.core.models import PaymentTransaction, UserSubscription

        pro_book_1 = Book.objects.create(
            title="Pro Systems Architecture",
            slug="pro-systems-arch",
            category=self.cat_cs,
            isbn="978-9-999-11111-1",
            publication_year=2026,
            language=Book.Language.EN,
            source_type=Book.SourceType.UNIVERSITY,
            pages_count=5,
            is_pro=True,
            price_kzt=2200,
            pdf_file=SimpleUploadedFile(
                "pro1.pdf", b"%PDF-1.4\n1 0 obj<<>>endobj\n%%EOF", content_type="application/pdf"
            ),
        )
        pro_book_1.authors.add(self.author_1)

        pro_book_2 = Book.objects.create(
            title="Pro Deep Learning",
            slug="pro-deep-learning",
            category=self.cat_cs,
            isbn="978-9-999-22222-2",
            publication_year=2026,
            language=Book.Language.EN,
            source_type=Book.SourceType.UNIVERSITY,
            pages_count=5,
            is_pro=True,
            price_kzt=2900,
            pdf_file=SimpleUploadedFile(
                "pro2.pdf", b"%PDF-1.4\n1 0 obj<<>>endobj\n%%EOF", content_type="application/pdf"
            ),
        )
        pro_book_2.authors.add(self.author_1)

        # Anonymous visitors can browse /catalog/, view PRO book detail, and open /checkout/ (200 OK)
        r_anon_cat = self.client.get(reverse("catalog:list"))
        self.assertEqual(r_anon_cat.status_code, 200)
        r_anon_det = self.client.get(reverse("catalog:detail", kwargs={"slug": pro_book_1.slug}))
        self.assertEqual(r_anon_det.status_code, 200)
        anon_html = r_anon_det.content.decode()
        self.assertIn("2200", anon_html)
        self.assertIn("10 990", anon_html)

        r_anon_chk = self.client.get(reverse("core:checkout"), {"mode": "book", "book": pro_book_1.slug})
        self.assertEqual(r_anon_chk.status_code, 200)
        self.assertIn("Kaspi QR", r_anon_chk.content.decode())

        # Anonymous POST to /checkout/confirm/ auto-logs in demo student, creates receipt, unlocks book
        r_anon_buy = self.client.post(
            reverse("core:checkout_confirm"),
            {"mode": "book", "book_slug": pro_book_1.slug, "method": "kaspi_qr"},
            follow=True,
        )
        self.assertEqual(r_anon_buy.status_code, 200)
        self.assertTrue(r_anon_buy.wsgi_request.user.is_authenticated)
        tx1 = PaymentTransaction.objects.get(book=pro_book_1)
        self.assertEqual(tx1.amount_kzt, 2200)
        self.assertEqual(tx1.method, PaymentTransaction.Method.KASPI_QR)
        self.assertTrue(tx1.receipt_code.startswith("LBR-"))
        self.assertEqual(
            self.client.get(reverse("reader:stream_pdf", kwargs={"slug": pro_book_1.slug})).status_code,
            200,
        )
        # pro_book_2 is still locked for that student
        self.assertEqual(
            self.client.get(reverse("reader:stream_pdf", kwargs={"slug": pro_book_2.slug})).status_code,
            403,
        )
        self.client.logout()
        tx1.delete()

        self.client.force_login(self.student)

        # Locked PRO book cannot be opened or streamed directly
        r_read_locked = self.client.get(reverse("reader:read", kwargs={"slug": pro_book_1.slug}))
        self.assertEqual(r_read_locked.status_code, 302)
        r_pdf_locked = self.client.get(reverse("reader:stream_pdf", kwargs={"slug": pro_book_1.slug}))
        self.assertEqual(r_pdf_locked.status_code, 403)

        # Detail page displays paywall purchase & PRO options
        r_det = self.client.get(reverse("catalog:detail", kwargs={"slug": pro_book_1.slug}))
        self.assertEqual(r_det.status_code, 200)
        self.assertIn("2200", r_det.content.decode())

        # Checkout page renders cleanly
        r_chk = self.client.get(reverse("core:checkout"), {"mode": "book", "book": pro_book_1.slug})
        self.assertEqual(r_chk.status_code, 200)
        self.assertIn("Kaspi QR", r_chk.content.decode())

        # Sandbox single-book purchase via Kaspi QR unlocks pro_book_1 only
        r_buy = self.client.post(
            reverse("core:checkout_confirm"),
            {"mode": "book", "book_slug": pro_book_1.slug, "method": "kaspi_qr"},
        )
        self.assertEqual(r_buy.status_code, 302)
        tx1 = PaymentTransaction.objects.get(user=self.student, book=pro_book_1)
        self.assertEqual(tx1.amount_kzt, 2200)
        self.assertEqual(tx1.method, PaymentTransaction.Method.KASPI_QR)
        self.assertTrue(tx1.receipt_code.startswith("LBR-"))

        self.assertEqual(
            self.client.get(reverse("reader:read", kwargs={"slug": pro_book_1.slug})).status_code,
            200,
        )
        self.assertEqual(
            self.client.get(reverse("reader:stream_pdf", kwargs={"slug": pro_book_1.slug})).status_code,
            200,
        )
        # pro_book_2 is still locked
        self.assertEqual(
            self.client.get(reverse("reader:stream_pdf", kwargs={"slug": pro_book_2.slug})).status_code,
            403,
        )

        # Sandbox LIBRORA PRO activation via Bank Card unlocks ALL PRO books
        r_pro = self.client.post(
            reverse("core:checkout_confirm"),
            {"mode": "pro", "book_slug": pro_book_2.slug, "method": "card"},
        )
        self.assertEqual(r_pro.status_code, 302)
        sub = UserSubscription.objects.get(user=self.student)
        self.assertTrue(sub.is_pro_active)
        self.assertEqual(
            self.client.get(reverse("reader:stream_pdf", kwargs={"slug": pro_book_2.slug})).status_code,
            200,
        )

        # Profile billing tab shows PRO plan and both receipt codes
        r_prof = self.client.get(reverse("accounts:profile"), {"tab": "billing"})
        self.assertEqual(r_prof.status_code, 200)
        prof_html = r_prof.content.decode()
        self.assertIn(tx1.receipt_code, prof_html)
        self.assertIn("LIBRORA PRO", prof_html)

    def test_step28_security_and_idempotency_regressions(self):
        from apps.core.models import PaymentTransaction

        pro_book = Book.objects.create(
            title="Locked PRO Textbook",
            slug="locked-pro-textbook",
            category=self.cat_cs,
            isbn="978-9-999-33333-3",
            publication_year=2026,
            language=Book.Language.EN,
            source_type=Book.SourceType.UNIVERSITY,
            pages_count=5,
            is_pro=True,
            price_kzt=2500,
            pdf_file=SimpleUploadedFile(
                "locked_pro.pdf",
                b"%PDF-1.4\n1 0 obj<<>>endobj\n%%EOF",
                content_type="application/pdf",
            ),
        )
        pro_book.authors.add(self.author_1)

        # 1. WhiteNoise static route NEVER serves media/books/*.pdf
        r_static_pdf = self.client.get(f"/static/media_bundle/{pro_book.pdf_file.name}")
        self.assertEqual(r_static_pdf.status_code, 404)

        # 2. Locked PRO book rejects /reader/book/<slug>/pdf/ AND /reader/api/progress/<slug>/ with 403
        self.client.force_login(self.student)
        self.assertEqual(
            self.client.get(reverse("reader:stream_pdf", kwargs={"slug": pro_book.slug})).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                reverse("reader:save_progress", kwargs={"slug": pro_book.slug}),
                data=json.dumps({"current_page": 2, "total_pages": 5}),
                content_type="application/json",
            ).status_code,
            403,
        )

        # 3. Free book checkout redirects cleanly to catalog:detail instead of PRO checkout
        r_free = self.client.get(reverse("core:checkout"), {"mode": "book", "book": self.book_1.slug})
        self.assertEqual(r_free.status_code, 302)
        self.assertEqual(r_free["Location"], reverse("catalog:detail", kwargs={"slug": self.book_1.slug}))

        # 4. Duplicate POST /checkout/confirm/ for same PRO book creates ONLY 1 transaction
        r_buy1 = self.client.post(
            reverse("core:checkout_confirm"),
            {"mode": "book", "book_slug": pro_book.slug, "method": "kaspi_qr"},
        )
        r_buy2 = self.client.post(
            reverse("core:checkout_confirm"),
            {"mode": "book", "book_slug": pro_book.slug, "method": "card"},
        )
        self.assertEqual(r_buy1.status_code, 302)
        self.assertEqual(r_buy2.status_code, 302)
        self.assertEqual(PaymentTransaction.objects.filter(user=self.student, book=pro_book).count(), 1)

        # 5. Once unlocked, save_progress_api succeeds (200)
        self.assertEqual(
            self.client.post(
                reverse("reader:save_progress", kwargs={"slug": pro_book.slug}),
                data=json.dumps({"current_page": 2, "total_pages": 5}),
                content_type="application/json",
            ).status_code,
            200,
        )


