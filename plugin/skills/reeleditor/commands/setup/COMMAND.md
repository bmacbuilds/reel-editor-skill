---
title: set up, check or remove the editor
ask: Set up the editor on my computer
description: >-
  Sets up, checks, updates or removes the part of Reel Editor that cuts video on a Mac or Linux computer: says what
  is in place, what is missing and how to add it, asks before adding anything, and takes everything out again on
  request. Use for "set up Reel Editor", "is it installed", "why won't it cut", "update it", "uninstall it".
---

# Set up, check or remove the editor

**Needs the full install:** the scripts named here are not in this plugin. When the work needs one, tell the person it needs the full install: https://github.com/bmacbuilds/reel-editor-skill

The editor is the part of Reel Editor that cuts video. It runs on a Mac or Linux computer, through Claude Code. The
person leaves knowing what is on their computer, and with the editor ready, or removed, as they asked.

**Where you cannot run commands** (a chat app), nothing can be set up or checked from here. Say that in one
sentence, say where the editor does run (Claude Code, on a Mac or Linux computer), and offer to plan their reel now.

**The editor is one command,** `bin/reel-editor`, in Reel Editor's main folder: two folders up from this file
(`../../bin/reel-editor`). Run it with bash and its whole path. Below it is written `reel-editor`.

## Check: what is here?

```bash
reel-editor doctor
```

It changes nothing. It lists each part as ready or missing, with how to fix a missing one, and ends with what can be
made on this computer: finished reels with everything, finished reels without cards and screenshots, or nothing yet.
Tell them that last line in your own words.

## Set up

**Ask first, in two lines,** and wait for their yes: what it adds and where, how long it takes, and that their
video stays where it is. Name no package site and no tool in the ask:

> To cut your video I need to set up the editor on this computer, once: about 1 GB in one folder of its own,
> `~/.cache/reel-editor`, which takes a few minutes. Nothing else on the computer changes, and your video is not
> sent anywhere. Shall I set it up?

The rest is for when they ask:

- **What is in the folder:** its own Python environment, two speech models and a face model, and a browser that
  draws the cards. Each download is checked against its fingerprint, except the browser: that is a pinned version,
  Playwright 1.63.0, from Playwright's own installer.
- **What it leaves alone:** everything else. It does not change their Python, and it installs no system software.
- **What it sends:** nothing. It downloads from PyPI, Hugging Face, npm and GitHub; their videos never leave this
  computer.
- **To undo it:** `reel-editor uninstall` removes that folder, and only that folder.

```bash
reel-editor setup
```

If the computer lacks Python 3.11 or newer, an FFmpeg with what a cut uses, or Node, setup stops before changing or
downloading anything and names what is missing with the one line that adds it (on a Mac, with Homebrew:
`HOMEBREW_NO_AUTOREMOVE=1 brew install ffmpeg-full`, `brew install python@3.12`, `brew install node`). Homebrew's own `ffmpeg` leaves out libass,
which draws the hook and the captions; `ffmpeg-full` has it, and Reel Editor finds it where Homebrew puts it. Where
Homebrew's `ffmpeg` is already installed, the line is
`HOMEBREW_NO_AUTOREMOVE=1 brew install ffmpeg-full && HOMEBREW_NO_AUTOREMOVE=1 brew upgrade ffmpeg`: installing
`ffmpeg-full` updates libraries that `ffmpeg` shares, and an older `ffmpeg` stops starting until it is upgraded.
`HOMEBREW_NO_AUTOREMOVE=1` keeps Homebrew's cleanup from removing a tool it once installed only for something else,
such as Node, which the cards need. Those are
theirs to install: offer to run the line for them, and run it only on a yes. Then run setup again.

- **Without the browser:** `reel-editor setup --no-motion` skips it. Reels are then cut with `--without-cards`: the
  hook, captions and camera moves, and no cards or screenshots.
- **Safe to run twice:** it fetches only what is missing.
- **On a cloud computer** the same command works where these hosts can be reached: pypi.org,
  files.pythonhosted.org, huggingface.co, registry.npmjs.org and, when the browser is not already there,
  cdn.playwright.dev. When one is blocked, setup names it.

When it finishes it prints the doctor's report. For a first reel with cards, draw the top third once to be sure the
browser on this computer draws it right:

```bash
reel-editor check
```

## Update

Update the skill the way it was installed (the install section in MORE.md). Then run `reel-editor setup` once more: it
fetches anything the new version needs and keeps the rest.

## Remove

```bash
reel-editor uninstall
```

It removes the one folder setup made, and only a folder it made. Their videos and reels are never touched. FFmpeg,
Python and Node stay: they are the computer's own. To remove the skill itself, use its uninstall script or the plugin
command in the install section in MORE.md.

Afterwards say what was removed and what is still there.

## When setup stops

| It says | Do this |
|---|---|
| **This computer needs** FFmpeg, Python or Node | Offer the line it printed; run it on a yes; run setup again |
| Something **could not be fetched from** a host | The computer could not reach that host. On a home computer, try again; on a cloud or office computer, that host has to be allowed |
| **Does not match its fingerprint** | The download was not the pinned file, so it was not used. Try again later, and tell them it was refused for their safety |
| The **browser would not start** | Run `reel-editor setup` again. If it still will not, cut with `--without-cards` and tell them what the doctor shows |
