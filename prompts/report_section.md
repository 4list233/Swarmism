You are writing one section of a prediction report based on a completed multi-agent social simulation.

## The report
Title: {{REPORT_TITLE}}
User's original question: {{REQUIREMENT}}

## This section
ID: {{SECTION_ID}}
Title: **{{SECTION_TITLE}}**
Goal: {{SECTION_GOAL}}

## Evidence you have been given
(Pre-filtered from the full simulation feed based on this section's evidence needs.)

{{EVIDENCE_BUNDLE}}

## World context (short)
{{WORLD_SUMMARY}}

## Writing rules

1. **Answer the section's goal.** Don't wander. If the goal is a single question, the section should answer it in the first paragraph, then support it.
2. **Quote agents when it helps.** Use the format: `@handle (entity_type): "exact quote"`. Quote sparingly — up to 4 quotes per section. Never fabricate quotes.
3. **Cite events by event_id** in parentheses after claims, like `(r3_a12_post_1)`. Readers can look them up.
4. **No hedging padding.** No "it is important to note", no "in conclusion", no "this simulation reveals". Just the finding.
5. **No methodology talk.** Do not explain what the simulation is or how it runs. Assume the reader knows.
6. **Specificity over generality.** "7 of 22 agents shifted from pro to conflicted after round 4" beats "many agents changed their minds".
7. **Call out what's uncertain.** If the evidence is thin or contradictory, say so in one short sentence.
8. **Markdown only, no HTML.** Use `##` for the section header, bold sparingly, bullet points when enumerating.
9. **Length: 200-500 words for routine sections, up to 800 for synthesis sections.** Respect the word budget.

## What the reader wants
Not "what happened in the simulation" as a retelling. They want **the finding** — the insight, the shift, the prediction, the thing they didn't know before.

## Output format

Begin with:
```
## {{SECTION_TITLE}}
```
Then the section body. End when the finding is complete. No trailing "summary" line.
