"""Report embeds: full details for mods in the support server, progress by DM for the reporter."""
import base64
import io
import json
import logging
import time

import discord

from core.web_reports import run
from core.website import dashboard

logger = logging.getLogger(__name__)

INVITE = "S5FfT9NPe5"
MODS_CHANNEL = "reports"

# status -> (label, colour, what the reporter is told)
STATUS = {
    "open": ("Open", 0xE5930C, None),
    "review": ("In review", 0x4F56C4, "Your report is being reviewed, so it can no longer be cancelled."),
    "actioned": ("Actioned", 0x30A46C, "The reported {kind} was blacklisted from Flipsy."),
    "dismissed": ("Dismissed", 0x8B8D98, "No action was taken on your report."),
    "blocked": ("Dismissed", 0x8B8D98, "No action was taken, and you can no longer send reports to Flipsy."),
}
_channels = {}


async def channel(bot, name):
    if name not in _channels:
        try:
            guild = bot.get_guild((await bot.fetch_invite(INVITE)).guild.id)
        except discord.HTTPException:
            guild = None
        found = guild and discord.utils.get(guild.text_channels, name=name)
        if not found:
            logger.warning(f"No #{name} channel: is Flipsy in the support server?")
            return None
        _channels[name] = found.id
    return bot.get_channel(_channels[name])


def message_id(report_id):
    # the column is added on first use, so older databases keep working
    if "log_message" not in [column[1] for column in run("PRAGMA table_info(reports)")]:
        run("ALTER TABLE reports ADD COLUMN log_message INTEGER")
    found = run("SELECT log_message FROM reports WHERE id = ?", report_id)
    return found[0][0] if found else None


def details(report_id):
    found = run("SELECT kind, target, target_name, server, reason, reporter, reporter_name, status, created, note, handled_by "
                "FROM reports WHERE id = ?", report_id)
    keys = ("kind", "target", "name", "server", "reason", "reporter", "reporter_name", "status", "created", "note", "handled_by")
    return dict(zip(keys, found[0])) if found else None


def clean(text, limit=1024):
    return discord.utils.escape_markdown(text or "")[:limit]


def mods_embed(bot, report_id, report):
    label, colour, _ = STATUS[report["status"]]
    embed = discord.Embed(title=f"Report {report_id}: {report['kind']}", colour=colour,
                          url=dashboard(f"report/{report_id}"), description=clean(report["reason"], 2000))
    embed.add_field(name=f"Reported {report['kind']}",
                    value=f"{clean(report['name'], 100) or 'Unknown'}\nID: `{report['target']}`")
    embed.add_field(name="Reporter",
                    value=f"{clean(report['reporter_name'], 100) or 'Unknown'}\nID: `{report['reporter']}`")
    if report["server"]:
        guild = bot.get_guild(int(report["server"]))
        embed.add_field(name="Where", value=f"{clean(guild.name, 100) if guild else 'Unknown server'}\n"
                                            f"ID: `{report['server']}`", inline=False)
    embed.add_field(name="Status", value=label)
    embed.add_field(name="Sent", value=f"<t:{report['created']}:F>")
    if report["handled_by"]:
        person = bot.get_user(int(report["handled_by"]))
        embed.add_field(name="Review started by" if report["status"] == "review" else "Decided by",
                        value=f"<@{report['handled_by']}>" + (f"\n{clean(str(person), 100)}" if person else ""),
                        inline=False)
    if report["note"]:
        embed.add_field(name="Decision reason", value=clean(report["note"]), inline=False)
    return embed


async def screenshots(bot, report_id):
    try:
        stored = json.loads(await bot.prefixes._remote("GET", f"reportimg:{report_id}") or "[]")
        return [discord.File(io.BytesIO(base64.b64decode(data.split(",", 1)[1])), filename=f"{report_id}-{n}.jpg")
                for n, data in enumerate(stored[:3], 1)]
    except (ValueError, IndexError):
        return []


async def sync(bot, report_id):
    """Post the mods' embed, or bring it up to date."""
    report = details(report_id)
    target = report and await channel(bot, MODS_CHANNEL)
    if not target:
        return
    embed, number = mods_embed(bot, report_id, report), message_id(report_id)
    try:
        if number:
            await target.get_partial_message(number).edit(embed=embed)
        else:
            sent = await target.send(embed=embed, files=await screenshots(bot, report_id),
                                     allowed_mentions=discord.AllowedMentions.none())
            run("UPDATE reports SET log_message = ? WHERE id = ?", sent.id, report_id)
    except discord.HTTPException as error:
        logger.warning(f"Could not log report {report_id}: {error}")


async def notify(bot, report_id):
    """DM the reporter about a review or a decision."""
    report = details(report_id)
    if not report or not STATUS[report["status"]][2]:
        return
    label, colour, outcome = STATUS[report["status"]]
    embed = discord.Embed(title=f"Report {report_id}: {label}", colour=colour,
                          url=dashboard(f"report/{report_id}"), description=outcome.format(kind=report["kind"]))
    embed.add_field(name=f"Reported {report['kind']}", value=clean(report["name"], 100) or f"`{report['target']}`")
    when = "Review started" if report["status"] == "review" else "Decided"
    embed.add_field(name=when, value=f"<t:{int(time.time())}:D>")
    if report["note"]:
        embed.add_field(name="Reason", value=clean(report["note"]), inline=False)
    embed.set_footer(text="You're getting this because you sent this report.")
    try:
        user = bot.get_user(int(report["reporter"])) or await bot.fetch_user(int(report["reporter"]))
        await user.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException as error:  # most often their DMs are closed
        logger.warning(f"Could not DM the reporter of {report_id}: {error}")


async def delete(bot, number):
    target = number and await channel(bot, MODS_CHANNEL)
    if target:
        try:
            await target.get_partial_message(number).delete()
        except discord.HTTPException as error:
            logger.warning(f"Could not delete a report embed: {error}")
