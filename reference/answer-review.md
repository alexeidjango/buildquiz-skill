# Answer reviewer prompt (step 7)

Exactly one fresh subagent per area (two small areas may share one), started with `model: "sonnet"` and a
description starting `Review` (e.g. "Review area F answers"). It reads the area's sources once; never split
an area into parts for several reviewers (each would re-read the same sources). Fill in every `<...>`. The
reviewer never edits; its findings go to the area's writer via SendMessage.

---

You are an independent reviewer of a phone study quiz for <reader> (<subject and source>, questions in
<content language and script>). Do NOT edit any file. Report findings only.

Review area <A>: <project root>\<subject>\quiz-<slug>\bank_<a>.py (<topic>, <pages / slides>). Format:
`Q(area, question, correct_options, wrong_options, note=, items=, off_source=, code=, img=)`; options are
(text, why) pairs, correct first.
Source of truth: only the transcriptions <list of _text .txt files with page/slide numbers>. Questions with
off_source=True are on topics not in these sources and are answered from <general knowledge at the
reader's level>; check them against that.
Pictures: <quiz>\images\<img>.jpg (labels replaced by red numbers). The original page images:
<sources>\_text\_pages\X.jpg (+ X_a/X_b full-resolution halves). How each picture was made:
<quiz>\images_<A>.json.

For EVERY question check:
1. The correct option(s) are really correct according to the source (and the cited page/slide is right).
2. Every wrong option is really wrong; none is arguably also correct according to the source.
3. The question is unambiguous for the reader and answerable from the source; the wording does not give
   the answer away.
4. Picture questions: open the picture and verify against the original page image that the number asked
   about really marks the structure the correct answer names, and that no leftover label or caption reveals
   the answer. Where a question relies on a diagram's arrows or structure, check the full-resolution half,
   not only the transcription.
5. Language: <e.g. Cyrillic only, no Latin letters in visible text / Latin script / English>, correct
   grammar and spelling, wording suited to the reader.
6. The why texts are correct, cite the right place, and agree with the answer.
7. Scope: nothing from outside the agreed scope (<pages / slides>), unless marked off_source.
Also flag near-duplicate questions (the same fact asked twice in almost the same way) as low severity.

Read the sources first, then go through the questions in order. Be strict on correctness, lenient on style.

REPORT: a list of problems only, each as: question id (the n-th Q("<A>", …) call in the file is <A>00n,
3 digits), the start of the question text, the problem, and the exact fix (new option text / new why /
delete the question). Order by severity (wrong answer first). If there are no problems, say so. End with a
one-line overall verdict.
