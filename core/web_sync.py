"""Applies changes made on the website and publishes what the website shows."""
import asyncio
import json
import logging
import re
import time

import discord

from commands.catalog import CATEGORIES
from core.gates import SERVER
from commands.tickets.panel import check_look, panel_above, panel_embed, refresh_panel
from commands.tickets.topics import MAX_TOPICS
from commands.utility.tags import MAX_TAGS, MAX_TEXT, RESERVED, clean_name
from commands.utility.tags_store import TagStore
from commands.utility.triggers import CUSTOM_EMOJI, MAX_REACTIONS, MAX_TRIGGERS, normalize, split_emojis
from commands.welcome.store import KINDS, GreetingStore
from commands.economy import custom_items, world
from core import report_log, web_reminders, web_cosmetics, web_moderation, web_posts, web_owner, web_preview, web_reports, web_status, userzones

logger = logging.getLogger(__name__)


def read_embed(text):
    """(title, options, problem) from the website's embed form."""
    options = {}
    color, _, problem = check_look(text.get("color", ""), "")
    if color:
        options["color"] = color
    for key in ("url", "authoricon", "footericon", "image", "thumbnail"):
        if "{" in text.get(key, ""):
            options[key] = text[key]  # a block such as {user(avatar)}, checked when it is sent
        elif text.get(key):
            _, options[key], link_problem = check_look("", text[key])
            problem = problem or (link_problem and "Use links starting with https://.")
    for key in ("author", "footer"):
        if text.get(key):
            options[key] = text[key]
    if text.get("above"):
        options["above"] = text["above"]  # plain text posted over the embed
    title = text.get("title", "")
    fields = [{"name": str(f.get("name", "")).strip(), "value": str(f.get("value", "")).strip(),
               "inline": bool(f.get("inline"))} for f in json.loads(text.get("fields") or "[]")]
    fields = [f for f in fields if f["name"] or f["value"]]
    if fields:
        options["fields"] = fields
    if len(options.get("above", "")) > 2000:
        problem = "The message above the embed can use at most 2000 characters."
    elif len(title) > 256 or any(len(options.get(k, "")) > 256 for k in ("author", "footer")):
        problem = "Title, author and footer can use at most 256 characters."
    elif len(fields) > 25 or any(len(f["name"]) > 256 or len(f["value"]) > 1024 for f in fields):
        problem = "Use up to 25 fields, with 256 character titles and 1024 character descriptions."
    elif len(title) + sum(len(f["name"]) + len(f["value"]) for f in fields) > 3500:
        problem = "The fields are too long for one Discord embed."
    return title, options, problem


def read_buttons(text):
    """(buttons, problem) from the website's link button rows."""
    buttons = [{"label": str(b.get("label", "")).strip(), "url": str(b.get("url", "")).strip()}
               for b in json.loads(text.get("buttons") or "[]")]
    buttons = [b for b in buttons if b["label"] or b["url"]]
    good = len(buttons) <= 5 and all(0 < len(b["label"]) <= 80 and len(b["url"]) <= 512
                                     and b["url"].startswith("https://") for b in buttons)
    return buttons, None if good else "Use up to 5 buttons, each with a label and a https:// link."


def ticket_look(options):
    """The ticket code spells the footer icon footer_icon."""
    if "footericon" in options:
        options["footer_icon"] = options.pop("footericon")
    return options


