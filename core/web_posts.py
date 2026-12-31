"""Messages the dashboard sends or edits in a channel, without a tag or trigger."""
import json
import re
import time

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


async def change(sync, guild, kind, text, read_embed):
    """Send, edit or load one message. Returns why it was refused, or None."""
    channel = guild.get_channel(int(text.get("channel") or 0))
    if channel is None:
        return "Choose a channel first."
    member = guild.get_member(int(text.get("by") or 0))
    theirs = member and channel.permissions_for(member)
    if not theirs or not (theirs.view_channel and theirs.send_messages):
        return f"You can't send messages in #{channel.name}, so Flipsy won't do it for you."
    ours = channel.permissions_for(guild.me)
    if not (ours.view_channel and ours.send_messages and ours.embed_links):
        return f"Flipsy needs to view, send and embed links in #{channel.name}."

    old, given = None, text.get("message", "")
    if given:
        ids = re.findall(r"\d{15,21}", given)  # an ID, or the end of a message link
        if not ids:
            return "That isn't a message ID or link."
        if not ours.read_message_history:
            return f"Flipsy needs Read Message History in #{channel.name}."
        try:
            old = await channel.fetch_message(int(ids[-1]))
        except sync.not_found:
            return f"There is no message with that ID in #{channel.name}."
        if old.author.id != guild.me.id:
            return "Flipsy can only edit messages that Flipsy sent."
        if old.flags.components_v2 or len(old.embeds) > 1:
            return "That message has a layout this editor can't change."

    if kind == "post_load":
        if old is None:
            return "Paste the ID or link of the message to load."
        draft = {**draft_of(old), "channel": str(channel.id), "message": str(old.id), "nonce": time.time()}
        await sync.bot.prefixes._remote("SET", f"post:{guild.id}:{member.id}", json.dumps(draft), "EX", 300)
        return None

    content, title, options = text.get("content", ""), "", {}
    if text.get("mode") == "embed":
        title, options, problem = read_embed(text)
        if problem:
            return problem
        if len(content) > 4096 or not (title or content or options.get("fields") or options.get("image")):
            return "Add a title, a description up to 4096 characters, a field or an image."
    elif not 0 < len(content) <= 2000:
        return "Write a message of 1 to 2000 characters."
    message = tag_body(title, content, options, guild, None, channel)
    if message.get("embed") and len(message["embed"]) > 6000:
        return "That embed is over Discord's 6000 character limit."
    if old:  # None clears whichever part the new version doesn't have
        await old.edit(content=message.get("content"), embed=message.get("embed"),
                       allowed_mentions=message["allowed_mentions"])
    else:
        await channel.send(**message)
    await sync.bot.prefixes._remote("DEL", f"post:{guild.id}:{member.id}")
    return None
