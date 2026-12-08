# The Next action screen in plain words

7 December 2026, on the `next-action` branch, after the guide [`demo/next-action/README.md`](../../demo/next-action/README.md).
The owner opened the screen on a real run and asked what he was looking at, how to use it and how to check the results
in Bloom. The change is words and order, with no server change, no new route and no type change. This file holds what
the integrator owns.

## What the screen says now

- The opening: what the example is, on made-up data, and that nothing is written to Neo4j until a person confirms;
  under it, "How to read this page", one line per card, always shown.
- The run: the steps in the order they run (pull, frames, embed, map, dataset, train, evaluate, recommend, stage,
  review, push), each with a plain title and one plain line built from its counts. The raw counts and the note (the
  loss per epoch, the vector's weights) sit under a closed Details toggle. A step the run's spec did not ask for is
  still pending when the run is done, and is not shown; the push is always shown. A step the run recorded as skipped
  (evaluate, with no answer key) is shown, labelled Skipped, with its reason, because that reason is the only place
  the screen says why there is no replay.
- "Went badly" is the screen's word for a defeat, defined once in the map's legend in the guide's words. The code and
  the data keep `defeat`.
- A last card, "Check it in Neo4j": where (Bloom or Browser), the captions, the guide's four Bloom search phrases and
  its counts query, each with a copy button and what to look for, filled with the run's numbers (the tree's headline
  and finer counts, the worst cluster and its size, the conversation open above, the stage step's counts), and the
  retract command with the run id. A test holds every query to the guide, word for word.

## For the integrator

- 99: the Next action screen's row can say it explains itself (the opening, the plain step lines, Details) and ends
  with how to check the run in Neo4j.
- The server's cluster summaries (`lab/packs/next_action/mapping/summarize.py`) still say "ended in defeat". They are data
  the screen shows as written. If the screen's word should hold everywhere, the summary text is the place to change it,
  with the guide's sentence "The data calls that a defeat" kept.
- The guide's tree check reads "One node, All, with the clusters under it and their smaller groups under those". When
  a run has noise clusters (level 2, directly under the root), the screen's sentence names them beside the clusters;
  the guide could say the same.
- The app mock now mirrors the server's eleven steps and count keys, and its dry run counts every tree node as a
  `MapCluster`, the root included, as the server stages them.
