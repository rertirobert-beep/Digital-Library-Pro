from io import BytesIO
from pathlib import Path

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm
from django.core.files.uploadedfile import UploadedFile
from django.utils.text import slugify
from PIL import Image, UnidentifiedImageError

from apps.catalog.models import Author, Book, Category
from apps.circulation.models import BookCopy

User = get_user_model()

ALLOWED_COVER_EXTS = {".jpg", ".jpeg", ".png", ".webp"}
MAX_COVER_BYTES = 5 * 1024 * 1024  # 5 MB
MAX_PDF_BYTES = 25 * 1024 * 1024  # 25 MB


def generate_unique_slug(model_cls, value: str, instance_pk=None) -> str:
    base = slugify(value) or "item"
    slug = base
    counter = 2
    qs = model_cls.objects.all()
    if instance_pk is not None:
        qs = qs.exclude(pk=instance_pk)
    while qs.filter(slug=slug).exists():
        slug = f"{base}-{counter}"
        counter += 1
    return slug


class BookManageForm(forms.ModelForm):
    class Meta:
        model = Book
        fields = (
            "title",
            "authors",
            "category",
            "description",
            "isbn",
            "publisher",
            "publication_year",
            "subject",
            "language",
            "source_type",
            "pages_count",
            "format",
            "cover_image",
            "pdf_file",
            "is_available",
        )
        widgets = {
            "title": forms.TextInput(attrs={"class": "form-input", "placeholder": "Book title"}),
            "authors": forms.SelectMultiple(attrs={"class": "form-input form-multiselect", "size": 5}),
            "category": forms.Select(attrs={"class": "form-input"}),
            "description": forms.Textarea(attrs={"class": "form-input form-textarea", "rows": 4}),
            "isbn": forms.TextInput(attrs={"class": "form-input", "placeholder": "978-..."}),
            "publisher": forms.TextInput(attrs={"class": "form-input"}),
            "publication_year": forms.NumberInput(attrs={"class": "form-input", "min": 1400, "max": 2100}),
            "subject": forms.TextInput(attrs={"class": "form-input"}),
            "language": forms.Select(attrs={"class": "form-input"}),
            "source_type": forms.Select(attrs={"class": "form-input"}),
            "pages_count": forms.NumberInput(attrs={"class": "form-input", "min": 1}),
            "format": forms.Select(attrs={"class": "form-input"}),
            "cover_image": forms.ClearableFileInput(
                attrs={"class": "form-input form-input-file", "accept": ".jpg,.jpeg,.png,.webp"}
            ),
            "pdf_file": forms.ClearableFileInput(
                attrs={"class": "form-input form-input-file", "accept": ".pdf,application/pdf"}
            ),
        }

    def clean_isbn(self):
        isbn = (self.cleaned_data.get("isbn") or "").strip()
        return isbn or None

    def clean_cover_image(self):
        cover = self.cleaned_data.get("cover_image")
        if not cover or not isinstance(cover, UploadedFile):
            return cover
        if cover.size > MAX_COVER_BYTES:
            raise forms.ValidationError("Cover image must be 5 MB or smaller.")
        ext = Path(cover.name).suffix.lower()
        if ext not in ALLOWED_COVER_EXTS:
            raise forms.ValidationError("Unsupported cover format. Allowed: JPG, JPEG, PNG, WEBP.")
        pos = cover.tell() if hasattr(cover, "tell") else 0
        raw = cover.read()
        if hasattr(cover, "seek"):
            cover.seek(pos)
        try:
            with Image.open(BytesIO(raw)) as img:
                img.verify()
                if img.format not in {"JPEG", "PNG", "WEBP"}:
                    raise forms.ValidationError("Invalid cover image content format.")
        except (UnidentifiedImageError, OSError, ValueError):
            raise forms.ValidationError("Uploaded cover is not a valid image.")
        return cover

    def clean_pdf_file(self):
        pdf = self.cleaned_data.get("pdf_file")
        if not pdf or not isinstance(pdf, UploadedFile):
            return pdf
        if pdf.size > MAX_PDF_BYTES:
            raise forms.ValidationError("PDF file must be 25 MB or smaller.")
        ext = Path(pdf.name).suffix.lower()
        if ext != ".pdf":
            raise forms.ValidationError("Uploaded file must have a .pdf extension.")

        pos = pdf.tell() if hasattr(pdf, "tell") else 0
        header = pdf.read(5)
        if hasattr(pdf, "seek"):
            pdf.seek(pos)
        if header != b"%PDF-":
            raise forms.ValidationError(
                "Invalid PDF file: missing %PDF- header signature."
            )
        return pdf

    def save(self, commit=True):
        book = super().save(commit=False)
        if not book.slug:
            book.slug = generate_unique_slug(Book, book.title, instance_pk=book.pk)
        if commit:
            book.save()
            self.save_m2m()
        return book


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ("name", "description", "icon")
        widgets = {
            "name": forms.TextInput(attrs={"class": "form-input", "placeholder": "Category name"}),
            "description": forms.TextInput(attrs={"class": "form-input", "placeholder": "Short description"}),
            "icon": forms.TextInput(attrs={"class": "form-input", "placeholder": "book-open"}),
        }

    def save(self, commit=True):
        obj = super().save(commit=False)
        if not obj.slug:
            obj.slug = generate_unique_slug(Category, obj.name, instance_pk=obj.pk)
        if commit:
            obj.save()
        return obj


