# Reel Editor

**Turn a video of yourself talking into a finished vertical reel: pauses and retakes cut, captions in your own words, and cards, screenshots and camera moves that land on the words you say.** Free and open source, for Claude and ChatGPT. Version 1.1.0.

## Use it right here

Paste this link into Claude or ChatGPT, then pick one, or say what you want in your own words:

1. **Cut my video into a reel.**
2. **Plan a reel before I film.**
3. **Show me what Reel Editor can do.**

Reel Editor's instructions are one plain text file, if you want to read them first:
https://raw.githubusercontent.com/bmacbuilds/reel-editor-skill/v1.1.0/reeleditor/SKILL.md

No sign-up, nothing sent to us, and your video never leaves the computer it is on.

In Claude Code on a Mac or Linux computer, Reel Editor cuts the finished reel. In the Claude app or ChatGPT it plans
the reel: the hook, the lines to say, how to film it, and what lands on which word.

**Developers:** install it in Claude Code to have `/reeleditor` ready.
[Install, update and remove](https://github.com/bmacbuilds/reel-editor-skill#install-update-and-remove).

**In a checkout of this repository**, the skill's files are `reeleditor/SKILL.md` and
`reeleditor/commands/<name>/COMMAND.md`. Reel Editor writes what it makes in a new folder outside this repository,
never inside it, and says where it is.
