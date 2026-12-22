---
title: cut a video into a reel
ask: Cut my video into a reel
description: >-
  Cuts a talking-head phone video into a finished vertical reel on the computer Claude Code is working on: pauses
  and retakes out, captions in their own words, a hook, and cards, screenshots, camera moves and sounds on the words
  they say. Use for "cut my video into a reel", "edit this video", "add captions", "change the hook", "move that
  card", or a video file with a request to make it a reel.
---

# Cut a video into a reel

**Needs the full install:** the scripts named here are not in this plugin. When the work needs one, tell the person it needs the full install: https://github.com/bmacbuilds/reel-editor-skill

The person leaves with a finished reel, 1080 by 1920, ready to post, and a one-line account of what was cut. This
needs commands run on a Mac or Linux computer (Claude Code). Anywhere else, plan the reel instead
(`../plan/COMMAND.md`) and say in one sentence why.

**The editor is one command,** `bin/reel-editor`, in Reel Editor's main folder: two folders up from this file
(`../../bin/reel-editor`). Run it with bash and its whole path. Below it is written `reel-editor`.

## 1. Their video, and the reel folder

**The video comes first.** Until you know where it is, ask for nothing else and say nothing about setting anything
up. Ask for it: a file on this computer (in Claude Code they can drag it into the chat). Several clips are fine,
in the order they were filmed. If they have not filmed yet, give them "How to film it" from the main instructions.

Make the reel folder beside the video, or where they ask, named for the reel (`my-reel/`). Everything for this reel
goes in it. The video itself stays exactly where it is.

On a cloud computer, the video has to be on that computer: ask for it as a file in the session, or a link this
computer can download from directly. Say where the finished reel will be, in the rule's words ("Where the files
are"): never a button or a screen you cannot see.

## 2. Is the editor ready here?

```bash
reel-editor doctor
```

It changes nothing, so run it without asking. Its last line says what can be made on this computer.

- **Everything ready:** go on, and say nothing about it.
- **"Not set up on this computer yet", or parts missing:** ask in two lines, in the words `../setup/COMMAND.md` gives
  under "Set up", and set it up on a yes. Then come back here.
- **Ready but for the browser:** reels can be cut now without cards and screenshots (`--without-cards`). Say so,
  and offer to set the browser up.

## 3. What they said

```bash
reel-editor hear --clip /path/to/video.mov --out my-reel/heard.txt
```

It writes down what was said, one sentence to a line, with every retake still in it. A video it cannot use is
refused here with the reason (see "When it stops"). When the note on its first line says **filmed in HDR**, the cut
converts the video to standard colour first: tell them so in one sentence, and carry on. Never ask anyone to film
again, or to turn HDR off, because of HDR.

Make `my-reel/script.txt` from it. If they brought a script, use theirs and check it against what was heard.

- **Keep each line once.** Where a line was said two or three times, or started and then said again from its first
  word, the script has it once, whole. The editor keeps the last good take and cuts the earlier ones, where there
  is a pause before each.
- **Spell it their way.** Names, brands and web addresses are heard roughly ("open AI", "example dot com"). Write
  them the way they are spelled ("OpenAI", "example.com"): the captions use the script's spelling. Ask about any
  name you are not sure of.
- **Their words, in their order.** Take a sentence out only if they ask.
- **One sentence to a line.**

## 4. The hook and the plan

- **The hook:** if they have none, offer three (the shapes are in `../plan/COMMAND.md`, step 2) and write the one
  they pick to `my-reel/hook.txt`: the title, two spaces, the line under it. Show each one as it will be drawn: both
  lines in Title Case ("**Hear Their Nails Click?** / That Means They're Too Long"). A reel can go without one.
- **The plan:** what the top third shows, where the camera moves, and the sounds. Read `../plan/MOVES.md` and
  `../plan/PLAN-FORMAT.md`, tell them the plan in plain words, change what they want, and write `my-reel/plan.json`.
  For a first reel, two or three moments are plenty. A reel can go without a plan: hook and captions alone.
- **Pictures and recordings** the plan names are given with `--screen NAME=PATH`, one for each.

## 5. Cut it

Say how long it will take before you start: **about six times the reel's length** on a four-core computer (a
50-second reel with cards took 5 minutes), and that it needs about 500 MB of free disk while it works. A video
filmed in HDR takes longer the first time only: about as long again as the video at 1080p, and four times that at 4K.

```bash
reel-editor cut --clip /path/to/video.mov --script my-reel/script.txt \
  --hook "$(cat my-reel/hook.txt)" --plan my-reel/plan.json \
  --screen dashboard=/path/to/dashboard.png --out my-reel/reel.mp4
```

Leave out what the reel does not have (`--hook`, `--plan`, `--screen`). Repeat `--clip` for several clips. Add
`--script-captions` once they have confirmed the script (step 3): inside each line the editor finds, a word the
speech model heard differently is then captioned as the script has it. It writes, in the reel folder:

