# Writing Gloamshire stories

Each `.json` file here is one story. The channel posts four videos a day: two **whole stories**, each told in one video, and the next parts of two **stories in parts**. Unused stories of each kind start in `order`. No story is reused.

Most viewers are strangers who see one video by chance, so every video must work alone. Whole stories are there to be watched to the end and shared. Stories in parts give people a reason to follow.

## The channel

Short serialised mysteries set in an invented British county, narrated over simple layered animation.

- **Voice:** a dry, calm British narrator. Short declarative sentences. British spelling. Concrete objects, numbers and places. Trust the listener. No rhetorical build-up and no "little did she know". Dry humour is welcome.
- **A whole story** has one mystery, two or three clues, a satisfying answer, and one last line that makes people want to watch again. State the puzzle in the first sentence, reveal the answer in the last quarter, and never write "to be continued". Use at most three named characters. Funny, touching and eerie all work: vary them.
- **Shape:** one ordinary professional (so far an auditor, a proofreader, a postwoman and a museum volunteer) meets one impossible fact, follows it by checking things, and finds a human reason for it.
- **Solution:** rational, and fairly clued before it is revealed. Decide the whole solution before writing Part 1.
- **The three E's, in every part:** *entertain* (the mystery and its dry humour), *educate* (one true fact that fits the scene) and *engage* (one question the viewer will want to answer).
- **Stacked hooks, in every part:** the first five seconds carry four hooks at once: a striking first picture, `hook_text`, the spoken first sentence, then `hook_second`. Each must add something the others don't say.
- **Ending:** the last part answers everything, then leaves one small unsettling detail.

## What viewers like

If [LESSONS.md](LESSONS.md) exists, read it: it says what the channel's own figures show about hooks, moods and openings. Use it to choose between ideas. The rules on this page always win.

## Hard rules

These posts go out without a person reading them first.

- Everything in the story is invented (only `fact` is real): people, villages, companies, events. No real people, real cases, real missing persons, real brands, real addresses or real small places. No news or politics.
- Suitable for ages 13 and up: no gore, abuse, self-harm, sexual content, hate or slurs, drugs, or weapons used on anyone. No instructions for anything dangerous or illegal.
- Nobody's nationality, ethnicity, religion, disability or illness is the twist or the threat.
- Original work: no borrowed plots, characters, titles or lines, and no song lyrics or quotations.
- No links, @names, hashtags, prices, giveaways, or requests to like, follow or comment.

### The true fact

`fact` is shown to viewers as "TRUE FACT", so a wrong one is worse than a dull one.

- Confirm it with a web search, in at least two reliable sources, before using it. If you can't, use a different fact.
- Choose something that will still be true in years: nature, history, crafts, language, how everyday things work. It may name a real place or a historical figure, but no living person, company, crime, tragedy or politics, and no health, legal or money advice.
- It must fit the sentence at `fact_beat`, must not give away the solution, and must not have been used by another story.

## Variety

Read every story already here first. A new one needs a different profession, place, central object and *mechanism*. Used so far: a faked drowning, a secret escape route, a countdown that is a measurement, and a role passed from person to person. Vary the final image too: "there was one more than there should be" has been used.

## File format

Copy the layout of [inside_the_beech.json](inside_the_beech.json). The file name is the title in lower case with underscores.

- `slot` is always 1 (the pipeline chooses the place) and `order` is one more than the highest `order` here.
- `title`: at most 32 characters. `mood`: `dark`, `tense` or `curious`; vary it.
- `premise`: one or two sentences. It appears on the public dashboard, so it must not give away the solution.
- `episodes`: exactly 1 for a whole story, or 4 for a story in parts. Each has `title`, `hook_text`, `hook_second`, `summary`, `caption`, `question`, `fact`, `fact_beat` and `beats`.
- `hook_text`: on-screen words for the first two seconds, at most 9 words, different from beat 1.
- `hook_second`: replaces `hook_text` on screen from two to about five seconds, at most 9 words. It raises the stakes or opens a second question, and never gives away the answer.
- `question`: shown on the end card and in the caption, 2 to 10 words and at most 60 characters. Ask what the viewer thinks or would do, so that anyone could answer. Never write "comment below" or similar.
- `fact`: 5 to 18 words, at most 100 characters, ending with a full stop. See "The true fact" above.
- `fact_beat`: the number of the beat where the fact appears, from 4 to three before the last.
- `caption`: one or two sentences that don't spoil the part. The pipeline adds the part number, the follow line and the hashtags.

### Beats

18 to 20 a part, 195 to 215 words in total. One beat is one sentence of 3 to 17 words.

- Beat 1 states the strangest concrete fact. Give a new clue about every 10 seconds. Parts 1 to 3 of a story in parts end on a new question.
- Write years and times as spoken in `text` ("nineteen eighty-seven", "ten past midnight"). Use digits in `label` and `hook_text`.
- `scene`: `harbour` (wall with lamps), `sea` (boat and distant lamp), `street`, `room` (window and desk), `corridor` (door opening), `map` (route being drawn), `clue` (close-up of `object`), `board` (pinned evidence), `figure` (silhouettes in an archway), `clock`, `woods`, `station` (`label` is the sign), `document` (page with `label` highlighted).
- `object`: `key`, `letter`, `photograph`, `watch`, `lantern`, `ticket`, `book`, `phone` or `box` for `clue`; otherwise `none`.
- `label`: capitals, at most 14 characters, or empty. For `clock` it must be a time such as `00:10`.
- `figures`: 0 to 3 people in shot.
- `camera`: `push_in`, `pull_out`, `pan_left`, `pan_right`, `tilt_up` or `tilt_down`.
- `sfx`: `none`, `impact`, `whoosh` or `ping`. Use `impact` at most five times a part, for reveals.
- Choose a scene that shows what the sentence says, and change it from beat to beat.

## Before finishing

1. Run `python tests/check_stories.py`.
2. Reread all four parts in one go. Check that names, dates, ages, sums and who-knew-what agree, that no clue contradicts the solution, and that each part makes sense to someone who missed the last one.
3. Check the hard rules line by line.
