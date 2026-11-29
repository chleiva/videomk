"""Long-video summarization, first slice (R189, docs/LONG_VIDEO_SUMMARIZATION_SLICE1_2026-11-29.md).

An isolated library: nothing here is imported by a handler or a stack. Stages (each one a module, each writes a plain JSON/JPEG result so a run can resume):
  media     ffprobe facts, audio extraction, chunk and window plans
  scenes    deterministic scene-cut detection (no model)
  frames    per-scene frame sampling and mosaics (contact sheets)
  stt       speech to text: Amazon Transcribe batch adapter, a fake for tests, the parser, the cost function
  passes    the two model passes (timeline per window, selection) with their schemas
  cutlist   segments -> cut list -> ffmpeg render
  ledger    the cost ledger with the hard cap per run
  pipeline  the stages in order
"""
