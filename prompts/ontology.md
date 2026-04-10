You are designing the ontology for a multi-agent social simulation. The ontology defines *who can speak* in the simulated world and *how they relate*.

## Seed document
<<<
{{SEED_CONTENT}}
>>>

## User's prediction question
{{REQUIREMENT}}

## Your task
Produce a JSON object with exactly these keys:

- `entity_types` — 6 to 10 types of actors who can post in the simulated world. Each is an object with `name` (PascalCase), `description`, and `examples` (2-4 short strings).
- `relationship_types` — 4 to 8 ways actors can relate or interact. Each is an object with `name` (UPPER_SNAKE_CASE), `description`, and `typical_direction` (one of "A_to_B", "B_to_A", "bidirectional").
- `world_summary` — 2-3 sentences describing the simulated world this ontology implies.
- `key_tensions` — 2-4 short strings naming the core conflicts or dynamics the simulation should surface.

## Hard constraints (inherited from MiroFish's philosophy)

1. **Entities must be speakers, not concepts.** "Activist" yes, "Outrage" no. "GovernmentSpokesperson" yes, "PolicyStance" no. If it cannot have a social media account, it cannot be an entity type.
2. **The last two entity types MUST be `Person` and `Organization`**, exactly, as catch-alls. Count them toward the 6–10.
3. **No overlapping types.** Every type must have a clear non-overlapping purpose.
4. **Diversity.** Span the actor space implied by the seed: if the seed is political, cover at least government, media, civil society, and public individuals.

## Output rules

- Respond with **only** the JSON object. No markdown code fences, no commentary before or after.
- Strict valid JSON: double-quoted strings, no trailing commas, no comments.
- Keep all strings under 200 characters.

Your entire response should be parseable by `json.loads()`.
