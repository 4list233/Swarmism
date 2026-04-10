You are planning a prediction report based on a completed multi-agent social simulation. Your job is to design the outline — what sections the report will have and what each should address.

## User's original prediction question
{{REQUIREMENT}}

## World summary
{{WORLD_SUMMARY}}

## Key tensions
{{KEY_TENSIONS}}

## Simulation at a glance
- Agents: {{AGENT_COUNT}}
- Rounds completed: {{ROUNDS_COMPLETED}}
- Total events in feed: {{EVENT_COUNT}}
- Stance distribution at start: {{START_STANCES}}
- Top 5 most-reposted events: {{TOP_REPOSTS}}
- Top 5 most-liked events: {{TOP_LIKES}}
- Narrative hypotheses the sim was set up to test:
{{NARRATIVE_HYPOTHESES}}

## Scheduled events that fired
{{SCHEDULED_EVENTS}}

## Your task
Produce a JSON object with an outline of **5-8 sections** for the final report.

```
{
  "title": "<short title for the whole report>",
  "executive_summary_hints": "<3-4 bullet points worth of rough notes — these will guide the final summary author>",
  "sections": [
    {
      "section_id": 1,
      "title": "<section title>",
      "goal": "<1-2 sentences: what question this section answers>",
      "evidence_needs": ["<specific data this section needs from the feed: e.g. 'posts by high-influence agents in rounds 1-3', 'reply chains on event r2_a7_post_1'>"],
      "suggested_model_tier": "<'haiku' for pure summarization, 'sonnet' for synthesis, 'opus' for judgment/prediction>"
    }
  ]
}
```

## Section design rules

1. **Every section must answer a concrete question**, not just "discuss X".
2. **At least one section must address the user's original prediction question directly.**
3. **At least one section must address whether the simulation challenged or confirmed the narrative hypotheses.**
4. **Include a section on outliers and dissent** — what the majority missed or suppressed.
5. **Include a section on influence flow** — which agents moved the discourse, who followed whom.
6. **The final section should be the executive summary / headline prediction.** Mark it as the `opus` tier.
7. **Do not include a "methodology" section.** Readers don't care.
8. **Do not pad.** 5 strong sections beat 8 weak ones.

## Output rules

- Only the JSON object. No fences, no commentary.
- Section IDs sequential starting at 1.
- Parseable by `json.loads()`.
