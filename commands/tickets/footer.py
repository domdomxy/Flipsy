"""Custom footers, and the combined form fields that make room for them (a form holds five)."""
from core.forms import join_icon, split_icon

FOOTER_HINT_LIMIT = 700  # text, separator and icon link


def apply_footer(embed, values, fill=str):
    """Empty keeps the default footer, "none" hides it."""
    text, icon = values.get("footer", ""), values.get("footer_icon", "")
    if text.lower() == "none":
        embed.remove_footer()
    elif text or icon:
        # Discord only draws a footer icon beside some text.
        embed.set_footer(text=fill(text)[:2048] if text else "\u200b", icon_url=icon or None)


def apply_extras(embed, values):
    """Author, title link and fields, as set on the website."""
    if values.get("url"):
        embed.url = values["url"]
    if values.get("author") or values.get("authoricon"):
        embed.set_author(name=values.get("author") or "\u200b", icon_url=values.get("authoricon") or None)
    for field in values.get("fields", []):
        embed.add_field(name=field["name"] or "\u200b", value=field["value"] or "\u200b", inline=field["inline"])


def footer_default(values):
    return join_icon(values.get("footer", ""), values.get("footer_icon", ""))


def read_footer(typed):
    """Returns (values to save, problem or None) from "Text | icon link"."""
    text, icon, problem = split_icon(typed)
    if len(text) > 200:
        problem = "The footer can hold up to 200 characters."
    return {"footer": text, "footer_icon": icon}, problem
