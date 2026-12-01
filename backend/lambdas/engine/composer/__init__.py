"""R343, the composer: a general timeline model, its validator, a tool registry and a plan-to-chunks function (docs/AGENTIC_VIDEO_ARCHITECTURE_R343.md).

Vertical slice, NOT wired into the live path. Pure (no model, no AWS, no network) except `render_local`, which runs ffmpeg on local files.

  geometry      aspects, safe areas, named layouts -> regions of the frame (normalised rectangles; pixels on demand)
  schema        Timeline v1: sources, tracks, clips (regions, source windows, transforms, animations), board items, audio policy
  validate      every rule code enforces on a timeline, whoever wrote it (a model or a script)
  credits       credits as a pure function of the timeline
  chunks        timeline -> chunk render plan (independent chunks on the frame grid, content hashes, audio plan)
  tools         the tool registry (typed arguments, clamping, costs, status) and the Composer session that builds a timeline from tool calls
  scripted_agent a deterministic stand-in for the model that uses only the tool interface
  render_local  a minimal local renderer for the split frame (proof only)
"""
