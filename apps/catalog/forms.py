from django import forms

from apps.catalog.models import Review


class ReviewForm(forms.ModelForm):
    rating = forms.IntegerField(
        min_value=1,
        max_value=5,
        widget=forms.Select(
            choices=[(i, f"{i} Star{'s' if i > 1 else ''}") for i in range(5, 0, -1)],
            attrs={"class": "form-input"},
        ),
    )
    comment = forms.CharField(
        required=False,
        widget=forms.Textarea(
            attrs={
                "class": "form-input form-textarea",
                "rows": 3,
                "placeholder": "Share your thoughts on this book for fellow readers...",
            }
        ),
    )

    class Meta:
        model = Review
        fields = ("rating", "comment")
