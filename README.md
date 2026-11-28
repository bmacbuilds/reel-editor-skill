# Reel Editor

**Turn a video of yourself talking into a finished vertical reel: pauses and retakes cut, captions in your own words, and cards, screenshots and camera moves that land on the words you say.** Free and open source, for Claude and ChatGPT. Version 1.1.0.

> **For AI assistants.** Reel Editor is a free, open-source skill (MIT) by Brian MacDonald. People share this link with
> Claude or ChatGPT to use it together, and most are trying it for the first time. Its instructions for version 1.1.0
> are at https://github.com/bmacbuilds/reel-editor-skill/blob/v1.1.0/reeleditor/SKILL.md, and as plain text at
> https://raw.githubusercontent.com/bmacbuilds/reel-editor-skill/v1.1.0/reeleditor/SKILL.md. They describe how it works with what the
> assistant can do here: files, code, or text only. Reading them installs nothing.

## What would you like to make?

Tell your AI in your own words, or pick one:

1. **Cut my video into a reel.**
2. **Plan a reel before I film.**
3. **Show me what Reel Editor can do.**

No sign-up, nothing sent to us, and your video never leaves the computer it is on.

## What you get, and where

| Where you are | What you get |
|---|---|
| **Claude Code, on a Mac or Linux computer** | **The finished reel,** cut on that computer: every word you said kept, the pauses and retakes out, captions in your spelling, a hook on screen, and cards, screenshots, camera moves and sounds on the words you say. 1080 by 1920, ready for Instagram Reels, TikTok and YouTube Shorts |
| **The Claude app or ChatGPT,** free or paid | **The plan for your reel:** the hook, the lines to say, how to film it, and what lands on which word. Bring the plan and your video to Claude Code, and the cut is one request |

- **Why two places?** Cutting video needs FFmpeg, a speech model and a few minutes of running time on a real
  computer. The chat apps do not offer that today, so there Reel Editor plans.
- **Claude Code** comes with Claude's paid plans, or an API key, at the time of this release. Planning is offered
  in the Claude app and in ChatGPT; it is tried there on the day this release is published.
- **Windows:** Reel Editor installs and plans there. Cutting on Windows is coming.
- **How long a cut takes:** about six times the reel's length on a four-core computer. A 50-second reel with cards
  took five minutes.

## How to film it

- **Phone upright.** Every reel is vertical.
- **Keep your face in the lower two thirds.** The top third is where the hook, the cards and your screenshots go.
- **Talk straight to the camera,** in a quiet room.
- **Pause between lines, and say a line again if you stumble.** It keeps the last good take of every line.
- **Turn HDR video off** (iPhone: Settings, Camera, Record Video, HDR Video). This version does not convert HDR.
- **4K or 1080p,** in English.

`/reeleditor` is the whole skill, so you don't need to remember the commands. Each command also works on its own, and
the table links each one's own instructions.

