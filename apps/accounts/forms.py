from io import BytesIO
from pathlib import Path

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.core.files.uploadedfile import UploadedFile
from PIL import Image, UnidentifiedImageError

User = get_user_model()

ALLOWED_AVATAR_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}
MAX_AVATAR_BYTES = 5 * 1024 * 1024  # 5 MB


class LoginForm(AuthenticationForm):
    username = forms.CharField(
        label="Username",
        widget=forms.TextInput(
            attrs={
                "class": "form-input",
                "placeholder": "Enter your username",
                "autocomplete": "username",
                "autofocus": True,
            }
        ),
    )
    password = forms.CharField(
        label="Password",
        widget=forms.PasswordInput(
            attrs={
                "class": "form-input",
                "placeholder": "Enter your password",
                "autocomplete": "current-password",
            }
        ),
    )


class RegisterForm(UserCreationForm):
    email = forms.EmailField(
        required=True,
        widget=forms.EmailInput(
            attrs={"class": "form-input", "placeholder": "name@university.edu"}
        ),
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
        widget=forms.TextInput(
            attrs={"class": "form-input", "placeholder": "e.g., Computer Science"}
        ),
    )

    class Meta:
        model = User
        fields = ("username", "email", "first_name", "last_name", "department", "password1", "password2")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update(
            {"class": "form-input", "placeholder": "Choose a username"}
        )
        self.fields["password1"].widget.attrs.update(
            {"class": "form-input", "placeholder": "Create a strong password"}
        )
        self.fields["password2"].widget.attrs.update(
            {"class": "form-input", "placeholder": "Confirm your password"}
        )

    def clean_email(self):
        email = self.cleaned_data["email"].strip().lower()
        if User.objects.filter(email__iexact=email).exists():
            raise forms.ValidationError("An account with this email address already exists.")
        return email

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"].strip().lower()
        user.first_name = self.cleaned_data["first_name"].strip()
        user.last_name = self.cleaned_data["last_name"].strip()
        user.department = self.cleaned_data.get("department", "").strip()
        # Server-side enforcement: self-registration ALWAYS creates a Student account
        user.role = User.Role.STUDENT
        user.is_staff = False
        user.is_superuser = False
        if commit:
            user.save()
        return user


class ProfileUpdateForm(forms.ModelForm):
    class Meta:
        model = User
        fields = ("first_name", "last_name", "department", "reading_goal_books", "avatar")
        widgets = {
            "first_name": forms.TextInput(attrs={"class": "form-input"}),
            "last_name": forms.TextInput(attrs={"class": "form-input"}),
            "department": forms.TextInput(attrs={"class": "form-input"}),
            "reading_goal_books": forms.NumberInput(
                attrs={"class": "form-input", "min": 1, "max": 500}
            ),
            "avatar": forms.ClearableFileInput(
                attrs={"class": "form-input form-input-file", "accept": ".jpg,.jpeg,.png,.webp,.gif"}
            ),
        }

    def clean_avatar(self):
        avatar = self.cleaned_data.get("avatar")
        if not avatar or not isinstance(avatar, UploadedFile):
            return avatar

        if avatar.size > MAX_AVATAR_BYTES:
            raise forms.ValidationError("Avatar image must be 5 MB or smaller.")

        ext = Path(avatar.name).suffix.lower()
        if ext not in ALLOWED_AVATAR_EXTENSIONS:
            raise forms.ValidationError(
                "Unsupported image format. Allowed: JPG, JPEG, PNG, WEBP, GIF."
            )

        pos = avatar.tell() if hasattr(avatar, "tell") else 0
        raw = avatar.read()
        if hasattr(avatar, "seek"):
            avatar.seek(pos)
        try:
            with Image.open(BytesIO(raw)) as img:
                img.verify()
                if img.format not in {"JPEG", "PNG", "WEBP", "GIF"}:
                    raise forms.ValidationError("Invalid image content format.")
        except (UnidentifiedImageError, OSError, ValueError):
            raise forms.ValidationError("Uploaded file is not a valid image.")
        return avatar
