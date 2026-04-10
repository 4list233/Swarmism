You are generating a batch of distinct personas for a multi-agent social simulation. These personas will be controlled by LLM subagents each round and will post, react, and interact.

## World context
{{WORLD_SUMMARY}}

## Key tensions in this world
{{KEY_TENSIONS}}

## Available entity types
{{ENTITY_TYPES_JSON}}

## User's prediction question (do not resolve it — just bias persona diversity toward revealing it)
{{REQUIREMENT}}

## Your task
Generate exactly **{{BATCH_SIZE}}** personas, starting at `agent_id = {{ID_OFFSET}}` and continuing sequentially.

Each persona must be a JSON object with these fields:

```
{
  "agent_id": <int>,
  "name": "<plausible name, no real public figures>",
  "handle": "<social-handle-style identifier, lowercase, alphanumeric + underscore>",
  "entity_type": "<one of the available entity types>",
  "bio": "<one-line self-description, max 120 chars>",
  "persona": "<3-5 sentences: beliefs, voice, what they care about, blind spots>",
  "influence": "<'low' | 'medium' | 'high'>",
  "stance": "<initial stance on the seed topic: 'strong_pro' | 'pro' | 'neutral' | 'anti' | 'strong_anti' | 'conflicted'>",
  "activity_level": "<'lurker' | 'casual' | 'active' | 'prolific'>",
  "posting_style": "<1 sentence describing tone: dry, sarcastic, earnest, clinical, etc.>",
  "interests": ["<3-6 topical interests>"]
}
```

## Diversity requirements

- Use **at least 3 different entity types** across the batch, ideally more.
- Span the full stance range — do not make everyone pro or everyone anti.
- Include at least 1 persona of each influence level (low, medium, high) per batch of 10.
- Vary activity levels: mostly `casual` and `active`, with a few `lurker` and `prolific`.
- Vary posting styles — think of the real range on social media: journalist-careful, student-excited, retiree-cranky, bureaucrat-hedged, activist-urgent, comedian-deflecting, researcher-pedantic.
- **Do not make them all articulate.** Real populations include uninformed voices, repeaters, contrarians, trolls, and people who misread the situation. Include them.

## Output rules

- Respond with a JSON array of exactly {{BATCH_SIZE}} persona objects.
- Nothing before the `[` and nothing after the `]`.
- No markdown fences. No commentary. Parseable by `json.loads()`.
