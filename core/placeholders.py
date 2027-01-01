"""{server}, {user} and the other variables staff can type into messages and embeds."""
import random
import re

import discord

from core.tagscript import Script



def properties(found, prefix, obj, **values):
    """{prefix(key)} for every value that exists here."""
    for key, value in values.items():
        if isinstance(value, (str, int)):
            found[f"{prefix}({key})"] = str(value)


def stamp(when):
    return when.strftime("%Y-%m-%d %H:%M:%S") if hasattr(when, "strftime") else None


def person(found, name, member, mentions):
    shown = member.display_name
    found[name] = member.mention if mentions else shown
    avatar = getattr(getattr(member, "display_avatar", None), "url", None)
    top = getattr(member, "top_role", None)
    properties(found, name, member, id=getattr(member, "id", None), name=getattr(member, "name", None),
               mention=member.mention, avatar=avatar, icon=avatar, proper=str(member),
               created_at=stamp(getattr(member, "created_at", None)),
               joined_at=stamp(getattr(member, "joined_at", None)),
               color=str(getattr(member, "color", "")), position=getattr(top, "position", None),
               roleids=" ".join(str(r.id) for r in getattr(member, "roles", [])))


def words(guild, member=None, channel=None, role=None, mentions=True, target=None):
    """What each variable stands for here. A variable with no value here is left as typed."""
    found = {}
    if guild:
        found["server"] = found["server.name"] = guild.name
        found["server.id"] = str(getattr(guild, "id", ""))
        count = getattr(guild, "member_count", None)
        if count:
            found["membercount"] = found["server.members"] = str(count)
        icon = getattr(getattr(guild, "icon", None), "url", "")
        members = getattr(guild, "members", None)
        properties(found, "server", guild, id=getattr(guild, "id", None), icon=icon, members=count,
                   owner=str(getattr(guild, "owner", None) or ""),
                   random=str(random.choice(members)) if members and len(members) else None,
                   roles=len(getattr(guild, "roles", [])), channels=len(getattr(guild, "channels", [])),
                   created_at=stamp(getattr(guild, "created_at", None)))
    if member:
        person(found, "user", member, mentions)
        person(found, "target", target or member, mentions)
        found["mention"] = member.mention if mentions else member.display_name
        name = member.display_name
        found["user"] = found["user.mention"] = member.mention if mentions else name
        found["username"] = found["user.name"] = name
        found["user.id"] = str(getattr(member, "id", ""))
        top = getattr(member, "top_role", None)
        if role is None and top is not None and not top.is_default():
            role = top
    if channel:
        found["channel"] = channel.mention if mentions else f"#{channel.name}"
        found["channel.name"] = channel.name
        properties(found, "channel", channel, id=getattr(channel, "id", None), mention=channel.mention,
                   topic=getattr(channel, "topic", None) or "", position=getattr(channel, "position", None),
                   slowmode=getattr(channel, "slowmode_delay", None))
    if role:
        found["role"] = role.mention if mentions else f"@{role.name}"
    return found


def fill(text, found):
    """Run the TagScript in the text. A value that contains a block stays as it is."""
    return Script(found).run(text)


def is_link(url):
    return isinstance(url, str) and re.match(r"https?://\S+$", url) is not None


def apply_blocks(embed, data):
    """Put what {embed(...)} blocks set onto the embed, cut to Discord's limits."""
    if data.get("title"):
        embed.title = data["title"][:256]
    if data.get("description"):
        embed.description = data["description"][:4096]
    if is_link(data.get("url")):
        embed.url = data["url"]
    color = data.get("color", "").strip().lstrip("#")
    if re.fullmatch(r"[0-9a-fA-F]{6}", color):
        embed.color = discord.Color(int(color, 16))
    for part, setter, limit in (("author", embed.set_author, 256), ("footer", embed.set_footer, 2048)):
        old = getattr(embed, part)
        key = "name" if part == "author" else "text"
        text, icon = data.get(part), data.get(f"{part}icon")
        icon = icon if is_link(icon) else old.icon_url
        if text or data.get(f"{part}icon"):
            setter(**{key: (text or getattr(old, key) or "\u200b")[:limit], "icon_url": icon})
    if is_link(data.get("image")):
        embed.set_image(url=data["image"])
    if is_link(data.get("thumbnail")):
        embed.set_thumbnail(url=data["thumbnail"])
    for name, value, inline in data.get("fields", []):
        if len(embed.fields) < 25:
            embed.add_field(name=name[:256] or "\u200b", value=value[:1024] or "\u200b", inline=inline)
    if data.get("timestamp", "").strip().lower() == "now":
        embed.timestamp = discord.utils.utcnow()
    return embed


def fill_embed(embed, guild, member=None, channel=None, role=None, script=None, description=True):
    """A copy of the embed with every part run as TagScript. One Script, so a variable saved in the
    description works in the title, fields, footer and links. Titles, authors and footers can't show
    mentions."""
    rich = words(guild, member, channel, role)
    plain = words(guild, member, channel, role, mentions=False)
    script = script or Script(rich, {})
    data = embed.to_dict()

    def show(found):
        """Swap how mentions look, but keep whatever the script saved itself."""
        for name, value in found.items():
            if script.values.get(name) in (rich.get(name), plain.get(name)):
                script.values[name] = value

    def put(target, key, limit, mentions=False):
        if target and target.get(key):
            show(rich if mentions else plain)
            target[key] = script.run(target[key])[:limit]

    if description:
        put(data, "description", 4096, True)
    put(data.get("author"), "name", 256)
    put(data, "title", 256)
    for field in data.get("fields", []):
        put(field, "name", 256)
        put(field, "value", 1024, True)
        field["name"], field["value"] = field["name"] or "\u200b", field["value"] or "\u200b"
    put(data.get("footer"), "text", 2048)
    for part, key in ((None, "url"), ("author", "icon_url"), ("footer", "icon_url"),
                      ("image", "url"), ("thumbnail", "url")):
        target = data if part is None else data.get(part)
        put(target, key, 2000)
        if target and key in target and not is_link(target[key]):
            del target[key]  # Discord refuses the whole message over one bad link
    for part, key in (("author", "name"), ("footer", "text")):
        if part in data and not data[part].get(key):
            data[part][key] = "\u200b"
    show(rich)  # a plain message filled after this can mention again
    return apply_blocks(discord.Embed.from_dict(data), (script.actions or {}).get("embed", {}))
