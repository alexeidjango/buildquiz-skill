---
name: buildquiz
description: Build a phone practice quiz (exam, test, school learning quiz; "kviz", "kolokvijum") from a folder of course materials (slides, old answer keys, scanned or photographed pages, docx/pptx), covering everything or only chosen topics, then check it, verify every answer independently and publish it as an artifact, public unless the user says otherwise, with a QR code of its link. Screens in English, Serbian (Latin or Cyrillic) or Russian, switchable on the page. Also rebuilds an existing quiz with the latest engine. Use for /buildquiz, or when the user asks for a quiz, test, "kviz" or "kolokvijum" from sources.
---

# /buildquiz

Turns a folder of course materials into one verified, offline, single-file quiz that the user runs on a
phone as an artifact, public unless the user says otherwise (anyone with the link opens it, no sign-in). Every quiz uses the same engine in `engine/` (next to this file): template,
builder, checker, source reader, picture tool, render check and screen language files. Only the sources
and the scope change.

Examples:

    /buildquiz take sources from networks/K2 and build a quiz about everything
    /buildquiz sources in english/test2, only topics "passive voice" and "reported speech"
    /buildquiz rebuild networks/quiz-k2

All commands below run from the project root (the folder that holds `.claude/`). `E` stands for
`.claude/skills/buildquiz/engine`. Nothing is installed and nothing goes to the network (see "Network").
Write quiz files (`quiz.toml`, `terms.py`, `bank_*.py`) with the Write tool, never through shell heredocs:
the shell eats the backslashes in regexes. In `quiz.toml`, regexes go in single quotes
(`citation = 'стр\. \d+'`).

## Cost

A run should use a small part of the user's usage limit:
- If this session runs on Opus, say once at the start that a Sonnet session (`/model sonnet`) uses much
  less of the usage limit, then carry on with the current model; do not switch it.
