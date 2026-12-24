"""Precise actions on the Mac: open an app, reminders, calendar, volume, music. Off by default.

Safety:
- A fixed list of actions, each one a fixed script. What the model writes is passed as data, never as code.
- Nothing can be deleted or changed: reminders and events are only added.
- Everything that acts asks the user (see tools.Actions). macOS also asks, once, for each app.
"""
import datetime
import re
import subprocess
from pathlib import Path

DATE = """
on makeDate(y, mo, d, h, mi)
	set x to current date
	set day of x to 1
	set year of x to y as integer
	set month of x to mo as integer
	set day of x to d as integer
	set time of x to (h as integer) * 3600 + (mi as integer) * 60
	return x
end makeDate
"""
REMINDER = DATE + """
on run {theTitle, theNotes, theList, y, mo, d, h, mi, timed}
	tell application "Reminders"
		if theList is "" then
			set target to default list
		else
			if not (exists list theList) then
				set AppleScript's text item delimiters to ", "
				return "NO LIST" & linefeed & ((name of lists) as text)
			end if
			set target to list theList
		end if
		set r to make new reminder at end of reminders of target with properties {name:theTitle}
		if theNotes is not "" then set body of r to theNotes
		if y is not "" then
			if timed is "yes" then
				set due date of r to my makeDate(y, mo, d, h, mi)
			else
				set allday due date of r to my makeDate(y, mo, d, 0, 0)
			end if
		end if
		return (name of r) & linefeed & (name of target)
	end tell
end run
"""
REMINDERS = """
on run
	set out to ""
	tell application "Reminders"
		repeat with l in lists
			set theNames to name of (reminders of l whose completed is false)
			set theDates to due date of (reminders of l whose completed is false)
			repeat with i from 1 to count of theNames
				set when to ""
				if item i of theDates is not missing value then
					set x to item i of theDates
					set when to ((year of x) as text) & "-" & ((month of x) as integer) & "-" & (day of x) & " " & ((time of x) div 60)
				end if
				set out to out & (name of l) & tab & when & tab & (item i of theNames) & linefeed
			end repeat
		end repeat
	end tell
	return out
end run
"""
EVENT = DATE + """
on run {theTitle, theNotes, theCalendar, thePlace, y, mo, d, h, mi, minutesLong, timed}
	tell application "Calendar"
		set found to every calendar whose writable is true
		if theCalendar is not "" then set found to every calendar whose writable is true and name is theCalendar
		if (count of found) is 0 then
			set AppleScript's text item delimiters to ", "
			return "NO LIST" & linefeed & ((name of (every calendar whose writable is true)) as text)
		end if
		set target to item 1 of found
		set startDate to my makeDate(y, mo, d, h, mi)
		set endDate to startDate + (minutesLong as integer) * 60
		set e to make new event at end of events of target with properties {summary:theTitle, start date:startDate, end date:endDate}
		if timed is "no" then set allday event of e to true
		if thePlace is not "" then set location of e to thePlace
		if theNotes is not "" then set description of e to theNotes
		return (summary of e) & linefeed & (name of target)
	end tell
end run
"""
VOLUME = """
on run {level}
	if level is "mute" then
		set volume with output muted
	else if level is "unmute" then
		set volume without output muted
	else if level is not "" then
		set volume output volume (level as integer) without output muted
	end if
	set s to get volume settings
	return ((output volume of s) as text) & " " & ((output muted of s) as text)
end run
"""
PLAYER = """
on run {what, q}
	tell application "APP"
		if what is "play" then
			SEARCH
			play
		else if what is "pause" then
			pause
		else if what is "next" then
			next track
		else if what is "previous" then
			previous track
		end if
		delay 0.7
		if player state is stopped then return "stopped"
		return (player state as text) & linefeed & (name of current track) & linefeed & (artist of current track)
	end tell
end run
"""
IN_LIBRARY = """if q is not "" then
				set found to (every track of library playlist 1 whose name contains q or artist contains q or album contains q)
				if (count of found) is 0 then return "NOT FOUND"
				play item 1 of found
				delay 0.7
				return (player state as text) & linefeed & (name of current track) & linefeed & (artist of current track)
			end if"""