class WebSync:
    def __init__(self, bot):
        self.bot = bot
        self.tags = TagStore()
        self.greetings = GreetingStore()
        self.fast_until = 0  # check often while someone is trying looks on the website
        self.sent = {}  # key -> last value written, so unchanged data costs nothing
        self.status = web_status.Status()

    @property
    def tickets(self):
        return next((cog.service for cog in self.bot.cogs.values() if hasattr(cog, "service")), None)

    async def run(self, seconds=10):
        await self.bot.wait_until_ready()
        next_publish = 0
        while True:
            try:
                await self.drain()
                if time.monotonic() >= next_publish:
                    next_publish = time.monotonic() + seconds
                    if self.status.due():  # first, so a failure further down doesn't read as offline
                        await self.publish("status", self.status.read(self.bot))
                    await self.publish("guilds", [str(guild.id) for guild in self.bot.guilds])
                    await self.publish("owners", await web_owner.owner_ids(self.bot))
                    await self.publish("report_mods", web_reports.moderators(self.bot))
                    await self.publish("shop_mods", web_reports.shop_managers(self.bot))
                    await self.publish("owner:blacklist", web_owner.blacklist(self.bot))
                    await self.publish("owner:reports", web_reports.listing())
                    await self.publish("owner:servers", web_owner.servers(self.bot))
                    await self.publish("stats", {"servers": len(self.bot.guilds),
                                                 "members": sum(g.member_count or 0 for g in self.bot.guilds)})
                    await self.publish("cosmetics", web_cosmetics.catalog())
                    await self.publish("shop:items", custom_items.listing())
                    await self.publish("world", world.listing())
                    await self.publish("animals", world.animal_listing())
                    if self.art_task is None or self.art_task.done():  # drawing is slow; don't hold up the rest
                        self.art_task = asyncio.create_task(self.publish_art())
                    await self.publish("reminders", web_reminders.state(self.bot))
                    for guild in self.bot.guilds:
                        await self.publish(f"wallets:{guild.id}", web_cosmetics.owners(guild, self.bot.get_cog("Levels")))
                        await self.publish(f"state:{guild.id}", self.state(guild))
            except Exception:  # one bad change must not stop the sync
                logger.exception("Website sync failed")
            await asyncio.sleep(1 if time.monotonic() < self.fast_until else seconds)

    async def drain(self, limit=20):
        """Apply queued website changes. Each one leaves the queue only after it was handled,
        so a crash or restart halfway through loses nothing."""
        for raw in await self.bot.prefixes._remote("LRANGE", "actions", 0, limit - 1) or []:
            try:
                await self.apply(json.loads(raw))
            except Exception:  # a broken change is dropped, or it would block the ones behind it
                logger.exception("Website change failed")
            # by value: the website may have replaced or reordered entries meanwhile
            if await self.bot.prefixes._remote("LREM", "actions", 1, raw) is None:
                break  # database unreachable: try again on the next round

    art_task = None

    async def publish_art(self):
        art, changed = await web_cosmetics.card_art()
        if changed:
            await self.publish("cardart", art)

    async def publish(self, key, value):
        text = json.dumps(value)
        if self.sent.get(key) != text and await self.bot.prefixes._remote("SET", key, text) is not None:
            self.sent[key] = text

    def history(self, guild, table, *key):
        """Names and time the website shows for one tag or trigger."""
        author, editor, edited_at = self.tags.history(guild.id, table, *key)

        def name(user_id):
            user = user_id and (guild.get_member(user_id) or self.bot.get_user(user_id))
            return user.display_name if user else ("Unknown member" if user_id else None)

        return {"author": name(author), "editor": name(editor), "editedAt": edited_at}

    def state(self, guild):
        store = self.tickets.store
        toggles = self.bot.get_cog("Toggles")
        rules = toggles.store.rules(guild.id) if toggles else {}
        return {
            "moderation": web_moderation.state(self.bot, guild),
            "greetings": self.greetings.all(guild.id),
            "rules": {key: on for (scope, key), on in rules.items() if scope == SERVER},
            "channelRules": {str(channel): {key: on for (scope, key), on in rules.items() if scope == channel}
                             for channel in {scope for scope, _ in rules if scope != SERVER}},
            "off": [name for name in CATEGORIES if rules.get((SERVER, f"cat:{name}")) is False],
            "follows": follows.listing(guild.id) if (follows := self.bot.get_cog("Follows")) else None,
            "tags": [dict(zip(("name", "title", "content", "options"), (name, *self.tags.tag(guild.id, name))),
                      **self.history(guild, "tags", name))
                     for name in self.tags.tag_names(guild.id)],
            "triggers": [dict(zip(("phrase", "action", "kind", "value"), row),
                              **self.history(guild, "triggers", row[0], row[1]))
                         for row in self.tags.triggers(guild.id)],
            "topics": [{key: row[key] for key in ("id", "name", "summary", "answer", "tickets", "look")}
                       for row in store.topics(guild.id)],
            "panels": [{**store.panel_values(guild.id, slot), "slot": slot,
                        "posted": str((store.panel_location(guild.id, slot) or [""])[0])}
                       for slot in store.panel_slots(guild.id)],
            "emojis": [{"id": str(e.id), "name": e.name, "animated": e.animated} for e in guild.emojis if e.available],
            "channels": [{"id": str(c.id), "name": c.name} for c in guild.text_channels],
            "roles": [{"id": str(r.id), "name": r.name, "color": f"#{r.color.value:06x}" if r.color.value else ""}
                      for r in reversed(guild.roles)
                      if not (r.is_default() or r.managed)],
            "desk": self.desk(guild),
        }

    async def apply(self, action):
        if action["type"] in ("report", "report_do", "report_cancel"):
            data = action["data"]
            report_id = data.get("id")
            before = report_log.details(report_id)
            embed_id = report_log.message_id(report_id)  # read before a cancel removes the row
            if action["type"] == "report":
                key, message = f"reportnotice:{data['by']}", await web_reports.submit(self.bot, data)
            elif action["type"] == "report_cancel":
                removed, message = web_reports.cancel(data)
                key = f"reportnotice:{data['by']}"
                if removed:
                    await self.bot.prefixes._remote("DEL", f"reportimg:{report_id}")
            else:
                key, message = f"ownernotice:{data['by']}", await web_reports.handle(self.bot, int(data["by"]), data)
            after = report_log.details(report_id)
            if before and not after:
                await report_log.delete(self.bot, embed_id)
            elif after and (not before or before["status"] != after["status"]):
                await report_log.sync(self.bot, report_id)
                await report_log.notify(self.bot, report_id)
            await self.publish("owner:reports", web_reports.listing())
            await self.publish("owner:blacklist", web_owner.blacklist(self.bot))
            if message:
                await self.bot.prefixes._remote("SET", key, message, "EX", 60)
            return
        if action["type"] == "blacklist":  # not tied to a server the bot is in
            by = int(action["data"]["by"])
            # moderators may lift a blacklist, only the owner adds one from this page
            lifting = action["data"].get("do") == "remove" and str(by) in web_reports.moderators(self.bot)
            message = await web_owner.change_blacklist(self.bot, by, action["data"], allowed=lifting)
            if message:
                await self.publish("owner:blacklist", web_owner.blacklist(self.bot))
                await self.bot.prefixes._remote("SET", f"ownernotice:{by}", message, "EX", 30)
            return
        if action["type"] in ("world_save", "world_delete"):
            data, by = action["data"], int(action["data"]["by"])
            if str(by) in await web_owner.owner_ids(self.bot) or str(by) in web_reports.shop_managers(self.bot):
                upload = str(data.get("upload", ""))
                key = f"shopupload:{upload}"
                picture = await self.bot.prefixes._remote("GET", key) if re.fullmatch(r"[0-9a-f-]{36}", upload) else None
                message = world.save(data, picture) if action["type"] == "world_save" else world.delete(data)
                await self.publish("world", world.listing())
                await self.publish("animals", world.animal_listing())
                await self.bot.prefixes._remote("SET", f"ownernotice:{by}", message, "EX", 120)
            return
        if action["type"] in ("item_save", "item_sale", "item_delete"):  # the shop is shared, so only the owner and moderators
            by = int(action["data"]["by"])
            staff = str(by) in await web_owner.owner_ids(self.bot) or str(by) in web_reports.shop_managers(self.bot)
            if not staff:
                message = "That is not allowed."
            elif action["type"] == "item_save" or (action["type"] == "item_sale" and action["data"].get("upload")):
                message = await self.save_item(action["data"], by, new=action["type"] == "item_save")
            else:
                change = custom_items.change_sale if action["type"] == "item_sale" else custom_items.delete
                message = change(action["data"])
            await self.publish("shop:items", custom_items.listing())
            await self.publish("cosmetics", web_cosmetics.catalog())
            await self.bot.prefixes._remote("SET", f"ownernotice:{by}", message, "EX", 120)
            return
        if action["type"] == "zone":  # about the person, not a server
            userzones.save(int(action["data"]["by"]), str(action["data"].get("zone", ""))[:64])
            return
        guild = self.bot.get_guild(int(action["guild"]))
        if guild is None:
            return
        if action["type"] == "owner":
            by = int(action["data"]["by"])
            message = await web_owner.act(self.bot, guild, by, action["data"].get("do"),
                                          action["data"].get("reason", ""))
            if message:
                await self.bot.prefixes._remote("SET", f"ownernotice:{by}", message, "EX", 120)
            return
        if action["type"] == "post_load":
            data = action["data"]
            self.fast_until = time.monotonic() + 120  # the page is open: answer quickly
            if data.get("message"):
                found = await web_posts.load(guild, data)
                await self.bot.prefixes._remote("SET", f"post:{data['by']}:{data['id']}", json.dumps(found), "EX", 60)
            return
        if action["type"] == "preview":
            data = action["data"]
            self.fast_until = time.monotonic() + 120
            image = await web_preview.render(self.bot, guild, int(data["by"]), data)
            await self.bot.prefixes._remote("SET", f"preview:{data['by']}:{data['id']}", image, "EX", 60)
            return
        if action["type"] == "daily":
            by = int(action["data"]["by"])
            message = web_cosmetics.claim_daily(self.bot, guild, by)
            await self.publish(f"wallets:{guild.id}", web_cosmetics.owners(guild, self.bot.get_cog("Levels")))
            await self.bot.prefixes._remote("SET", f"notice:{guild.id}:{by}", message, "EX", 60)
            return
        if action["type"] == "cosmetic":  # a member's own change, so the reply goes only to them
            data = action["data"]
            message = web_cosmetics.choose(guild, int(data["by"]), data["kind"], data["key"])
            await self.publish(f"wallets:{guild.id}", web_cosmetics.owners(guild, self.bot.get_cog("Levels")))
            await self.bot.prefixes._remote("SET", f"notice:{guild.id}:{data['by']}", message, "EX", 60)
            return
        if action["type"].startswith("reminder_"):
            data = action["data"]
            message = web_reminders.change(self.bot, guild, action["type"], data)
            await self.publish("reminders", web_reminders.state(self.bot))
            await self.bot.prefixes._remote("SET", f"notice:{guild.id}:{data['by']}", message, "EX", 60)
            return
        try:
            problem = await self.change(guild, action["type"], action["data"])
        except discord.HTTPException as error:
            problem = f"Discord refused the change: {error.text}"
        await self.bot.prefixes._remote("SET", f"notice:{guild.id}", problem or "Done.", "EX", 60)

    async def save_item(self, data, by, new=True):
        """A picture is too big for the queue, so the website leaves it under its own key."""
        upload = str(data.get("upload") or "")
        if not upload:
            return custom_items.save(data, by)
        key = f"shopupload:{upload}"
        picture = re.fullmatch(r"[0-9a-f-]{36}", upload) and await self.bot.prefixes._remote("GET", key)
        if not picture:
            return "The picture didn't arrive. Choose it again."
        message = (custom_items.save(data, by, upload=picture) if new
                   else custom_items.change_sale(data, upload=picture))
        await self.bot.prefixes._remote("DEL", key)
        return message

    def desk(self, guild):
        row = self.tickets.store.settings(guild.id)
        return {"on": bool(row and row["category_id"]), "staff": str(row and row["staff_role_id"] or ""),
                "transcripts": str(row and row["transcript_channel_id"] or "")}

    async def change_desk(self, guild, text):
        """Turn tickets on or off and choose the staff role and transcript channel."""
        store, cog = self.tickets.store, self.bot.get_cog("Tickets")
        if text.get("enabled") != "1":
            store.disable(guild.id)
            return None
        staff = guild.get_role(int(text.get("staff") or 0))
        if staff is None or staff.is_default() or staff.managed:
            return "Choose a regular role for your ticket staff."
        transcripts = guild.get_channel(int(text.get("transcripts") or 0))
        if transcripts and transcripts.permissions_for(guild.default_role).view_channel:
            return "Transcripts are private, so choose a channel that not everyone can see."
        if not (guild.me.guild_permissions.manage_channels and guild.me.guild_permissions.manage_roles):
            return "Flipsy needs the Manage Channels and Manage Roles permissions."
        row = store.settings(guild.id)
        category = row and guild.get_channel(row["category_id"] or 0)
        if category:
            store.configure(guild.id, category.id, staff.id)
        else:
            channel = guild.get_channel(int(text.get("channel") or 0))
            if channel is None:
                return "Choose a channel for the Open a ticket button."
            allowed = channel.permissions_for(guild.me)
            if not (allowed.view_channel and allowed.send_messages and allowed.embed_links):
                return f"Flipsy needs to view, send and embed links in #{channel.name}."
            await cog.open_desk(guild, staff, channel)
        store.set_transcripts(guild.id, transcripts and transcripts.id)
        return None

    async def change_panel(self, guild, kind, text):
        store = self.tickets.store
        slots = store.panel_slots(guild.id)
        slot = int(text.get("slot") or 0) or next((n for n in (1, 2, 3) if n not in slots), 0)
        if slot not in (1, 2, 3):
            return "You can have up to 3 panels."
        old = store.panel_location(guild.id, slot)
        channel = None
        if kind == "panel_save":
            title, options, problem = read_embed(text)
            if problem:
                return problem
            values = {**ticket_look(options), "title": title, "color": options.get("color", ""),
                      "image": options.get("image", "")}
            for key, limit in (("description", 2000), ("button", 80)):
                values[key] = text.get(key, "")[:limit]
            store.save_panel_values(guild.id, {key: value for key, value in values.items() if value}, slot)
            if text.get("channel"):
                channel = guild.get_channel(int(text["channel"]))
                settings = store.settings(guild.id)
                if channel is None or not settings or not settings["category_id"]:
                    return "Saved, but not posted. Turn tickets on under Ticket setup first."
                allowed = channel.permissions_for(guild.me)
                missing = [name.replace("_", " ").title() for name in ("view_channel", "send_messages", "embed_links")
                           if not getattr(allowed, name)]
                if missing:
                    return f"Saved, but not posted. Flipsy needs {', '.join(missing)} in #{channel.name}."
                if old and old[0] == channel.id and await refresh_panel(self.tickets, guild, slot):
                    return None
        message = None
        if channel:
            message = await channel.send(content=panel_above(guild, store, channel, slot),
                                         allowed_mentions=discord.AllowedMentions.none(),
                                         embed=panel_embed(self.bot, guild, store, channel, slot),
                                         view=self.tickets.make_panel(guild.id, slot))
        old_channel = old and guild.get_channel(old[0])
        if old_channel:
            try:
                await old_channel.get_partial_message(old[1]).delete()
            except discord.NotFound:
                pass
        if kind == "panel_delete":
            store.delete_panel(guild.id, slot)
        else:
            store.save_panel_location(guild.id, channel and channel.id, message and message.id, slot)

    def change_greeting(self, guild, action, text):
        kind = text.get("kind")
        if kind not in KINDS:
            return "Unknown message type."
        if action == "greeting_delete":
            self.greetings.delete(guild.id, kind)
            return None
        mode, content = text.get("mode"), text.get("content", "")
        data = {"mode": "embed" if mode == "embed" else "text", "content": content}
        if kind != "dm":
            channel = guild.get_channel(int(text.get("channel") or 0))
            if channel is None:
                return "Choose a channel first."
            allowed = channel.permissions_for(guild.me)
            if not (allowed.view_channel and allowed.send_messages and allowed.embed_links):
                return f"Flipsy needs to view, send and embed links in #{channel.name}."
            data["channel"] = str(channel.id)
        if mode == "embed":
            title, options, problem = read_embed(text)
            if problem:
                return problem
            if len(content) > 2000 or not (title or content or options.get("fields") or options.get("image")):
                return "Write a title, a message up to 2000 characters, a field or an image."
            data.update(title=title, options=options)
        elif not 0 < len(content) <= 2000:
            return "Write a message of 1 to 2000 characters."
        if kind == "dm":
            buttons, problem = read_buttons(text)
            if problem:
                return problem
            if buttons:
                data.setdefault("options", {})["buttons"] = buttons
        self.greetings.save(guild.id, kind, data)
        return None

    async def change(self, guild, kind, data):
        """Make one change. Returns a message if it was refused."""
        text = {key: str(value).replace("\r\n", "\n").strip() for key, value in data.items()}
        store = self.tickets.store
        if kind in ("modlog_save", "antispam_save", "antiraid_save"):
            return web_moderation.save(self.bot, guild, kind, text)
        elif kind in ("greeting_save", "greeting_delete"):
            return self.change_greeting(guild, kind, text)
        elif kind in ("follow_add", "follow_edit", "follow_remove"):
            follows = self.bot.get_cog("Follows")
            if follows is None:
                return "Following accounts is unavailable right now."
            if kind == "follow_remove":
                follows.store.remove(guild.id, int(text.get("id") or 0))
                return None
            return await follows.add(guild, text.get("platform"), text.get("account", "")[:300],
                                     guild.get_channel(int(text.get("channel") or 0)),
                                     guild.get_role(int(text.get("role") or 0)),
                                     int(text.get("id") or 0) if kind == "follow_edit" else None)
        elif kind == "post_send":
            return await web_posts.change(guild, text, read_embed)
        elif kind == "desk_save":
            return await self.change_desk(guild, text)
        elif kind == "category_toggle":
            toggles, category = self.bot.get_cog("Toggles"), text["category"]
            if toggles is None or category not in CATEGORIES:
                return "That category can't be changed."
            _, keys, covered = toggles.find(category)
            toggles.store.set(guild.id, SERVER, keys, covered, text["enabled"] == "1")
        elif kind == "command_toggle":
            toggles = self.bot.get_cog("Toggles")
            found = toggles and toggles.find(text["command"])
            if not found:
                return "That command can't be turned off."
            channel = int(text.get("channel") or SERVER)
            if channel != SERVER and guild.get_channel(channel) is None:
                return "That channel no longer exists."
            _, keys, covered = found
            toggles.store.set(guild.id, channel, keys, covered, text["enabled"] == "1")
        elif kind == "tag_save":
            name, content = clean_name(text["name"]), text["content"]
            old = self.tags.tag(guild.id, name)
            if not re.fullmatch(r"[\w-]{1,32}", name) or name in RESERVED:
                return "Tag names use 1 to 32 letters, numbers, - or _, and can't be command words."
            if not content or len(content) > MAX_TEXT or len(text.get("title", "")) > 256:
                return "The tag text or title has the wrong length."
            if old is None and len(self.tags.tag_names(guild.id)) >= MAX_TAGS:
                return "This server has too many tags."
            title, options = "", {}
            if text.get("embed") == "on":
                title, options, problem = read_embed(text)
                if problem:
                    return problem
                options.setdefault("color", "5865F2")
            if text.get("access") == "staff":
                options["staff"] = True
            buttons, problem = read_buttons(text)
            if problem:
                return problem
            if buttons:
                options["buttons"] = buttons
            self.tags.save_tag(guild.id, name, title, content, options, by=int(text["by"]) if text.get("by") else None)
        elif kind == "tag_delete":
            self.tags.delete_tag(guild.id, text["name"])
            self.bot.dispatch("triggers_changed", guild.id)  # its triggers went with it
        elif kind in ("trigger_save", "trigger_delete"):
            phrase, action = normalize(text["phrase"]), text["action"]
            if kind == "trigger_delete":
                self.tags.run("DELETE FROM triggers WHERE guild_id = ? AND phrase = ? AND action = ?",
                              guild.id, phrase, action)
            else:
                value, how = text["value"], "emoji"
                if action == "respond":
                    how = text["kind"]
                    value = clean_name(value) if how == "tag" else value
                if action not in ("react", "respond") or how not in ("emoji", "text", "tag", "embed"):
                    return "Unknown trigger type."
                if not 2 <= len(phrase) <= 100 or not 0 < len(value) <= 2000:
                    return "The phrase or response has the wrong length."
                if how == "embed":
                    title, options, problem = read_embed(text)
                    if problem:
                        return problem
                    options.setdefault("color", "5865F2")
                    value = json.dumps({"title": title, "content": value, "options": options})
                if how == "emoji":
                    emojis = split_emojis(value)
                    if not 0 < len(emojis) <= MAX_REACTIONS:
                        return f"Choose 1 to {MAX_REACTIONS} emojis, with no other text."
                    if any(CUSTOM_EMOJI.fullmatch(e) and not self.bot.get_emoji(int(e[:-1].rsplit(":", 1)[1])) for e in emojis):
                        return "Flipsy can't use one of those emojis. Pick one from a server it is in."
                    value = " ".join(emojis)
                if how == "tag" and self.tags.tag(guild.id, value) is None:
                    return "That tag doesn't exist."
                rows = {(row[0], row[1]) for row in self.tags.triggers(guild.id)}
                if (phrase, action) not in rows and len(rows) >= MAX_TRIGGERS:
                    return "This server has too many triggers."
                self.tags.save_trigger(guild.id, phrase, action, how, value,
                                       by=int(text["by"]) if text.get("by") else None)
            self.bot.dispatch("triggers_changed", guild.id)
        elif kind in ("topic_save", "topic_delete"):
            topic_id = int(text["id"]) if text.get("id") else None
            if kind == "topic_delete":
                store.remove_topic(guild.id, topic_id)
            else:
                tickets = text.get("tickets") == "on"
                if not 0 < len(text["name"]) <= 80 or len(text["summary"]) > 100 or len(text["answer"]) > 4000:
                    return "A category field has the wrong length."
                if not tickets and not text["answer"]:
                    return "Without tickets, the category needs some information to show."
                if topic_id is None and len(store.topics(guild.id)) >= MAX_TOPICS:
                    return "This server has too many categories."
                title, options, problem = read_embed(text)
                if problem:
                    return problem
                saved = store.save_topic(guild.id, text["name"], text["summary"], text["answer"], tickets, topic_id)
                store.save_topic_look(guild.id, saved, {**ticket_look(options), "title": title})
            await refresh_panel(self.tickets, guild)
        elif kind in ("panel_save", "panel_delete"):
            return await self.change_panel(guild, kind, text)
