"""Reports sent from the website, handled there by the bot owner and support moderators."""
import sqlite3
import time
from contextlib import closing

from core import web_owner
from core.config import BLACKLIST_DATABASE

MAX_OPEN = 5  # per reporter
MOD_ROLE = 1587655376252440808  # in the support server; its members handle reports


def run(query, *values):
    with closing(sqlite3.connect(BLACKLIST_DATABASE)) as db:
        with db:
            db.execute("CREATE TABLE IF NOT EXISTS reports (id TEXT PRIMARY KEY, kind TEXT, target TEXT, "
                       "target_name TEXT, server TEXT, reason TEXT, reporter TEXT, reporter_name TEXT, "
                       "status TEXT DEFAULT 'open', created INTEGER)")
            # the owner's reason was added later, so older databases need the column
            if "note" not in [column[1] for column in db.execute("PRAGMA table_info(reports)")]:
                db.execute("ALTER TABLE reports ADD COLUMN note TEXT DEFAULT ''")
            if "handled_by" not in [column[1] for column in db.execute("PRAGMA table_info(reports)")]:
                db.execute("ALTER TABLE reports ADD COLUMN handled_by TEXT DEFAULT ''")
            # what the reported user or server was told, kept apart from the reporter's reason
            if "target_note" not in [column[1] for column in db.execute("PRAGMA table_info(reports)")]:
                db.execute("ALTER TABLE reports ADD COLUMN target_note TEXT DEFAULT ''")
            return db.execute(query, values).fetchall()


async def submit(bot, data):
    """Saves a report. Returns the message for the reporter."""
    kind, target, reporter = data.get("kind"), web_owner.parse_id(data.get("target", "")), str(data["by"])
    reason, server = data.get("reason", "").strip()[:1000], web_owner.parse_id(data.get("server", ""))
    if kind not in ("user", "server") or target is None or len(reason) < 10:
        return "Report not sent: check the ID and describe what happened."
    if str(target) == reporter or target == bot.user.id:
        return "Report not sent: you can't report yourself or Flipsy."
    if bot.blacklist.entries.get(int(reporter)):
        return "Report not sent: you can't send reports."
    if run("SELECT COUNT(*) FROM reports WHERE reporter = ? AND status IN ('open', 'review')", reporter)[0][0] >= MAX_OPEN:
        return "Report not sent: wait for your open reports to be reviewed."
    if kind == "user":
        try:
            name = str(bot.get_user(target) or await bot.fetch_user(target))
        except Exception:
            return "Report not sent: no Discord user has that ID."
    else:
        guild = bot.get_guild(target)
        name, server = guild.name if guild else "", None
    sender = bot.get_user(int(reporter))
    run("INSERT OR IGNORE INTO reports (id, kind, target, target_name, server, reason, reporter, reporter_name, created) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", data["id"], kind, str(target), name, str(server or ""), reason,
        reporter, str(sender or data.get("name", "")), int(time.time()))
    return f"Report {data['id']} sent."


def listing():
    keys = ("id", "kind", "target", "targetName", "server", "reason", "reporter", "reporterName", "status", "created", "note", "targetReason")
    # columns are named because older databases don't all have them in the same order
    query = ("SELECT id, kind, target, target_name, server, reason, reporter, reporter_name, status, created, note, "
             "target_note FROM reports ORDER BY created DESC LIMIT 300")
    return [dict(zip(keys, row)) for row in run(query)]


def moderators(bot):
    """IDs of everyone holding the moderator role, minus blacklisted people and bots."""
    roles = (guild.get_role(MOD_ROLE) for guild in bot.guilds)
    return [str(member.id) for role in roles if role for member in role.members
            if not member.bot and member.id not in bot.blacklist.entries]


SHOP_ROLE = 1588678579791728782


def shop_managers(bot):
    """IDs that may manage the shop besides the owner: the shop role, minus blacklisted people and bots."""
    roles = (guild.get_role(SHOP_ROLE) for guild in bot.guilds)
    return [str(member.id) for role in roles if role for member in role.members
            if not member.bot and member.id not in bot.blacklist.entries]


async def handle(bot, user_id, data):
    """A review or decision on one report, by the bot owner or a moderator."""
    owner = str(user_id) in await web_owner.owner_ids(bot)
    if not owner and str(user_id) not in moderators(bot):
        return "Only Flipsy's moderators can do that."
    found = run("SELECT kind, target, reporter FROM reports WHERE id = ?", data.get("id"))
    action = data.get("do")
    if not found:
        return f"Report {data.get('id')} isn't in the bot's database."
    if action not in ("review", "dismiss", "blacklist", "reporter"):
        return "The chosen action didn't reach Flipsy. Refresh the page and try again."
    kind, target, reporter = found[0]
    status = run("SELECT status FROM reports WHERE id = ?", data["id"])[0][0]
    if status not in ("open", "review"):
        return "That report already has a decision."
    if not owner and (str(user_id) == reporter or (kind == "user" and str(user_id) == target)):
        return "You can't handle a report you're part of. Leave it for another moderator."
    if action == "review":
        run("UPDATE reports SET status = 'review', handled_by = ? WHERE id = ?", str(user_id), data["id"])
        return "Report marked as in review."
    note = str(data.get("note", "")).strip()[:500]
    if len(note) < 3:
        return "Give a reason for your decision."
    message, status, sent_reason = "Report dismissed.", "dismissed", ""
    if action != "dismiss":
        if action == "reporter":
            kind, target = "user", reporter
        if not owner and kind == "user" and target in moderators(bot):
            return "Only the bot owner can blacklist a moderator."
        # never reuse the reporter's reason here, the two people read different messages
        target_reason = str(data.get("targetNote", "")).strip()[:web_owner.REASON_MAX]
        if len(target_reason) < 3:
            return f"Give a reason to send to the blacklisted {kind}."
        reason = f"{target_reason} ({data['id']})"
        already = int(target) in bot.blacklist.entries
        message = await web_owner.change_blacklist(
            bot, user_id, {"kind": kind, "target": target, "do": "add", "reason": reason}, allowed=True)
        if int(target) not in bot.blacklist.entries:
            return message
        status = "actioned" if action == "blacklist" else "blocked"
        sent_reason = "" if already else target_reason  # nothing is sent if they were already blacklisted
    run("UPDATE reports SET status = ?, note = ?, target_note = ?, handled_by = ? WHERE id = ?",
        status, note, sent_reason, str(user_id), data["id"])
    return message


def cancel(data):
    """The reporter withdraws a report nobody has started on. Returns (removed, message)."""
    removed = run("DELETE FROM reports WHERE id = ? AND reporter = ? AND status = 'open' RETURNING id",
                  data.get("id"), str(data["by"]))
    if removed:
        return True, f"Report {data['id']} cancelled and deleted."
    return False, "This report can't be cancelled because it's already being handled."