APPS = ("/Applications", "/System/Applications", "/System/Applications/Utilities", "/Applications/Utilities", "~/Applications")
# Asked once per session at most; everything else is asked each time.
LIGHT = {"open_app": "opening apps", "volume": "the volume", "music": "music"}
NAMES = ["open_app", "volume", "music", "create_reminder", "list_reminders", "create_event"]


class ActionError(Exception):
    pass


def script(source, *args, timeout=120):
    """Runs a fixed script. The first time, macOS asks the user whether the terminal may control the app."""
    try:
        r = subprocess.run(["/usr/bin/osascript", "-", *map(str, args)], input=source, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        raise ActionError("No answer from the app. If macOS is showing a permission window, the user must accept it, then ask again. "
                          "The action may still have been done: check before repeating it.")
    if r.returncode:
        if "-1743" in r.stderr:
            raise ActionError("macOS refuses that the terminal controls this app. The user can allow it in System Settings > "
                              "Privacy & Security > Automation.")
        raise ActionError("The app refused: " + r.stderr.strip()[-300:])
    return r.stdout.strip("\n")


def moment(when):
    """(date, whether a time was given)"""
    when = str(when).strip()
    try:
        date = datetime.datetime.fromisoformat(when)
    except ValueError:
        raise ActionError("Give the date as 2026-12-31 or 2026-12-31 15:00.")
    if date.tzinfo:
        date = date.astimezone().replace(tzinfo=None)
    timed = len(when) > 10
    now = datetime.datetime.now()
    if (date if timed else date + datetime.timedelta(days=1)) < now:
        raise ActionError(f"{when} is in the past: today is {now:%A %Y-%m-%d, %H:%M}. Correct the date, or ask the user.")
    return date, timed


def spoken(date, timed):
    return f"{date:%A} {date.day} {date:%B %Y}" + (f", {date:%H:%M}" if timed else ", all day")


def find_app(name):
    """An installed application, by its name. Never a path: nothing else can be started."""
    wanted = str(name).strip().lower().removesuffix(".app")
    apps = {}
    for folder in APPS:
        for p in Path(folder).expanduser().glob("*.app"):
            apps.setdefault(p.stem.lower(), p)
    if wanted in apps:
        return apps[wanted]
    # Apps shown under a translated name: "Calendrier" is Calendar.app.
    found = [p for stem, p in apps.items() if wanted and (wanted in stem.split() or stem.startswith(wanted))]
    if len(found) == 1:
        return found[0]
    raise ActionError(f"No single app is called '{name}'." + (f" Close names: {', '.join(p.stem for p in found[:8])}." if found else
                      " Give its English name (Calendar, Notes, System Settings…)."))


def prepare(action, title="", when="", minutes=60, value="", notes="", place="", into=""):
    """Checks a request. Returns (lines shown to the user, function that does it)."""
    title, notes, place, into = (" ".join(str(x or "").split()) if x is not notes else str(x or "").strip() for x in (title, notes, place, into))
    value = str(value if value is not None else "").strip()
    if action == "open_app":
        app = find_app(value or title)

        def run():
            r = subprocess.run(["/usr/bin/open", str(app)], capture_output=True, text=True, timeout=30)
            if r.returncode:
                raise ActionError(r.stderr.strip()[:300])
            return f"{app.stem} is open."
        return [f"Open {app.stem}"], run
    if action == "volume":
        level = value.lower().rstrip("% ")
        if level not in ("", "mute", "unmute") and not (level.isdigit() and int(level) <= 100):
            raise ActionError("value must be a number from 0 to 100, mute, unmute, or empty to know the volume.")

        def run():
            now, muted = script(VOLUME, level).rsplit(" ", 1)
            if now == "missing value":
                raise ActionError("The volume of this output (screen, audio interface) cannot be set by the Mac.")
            return f"Volume: {now}%" + (", muted" if muted == "true" else "")
        return [f"Set the volume to {level}%" if level.isdigit() else f"Sound: {level}"] if level else None, run
    if action == "music":
        what = value.lower() or ("play" if title else "")
        if what not in ("play", "pause", "next", "previous", "playing", ""):
            raise ActionError("value must be play, pause, next, previous, or playing to know the current song.")
        open_now = lambda name: subprocess.run(["/usr/bin/pgrep", "-xq", name]).returncode == 0
        app = "Spotify" if open_now("Spotify") else "Music"
        if app == "Spotify" and title:
            raise ActionError("Spotify can be paused or resumed, but not searched. Ask the user to choose the song in Spotify, or to close it to use Music.")

        def run():
            if what in ("playing", "") and not open_now(app):
                return "No music app is open."
            out = script(PLAYER.replace("APP", app).replace("SEARCH", IN_LIBRARY if app == "Music" else ""), what, title).split("\n")
            if out[0] == "NOT FOUND":
                raise ActionError(f"Nothing called '{title}' in the user's Music library.")
            return f"{app}: {out[0]}" + (f", {' - '.join(filter(None, out[1:]))}" if len(out) > 1 else "")
        return None if what in ("playing", "") else [f"{app}: {what}" + (f" \"{title}\"" if title else "")], run
    if action == "list_reminders":
        def run():
            rows = []
            for line in script(REMINDERS).splitlines():
                if line.count("\t") < 2:  # rest of a title on several lines
                    continue
                name, date, text = line.split("\t", 2)
                if date:
                    day, mins = date.split(" ")
                    date = "{:04}-{:02}-{:02}".format(*map(int, day.split("-"))) + (f" {int(mins) // 60:02}:{int(mins) % 60:02}" if int(mins) else "")
                rows.append((date or "9", f"- {text} ({name}{', ' + date if date else ''})"))
            return f"{len(rows)} reminders to do\n" + "\n".join(r for _, r in sorted(rows))
        return ["Read the reminders that are not done"], run
    if action not in ("create_reminder", "create_event"):
        raise ActionError(f"Unknown action. Possible: {', '.join(NAMES)}.")
    if not title:
        raise ActionError("Give a title.")
    if action == "create_event" and not when:
        raise ActionError("Give the date in when. If the user did not say it, ask them.")
    date, timed = moment(when) if when else (None, False)
    minutes = int(minutes or 60)
    if not 1 <= minutes <= 60 * 24 * 31:
        raise ActionError("minutes is the length of the event: from 1 to 44640.")
    parts = (date.year, date.month, date.day, date.hour, date.minute) if date else ("",) * 5
    event = action == "create_event"
    lines = [f"New {'event' if event else 'reminder'}: {title}"]
    if date:
        end = date + datetime.timedelta(minutes=minutes)
        lines.append(spoken(date, timed) + (f" to {end:%H:%M}" + (f" on {end:%A}" if end.date() != date.date() else "") if event and timed else ""))
    lines += [f"{k}: {v}" for k, v in (("Place", place if event else ""), ("Notes", notes), ("Calendar" if event else "List", into)) if v]

    def run():
        flag = "yes" if timed else "no"
        out = script(EVENT, title, notes, into, place, *parts, minutes, flag) if event else script(REMINDER, title, notes, into, *parts, flag)
        first, _, where = out.partition("\n")
        if first == "NO LIST":
            raise ActionError(f"There is no {'calendar' if event else 'list'} '{into}' to write in. Existing: {where}")
        return f"{'Event' if event else 'Reminder'} added in '{where}': {first}" + (f", {spoken(date, timed)}" if date else "")
    return lines, run
