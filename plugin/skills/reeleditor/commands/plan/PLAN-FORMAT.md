# The edit plan, exactly

The edit plan is one JSON file, `plan.json`. It says what shows when. The editor follows it to the frame and refuses,
in a plain sentence, anything in it that it cannot do, so a plan never half works.

```json
{
  "shots": [
    {"text": "45%", "sub": "of buyers ask AI first", "at": "forty-five percent", "until": "That is up",
     "marks": [{"mark": "count", "at": "forty-five percent", "sound": "tick"}], "sound": "whoosh"},
    {"file": "dashboard.png", "at": "Here is my dashboard", "until": "So what do you do",
     "crop": [0, 0.1, 1, 0.4], "marks": [{"mark": "zoom", "rect": [0.55, 0.2, 0.4, 0.3], "at": "this number"}]},
    {"text": "Comment GUIDE", "sub": "and I'll send it to you", "at": "Comment GUIDE",
     "marks": [{"mark": "type", "text": "GUIDE", "at": "GUIDE", "sound": "tick"}]}
  ],
  "camera": [
    {"move": "push", "at": "This is the part", "until": "So what do you do"}
  ]
}
```

## When: `at` and `until`

- **A phrase from the script,** two to five words, exactly as the script has them. Capitals and punctuation do not
  matter. The moment is when those words are said in the finished reel.
- **Or a number:** seconds from the start of the finished reel.
- **`until` is optional.** Without it, a shot stays until the next shot starts, or to the end of the reel. A camera
  move without it lasts two to four seconds, by its kind.
- **A phrase said twice** is taken the first time it is said at or after the shot starts.
- **A phrase the script never says is refused,** with the phrase named. Choose words that are in `script.txt`.

## `shots`: the top third

Each shot is one box. Give it exactly one of `text`, `file` or `doc`.

| Shot | Fields | Marks it can take |
|---|---|---|
| **Card** | `text`: the big words. `sub`: a smaller line under them (optional) | `count`, `type`, `stamp` |
| **Picture or recording** | `file`: its name, as given to the editor with `--screen NAME=PATH`. `crop`: `[x, y, w, h]`, the part to show, as fractions of the picture (optional). For a recording: `from`, seconds into it to start (optional), and `follow` (below) | `zoom`, `stamp` |
| **Document** | `doc`: `{"paragraphs": ["first paragraph", "second, with **bold**"]}` | `highlight`, `strike`, `tick`, `view`, `fit`, `zoom`, `stamp` |

Any shot can have `"sound"`: one of `whoosh`, `stamp`, `tick`, `tap`, `click`, `paper`, played as the box lands.

A shot shorter than a fifth of a second is left out.

## `marks`: what happens inside a shot

Each mark is `{"mark": NAME, "at": WHEN}` and must fall inside its shot. Any mark can have its own `"sound"`.

| Mark | On | Also needs | What it does |
|---|---|---|---|
| `count` | Card | A number in the card's `text` | Counts the number up from zero in 0.8 seconds |
| `type` | Card | `text`: the word at the end of the card's `text` (the last word if left out) | Types that word out, letter by letter |
| `stamp` | Any shot | `label`: a few words, in capitals | Presses the label onto the box's lower edge |
| `zoom` | Picture | `rect`: `[x, y, w, h]`, fractions of the picture. `scale` (optional, 1.8 if left out) | Closes in on that part |
| `zoom` | Document | `text`: words the document says | Closes in on that line |
| `highlight` | Document | `text`: words the document says, in one paragraph | Runs the marker across them |
| `strike` | Document | `text`, the same way | Crosses them out |
| `tick` | Document | `text`, the same way | Puts a tick before them |
| `view` | Document | `text`, the same way | Slides the view so that line is at the top |
| `fit` | Document | nothing | Shows the whole document |

A card counts or types once. A stamp must land before the next shot covers its box.

## `camera`: the video itself

Each move is `{"move": NAME, "at": WHEN}`, with `until` and `zoom` optional.

| Move | Zoom if not given | Lasts, without `until` |
|---|---|---|
| `reframe` | 1.08 | 2 seconds |
| `snap` | 1.22 | 2 seconds |
| `creep` | 1.12 | 4 seconds |
| `push` | 1.15 | 3 seconds |
| `pullback` | 1.15 | 3 seconds |

The editor holds every plan to these, and says which one a plan broke:

- **Nothing moves in the first 2 seconds,** while the hook is read.
- **Moves start at least 7 seconds apart,** and never overlap.
- **A zoom is lowered to what stays sharp:** 1.25 on a 4K video, 1.12 on a 1080p one. The report says when it was.
- **A move is made about their face.** Where no face is found at its start, that move is left out, and the report
  says so.

## Other fields

- `"hook": {"title": "...", "sub": "..."}`: the hook, when it is not given with `hook.txt`.
- `"box": {"width": 1040, "height": 620, "top": 30, "edge": 6}`: where the top third's box sits, when the standard
  place covers their face. Any of the four can be left out.

## A recording that follows the finger

`"follow": true` on a recording of a tall phone screen shows the strip of the screen where the fingertip is, and
glides to it as it moves. It needs the fingertip's path: either a list in the plan, `"follow": [[seconds, y], ...]`
with `y` in the recording's own pixels, or a file beside the recording named like it with `.focus.json` at the end,
holding `{"points": [[seconds, y], ...]}`. Without `follow`, a recording is fitted in the box like a picture.

## Without a plan

A reel needs no plan: with none, it is cut with the hook and captions alone. A script can also place pictures by
itself, with no plan, by naming them where they go: `[cue: dashboard]` shows the picture given as
`--screen dashboard=PATH` from that word on, and `[cue: off]` clears it. When a plan is given, the plan decides and
the script's cues are left alone.