| File | What it is |
|---|---|
| `reel.mp4` | The finished reel, captioned |
| `reel.master.mp4` | The same cut without captions |
| `reel.sheet.jpg` | Eight frames across the reel, side by side |
| `reel.report.json` | What was kept, cut and placed, to the frame |
| `<their video's name>.sdr.mov` | Only when the video was filmed in HDR: the same video in standard colour. It is made once, and later cuts of this reel use it |

## 6. Look before you hand it over

Read what the cut printed, then open `reel.sheet.jpg` and look at it. The reel is ready when:

- **Every line was kept** ("13 of 13 lines kept"). A line it lists as "never said cleanly" is not in the reel: tell
  them which, and ask whether to re-film that line or drop it from the script.
- **No line is in twice.** Compare "retakes cut" with the lines `heard.txt` shows said or started more than once.
  An earlier take stays in when there was no pause before it, or when they said something else before starting
  again: tell them which line is in twice, and that this cut could not take it out.
- **The captions reach the last word.** In `reel.report.json`, `captions` has their `words` and when the last one
  ends (`last_ends`): near the reel's end when they talk to the end. The last frame of `reel.sheet.jpg` shows words
  from their last line. A printed line that starts "Captions:" means they were timed a second way: say so. Where
  `words` differs from `script.txt`, a word they confirmed that was heard differently is put right by cutting again
  with `--script-captions`. What still differs is something they said that the script does not have (an aside, an
  earlier take left in): tell them which. Never change a caption any other way.
- **The hook is whole** where no card covers it, and no letter of it shows beside or under a card.
- **Every card's words fit** inside its box and read at phone size.
- **Nothing covers their face.** If a box does, lower nothing: raise the face next time (the filming guide), or make
  the box smaller for this reel with the plan's `box`.
- **Each move is in the report** as made. A camera move it left out (no face found, or a zoom lowered) is named
  there: say so.
- **The colours look right, when it was filmed in HDR.** A printed line that starts "Colours:" says the video was
  converted to standard colour, and how well this computer's FFmpeg could do it. In the frames, skin and whites
  look natural, not grey or flat. Give them the line's point in one sentence. Where it says the colours may look
  different or flatter, say that, and ask them to watch the reel before they post it.

If something is off, fix the script, the hook or the plan and cut again. Then tell them, in a few lines: where the
reel is, what was cut (the report's own sentence), what is in it, and anything left out and why.

**Hand over the post with the reel,** in the same message, under "To post it with". Write it from their own lines,
and add no fact they did not say:

- **A caption:** two or three short lines in their voice: the point of the hook, then their own ask ("Message me
  the word groom"). Their names as the script spells them.
- **Three to five hashtags:** what the reel is about and, if they named one, their town.
- **The cover:** a moment to choose as the cover in the app they post from, as a time ("0:02"): one where the hook
  is whole and no card is up. The report lists when each card is on screen.

Save the caption and the hashtags as `my-reel/post.txt`. Posting stays theirs.

## 7. Changes

They ask in plain words; you change the file and cut again.

| They say | Change |
|---|---|
| "Shorter hook", "new hook" | `hook.txt` |
| "Put the card on the other line", "no sound there", "add a push on this line" | `plan.json` |
| "Fix that caption", "that name is spelled wrong" | The word in `script.txt` |
| "Cut that sentence" | Take the sentence out of `script.txt` |
| "Make the marker green", "keep my brand's name spelled this way" | A preset: copy `../../presets/standard.json` into the reel folder, change `mark_color` or `keep_as_written`, and add `--preset my-reel/look.json` |

A new cut writes over the reel folder's earlier reel, never over their video. To keep an earlier cut, give the new
one another name with `--out`.

## When it stops

The editor stops with one sentence that starts "Reel Editor:". The common ones:

| It says | Do this |
|---|---|
| The video was filmed in HDR, and FFmpeg **could not convert it** | Rare: an HDR video is converted for them. Run `reel-editor doctor` and give them the sentence. Only then do they film again with HDR off (iPhone: Settings, Camera, Record Video, HDR Video), or export the video without HDR, and you cut that |
| **No speech was heard** | Check it is the right video and that it has their voice, in English |
| **The script never says** a phrase | The plan names words that are not in `script.txt`. Use words that are |
| A camera move **starts in the first 2 seconds**, or too soon after another | Move it later, or take it out (the limits are in `../plan/PLAN-FORMAT.md`) |
| Cards or screens **are drawn in a browser** that is not set up | Set it up (`../setup/COMMAND.md`), or cut now with `--without-cards` |
| A part **is not set up**, or **run `reel-editor setup`** | `../setup/COMMAND.md` |
| **Try the cut again** | Cut once more. If it stops the same way, run `reel-editor doctor` and tell them what it shows |

For anything else, give them the sentence as it is, say what you tried, and run `reel-editor doctor`.
