"""Messages the dashboard sends or edits in a channel, without a tag or trigger."""
import json
import re
import time

import discord

from commands.utility.tags import tag_body


def draft_of(message):
    """A message as the website's editor fields."""
    if not message.embeds:
        return {"mode": "text", "content": message.content, "title": "", "options": {}}
    embed = message.embeds[0]
    options = {"color": f"{embed.color.value:06x}" if embed.color else "5865f2",
               "above": message.content, "url": embed.url,
               "author": embed.author.name, "authoricon": embed.author.icon_url,
               "footer": embed.footer.text, "footericon": embed.footer.icon_url,
               "image": embed.image.url, "thumbnail": embed.thumbnail.url,
               "fields": [{"name": f.name, "value": f.value, "inline": bool(f.inline)} for f in embed.fields]}
    return {"mode": "embed", "content": embed.description or "", "title": embed.title or "",
            "options": {key: value.strip("\u200b") if key in ("author", "footer") else value
                        for key, value in options.items() if value}}


def mentions(member, channel):
    """Ping what this person could ping themselves. Only text outside an embed ever pings."""
    anyone = channel.permissions_for(member).mention_everyone
    roles = True if anyone else [role for role in member.guild.roles if role.mentionable]
    return discord.AllowedMentions(everyone=anyone, roles=roles, users=True)


def refusal(guild, member, channel):
    theirs = member and channel.permissions_for(member)
    if not theirs or not (theirs.view_channel and theirs.send_messages):
        return f"You can't send messages in #{channel.name}, so Flipsy won't do it for you."
    ours = channel.permissions_for(guild.me)
    if not (ours.view_channel and ours.send_messages and ours.embed_links):
        return f"Flipsy needs to view, send and embed links in #{channel.name}."
    return None


async def find(guild, member, channel, given):
    """(channel, message, problem) for an ID or link. Without a channel, every one is searched."""
    ids = re.findall(r"\d{15,21}", given)
    if not ids:
        return channel, None, "That isn't a message ID or link."
    for place in [channel] if channel else guild.text_channels[:60]:
        problem = refusal(guild, member, place)
        if not problem and not place.permissions_for(guild.me).read_message_history:
            problem = f"Flipsy needs Read Message History in #{place.name}."
        if problem:
            if channel:
                return channel, None, problem
            continue
        try:
            message = await place.fetch_message(int(ids[-1]))
        except (discord.NotFound, discord.Forbidden):
            continue
        if message.author.id != guild.me.id:
            return place, None, "Flipsy can only edit messages that Flipsy sent."
        if message.flags.components_v2 or len(message.embeds) > 1:
            return place, None, "That message has a layout that can't be changed here."
        return place, message, None
    where = f"in #{channel.name}" if channel else "in the channels you can post in"
    return channel, None, f"There is no message with that ID {where}."


async def load(guild, data):
    """A message as editor fields for the website, or {"error": why not}."""
    member = guild.get_member(int(data.get("by") or 0))
    channel = guild.get_channel(int(data.get("channel") or 0))
    channel, message, problem = await find(guild, member, channel, str(data.get("message", "")))
    if problem or member is None:
        return {"error": problem or "You aren't a member of this server."}
    return {**draft_of(message), "channel": str(channel.id), "message": str(message.id)}


async def deliver(guild, member, channel, old, mode, content, title="", options=None):
    """Send a new message, or replace `old`. Returns why it was refused, or None."""
    problem = refusal(guild, member, channel)
    if problem:
        return problem
    options = options or {}
    if mode == "embed":
        if len(content) > 4096 or not (title or content or options.get("fields") or options.get("image")):
            return "Add a title, a description up to 4096 characters, a field or an image."
    elif not 0 < len(content) <= 2000:
        return "Write a message of 1 to 2000 characters."
    message = tag_body(title, content, options if mode == "embed" else {}, guild, None, channel)
    if message.get("embed") and len(message["embed"]) > 6000:
        return "That embed is over Discord's 6000 character limit."
    message["allowed_mentions"] = mentions(member, channel)
    if old:  # None clears whichever part the new version doesn't have
        await old.edit(content=message.get("content"), embed=message.get("embed"),
                       allowed_mentions=message["allowed_mentions"])
    else:
        await channel.send(**message)
    return None


async def change(guild, text, read_embed):
    """The website's Send or Save button."""
    channel = guild.get_channel(int(text.get("channel") or 0))
    if channel is None:
        return "Choose a channel first."
    member = guild.get_member(int(text.get("by") or 0))
    old = None
    if text.get("message"):
        _, old, problem = await find(guild, member, channel, text["message"])
        if problem:
            return problem
    title, options = "", {}
    if text.get("mode") == "embed":
        title, options, problem = read_embed(text)
        if problem:
            return problem
    return await deliver(guild, member, channel, old, text.get("mode"), text.get("content", ""), title, options)
