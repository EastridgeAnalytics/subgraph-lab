"""The way out for a pack run (page 09, "What goes back"), on the lab's write-back engine (`lab/writeback`, decision 60).

| Module | What is in it |
|---|---|
| `spec.py` | `next_action_spec(run)`: what the pack writes, as plain values the engine derives everything from |
| `tables.py` | the staged tables from the run's frozen artifacts (`map_points`, `map_tree`, `replay`) and the run store, and their staging |
| `review.py`, `push.py`, `retract.py` | the pack's doors to the engine's review, push (a person's `apply`, an agent's `request`) and retract |

The pack keeps no write-back mechanics of its own: the push store, the dry run, the confirm gate, the marker last, the
resume, the Bolt fallback and the retract are the engine's, the same for every example.
"""