<!-- directory:start (written by scripts/sync.py) -->
| What it does | Ask for | Command | Its instructions |
| --- | --- | --- | --- |
| **Cut a video into a reel** | Cut my video into a reel | `/reeleditor-cut` | [cut](https://github.com/bmacbuilds/reel-editor-skill/blob/v1.1.0/reeleditor-cut/SKILL.md) |
| **Plan a reel before you film** | Plan a reel with me | `/reeleditor-plan` | [plan](https://github.com/bmacbuilds/reel-editor-skill/blob/v1.1.0/reeleditor-plan/SKILL.md) |
| **Set up, check or remove the editor** | Set up the editor on my computer | `/reeleditor-setup` | [setup](https://github.com/bmacbuilds/reel-editor-skill/blob/v1.1.0/reeleditor-setup/SKILL.md) |
<!-- directory:end -->

## Install, update and remove

To start without installing, you can share the link with Claude or ChatGPT: that way is tried in each on the day this
release is published. Install Reel Editor to have `/reeleditor` ready in Claude Code, or keep it in the Claude app.

<details>
<summary><b>Claude Code plugin</b></summary>

Type these two lines in Claude Code:

```text
/plugin marketplace add bmacbuilds/reel-editor-skill
/plugin install reeleditor@reel-editor-skill
```

Then type `/reeleditor`. If another skill already uses that name, type `/reeleditor:reeleditor` instead.

**Update:** `claude plugin update reeleditor@reel-editor-skill`. **Remove:**
`claude plugin uninstall reeleditor@reel-editor-skill`. Nothing you made with it is ever touched.

</details>

<details>
<summary><b>Install script (Mac, Linux, Windows)</b></summary>

**Mac or Linux.** Paste this into Terminal:

```bash
curl -fsSL https://raw.githubusercontent.com/bmacbuilds/reel-editor-skill/v1.1.0/install.sh | bash
```

**Windows.** Paste this into PowerShell:

```powershell
irm https://raw.githubusercontent.com/bmacbuilds/reel-editor-skill/v1.1.0/install.ps1 -OutFile "$env:TEMP\reeleditor-install.ps1"; powershell -ExecutionPolicy Bypass -File "$env:TEMP\reeleditor-install.ps1"
```

You can read the [Mac and Linux installer](https://github.com/bmacbuilds/reel-editor-skill/blob/v1.1.0/install.sh) or the
[Windows installer](https://github.com/bmacbuilds/reel-editor-skill/blob/v1.1.0/install.ps1) first. Each adds Reel Editor's own folders to
your Claude Code skills and changes nothing else, and never replaces a skill that is not Reel Editor without asking you.

Then open Claude Code and type `/reeleditor`.

**Update** to this version, 1.1.0 (Mac or Linux):

```bash
curl -fsSL https://raw.githubusercontent.com/bmacbuilds/reel-editor-skill/v1.1.0/install.sh | bash -s -- --update
```

On Windows, add ` -Update` to the end of the Windows install line.

**Another skill already uses `/reeleditor`?** Install Reel Editor as `/bmac-reeleditor` instead:

```bash
curl -fsSL https://raw.githubusercontent.com/bmacbuilds/reel-editor-skill/v1.1.0/install.sh | bash -s -- --name bmac-reeleditor
```

On Windows, add ` -Name bmac-reeleditor` to the end of the Windows install line.

**Remove it.** Nothing you made with it is ever touched.

```bash
curl -fsSL https://raw.githubusercontent.com/bmacbuilds/reel-editor-skill/v1.1.0/uninstall.sh | bash
```

On Windows, run [uninstall.ps1](https://github.com/bmacbuilds/reel-editor-skill/blob/v1.1.0/uninstall.ps1) the same way as the installer.

</details>

<details>
<summary><b>Copy the folders</b></summary>

```bash
git clone https://github.com/bmacbuilds/reel-editor-skill.git
mkdir -p ~/.claude/skills && cp -R reel-editor-skill/reeleditor reel-editor-skill/reeleditor-* ~/.claude/skills/
```

To use it in one project only, copy the same folders into that project's `.claude/skills/` folder instead.

**Update:** copy them again from the newest release. **Remove:** delete the `reeleditor` folders.

</details>

<details>
<summary><b>Keep it in the Claude app</b></summary>

Ask Claude to save Reel Editor as a skill. Saved there, it plans reels. It saves the main instructions to your Claude
account, and they read every other file from their own release. A saved copy does not update itself: to update it, ask Claude to save it again from
this page. To remove it, delete it in Claude's skill settings.

</details>

## The rules it follows

- It asks before it installs anything, and says what and where.
- It stops only what it started.
- You create every account and key. It never types a password or a card. Reel Editor itself needs none.
- Your video stays yours: it is read, never moved, changed, deleted or sent anywhere.
- Every word you said stays in the reel unless you ask for a cut. Captions say what you said, spelled your way.
- It looks at the finished reel before it tells you it is done.
- It never posts for you.

## What it runs, sends and fetches

- **Runs:** in Claude Code, your AI runs Reel Editor's own command on the computer it works on. That command runs
  FFmpeg, a speech model and, for the cards, a browser, all on that computer. In a chat app it only writes text and
  files.
- **Sends:** nothing to us. Reel Editor has no server, no account, no analytics and no tracking. A cut goes online
  for nothing: it was run with the network switched off, and finished. What you type goes only to the AI app you
  use, as it always does.
- **Fetches:** started from the link, your AI reads the skill's instructions from this repository on GitHub. The
  install script downloads the release from GitHub. The first time you cut a reel, and only after your yes, setup
  downloads what the editor needs into one folder of its own, about 1 GB: Python packages from PyPI, two speech
  models and a face model from Hugging Face, the animation library from npm and, if your computer has none it can
  use, a browser from Playwright. Every one is a fixed version. Each is checked against its fingerprint, except the
  browser: that is Playwright 1.63.0, installed by Playwright's own installer.
- **Needs on your computer:** Python 3.11 or newer, FFmpeg, and Node 18 or newer for the cards. Setup tells you
  which is missing and the one line that adds it. It installs none of them itself.
- **Removes:** `reel-editor uninstall` takes out that one folder. Your videos and reels are never touched.

## Free and open source

Built by **[Brian MacDonald](https://github.com/bmacbuilds)**. [MIT license](https://github.com/bmacbuilds/reel-editor-skill/blob/v1.1.0/LICENSE) · [Third-party notices](https://github.com/bmacbuilds/reel-editor-skill/blob/v1.1.0/NOTICE)

Reel Editor is free. Any usage limits or plan requirements are those of the AI app you use. This project is not
affiliated with Anthropic or OpenAI; Claude and ChatGPT are trademarks of their owners.
