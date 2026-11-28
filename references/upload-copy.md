# Upload Copy

One Markdown file per short, `OUT/short_NN.md`, next to its exports. Every `## `
section is one block the user pastes as is; `review_page.py` shows each section with
its own copy button. Text above the first `## ` heading is not shown.

## Format

```markdown
# Short 01

## Title
Nobody talks about the hidden cost of scaling

## Description
We lost 40% of our users in a week. Here is the one change that fixed it.

Source: "Scaling in 2026" by Example Channel, https://www.youtube.com/watch?v=abc123

## Hashtags
#startups #scaling #saas
```

## Rules

- **Language:** the clip's language (the transcript's `language`) unless the user
  asks for another. Polish clips get Polish copy and Polish hashtags.
- **Grounding:** base the copy on the final spoken opener and payoff from Step 8d
  (`candidates.py final`), not on the candidate notes. Claim nothing the clip does
  not say or show. For screen recordings and demos, name the feature or result that
  is visible on screen.
- **Title:** under 100 characters; front-load the hook. Do not repeat the hook
  overlay word for word.
- **Description:** 1–2 sentences.
- **Hashtags:** 3–5 specific ones, no duplicates. Add a generic tag such as
  `#shorts` only if the user wants it.
- **Source credit:** when the user wants it or the reuse terms require it, end the
  description (and every description variant) with one line built from
  `WORK/source.json`: `Source: "<title>" by <channel>, <url>`. Never put local
  paths in public copy.

## Platform variants

Write them only when the user chose more than one platform and the copy should
differ, for example a shorter TikTok caption or an Instagram caption with the
hashtags inline. Add labelled sections after the shared ones:

```markdown
## TikTok caption
We lost 40% of our users in a week. This fixed it. #startups #scaling

## Instagram caption
...
```

The shared Title, Description and Hashtags stay the default for every platform.

`review_page.py --csv` writes the same sections to `OUT/posting.csv` (one row per
export, one column per section heading) for handing a batch to someone else.
