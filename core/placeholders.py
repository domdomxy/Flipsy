"""{server}, {user} and the other variables staff can type into messages and embeds."""
import discord

from core.tagscript import Script



def words(guild, member=None, channel=None, role=None, mentions=True):
    """What each variable stands for here. A variable with no value here is left as typed."""
    found = {}
    if guild:
        found["server"] = found["server.name"] = guild.name
        found["server.id"] = str(getattr(guild, "id", ""))
        count = getattr(guild, "member_count", None)
        if count:
            found["membercount"] = found["server.members"] = str(count)
    if member:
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
    if role:
        found["role"] = role.mention if mentions else f"@{role.name}"
    return found


def fill(text, found):
    """Run the TagScript in the text. A value that contains a block stays as it is."""
    return Script(found).run(text)


def fill_embed(embed, guild, member=None, channel=None, role=None):
    """A copy of the embed with variables filled. Titles, authors and footers can't show mentions."""
    rich = words(guild, member, channel, role)
    plain = words(guild, member, channel, role, mentions=False)
    data = embed.to_dict()

    def put(target, key, found, limit):
        if target and target.get(key):
            target[key] = fill(target[key], found)[:limit]

    put(data, "title", plain, 256)
    put(data, "description", rich, 4096)
    put(data.get("author"), "name", plain, 256)
    put(data.get("footer"), "text", plain, 2048)
    for field in data.get("fields", []):
        put(field, "name", plain, 256)
        put(field, "value", rich, 1024)
    return discord.Embed.from_dict(data)
