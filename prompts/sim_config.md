You are configuring a multi-agent social simulation. You'll decide the timing, the initial triggering event, and scheduled developments that can interrupt the world mid-simulation.

## World summary
{{WORLD_SUMMARY}}

## Key tensions
{{KEY_TENSIONS}}

## User's prediction question
{{REQUIREMENT}}

## Seed document (verbatim, for grounding)
<<<
{{SEED_CONTENT}}
>>>

## Agent population summary
- Total agents: {{AGENT_COUNT}}
- Stance distribution: {{STANCE_DISTRIBUTION}}
- Influence tiers: {{INFLUENCE_DISTRIBUTION}}

## Your task
Produce a JSON object configuring this simulation:

```
{
  "initial_event": {
    "poster_agent_id": <int, which agent kicks things off — usually a high-influence agent relevant to the seed>,
    "post_content": "<the first post that ignites the discourse, 1-3 sentences, written in-character for the poster>",
    "context_note": "<1 sentence about why this post matters in this world>"
  },
  "time": {
    "total_rounds": {{TOTAL_ROUNDS}},
    "hours_per_round": <int, e.g. 4 for a fast-moving story or 12 for a slow one>,
    "start_hour": <0-23, hour of day the simulation starts>,
    "peak_hours": [<list of hour-of-day ints when discourse spikes>]
  },
  "scheduled_events": [
    {
      "round": <int, which round this fires at, between 2 and total_rounds-1>,
      "headline": "<1 line describing what happens>",
      "injection": "<the text that gets injected into the world as a system post>",
      "intended_effect": "<1 sentence on how this should shift the discourse>"
    }
  ],
  "narrative_hypotheses": [
    "<3-5 short hypotheses about how this discourse could plausibly unfold — these are NOT predictions, they are branches the simulation should be able to reveal or rule out>"
  ]
}
```

## Design guidance

- **Schedule 2-4 events total.** Do not over-script the world. The point is emergent behavior, not a railroaded story. Each event should be plausible given the seed (a new leak, a counter-statement, a viral video, a policy change, a scandal).
- **Initial event must feel natural for the poster's persona.** Don't make a careful bureaucrat post something inflammatory as the opener.
- **Peak hours** should reflect the simulated world's timezone implied by the seed.
- **narrative_hypotheses** should include both the "obvious" outcome and at least one counter-intuitive possibility. This helps frame the report later.

## Output rules

- Only the JSON object. No fences, no commentary.
- Every referenced `poster_agent_id` must exist in the agent population.
- `total_rounds` must equal {{TOTAL_ROUNDS}}.
- Parseable by `json.loads()`.