- Every helper subagent (transcription, writers, reviewers) is started with `model: "sonnet"` in the Agent
  call. Its Agent description starts with `Transcribe`, `Write` or `Review` (e.g. "Write area F
  questions"): `python E/usage.py` groups the run's usage by these words.
- The bank is capped (`[cap]`, step 3): every topic is asked at least twice (`min_per_topic`), not every
  fact.
- Never repeat a step's work: one transcription round, one writer and one reviewer per area.

## Source rules (binding)

- **Slides** (lecture decks, photographed slides, handouts, the textbook for school quizzes) are the only
  source of truth. Every correct and every wrong option is justified from them, and every `why` cites the
  place, e.g. `P3, sl. 26` for slides, `стр. 51` / `p. 51` for book pages.
- **Keys** (old student question-and-answer lists) decide which questions get asked and how they are
  worded, never the answers. Where a key disagrees with the slides, the slide wins; the `note` may say the
  old key gives a different answer. Every in-scope key question enters the bank once (duplicates merged).
- **Key questions whose topic is not in the slides** enter the bank with `off_source=True` (tagged "not on
  the slides" in the screen language, or the quiz's `off_source_label`). Their answer comes from general
  knowledge, or from public sources only if the user allows a search in this conversation.
- **Reference material** (posters, notes, mock tests, book review questions) can supply questions and
  detail; the slides override it.
- **One quiz covers one exam.** Material for another exam stays out, even in the same folder.
- **Out of scope:** a question whose answer can only be confirmed by running code is not written; tell the
  user. Showing a snippet whose answer is stated on a slide is fine (the `code` field).

## Layout

    <subject>/<sources>/              what the user points at (e.g. networks/K2, biology/book)
    <subject>/<sources>/_text/        extracted text, one .txt per source (+ _pages/ page images,
                                      OVERVIEW.md for photographed pages); shared by every quiz from them
    <subject>/quiz-<slug>/            one folder per quiz:
      quiz.toml                       settings (annotated example: reference/quiz.toml.example)
      bank.py                         exactly: from bank_api import Bank; B = Bank(); Q = B.q; BANK = B.questions
      bank_<area>.py                  one per area letter, lowercase (bank_k.py); starts `from bank import Q`
      terms.py                        topics, each asked by >= min_per_topic questions: TERMS = {"K": {"name": r"regex"}, ...}
      items.py                        optional: ITEMS = {"K12": "K", "O53-2": "J"}  (book/key item -> area)
      images/<id>.jpg, images_<A>.json  pictures and how each was made
      <output>.html                   the built quiz (the file that is published)

A question: `Q("K", "text", [(correct, why), ...], [(wrong, why), ...], note=, items=("K12",), off_source=, code=, img=)`.
Always two lists: the correct options, then the wrong ones (never one combined list or a wrapper around `Q`).
More than one correct = multi-answer (scored all-or-nothing). Ids are assigned per area in file order
(K001, K002, ...).

## Pipeline

### 1. Parse the request
Source folder(s), scope (everything / topic list), and which exam if given. A missing or ambiguous source
folder is the only reason to stop and ask before reading. "rebuild <quiz folder>" goes to **Rebuild**.

### 2. Read the sources
Run `python E/read_sources.py <sources>`. It writes `_text/<file name>.txt`, e.g. `_text/IMG_8149.JPG.txt`,
with subfolders mirrored (PDF per page `=== pN`, pptx per slide `=== sN`, docx, txt/md) and skips files
whose .txt is newer than the source, so transcriptions survive reruns. It ignores folders starting with
`.` or `_` and quiz folders. Every `READ <txt> <- <image>` line is a page Claude must read; every `ERROR`
line must be resolved or reported. A PDF page or slide with under 150 characters of text is flagged even
when it has a heading, so heading-plus-diagram slides are read in this first round, not later. A PDF page
that carries more big pictures (at least 5 % of the page) than the deck's other pages is flagged too, even
with a long text layer: tables, charts and worksheets pasted as pictures next to text.

**Needs reading** (scans, photos, picture-only slides). For each `READ` line, replace the
`[TO READ: ...]` placeholder in that .txt with a transcription in the format of `reference/transcription.md`
(page number, heading, main text with `**bold**`, side boxes and margin notes, handwriting
`[HANDWRITTEN: ...]`, figures and labels, questions, notes). Use the preview `<x>.jpg` for layout and the
full-resolution halves `<x>_a.jpg` / `<x>_b.jpg` for small text. Never guess: unreadable words become
`[illegible]`. More than about 5 pages: parallel subagents with 5 pages each, started with
`model: "sonnet"` and a description starting `Transcribe` (e.g. "Transcribe deck 05 pages 7-20"), given the
`reference/transcription.md` prompt. No Anthropic API; reading happens in this session.

For photographed pages also write `_text/OVERVIEW.md`: a table of page number, photo, lesson; then
missing pages, duplicate shots and blurry photos replaced by better ones. A description of a diagram's
arrows or structure is checked against the full-resolution image before any question relies on it.

**HEIC:** if `read_sources.py` reports `HEIC NOT CONVERTED`, tell the user. The fallback is `pillow-heif`
from PyPI, which needs the user's explicit permission first.

**Photographed books:** stop once here, before the checkpoint: list the topics found (lessons, page
ranges), gaps and practical tasks, and let the user choose the topics. Then continue with step 3.

### 3. Checkpoint with the user (one message, the only stop before the bank)
Show:
- a table of the sources and the role of each (slides / key / reference / not used, and why);
- `_text/OVERVIEW.md` for photographed pages: page order, gaps, duplicates; which gaps to skip;
- the scope mapped to concrete decks and slide ranges or book pages;
- who the quiz is for and their level (the user at university, or their child and the grade): this sets
  the wording of questions and explanations;
- exam quiz or learning quiz. Exam: the format (number of questions, pass mark, time) taken from the
  slides with the slide cited, otherwise proposed with "please confirm". Learning: no pass mark; the third
  mode is the knowledge check, with a score and a message;
- the default screen language: English / Srpski (latinica) / Српски (ћирилица) / Русский, or any other
  file in `engine/lang/`; the others stay selectable on the page (`language`). Propose the user's own
  language;
- the questions' language and script (`content_language`, from the sources), and whether the Cyrillic-only
  check applies (`cyrillic_only = true` for Cyrillic sources);
- for a book or other non-slide source: the tag for off-source questions (`off_source_label`, e.g.
  „ван ових страна“ / "not in these pages"), since the default tag says "not on the slides";
- the areas (2 to 7, one uppercase ASCII letter each, with a label) and the simulation (N random
  questions, or a fixed mix per area);
- the bank size: every in-scope topic is asked by at least 2 questions (`min_per_topic`, default 2; the
  topics are the slide headings / bold terms of step 4, counted per area now). Each area's cap is the
  larger of: 2 × its topics plus its merged key items, and its share of 4 × the simulation size for an exam
  (30 questions → about 120) or of a cap per lesson / page range for a learning quiz. Give the number of
  key questions once duplicates across the key lists are merged, and the split per area, written to
  `[cap]` in `quiz.toml`;
- the quiz folder (`<subject>/quiz-<slug>`) and title.

Once confirmed, write the short design note `plans/<subject>/YYYY-MM-DD-quiz-<slug>.md` from
`reference/quiz-design-note.md`, create the quiz folder with `quiz.toml` and `bank.py`, and continue without
further stops. Put a `description` in `quiz.toml`: two to four plain sentences on what the page is and what a
person does in it (the page's search text; without it build.py makes one from the intro).

### 4. Key items and topic terms
- `items.py`: every question-like item in scope with its area, one id per distinct question (the same
  question in several key lists is merged into one item): old key questions (`K12`), book review
  questions (`O53-2`), exercises, test tasks (`T73-6`). Each must be covered by a question's `items=(...)`;
  `check.py` fails otherwise.
- `terms.py`: the in-scope topics; `check.py` fails until each is asked by at least `min_per_topic`
  questions of its area (the regex matches the question text or a correct option). Where transcriptions
  mark bold words, start from
  `python E/read_sources.py <sources> --terms` (stem regexes, so inflected forms match). Slides that kept
  their own text layer carry no bold marks, so for them take the slide headings of each area instead (one
  term per topic heading, a short stem regex that also matches inflected forms); otherwise the check
  misses most topics. Group the terms by area and trim lightly.

### 5. Write the bank
One writer subagent per area, in parallel, started with `model: "sonnet"` and a description starting
`Write` (e.g. "Write area F questions"), with the prompt in `reference/area-writer.md` (filled in for the
area: letter, pages, files, key/book items, reader, the area's cap). Fill order within the cap: every key
item of the area first, then two questions for every topic of `terms.py`, then the most important slide
facts not yet asked, up to the cap; no fact twice.
Each writer writes only its own `bank_<area>.py`, makes its own pictures, and runs
`python E/check.py <quiz> --area <A>` until it exits 0. `--area` imports only that area's file, so other
writers' half-written files cannot break it. For a small bank (under ~60 questions) write it yourself.

Rules for every question:
- one `why` per option, 1-2 sentences for the agreed reader, citing the source so it matches `citation`;
- wrong options plausible and taken from neighbouring content; never "all of the above" / "none of the
  above" (in any language), double negatives, or wording that gives the answer away;
- exactly one defensible answer set; multi-answer only where natural (at most ~15 %);
- a topic's second question tests another fact of it, or, where the slide states one fact, another angle
  (a scenario, the reverse direction, a contrast with a neighbouring item), never the same fact reworded;
- the correct option is not the longest by far: `check.py` fails a single answer more than
  `max_answer_length_ratio` (default 1.15) times as long as the longest wrong option; trim it or make the
  wrong options as specific; absolutes ("only", "always") never only in the wrong options;
- with `cyrillic_only`, no Latin letters in visible text (allowed exceptions go in `latin_allowed`).

Pictures (`img`): `python E/pictures.py <quiz> <A_id> <source-image> x0 y0 x1 y1 [--mask x0,y0,x1,y1,N]... [--number x,y,N]...`
- coordinates are in the page preview from `_text/_pages/<page>.jpg`; the source image is the original
  photo (for a PDF page: `_pages/<page>_pN.png`; for HEIC: `_pages/<stem>_heic.jpg`);
- crop without the caption; cover every printed label that names an answer (`--mask`) and ask "What is
  marked with number N?" or "What is shown in the picture?" in the content language;
- use the book's empty numbered circles (`--number`) only where each arrow's target is unambiguous;
- open every output picture and check it; the call is recorded in `images_<A>.json`.

### 6. Mechanical check
`python E/check.py <quiz>` must exit 0: integrity (3-7 options, no duplicates, at least one right and one
wrong, no empty why, no repeated question+picture), citations, pictures present, script, every book/key
item covered, every topic asked by at least `min_per_topic` questions, no single answer given away by its
length, no area above its cap, simulation not larger than the bank. With `min_per_topic = 0` (older
quizzes) topics no question asks about only print as `NOTE terms: ...` lines.

### 7. Independent verification
Exactly one reviewer subagent per area (two small areas may share one), never split into parts, started
with `model: "sonnet"` and a description starting `Review` (e.g. "Review area F answers"), with
`reference/answer-review.md`.
Reviewers read only `_text/`, the pictures and the original page images, and edit nothing. Send each
finding list to that area's writer (SendMessage, so it keeps its context); it applies the fixes and
reruns `check.py --area <A>`. Decide disputed findings yourself against the source. Then rerun the
full `check.py`.

### 8. Build and render check
`python E/build.py <quiz>` writes `<quiz>/<output>`. Then `python E/render_check.py <quiz>/<output>` must
exit 0: it plays every mode headless (with and without localStorage), checks a picture renders, and
switches through every screen language.

### 9. Publish
New quiz: follow the Artifact tool's own instructions for a new page (its `quickstart` / design guidance),
then publish `<quiz>/<output>` as a new artifact with an `icon` (e.g. "quiz") and a one-line
`description`, and write the returned URL into `artifact` in `quiz.toml`. The built page already carries
its search text (`<meta name="claude:search">`, from `description`).

Visibility: public (anyone with the link), unless the user asked for a private or shared-only quiz.
If the publishing tool can set the visibility, publish it as public. If it cannot (the claude-artifacts
server publishes every new artifact private and cannot change that), tell the user in the report, right
under the QR code: "Make it public: open the link on claude.ai → Share → public link". When the user says
it is done, check it with `get_artifact` (`read` must be `public`); the link and the QR code stay the same.
A private quiz still needs the QR code, and the user must be signed in on the phone to open it.
Rebuild: first `read` the stored `artifact` URL with the Artifact tool (it refuses a publish to a URL this
conversation has not read), then publish `<quiz>/<output>` with `url` set to it, so the phone link keeps
working. Never publish over another quiz's URL. With the claude-artifacts server: `get_artifact` first; if
`read` is `public` (or `users`/`org`), pass it as `shared_live`, and with `public` also `artifact_title`, or
the republish is refused. Don't change a rebuilt quiz's visibility; if it is not public, say so once.

### 10. Report
Questions per area and in total (and the cap), pictures, everything marked `off_source`, `[illegible]`
places, key/slide disagreements, judgment calls the user may want to check, the topics with the fewest
questions (with `min_per_topic = 0`: the `NOTE terms:` lines of `check.py`), and the link with its QR code.

QR code, after every publish (new quiz and rebuild), before anything else in the reply: run
`python E/qr.py <quiz>` (writes `<quiz>/qr.png` from `artifact` in `quiz.toml` and prints the code as
text). Command output is not shown to the user, so paste the printed code itself into your reply, in a
fenced code block with nothing else in it, followed by the link, the PNG's full path and, if the quiz is
not public yet, the one-line "Make it public" instruction from step 9. Also open the PNG on the screen
(`Start-Process` / `open` / `xdg-open`) as a backup in case the terminal font distorts the blocks. Then
the rest of the report. End the report
with the output of `python E/usage.py` (tokens per phase and each phase's share; an estimate).

## Rebuild

"/buildquiz rebuild <quiz folder>": skip steps 1-5; run `check.py`, `build.py`, `render_check.py`, then
publish to the URL in `quiz.toml` (step 9). This is how engine fixes reach a quiz. Pictures can be
regenerated with `python E/pictures.py <quiz> --rebuild`.

A quiz made before `min_per_topic` and the answer-length check may fail them on a rebuild. Tell the user
and let them choose: add questions (steps 5-7 for the missing topics, then bump `storage_key`), or keep
the old behaviour with `min_per_topic = 0` and/or `max_answer_length_ratio = 0` in its `quiz.toml`.

Question ids are positions within an area (K001, K002, ...), and the phone keeps progress by id. If a
question was added, deleted or moved since the last publish, bump `storage_key` (e.g. `-v1` → `-v2`)
before building, so old progress is not attached to the wrong questions. Fixing a question's text in
place needs no bump.

## Screen languages

Screen texts (buttons, modes, results) live in `engine/lang/<code>.json`, one file per language; every
page carries all of them and remembers the phone's choice. Questions, explanations and area labels stay
in the content language. To add a language, copy `en.json`, translate it and run the engine tests (see
README).

## Network

Web searches (e.g. checking an `off_source` answer against public documentation) only with the user's
explicit permission in this conversation, and only the query leaves the machine. Publishing the artifact
is the normal end of the pipeline.
