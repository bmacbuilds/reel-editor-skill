# Reel Editor

**Turn a video of yourself talking into a finished vertical reel: pauses and retakes cut, captions in your own words, and cards, screenshots and camera moves that land on the words you say.** Free and open source, for Claude and ChatGPT. Version 1.5.6.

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
- **HDR on or off, both work.** A video filmed in HDR, as many iPhones film, is converted to standard colour before
  the cut.
- **4K or 1080p,** in English.

`/reeleditor` is the whole skill, so you don't need to remember the commands. Each command also works on its own, and
the table links each one's own instructions.

<!-- directory:start (written by scripts/sync.py) -->
| What it does | Ask for | Command | Its instructions |
| --- | --- | --- | --- |
| **Cut a video into a reel** | Cut my video into a reel | `/reeleditor-cut` | [cut](https://github.com/bmacbuilds/reel-editor-skill/blob/v1.5.6/reeleditor-cut/SKILL.md) |
| **Plan a reel before you film** | Plan a reel with me | `/reeleditor-plan` | [plan](https://github.com/bmacbuilds/reel-editor-skill/blob/v1.5.6/reeleditor-plan/SKILL.md) |
| **Set up, check or remove the editor** | Set up the editor on my computer | `/reeleditor-setup` | [setup](https://github.com/bmacbuilds/reel-editor-skill/blob/v1.5.6/reeleditor-setup/SKILL.md) |
<!-- directory:end -->

## Install, update and remove

To start without installing, you can share the link with Claude or ChatGPT: that way is tried in each on the day this
release is published. Install Reel Editor to have `/reeleditor` ready in Claude Code, or keep it in the Claude app.

To hear about new versions, choose **Watch**, then **Custom**, then **Releases** at the top of
[the repository](https://github.com/bmacbuilds/reel-editor-skill). A star helps other people find it.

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
curl -fsSL https://raw.githubusercontent.com/bmacbuilds/reel-editor-skill/v1.5.6/install.sh | bash
```

**Windows.** Paste this into PowerShell:

```powershell
irm https://raw.githubusercontent.com/bmacbuilds/reel-editor-skill/v1.5.6/install.ps1 -OutFile "$env:TEMP\reeleditor-install.ps1"; powershell -ExecutionPolicy Bypass -File "$env:TEMP\reeleditor-install.ps1"
```

You can read the [Mac and Linux installer](https://github.com/bmacbuilds/reel-editor-skill/blob/v1.5.6/install.sh) or the
[Windows installer](https://github.com/bmacbuilds/reel-editor-skill/blob/v1.5.6/install.ps1) first. Each adds Reel Editor's own folders to
your Claude Code skills and changes nothing else, and never replaces a skill that is not Reel Editor without asking you.

Then open Claude Code and type `/reeleditor`.

**Update** to this version, 1.5.6 (Mac or Linux):

```bash
curl -fsSL https://raw.githubusercontent.com/bmacbuilds/reel-editor-skill/v1.5.6/install.sh | bash -s -- --update
```

On Windows, add ` -Update` to the end of the Windows install line.

**Another skill already uses `/reeleditor`?** Install Reel Editor as `/bmac-reeleditor` instead:

```bash
curl -fsSL https://raw.githubusercontent.com/bmacbuilds/reel-editor-skill/v1.5.6/install.sh | bash -s -- --name bmac-reeleditor
```

On Windows, add ` -Name bmac-reeleditor` to the end of the Windows install line.

**Remove it.** Nothing you made with it is ever touched.

```bash
curl -fsSL https://raw.githubusercontent.com/bmacbuilds/reel-editor-skill/v1.5.6/uninstall.sh | bash
```

On Windows, run [uninstall.ps1](https://github.com/bmacbuilds/reel-editor-skill/blob/v1.5.6/uninstall.ps1) the same way as the installer.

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

Claude can't save a skill to your account by itself, so you add it once:

1. Download [reeleditor.zip](https://github.com/bmacbuilds/reel-editor-skill/releases/download/v1.5.6/reeleditor.zip).
2. In Claude, open **Customize → Skills → Upload** and choose that file.

On a phone, you can instead start a new chat, paste that link, say "Download this and install it as a skill",
then tap Save. It does not update itself: to update it, do the same with the newest reeleditor.zip. To remove it,
delete it in Claude's skill settings.

</details>

<details>
<summary><b>Keep it in ChatGPT</b></summary>

On a ChatGPT Business, Enterprise, Healthcare or Edu plan, ChatGPT takes the same reeleditor.zip: open **Plugins**, the
**Skills** tab, then **Add → Upload from your computer**, and choose the file. ChatGPT checks it first; most skills
are ready right away. OpenAI does not offer skill uploads on Free, Plus or Pro yet ([OpenAI's page](https://help.openai.com/en/articles/20001066-skills-in-chatgpt)): there,
paste this page's link into a new chat whenever you want Reel Editor.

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
- **Fetches:** when you start it from the link, your AI app opens this repository's files on GitHub. The
  install script downloads the release from GitHub. The first time you cut a reel, and only after your yes, setup
  downloads what the editor needs into one folder of its own, about 1 GB: Python packages from PyPI, two speech
  models and a face model from Hugging Face, the animation library from npm and, if your computer has none it can
  use, a browser from Playwright. Every one is a fixed version. Each is checked against its fingerprint, except the
  browser: that is Playwright 1.63.0, installed by Playwright's own installer.
- **Needs on your computer:** Python 3.11 or newer, FFmpeg, and Node 18 or newer for the cards. Setup tells you
  which is missing and the one line that adds it. It installs none of them itself.
- **Removes:** `reel-editor uninstall` takes out that one folder. Your videos and reels are never touched.

## Free and open source

Built by **[Brian MacDonald](https://github.com/bmacbuilds)**. [MIT license](https://github.com/bmacbuilds/reel-editor-skill/blob/v1.5.6/LICENSE) · [Third-party notices](https://github.com/bmacbuilds/reel-editor-skill/blob/v1.5.6/NOTICE)

Reel Editor is free. Any usage limits or plan requirements are those of the AI app you use. This project is not
affiliated with Anthropic or OpenAI; Claude and ChatGPT are trademarks of their owners.

## More free skills

The same author's other free skills, each in its own repository, for Claude and ChatGPT unless it says otherwise.

- **[App Cloning](https://github.com/bmacbuilds/app-cloning-skill)**: Turns an idea, an app you like, or screenshots into a working, tested first version.
- **[Builder](https://github.com/bmacbuilds/builder-skill)**: Builds an AI agent for a real business, right in your Claude chat, tested on the business's own example.
- **[Closer](https://github.com/bmacbuilds/closer-skill)**: Runs a small sales team: leads from public listings, cold email drafted for your yes, follow-ups, proposals and the forecast.
- **[Founder](https://github.com/bmacbuilds/founder-skill)**: Tests a business before you launch it: a board, simulated buyers, pricing, a CFO and a business plan with a verdict.
- **[Funder](https://github.com/bmacbuilds/funder-skill)**: Takes a startup from idea to a funded round: market size, the model, the plan and deck, and investors ranked by fit.
- **[Instagram](https://github.com/bmacbuilds/instagram-skill)**: Runs your Instagram with you: reels, captions, carousels, stories, your week, comments and DMs. It writes; you post.
- **[LinkedIn](https://github.com/bmacbuilds/linkedin-skill)**: Runs your LinkedIn with you: posts in your own voice, comments, replies, your profile, carousels and DMs.
- **[Owner](https://github.com/bmacbuilds/owner-skill)**: Helps run a small business: cash and payroll, bills, invoices, the month-end close, leads, contracts and hiring; nothing sent without your yes.
- **[Trader](https://github.com/bmacbuilds/trader-skill)**: Trading research and hypothetical planning in Claude Code, with paper orders only, never live. Not investment advice.
- **[YouTube](https://github.com/bmacbuilds/youtube-skill)**: Runs your channel with you: scripts with a scored hook, the title and thumbnail, an edit list, Shorts and chapters.