class AuthorForm(forms.ModelForm):
    class Meta:
        model = Author
        fields = ("full_name", "country", "bio")
        widgets = {
            "full_name": forms.TextInput(attrs={"class": "form-input", "placeholder": "Author full name"}),
            "country": forms.TextInput(attrs={"class": "form-input", "placeholder": "Country"}),
            "bio": forms.TextInput(attrs={"class": "form-input", "placeholder": "Short biography"}),
        }

    def save(self, commit=True):
        obj = super().save(commit=False)
        if not obj.slug:
            obj.slug = generate_unique_slug(Author, obj.full_name, instance_pk=obj.pk)
        if commit:
            obj.save()
        return obj


class BookCopyForm(forms.ModelForm):
    class Meta:
        model = BookCopy
        fields = ("book", "inventory_number", "shelf_location", "status")
        widgets = {
            "book": forms.Select(attrs={"class": "form-input"}),
            "inventory_number": forms.TextInput(attrs={"class": "form-input", "placeholder": "LIB-2026-0099"}),
            "shelf_location": forms.TextInput(attrs={"class": "form-input", "placeholder": "Wing A-1 / Shelf 2"}),
            "status": forms.Select(attrs={"class": "form-input"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["status"].choices = [
            (BookCopy.Status.AVAILABLE, "Available"),
            (BookCopy.Status.MAINTENANCE, "Maintenance"),
        ]


class StaffCreateUserForm(UserCreationForm):
    email = forms.EmailField(
        required=True,
        widget=forms.EmailInput(attrs={"class": "form-input", "placeholder": "user@librora.edu.kz"}),
    )
    first_name = forms.CharField(
        required=True,
        max_length=150,
        widget=forms.TextInput(attrs={"class": "form-input", "placeholder": "First name"}),
    )
    last_name = forms.CharField(
        required=True,
        max_length=150,
        widget=forms.TextInput(attrs={"class": "form-input", "placeholder": "Last name"}),
    )
    department = forms.CharField(
        required=False,
        max_length=120,
        widget=forms.TextInput(attrs={"class": "form-input", "placeholder": "Department"}),
    )
    role = forms.ChoiceField(
        choices=User.Role.choices,
        initial=User.Role.LIBRARIAN,
        widget=forms.Select(attrs={"class": "form-input"}),
    )

    class Meta:
        model = User
        fields = ("username", "email", "first_name", "last_name", "department", "role", "password1", "password2")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update({"class": "form-input", "placeholder": "Username"})
        self.fields["password1"].widget.attrs.update({"class": "form-input", "placeholder": "Password"})
        self.fields["password2"].widget.attrs.update({"class": "form-input", "placeholder": "Confirm password"})

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("A user with this email already exists.")
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"].strip().lower()
        user.role = self.cleaned_data["role"]
        user.is_staff = user.role in (User.Role.LIBRARIAN, User.Role.ADMIN)
        user.is_superuser = user.role == User.Role.ADMIN
        if commit:
            user.save()
        return user
