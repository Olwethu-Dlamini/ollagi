# 0043: Stop a session whose freeze frees nothing

Date: 2026-12-25

## Context

The RAM watcher (0008) freezes the heaviest session after 10 s of red and thaws it after 60 s of
green. A frozen session keeps its memory. On 25 December a session that had started FIFA 18 grew to
10.3 GiB of the laptop's 11.7; the watcher froze it at 06:30:33, which paused the game, the agent and
its terminal. The frozen session still held the memory, so the machine could never turn green, the
thaw never came, and nothing else acted either: systemd-oomd only kills under pressure, and frozen
programs make none. The only way out was a reboot six minutes later. Replaying those readings
through `Watcher.step` gave no action for a full hour.

## Decision

New setting `stuck_seconds` (default 60). When the machine has stayed red without a break that long
since the watcher froze a session, the freeze freed nothing, and the watcher stops that session
(thaw, then end it, through `sessions.stop`). The phone gets the existing "Stopped … to free memory."
notice.

- Only sessions the watcher froze itself, as before; one action per red period, as before.
- Amber is not enough: a freeze that brings memory back above the red line is working, so the
  session waits for green and is thawed as before. A later red caused by another session freezes
  that session instead of stopping this one.
- If that second freeze frees nothing, the second session is stopped first. The one whose freeze had
  worked is stopped only if the machine is still red after that; never stopping it could leave the
  laptop stuck at red again.
- A stop that fails and leaves the session frozen is tried again after another `red_seconds` of red.
  If it was thawed before the stop failed, it counts as a running session again and can be refrozen.

Chosen over two alternatives: thawing it again and not refreezing until green (nothing killed, but
the laptop stays stuck at red until I close something), and thawing after a fixed time (simplest,
but it can bounce: thaw, 10 s of red, freeze again).

## Consequences

- Stopping ends the programs in the session. An agent conversation is saved on disk and can be
  resumed; anything unsaved inside the session (a game, an editor buffer) is lost.
- Games and other heavy programs should not run inside an ollagi session at all; a separate systemd
  scope keeps them out of the watcher's reach.
