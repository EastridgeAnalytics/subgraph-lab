# Video · the shot list

One video of up to two minutes, recorded by the owner: the fraud example in the first minute, in four beats, then
the next-action example in the second. Each beat names what is on screen, the exact clicks and, in Neo4j Browser,
the exact Cypher. The voice-over lines are suggestions in plain words. Every number said aloud comes from
[98](98-measured.md) or from the generator's own counts.

The hackathon's rules for the video: it is the entrant's own work, filming, editing and graphics; any music or
image from someone else needs permission; and judges must be able to watch it without a login or a payment. An
unlisted YouTube link meets that.

## Before recording

One setup serves both halves. It is in the second minute's shot list,
[`demo/next-action/video.md`](../demo/next-action/video.md#before-recording), under "Before recording". For the first minute it needs one fraud loop run off camera, so the search in beat 1 has its first pass
and nothing on camera waits.

## The first minute: fraud, four beats

| # | Time | On screen | Clicks and Cypher | Voice-over |
|---|---|---|---|---|
| 1 | 0:00 to 0:15 | The graph, then the slice | Neo4j Browser, the first query below. App: Slice, By search, text "money in and out within a day across new accounts", Estimate | "Ten thousand accounts with their devices, emails and addresses, and rings hidden among honest look-alikes. Vector and full-text search in one statement, then one step out from each hit. The lab says how big the slice is before anything moves." |
| 2 | 0:15 to 0:30 | Score | Run this slice; Run with every step done (`relate pull`, the first pass, the scores). Models: Show code on "Money in and out within a day" | "`relate pull` brings the slice into Relate. Risk factors in a YAML file, scored by Cypher, a forecast and a temporal model. Anyone can add one." |
| 3 | 0:30 to 0:45 | Explain | Results, Communities, the top community: its graph, its parts, its summary, its evidence | "The ring, its shared device, the money that came back. A summary written only from checked evidence, with the innocent reading to rule out." |
| 4 | 0:45 to 1:00 | Review and push | Review and push: What changes, Push to the master graph, Confirm and push. Neo4j Browser, the second and third queries below | "A dry run, the delta, one confirm. Back in Neo4j: the community, its members, and the run that put them there. An agent can ask for the push; a person confirms it here." |

## The second minute: next action

The next-action example, from 1:00 to 2:00, has its own shot list beside its demo:
[`demo/next-action/video.md`](../demo/next-action/video.md).

## The Cypher

Beat 1, accounts that share a device:

```cypher
MATCH (a:Account)-[:USES_DEVICE]->(d:Device)<-[:USES_DEVICE]-(b:Account)
WHERE a.account_id < b.account_id
RETURN a, d, b LIMIT 25
```

Beat 4, the top community with its members:

```cypher
MATCH (c:RiskCommunity)<-[:IN_RISK_COMMUNITY]-(a:Account)
WITH c, collect(a) AS members ORDER BY c.score DESC LIMIT 1
RETURN c, members
```

Beat 4, the run that wrote it:

```cypher
MATCH (r:LabRun)
RETURN r.run_id, r.route_pull, r.route_push, r.finished_at
ORDER BY r.finished_at DESC LIMIT 1
```

## Notes

- Beat 2 can swap Models for the agent: Claude Code with the lab's MCP tools running `search_slice` and `score`,
  then `preview_push`, and `apply_push` asking for the push and sending nothing. Beat 4 then opens on Review and
  push saying an agent asked, and the person confirms. Ten seconds, if the cut allows it.
- Say "Built with Relate by Neo4j". No Neo4j logo, and nothing that implies an endorsement.
- Never say a precision, a recall, an accuracy or a time that is not on 98.
