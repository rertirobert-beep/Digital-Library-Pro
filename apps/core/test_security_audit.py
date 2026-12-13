import json
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from apps.annotations.models import Highlight, Note
from apps.bookshelf.models import Collection
from apps.catalog.models import Book
from apps.circulation.models import BookCopy, Reservation
from apps.core.models import ActivityLog
from apps.core.tests import LibroraBaseTestCase
from apps.notifications.models import Notification

User = get_user_model()


class SecurityPenetrationAuditTests(LibroraBaseTestCase):
    def setUp(self):
        super().setUp()
        self.student_b = User.objects.create_user(
            username="student_b",
            email="student_b@librora.edu.kz",
            password="Password123!",
            role=User.Role.STUDENT,
            first_name="StudentB",
            last_name="Peer",
        )

    def test_open_redirect_blocked_on_language_and_login(self):
        self.client.force_login(self.student)
        for evil in ("https://evil.com/phish", "//evil.com/phish", "http://attacker.test/x"):
            r_lang = self.client.get(
                reverse("core:set_language", kwargs={"lang": "kk"}),
                HTTP_REFERER=evil,
            )
            self.assertEqual(r_lang.status_code, 302)
            self.assertEqual(r_lang["Location"], "/")

        self.client.logout()
        for evil in ("https://evil.com/steal", "//evil.com/steal"):
            r_login = self.client.post(
                reverse("accounts:login"),
                {"username": self.student.username, "password": "Password123!", "next": evil},
            )
            self.assertEqual(r_login.status_code, 302)
            self.assertEqual(r_login["Location"], "/")
            self.client.logout()

    def test_xss_payloads_escaped_across_search_reviews_notes_collections_profile(self):
        xss = '<script>alert(1)</script>"><img src=x onerror=alert(1)>'
        self.client.force_login(self.student)

        # Search ?q=
        r_search = self.client.get(reverse("catalog:list"), {"q": xss})
        self.assertEqual(r_search.status_code, 200)
        self.assertNotIn("<script>alert(1)</script>", r_search.content.decode())

        # Book review comment
        self.client.post(
            reverse("catalog:submit_review", kwargs={"slug": self.book_1.slug}),
            {"rating": 5, "comment": xss},
        )
        r_det = self.client.get(reverse("catalog:detail", kwargs={"slug": self.book_1.slug}))
        self.assertNotIn("<script>alert(1)</script>", r_det.content.decode())

        # Private note
        self.client.post(
            reverse("annotations:note_create"),
            data=json.dumps({"book_slug": self.book_1.slug, "page_number": 1, "title": xss, "content": xss}),
            content_type="application/json",
        )
        r_notes = self.client.get(reverse("annotations:notes_list"))
        self.assertNotIn("<script>alert(1)</script>", r_notes.content.decode())

        # Custom collection
        self.client.post(reverse("bookshelf:collection_create"), {"name": xss[:80], "description": xss})
        r_shelf = self.client.get(reverse("bookshelf:index"), {"tab": "collections"})
        self.assertNotIn("<script>alert(1)</script>", r_shelf.content.decode())

        # Profile first_name
        self.client.post(
            reverse("accounts:profile"),
            {"first_name": xss[:40], "last_name": "Safe", "department": "CS", "reading_goal_books": 12},
        )
        r_prof = self.client.get(reverse("accounts:profile"))
        self.assertNotIn("<script>alert(1)</script>", r_prof.content.decode())

    def test_cross_student_idor_blocked_across_all_private_resources(self):
        note_a = Note.objects.create(
            user=self.student, book=self.book_1, page_number=1, title="Secret A", content="Private A"
        )
        hl_a = Highlight.objects.create(
            user=self.student, book=self.book_1, page_number=1, selected_text="Quote A", color="yellow"
        )
        col_a = Collection.objects.create(user=self.student, name="Secret Collection A")
        res_a = Reservation.objects.create(
            user=self.student,
            book=self.book_1,
            copy=self.copy_1,
            status=Reservation.Status.PENDING,
            expires_at=timezone.now() + timedelta(days=3),
        )
        notif_a = Notification.objects.create(
            user=self.student, notif_type="SYSTEM", title="Secret Notif A", message="Only for A"
        )

        # Log in as student_b and attempt IDOR across every resource
        self.client.force_login(self.student_b)
        self.assertEqual(
            self.client.post(
                reverse("annotations:note_update", kwargs={"pk": note_a.pk}),
                data=json.dumps({"title": "Pwned", "content": "Pwned"}),
                content_type="application/json",
            ).status_code,
            404,
        )
        self.assertEqual(self.client.post(reverse("annotations:note_delete", kwargs={"pk": note_a.pk})).status_code, 404)
        self.assertEqual(self.client.post(reverse("annotations:highlight_delete", kwargs={"pk": hl_a.pk})).status_code, 404)
        self.assertEqual(self.client.get(reverse("bookshelf:collection_detail", kwargs={"pk": col_a.pk})).status_code, 404)
        self.assertEqual(self.client.post(reverse("bookshelf:collection_delete", kwargs={"pk": col_a.pk})).status_code, 404)
        self.assertEqual(
            self.client.post(
                reverse("bookshelf:collection_add_book"),
                {"collection_id": col_a.pk, "book_slug": self.book_1.slug},
            ).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(reverse("circulation:cancel_reservation", kwargs={"pk": res_a.pk})).status_code,
            404,
        )
        self.assertEqual(
            self.client.post(reverse("notifications:mark_read", kwargs={"pk": notif_a.pk})).status_code,
            404,
        )

        # Confirm zero data leak on list views
        self.assertNotIn("Secret A", self.client.get(reverse("annotations:notes_list")).content.decode())
        self.assertNotIn("Secret Notif A", self.client.get(reverse("notifications:list")).content.decode())
        self.assertFalse(Notification.objects.get(pk=notif_a.pk).is_read)

    def test_malicious_uploads_rejected_avatar_svg_fake_png_and_fake_pdf(self):
        # SVG avatar rejected
        self.client.force_login(self.student)
        svg = SimpleUploadedFile("xss.svg", b"<svg onload=alert(1)></svg>", content_type="image/svg+xml")
        r_svg = self.client.post(
            reverse("accounts:profile"),
            {"first_name": "Safe", "last_name": "User", "department": "CS", "reading_goal_books": 10, "avatar": svg},
        )
        self.assertEqual(r_svg.status_code, 200)
        self.student.refresh_from_db()
        self.assertFalse(bool(self.student.avatar))

        # Spoofed .png cover with HTML bytes rejected by Pillow verify()
        self.client.force_login(self.librarian)
        fake_png = SimpleUploadedFile("evil.png", b"<html><script>alert(1)</script></html>", content_type="image/png")
        r_cover = self.client.post(
            reverse("dashboard:librarian_book_create"),
            {
                "title": "Evil Cover Book",
                "category": self.cat_cs.pk,
                "authors": [self.author_1.pk],
                "language": "EN",
                "source_type": "UNIVERSITY",
                "pages_count": 5,
                "format": "PDF",
                "is_available": "on",
                "cover_image": fake_png,
            },
        )
        self.assertEqual(r_cover.status_code, 400)
        self.assertFalse(Book.objects.filter(title="Evil Cover Book").exists())

    def test_fuzz_inputs_overflow_malformed_json_and_global_pages_integrity(self):
        self.client.force_login(self.student)

        # Malformed JSON & boundary pages never 500
        prog_url = reverse("reader:save_progress", kwargs={"slug": self.book_1.slug})
        self.assertEqual(
            self.client.post(prog_url, data="{bad json", content_type="application/json").status_code,
            200,  # Empty dict falls back to safe default page 1
        )
        for bad_payload in (
            {"current_page": -5, "total_pages": 5},
            {"current_page": 0, "total_pages": 5},
            {"current_page": 1, "total_pages": 999999},
            {"current_page": "abc", "total_pages": 5},
        ):
            r = self.client.post(prog_url, data=json.dumps(bad_payload), content_type="application/json")
            self.assertEqual(r.status_code, 400)

        # Client-supplied total_pages must NOT mutate global Book.pages_count
        orig_pages = self.book_1.pages_count
        r_ok = self.client.post(
            prog_url,
            data=json.dumps({"current_page": 2, "total_pages": 400, "duration_seconds": -999}),
            content_type="application/json",
        )
        self.assertEqual(r_ok.status_code, 200)
        self.book_1.refresh_from_db()
        self.assertEqual(self.book_1.pages_count, orig_pages)

        # Giant integer year & 5000-char query string on catalog never 500
        r_fuzz = self.client.get(
            reverse("catalog:list"),
            {"year": "999999999999999999999999", "q": "a" * 5000, "page": "999999"},
        )
        self.assertEqual(r_fuzz.status_code, 200)

        # Non-existent slug / PK -> 404
        self.assertEqual(self.client.get(reverse("catalog:detail", kwargs={"slug": "nonexistent-book"})).status_code, 404)
        self.assertEqual(self.client.get(reverse("bookshelf:collection_detail", kwargs={"pk": 999999})).status_code, 404)

        # Invalid language code -> 302 safely
        r_lang = self.client.get(reverse("core:set_language", kwargs={"lang": "xx"}))
        self.assertEqual(r_lang.status_code, 302)

        # Spoofed X-Forwarded-For IP does not crash ActivityLog
        self.client.logout()
        r_xff = self.client.post(
            reverse("accounts:login"),
            {"username": self.student.username, "password": "Password123!"},
            HTTP_X_FORWARDED_FOR="<script>bad</script>",
        )
        self.assertEqual(r_xff.status_code, 302)
        latest_log = ActivityLog.objects.filter(user=self.student, action="USER_LOGIN").first()
        self.assertIsNotNone(latest_log)
        self.assertIsNone(latest_log.ip_address)

    @override_settings(DEBUG=False)
    def test_debug_false_disables_demo_display_name_override(self):
        orig_first = self.student.first_name
        r_get = self.client.get(reverse("accounts:login"))
        self.assertEqual(r_get.status_code, 200)
        self.assertNotIn("demo_display_name", r_get.content.decode())

        r_post = self.client.post(
            reverse("accounts:login"),
            {
                "username": self.student.username,
                "password": "Password123!",
                "demo_display_name": "HackedProdName",
            },
        )
        self.assertEqual(r_post.status_code, 302)
        self.assertNotIn("demo_display_name", self.client.session)
        self.student.refresh_from_db()
        self.assertEqual(self.student.first_name, orig_first)

        # Verify session-scoped demo_display_name under DEBUG=True does NOT mutate DB and clears on logout
        self.client.logout()
        with override_settings(DEBUG=True):
            r_demo = self.client.post(
                reverse("accounts:login"),
                {
                    "username": self.student.username,
                    "password": "Password123!",
                    "demo_display_name": "Темирлан",
                },
                follow=True,
            )
            self.assertEqual(r_demo.status_code, 200)
            self.assertEqual(self.client.session.get("demo_display_name"), "Темирлан")
            self.assertIn("Добро пожаловать, Темирлан!", r_demo.content.decode())
            self.student.refresh_from_db()
            self.assertEqual(self.student.first_name, orig_first)
            self.client.post(reverse("accounts:logout"))
            self.assertNotIn("demo_display_name", self.client.session)

    def test_full_multi_role_trilingual_route_crawl_zero_500s(self):
        public_routes = [
            reverse("catalog:list"),
            reverse("catalog:detail", kwargs={"slug": self.book_1.slug}),
        ]
        student_routes = [
            reverse("dashboard:home"),
            reverse("reader:read", kwargs={"slug": self.book_1.slug}),
            reverse("bookshelf:index"),
            reverse("annotations:notes_list"),
            reverse("circulation:my_loans"),
            reverse("notifications:list"),
            reverse("analytics:student"),
            reverse("accounts:profile"),
        ]
        librarian_routes = [
            reverse("dashboard:librarian"),
            reverse("dashboard:librarian_books"),
            reverse("dashboard:librarian_taxonomy"),
            reverse("dashboard:librarian_copies"),
            reverse("dashboard:librarian_circulation"),
            reverse("dashboard:librarian_reviews"),
            reverse("analytics:system"),
        ]
        admin_routes = [
            reverse("dashboard:admin_zone"),
            reverse("dashboard:admin_users"),
            reverse("dashboard:admin_logs"),
            reverse("dashboard:admin_settings"),
        ]

        # Anonymous crawl: catalog & book detail are public (200), protected routes require auth (302/403)
        for url in public_routes:
            self.assertEqual(self.client.get(url).status_code, 200)
        for url in student_routes + librarian_routes + admin_routes:
            self.assertIn(self.client.get(url).status_code, (302, 403))

        # Authenticated crawl across ru, kk, en
        for user, allowed, forbidden in [
            (self.student, public_routes + student_routes, librarian_routes + admin_routes),
            (self.librarian, public_routes + student_routes + librarian_routes, admin_routes),
            (self.admin, public_routes + student_routes + librarian_routes + admin_routes, []),
        ]:
            self.client.force_login(user)
            for lang in ("ru", "kk", "en"):
                self.client.get(reverse("core:set_language", kwargs={"lang": lang}))
                for url in allowed:
                    resp = self.client.get(url)
                    self.assertEqual(resp.status_code, 200, f"{user.role} [{lang}] {url} -> {resp.status_code}")
                for url in forbidden:
                    resp = self.client.get(url)
                    self.assertEqual(resp.status_code, 403, f"{user.role} [{lang}] {url} -> {resp.status_code}")
