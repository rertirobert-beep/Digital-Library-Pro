from django import template

from apps.core.translations import translate_category_name

register = template.Library()


@register.simple_tag(takes_context=True)
def query_replace(context, **kwargs):
    """Return encoded query string with current GET params updated by kwargs.
    Pass None or empty string to remove a parameter.
    """
    request = context.get("request")
    if request is None:
        return ""
    query = request.GET.copy()
    for key, value in kwargs.items():
        if value is None or value == "":
            query.pop(key, None)
        else:
            query[key] = str(value)
    return query.urlencode()


@register.filter
def cat_name(category, lang: str = "ru") -> str:
    """Return localized category name by slug, falling back to category.name."""
    if category is None:
        return ""
    slug = getattr(category, "slug", "")
    name = getattr(category, "name", str(category))
    return translate_category_name(slug, name, lang)
