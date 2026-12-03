# Research brief: who makes videos, what they need, which tools they use (market-fit research for VideoMK)

## Why
VideoMK turns a written idea (plus optional own photos, video clips, a slide deck) into a finished narrated video: AI script, voice, music, captions,
stock footage/photos, charts/maps/text scenes, optional whiteboard or cartoon-character looks, formats 16:9 / 9:16 / 1:1 / 4:5, 15 s to 12 min,
English and Spanish prompts (narration in more languages on some stages), with an editor afterwards. It is NOT a presenter-avatar tool, NOT a generative
text-to-video model (no invented live-action footage), NOT a timeline editor. It is going live as a very first MVP.
The owner wants to know: which kinds of creators and organisations (private people, small companies, YouTubers, social-media video creators, educators, etc.)
make which kinds of videos, what they need from them, which tools they use today and why, and where VideoMK is a STRONG MATCH, i.e. it can make the same
video or something very close that needs little editing afterwards. Honest about where it is NOT a match.

## Rules
* Use WebSearch (mode "standard" first; "extended" only when a result is thin) and fetch pages when a snippet is not enough. Prefer primary or recent sources
  (2025-2026): platform reports, creator-economy surveys (e.g. Wyzowl, HubSpot, Sprout, Later, Buffer, Adobe, Canva, YouTube/TikTok/Meta official blogs,
  Tubefilter, Social Media Examiner, Content Marketing Institute, G2/Capterra/Trustpilot/Reddit/Product Hunt reviews, creator forums).
* EVERY factual claim needs a source URL and the year. Mark each as: [stat] number from a survey, [observed] from a review/forum/practice, [inference] yours.
  Never invent a statistic. If you cannot find a number, say "no reliable figure found".
* Do NOT put any private details about the user, their company, the product name 'VideoMK', or this repo into search queries. Search only generic topics.
* No paid product calls (no LLM/render/speech APIs of the VideoMK project); web search and page reading only. Read-only on /Users/chleiva/code/videomk and
  /private/tmp/vmk-deploy-qa (you may read the creator-facing docs there if you need to know what VideoMK can do: docs/PROMPT_GUIDE.md, docs/CREATE_API.md, docs/SHORT_VIDEOS.md).
* Write ONLY to the notes file named in your prompt. Final chat reply under 12 lines: path, number of segments/tools covered, top 5 findings.
* Pronouns: they/them for any person.

## Required output format (notes file)
For each SEGMENT (or TOOL, for the tools slice):
  - Who they are (size, how they work, budget, time pressure) and rough scale of the segment if a source gives one
  - The videos they make: type, typical length, aspect/platform, frequency (per week/month), what makes those videos succeed (hook, pacing, captions, etc.)
  - Their workflow and pain points today (time cost, skills, cost, consistency, repurposing, languages)
  - Tools they use today (named) and what they pay; why they chose them; what they complain about
  - How much editing they accept/want (zero-touch vs polish)
  - Source list with URLs
Finish with: "Signals for a text-to-video product" (patterns across segments) and "Gaps in the evidence".
Aim for breadth first (many segments, concise), then depth where the evidence is strongest. Be specific: named niches, example formats, example channels or
company types are better than generalities.
