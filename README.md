# Flipsy Discord Bot

A Discord bot for moderation, levels, music, games, tickets and more, based on Flipsy from the [NoodleCore](https://noodlecore.net/) show.

- Website and dashboard: https://flipsy-website.vercel.app ([source](https://github.com/domdomxy/Flipsy-website))
- Support server: https://discord.gg/S5FfT9NPe5
- NoodleCore community: https://discord.gg/rUNsVDxbHa

## Setup

1. Keep your existing `.env` file in the project root.
2. Make sure it contains your Discord bot token:
   `DISCORD_TOKEN=your_token_here`
3. Activate your virtual environment.
4. Install dependencies if needed:
   `pip install -r requirements.txt`
5. Start the bot:
   `python bot.py`

Do not share your `.env` file or publish your Discord token.

The bot also needs the **Server Members** and **Message Content** intents, switched on in the Discord developer portal.

## Website

The website and the bot talk through an Upstash Redis database. To use it, add these to `.env`, with the same values the website uses:

```
UPSTASH_REDIS_REST_URL=...
UPSTASH_REDIS_REST_TOKEN=...
```

Changes made on the website are applied by the bot, so it has to be running. It also sends a status report every 30 seconds, which the website's status page reads. Restart the bot after updating it.

## Reports and moderators

`/report` or the website sends a report about a user or server, with up to 5 screenshots. A report is **open**, then optionally **in review**, then **actioned** or **dismissed**. The reporter can cancel it while it is open, and gets a DM when it goes into review or is decided.

Reports are logged in a private `#reports` channel in the support server, showing who started the review or decided. Screenshots stay on the website.

The bot owner and everyone with the moderator role (`MOD_ROLE` in `core/web_reports.py`) can handle reports. Moderators cannot handle a report they sent or are named in, and only the owner can blacklist a moderator. Give the role access to `#reports`.

## Slowmode

- `!cooldown set #general 30s` - set a channel's slowmode.
- `!cooldown bypass #general @VIP` - let a role skip it.
- `!cooldown reset #general` - turn it off. Add a role to remove only that role's bypass.

The bypass uses Discord's **Bypass Slowmode** permission. Flipsy needs that permission and **Manage Roles** to grant it; the invite link does not include Bypass Slowmode, so give it to Flipsy's role yourself.

## Music

Music needs two programs on the computer running the bot. On Windows:

1. `winget install Gyan.FFmpeg` (plays the audio)
2. `winget install DenoLand.Deno` (needed for YouTube)

Then open a new terminal and run `pip install -U -r requirements.txt`. Flipsy needs the **Connect** and **Speak** permissions.

- `!play <song or link>` - play or queue a song (YouTube search, or a YouTube, SoundCloud or Spotify link). Alias `!p`.
- Spotify songs, albums and playlists work without an API key: the names are read from Spotify and each song is played from YouTube, so a version can occasionally differ. Private playlists don't work, and only the first songs that fit in the queue are added.
- `!pause`, `!resume`, `!skip` - control playback.
- `!queue` - show what's playing and what's next, with a menu to play a queued song now and Previous / Next pages. Aliases `!q`, `!np`.
- `!stop` - clear the queue and leave. Alias `!leave`.

Only members in the bot's voice channel can control it. It leaves after 3 minutes with an empty queue or 1 minute alone. YouTube and SoundCloud playlists are not supported.

If YouTube stops working, update with `pip install -U "yt-dlp[default]"` and restart the bot.

## XP and ranking system

The XP system is enabled by default in each server. Every message that counts earns XP immediately:

- **12 to 18 XP** at random for a message that counts.
- **Up to 10 bonus XP** for longer messages (1 for every different word).
- **5 bonus XP** for an attachment.
- **30 XP** at most per message.

Nothing is earned for bot commands, repeating your last rewarded message, or messages with fewer than 4 letters or digits or fewer than 3 different characters (links, mentions and custom emojis are not counted). An attachment still earns XP on its own.

XP, rankings, system settings, and level rewards are saved in `levels.db` in the project root. The database is created automatically and survives bot restarts.

### Member commands

- `!rank` - show your level and XP progress.
- `!rank @member` - show another member's rank.
- `!leaderboard` - show the overall top 10. Use `!leaderboard weekly` or `!leaderboard monthly` for the current week or month.
- `!lb` - leaderboard alias.

The leaderboard is one box with Rank or Economy buttons, period buttons, the picture, then Previous and Next. Weeks start on Monday and months on the 1st, using the host computer's clock. Weekly and monthly XP is counted from the day this feature is first run. Each page shows 10 members. Only the person who opened the leaderboard can use its buttons.

### Administrator commands

Replace `!` with the server's current prefix.

- `!levels enable` - enable XP collection and level-up announcements.
- `!levels disable` - pause XP collection and level-up announcements. Existing XP and rewards are kept.
- `!status` - see whether levels are on.
- `!levelreward add 5 @Member` - give the Member role when someone reaches level 5.
- `!levelreward add 10 @Veteran` - add another reward.
- `!levelreward remove 10 @Veteran` - remove one role reward from level 10.
- `!levelreward remove 10` - remove all role rewards for level 10.
- `!levelreward list` - list configured rewards.

You can configure multiple roles for the same level. Flipsy needs the **Manage Roles** permission, and its highest role must be above every reward role it needs to assign. Deleted or inaccessible roles are skipped and logged in the terminal.

### XP progression

The total XP required to reach each level increases as members progress: `20 × level² + 60 × level` (level 1 at 80 XP, level 5 at 800, level 10 at 2,600). At each level-up, members also receive any earlier role reward they are missing. The `rank` command shows the member's current progress toward the next level.

## Other notes

- The bot must be online to collect XP and send level-up announcements.
- The `levels.db` file contains server/member XP data. Back it up if you want to preserve rankings when moving the project.
- Keep `.env`, `.venv/`, and `__pycache__/` out of public repositories.

### Rank and leaderboard images

The `rank` and `leaderboard` commands send generated PNG image cards instead of embeds. The leaderboard still shows 10 members per page. Its navigation buttons are plain-text **Previous** and **Next** buttons without emojis. Pillow is installed automatically when you run `pip install -r requirements.txt`.

## Restoring roles

`!restore @member` gives a member the roles they had before they left or were kicked or banned. They must be back in the server first (unban them if needed). It needs the **Manage Roles** permission.

Flipsy saves roles when it starts, whenever they change and when a member leaves, so it can only restore members it has seen with those roles since this feature was added. Deleted roles, roles managed by integrations, the Muted role and roles ranked too high are skipped.

## Shared economy

Coins, items, upgrades, cooldowns and the rich list are the same in every server. XP, levels, ranks and level rewards stay separate per server.

The first start after updating merges the old per-server wallets (coins and trophies add up; upgrades keep the best) and saves `economy.per-server-backup.db` first.

## Economy level

One global level, separate from each server's chat levels. You earn XP from `!daily` (50), `!cook` (10), `!deliver` (15) and successful hunts (20). Level N starts at `50 x N x (N+1)` XP and pays N x 100 coins. It shows in `!profile`. Change the numbers in `commands/economy/ranks.py`.

## Menus

`!profile` has a menu for Overview, Kitchen, Hunting and (on your own) Cooldowns. `!recipes` and `!cooldowns` open it on that page. `!rich` switches between coins and economy level.

## Confirmations

`!give`, `!gift`, `!take` and `!trade` ask for Confirm or Cancel first (30 seconds). A trade still needs the buyer to press Accept.

## Noodle economy

Members must agree to the rules (**I agree** button) before using any economy command, once in total. Edit them in `commands/economy/rules.py` and raise `RULES_VERSION` to ask everyone again.

- `!daily`, `!cook`, `!cooldowns`, `!balance`, `!rich`, `!inventory`, `!recipes`, `!shop`, `!give`
- `!deliver` (20 to 50 minute cooldown, depending on where you go), `!coinflip 100 tails` (up to 5,000 per bet), and a bonus for cooking 5 times in a day.
- `!gift @member 1000`, `!take @member 1000` - bot owner only.
- Cooldowns and rewards are at the top of `commands/economy/kitchen.py`. Cooking has a 30 second cooldown (18 with the best stove) and hunting 25 seconds, counted from the end of the hunt.
- `!slots 100`, `!blackjack 100` - casino games, up to 5,000 per bet.
- `!hunt` - aim with the arrow buttons and shoot. `!profile` shows weapons and trophies, `!use <id>` (or `!equip`) equips a weapon, background or frame you own. Buy weapons and kitchen tools in `!shop`.
- `!profile [@member]` - level, noodles, gear and trophies.
- Bought weapons wear out (bow 10 hunts, shotgun 15, rifle 20). Change `DURABILITY` in `commands/economy/games.py`.
- Cooldown notices delete themselves when the cooldown ends.
- `!roulette 100 red` - red, black, even, odd pay x2; a single number pays x36.
- `!trade @member deer 500 2` - offer weapons or trophies for noodles; the buyer presses Accept.
- After a cooldown notice, repeats of that command are ignored until the cooldown ends.
- `!economyrules` (`!erules`) - the rules and a how-to-play guide. The guide is in `commands/economy/rules.py`.

## Server invites

The owner-only `!servers` panel has a **Get invite** button on each server's details screen. It uses the public vanity link if there is one, otherwise it creates a single-use invite that expires in an hour and shows in that server's audit log.

## Command limit

Anyone using more than 5 commands in 10 seconds is told to slow down. Change `LIMIT` and `WINDOW` in `core/ratelimit.py`.

## Time zones

- `!tz set Tunis` - save your city and time zone. `Paris, France` and `Africa/Tunis` work too.
- `!tz` or `!tz @member` - show the location, time zone and local time.
- `!tz list` - show everyone who has set one.
- `!tz remove` - delete yours.

City lookup uses the free [Open-Meteo geocoding API](https://open-meteo.com/en/docs/geocoding-api) (non-commercial use). Entries are saved per server in `timezones.db`.

## Snipe

`!snipe` shows the last message deleted in the channel, for up to 10 minutes. `!snipe list` pages through the last 25 with Back / Next buttons, and `!snipe clear` (Manage Messages) forgets them. Deleted messages are kept in memory only. Bot messages, bulk deletes such as `!clear`, and messages sent before the bot started are not captured.

## Giveaways

Staff (**Manage Server**, **Manage Messages** or **Timeout Members**) run giveaways. Members join with the **Enter** button, and the host is whoever starts it.

- `!giveaway start 1d 1 Discord Nitro donor: @member message: Good luck!` - duration, winners, prize, then any options. `channel:`, `role:` (needed to enter) and `image:` also work. The donor message is sent in its own embed.
- `!giveaway` lists running giveaways.
- `!giveaway end <ID|link>`, `!giveaway reroll <ID|link> [winners]`, `!giveaway cancel <ID|link>`

Giveaways are saved in `giveaways.db`. One that ran out while the bot was off is drawn at the next start.

## Tags and triggers

Tags are saved messages. Anyone can send one with `!tag <name>`; managing them needs **Manage Messages**.

- `!tag create rules Be kind.` or `!tag embed rules Server rules | Be kind.`
- `!tag edit`, `!tag delete`, `!tag list`
- `!tag set <name> <option> <value>` customizes the embed. Options: `title`, `color`, `author`, `authoricon`, `footer`, `footericon`, `image`, `thumbnail`, `url` (the title's link). Use `none` to remove one. Triggers that send the tag use the same look.

Ticket footers are a field in the **Edit panel** and **Edit ticket message** forms, written as `Text | icon link`. Leave it empty for the default footer, or type `none` to hide it.

`!tag edit <name>` with no text opens the same kind of editor for a tag. `!tag embed <name>` with no text creates a new embed tag there.

Triggers need **Manage Server**. Put phrases of more than one word in quotes.

- `!trigger reply "good morning" Morning!`
- `!trigger tag "the rules" rules`
- `!trigger react "good job" 🎉`
- `!trigger` lists them and `!trigger delete good job` removes one.

Phrases match whole words and ignore capitals. A message gets at most one reply and three reactions, and replies are limited to one every 5 seconds per channel.

## Temporary bans

`!softban @member 7d Spamming` (or `!tempban`) bans someone and unbans them when the time is up, up to 365 days. It needs **Ban Members**. Running it again changes the duration, `!ban` makes it permanent and `!unban` ends it early. The bot must be running to lift a ban; if it was off, it does so when it next starts.

## Slash commands

Every command works both as a prefix command and as a slash command. Invite the bot with the `bot` and `applications.commands` OAuth2 scopes. Slash commands are synced at startup; global updates can take some time to appear. Slash command replies are private, prefix command replies are normal channel messages.

## Project layout

- `bot.py` - entry point.
- `core/` - bot class, settings, embeds, prefixes, durations and error handling.
- `commands/` - one folder per help category.
- `commands/catalog.py` - descriptions, usage and permissions of every command.

To add a command, add its entry to `catalog.py`, then write it in a cog. A new file also needs a line in `EXTENSIONS` in `core/config.py`.

## Text to speech

Join a voice channel and run `!tts Hello` (or `/tts say`). `!tts channel #channel` sets the channel Flipsy joins and reads by itself:

- **A voice channel:** Flipsy joins as soon as someone is in it and reads its chat.
- **A text channel:** Flipsy joins your voice channel when you write there.

It leaves when no one is left. After `!tts leave` it stays out until that voice channel empties, or you use `!tts join`. Each member can set their own voice, speed and pitch; server settings need **Manage Server**. See `!help voice` for every command.

It needs FFmpeg and an internet connection. Speech is generated by Microsoft Edge's online voices through `edge-tts`, so spoken text is sent to Microsoft. Music and text to speech share one voice connection: `play` takes it over, and `tts` waits until music is stopped.

## Personal voice channels

An administrator runs `!vc setup` once. Anyone who joins **➕ Join to create** gets their own channel and is moved into it. The owner controls it with the buttons in its chat or with `!vc` commands (see `!help voice`): name, member limit, lock, hide, permit, remove and transfer. Name and limit are remembered. The channel is deleted when everyone leaves.

Flipsy needs **Manage Channels**, **Manage Roles**, **Move Members** and **Connect**.

## Tickets

1. An administrator runs `!ticket setup @Staff #support`. Flipsy creates a **Tickets** category and posts an **Open a ticket** button.
2. Optional: staff run `!ticket panel` to change the panel and the message inside new tickets. The message can use `{user}`, `{subject}`, `{details}`, `{number}` and `{server}`.
3. Optional: `!ticket transcripts #private-channel` keeps a text copy of every deleted ticket.
4. Members press the button and get a private channel. Each member can have one open ticket.

Staff can claim, unclaim, close, reopen and delete tickets, and use `!ticket add` / `!ticket remove`. The staff role and anyone with **Manage Server** count as staff. Flipsy needs **Manage Channels** and **Manage Roles**.

## Translating

`!tr fr Good morning` translates into French; the source language is detected. `!tr Bonjour` translates into English, `!tr en>ar Hello` sets the source, and replying to a message with `!tr ar` translates it. Members can also right-click (or long-press) a message and choose **Apps → Translate** to get it privately in their Discord language.

Text goes to Google's free translation endpoint (unofficial), or to MyMemory if that fails.

## Turning commands off

Staff (**Manage Server**, **Manage Messages** or **Timeout Members**) can switch a command or a whole category on and off.

- `!command disable music` - off in the whole server.
- `!command enable music #music` - then allow it in one channel.
- `!command disable rank #general` - off in one channel.
- `!command list [#channel]` shows every command and whether it is enabled. `!command reset` removes all rules and needs **Manage Server**. Quote two-word names: `"ticket close"`.

Channel rules beat server rules, and threads follow their parent channel. `help`, `command`, `prefix`, `blacklist` and `servers` can't be turned off. Buttons already posted (ticket panels, menus) keep working.

## Welcome, farewell and welcome DM

Build the three messages on the website (**Welcome** in the server sidebar), as plain text or an embed. `!greeting` previews them all. `!command disable welcome` (or `greeting welcome`, `greeting farewell`, `greeting dm`) stops them.

## Log channels

Administrators can send the moderation log to up to 5 channels with `!modlog add` and `!modlog remove`. Use `!modlog remove` to drop one.

Each channel shows `all`, `public` or `private` logs:

- `!modlog add #punishments public` - bans, softbans, unbans, kicks, timeouts, mutes and their reversals.
- `!modlog add #staff-logs private` - roles, restores, clears, locks, unlocks and slowmode.

Bot blacklist changes are public logs, posted only in the support server (found through the support invite). The log type switches apply before channel routing.

## Tests

Run `python -m unittest discover tests`.

## Anti-spam

`!antispam on` watches for floods (5 messages in 5 seconds), the same message 4 times in 30 seconds, and 6 or more mentions in one message. It deletes the spam, times the sender out for 5 minutes and logs it. Members with **Manage Messages** are ignored.

- `!antispam` shows the settings and `!antispam off` stops it.
- `!antispam limit 6 5` changes the flood limit.
- `!antispam timeout 10m` changes the timeout.
- `!antispam ignore #channel` or `@role` adds an exception; run it again to remove it.

Managing it needs **Manage Server**. The bot needs **Manage Messages** and **Timeout Members**.

## Anti-raid and lockdown

- `!antiraid on [age]` kicks accounts younger than the age (default `7d`) as they join. `!antiraid off` stops it, and `!antiraid` shows the setting.
- `!lockdown [reason]` stops members from sending messages, reacting, creating threads and joining voice in public channels. `!lockdown end` restores the previous permissions.

Lockdown needs Administrator to use, and the bot needs Manage Roles plus the permissions it is blocking. Staff (Manage Messages or Timeout Members) can still talk. Channels created during a lockdown and per-member allows are not locked.

## Tasks

`!tasks` shows daily, weekly and monthly lists on your shop background, mixing work (cook, deliver, hunt, daily bowl) with fun (social commands, rock paper scissors, duels, ship and vibecheck). Reroll lets you pick one unfinished task to swap; each task slot can be rerolled once per period. Targets and rewards are in `commands/economy/task_store.py`.

## Warnings and reminders

- `!warn @member reason` records a warning and messages the member. `!warnings @member` lists them; `!warnings remove <number>` and `!warnings clear @member` delete them. Needs **Moderate Members**.
- `!remind 2h text` sends the reminder later, in the same channel or by DM. `!remind list` and `!remind cancel <number>` manage them.
- Claiming every task on a daily, weekly or monthly list pays a one-time bonus.
- `gift` and `take` are for the bot owner only.

- Starting a `pot` needs **Manage Messages**, **Manage Server** or **Timeout Members**. Anyone can join one.
