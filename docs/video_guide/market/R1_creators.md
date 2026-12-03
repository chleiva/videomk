# R1: Individual and creator-economy segments (research notes, 3 Dec 2026)

Method: web search and page reads only, generic queries. Tags: [stat] = number from a survey/dataset/company report, [observed] = from reviews, press,
forums, practice guides, [inference] = my reading. Year is given with each claim. Many "faceless channel" sources are tool vendors with affiliate
interest; they are marked (vendor). Where a page could not be opened (TikTok and Meta help pages returned only a shell), the claim rests on the
search snippet of that official page and is marked "snippet".

Short source keys used below are resolved in the source list at the end of each segment.

---------------------------------------------------------------------------------------------------------------------------------------------

## 0. Platform rules a text-to-video user must know (applies to every segment)

### YouTube: monetisation ("inauthentic" and "reused" content)
* [observed, 2025] On 15 Jul 2025 YouTube renamed its "repetitious content" rule to "inauthentic content" and clarified it covers mass-produced
  or repetitive content; YouTube said such content was always ineligible. https://techcrunch.com/2025/07/09/youtube-prepares-crackdown-on-mass-produced-and-repetitive-videos-as-concern-over-ai-slop-grows
* [observed, policy text read Dec 2026] Not monetisable: "Image slideshows, templated storylines, or scrolling text with minimal or no narrative,
  commentary, or educational value"; "AI-generated content made with generic or unoriginal templates giving the impression of mass production";
  "Similar or repetitive content with low educational value, commentary, narratives, or minimal variation across videos"; (reused) "Content that
  exclusively features readings of other materials you did not originally create". Allowed: same intro/outro with different bulk content; a series
  with a consistent format; reused footage with added storyline and commentary. The page does not mention text-to-speech or AI voices at all.
  https://support.google.com/youtube/answer/1311392?hl=en
* [observed, 2026] July 2026 clarification split the rule into three groups: (1) generic or repetitive/templated, (2) "unsatisfying or
  off-putting" (shock formulas, unrelated AI clips stitched together, fake disasters/celebrity deaths), (3) AI personas posing as human experts
  on health, finance, law. Tubefilter says it is a restatement, not a new policy. https://www.tubefilter.com/2026/07/13/youtube-inauthentic-content-monetization-policy-update/
  and https://techcrunch.com/2026/07/20/youtube-clarifies-policies-around-ai-slop-and-upsetting-videos/
* [stat, 2026, press] Jan 2026: YouTube terminated 16 channels with about 35 million subscribers and 4.7 billion lifetime views under this policy.
  Enforcement is at channel level (a pattern across recent uploads can demonetise the whole channel). In Mar 2026 YouTube began testing a viewer
  pop-up rating whether a video "feels like AI slop". https://thenextweb.com/news/youtube-ai-slop-crackdown-faceless-creators-collateral-damage
* [observed, 2026] Faceless creators who use no AI report being caught too; one creator with 1.7 M subscribers: "the people who do the same
  content as me without their face in it, most of them are getting demonetised". Some hire cheap on-camera hosts; niche educational channels are
  reported to hold up better than broad-topic ones. https://www.hollywoodreporter.com/business/digital/faceless-creators-youtube-ai-damage-1236617586/
  (via the TNW summary above; THR page itself not opened).
* [observed, 2025] YouTube told press the 2025 change is not a ban on faceless or reaction channels as such. https://techcrunch.com/2025/07/09/... (above)
* [stat, 2026] Partner Programme thresholds in force today: 500 subscribers for fan funding; 1,000 subscribers plus 4,000 watch hours (12 months)
  or 10 million Shorts views (90 days) for ad revenue. Search snippets mention new terms effective 1 Feb 2027 with possibly higher thresholds;
  NOT verified, check https://support.google.com/youtube/answer/72851 before quoting.

### YouTube: disclosure label ("altered or synthetic content")
* [observed, help page read Dec 2026] Must disclose realistic content that is meaningfully altered or synthetic (examples: AI-generated extra
  footage of a real place, a real person appearing to say something they did not, a realistic fake event; the page also lists "AI generated
  music"). Need NOT disclose: clearly unrealistic or animated content, AI used for scripts, ideas, captions, cloning one's own voice for
  voice-overs or dubs, upscaling, beauty filters. The page does not rule directly on a generic synthetic narrator voice.
  "Disclosing AI content alone won't limit a video's audience or impact its eligibility to earn money." Repeated non-disclosure can lead to
  content removal or suspension from the Partner Programme. https://support.google.com/youtube/answer/14328491?hl=en
* [observed, May 2026] YouTube now applies AI labels automatically to realistic AI video (internal detection, C2PA metadata, SynthID) and made
  the label more prominent (below the player on long-form). Unrealistic/animated content keeps the label in the expanded description only.
  https://blog.youtube/news-and-events/improving-ai-labels-viewers-creators/ and https://9to5google.com/2026/05/27/youtube-updating-ai-content-labels/
* [inference] A video built from stock footage, the user's own photos, charts, maps, text scenes, whiteboard or cartoon looks, with an AI
  narrator, normally sits on the "no disclosure needed" side (not realistic synthetic footage of real people/events). AI-generated music is the
  one item that could trigger the label; worth a line in user guidance.

### TikTok
* [observed, help page snippet, 2026] TikTok "requires creators to label all AI-generated content that contains realistic images, audio, and
  video" and encourages labelling anything fully generated or significantly edited by AI. TikTok may auto-apply an "AI-generated" label
  (including from C2PA Content Credentials) and the creator cannot remove an auto label. https://support.tiktok.com/en/using-tiktok/creating-videos/ai-generated-content
* [stat, 2025-2026] Invisible watermarking of AI content announced 24 Nov 2025; over 1.3 billion videos labelled by Mar 2026 (a Jul 2026 post
  is reported as "over 3 billion"; snippet only). https://newsroom.tiktok.com/more-ways-to-spot-shape-and-understand-ai-generated-content?lang=en-GB
* [observed, secondary, 2025] Hootsuite's reading: generic text-to-speech voice-overs and AI-written scripts/captions do not need the label; the
  rule is about realistic people or scenes. https://blog.hootsuite.com/ai-disclosure-policy-for-tiktok/
* [observed, secondary, 2025-2026] Creator Rewards Programme pays only for original videos of at least one minute; Photo Mode posts, Duets,
  Stitches, sponsored posts and watermarked videos are excluded; "reproduced content with only minimal changes" and others' pictures "without
  original elements" are not original. Usual thresholds 10,000 followers and 100,000 views in 30 days, age 18+. Country list in guides: US, UK,
  Germany, France, Japan, South Korea, Brazil; Spain and Mexico NOT confirmed. Official page not reached.
  https://buffer.com/resources/tiktok-creativity-program/ , https://manychat.com/blog/tiktok-creator-rewards-program/ , https://newsroom.tiktok.com/introducing-the-new-creator-rewards-program
* [observed, 2024-2025] 404 Media documented spam operations using AI tools for Reddit-story and split-screen formats on TikTok.
  https://www.404media.co/inside-the-world-of-tiktok-spammers-and-the-ai-tools-that-enable-them/

### Meta (Facebook, Instagram, Threads)
* [observed, help page snippet, 2025-2026] Meta "may require an AI label when content has photorealistic video or realistic-sounding audio that
  was digitally created, modified or altered, including with AI. This requirement does not apply to images." Labels also come from detected
  industry signals. "There may be penalties" for missing a required label. https://www.meta.com/help/artificial-intelligence/1783222608822690/
* [inference] "Realistic-sounding audio" is wider than YouTube's wording: an AI narrator voice can plausibly fall under it. Safe guidance for
  users: switch on Meta's AI label when the narration is synthetic. Not confirmed by an official example.
* [observed, 2024] Content only edited with AI gets the "AI info" note in the post menu; fully generated content shows it prominently.
  https://techcrunch.com/2024/09/12/meta-is-making-its-ai-info-label-less-visible-on-content-edited-or-modified-by-ai-tools
* [observed, Jul 2025] Facebook: accounts that repeatedly reuse others' content without "meaningful enhancements" lose monetisation for a period
  and get reduced distribution; Meta said it removed about 10 million impersonating profiles. https://creators.facebook.com/blog/combating-unoriginal-content
  and https://techcrunch.com/2025/07/14/following-youtube-meta-announces-crackdown-on-unoriginal-facebook-content
* [observed, 2024 and Apr 2026] Instagram removed aggregators from recommendations (2024) and in Apr 2026 extended originality ranking to photos
  and carousels; a watermark, border or caption credit does not make a repost original. https://creators.instagram.com/blog/rewarding-original-creators-on-instagram
  and https://tubefilter.com/2026/04/30/instagram-removes-algorithm-recommendations-repost-content-aggregator

### What this means in one paragraph [inference]
All three platforms accept AI tools; none bans AI voice or stock visuals. What they punish is (a) realistic synthetic media without a label,
(b) many near-identical videos from one channel, (c) other people's material re-read or re-posted without the creator's own angle. A
text-to-video tool is safe when each video has its own script, structure and point of view, and risky when it is used as a daily template
machine. The user's own photos, clips, slides and written idea are the strongest protection, because they are original by definition.

---------------------------------------------------------------------------------------------------------------------------------------------

## 1. Faceless YouTube channels (explainers, documentary-style, history, finance, top-10, true crime, science, "AI voice" channels)

**Who they are.** Mostly solo operators or tiny teams running one to several channels as a side business; some outsource script, voice and
editing to freelancers. Scale: no reliable count of faceless channels found. Context: over 20 million videos uploaded to YouTube per day
(YouTube, Apr 2025, via secondary) [stat]; Kapwing found about 21% of the first 500 Shorts recommended to a new account were "AI slop" and
278 of the top-100-trending channels across countries were slop channels with 63 billion views and 221 million subscribers (Nov 2025) [stat].
Spain's top-100 held 8 such channels with 20.22 million subscribers, the highest subscriber total of any country [stat, 2025].

**Videos they make.** Narrated long-form 8-20 min, 16:9: finance explainers, business case studies, history and "animated history", science,
true crime, top-10 lists, stoicism/motivation, plus Shorts cut from the same scripts. Length evidence: 8+ min is needed for mid-roll ads
(Descript, 2025) [observed]; AIR Media-Tech calls 10-20 min the ideal for most creators (2025) and says it varies by niche across 18,080
channels (2026) [stat, vendor]; SociaVault's 2,000-video sample found videos under 8 min lagged and typical long-form was 22 min (Nov 2026)
[stat, small sample]. RPM: TubeBuddy puts the average at USD 2-8 per 1,000 views; finance is quoted at USD 15-30 CPM by vendors; Shorts USD
0.04-0.40 per 1,000 (2026) [stat, vendor, inconsistent]. No solid true-crime RPM found.

**What makes them work.** Original research and a clear narrative arc, strong first 30 seconds, visuals that match the sentence being spoken,
consistent series identity. After 2025-2026 enforcement, "own script, own angle" is the difference between a monetised documentary channel
and a demonetised one [observed, 2026, several guides and press].

**Workflow and pain.** Script (often LLM-assisted), voice (ElevenLabs or a human), visuals (stock footage, AI images, simple motion), edit in
CapCut/Premiere/DaVinci, thumbnail, upload. Vendors claim AI voice cuts production from 5-8 h to under 1 h per video (2026) [observed, vendor].
Independent time data: 70% of creators with 100k+ subscribers spend 6+ hours per video (Grapevine survey, 1,861 creators, older) [stat]; forum
consensus about 3-4 h editing for a 10-min video [observed]. Pains: matching visuals to narration, generic look, cost of credits, and now
monetisation risk.

**Tools and spend.** InVideo AI, Pictory, Fliki, Faceless.video, revid.ai, CapCut, ElevenLabs, Storyblocks, Canva. Stack cost quoted at USD
30-150 per month (2026) [observed, vendor]. Complaints: output "looks exactly like every other AI faceless channel" without manual work
(review of Faceless.video, 2026) [observed]; InVideo Trustpilot reviews cite credits, value and support (2025) [observed]; Product Hunt notes
on Pictory say AI scene choice and rendering need work [observed]; Capterra ratings are high (InVideo 92% positive of 413, Fliki 4.7, Pictory
4.8) while Pictory Trustpilot is 3.6 from 527 [stat, 2026].

**Editing they accept.** They want a first draft in minutes but expect to replace scenes, fix pacing and check facts; reviewers describe these
tools as "first draft" makers (2025) [observed]. Zero-touch daily upload is exactly the pattern platforms now punish.

**Fit.** STRONG on format (narrated 16:9 up to 12 min, charts, maps, text scenes, whiteboard look for explainers/finance/science/history).
CAUTION on business model: the tool must not be sold as an "automation channel" machine. True crime and real-event history need real archive
images; stock footage alone reads as generic. Top-10 lists about named products/films need specific imagery the stock library may not have.

Sources: https://www.kapwing.com/blog/ai-slop-report-the-global-rise-of-low-quality-ai-videos/ ; https://www.descript.com/blog/article/how-long-should-a-youtube-video-be ;
https://air.io/en/audience-growth/ideal-youtube-video-length-by-niche-data-from-18000-channels ; https://sociavault.com/blog/how-long-should-a-youtube-video-be ;
https://fliki.ai/blog/best-faceless-youtube-niches (vendor) ; https://kineclip.com/blog/youtube-rpm-by-niche-faceless/ (vendor) ;
https://fluxnote.io/guides/faceless-video-review (vendor) ; https://www.trustpilot.com/review/invideo.io ; https://www.capterra.com/compare/180680-229347/InVideo-vs-Pictory ;
https://www.producthunt.com/products/pictory ; https://martech.org/what-it-takes-to-become-a-youtube-star-time ; https://www.tastyedits.com/how-much-time-does-video-editing-really-take-how-creators-save-time/ ;
https://www.storyblocks.com/resources/blog/faceless-youtube-channel ; policy sources in section 0.

---------------------------------------------------------------------------------------------------------------------------------------------

## 2. YouTube educators and tutorial makers

**Who.** Teachers, subject experts, students, hobby experts; from solo to small studios (Kurzgesagt, Veritasium, Simple History, CrashCourse,
Khan Academy at the top). YouTube says "billions" use it to learn (2025) [stat, company, vague]. No reliable count of educator channels found.

**Videos.** Concept explainers 5-15 min, 16:9; animated or whiteboard explainers; screen-recorded software tutorials; exam revision; Shorts
with one fact or one worked step. Evergreen: educational videos "age better than almost any other YouTube content" (AIR, 2025) [observed, vendor].
Reported to be the faceless category that survives enforcement best (2026) [observed].

**Workflow and pain.** Script and research are the real work; animation is the bottleneck (expensive, slow); screen recording needs Camtasia,
Loom, OBS, Descript. Translation is growing: creators using multi-language audio got over 25% of watch time from non-primary languages on
average (YouTube, Sep 2025) [stat, company]; auto-dubbing covers 27 languages (2025-2026) [observed].

**Tools.** Camtasia, Descript, Canva, PowerPoint/Keynote export, VideoScribe/Doodly (whiteboard), After Effects, CapCut.

**Editing accepted.** High care for accuracy; they will edit text, numbers and diagrams. They accept simple visuals if the explanation is clear.

**Fit.** STRONG for concept explainers, whiteboard-style lessons, slide-deck-to-video, charts and maps. NOT a fit for software tutorials
(needs screen capture) or hands-on demonstrations (needs camera footage), unless the user uploads those clips.

Sources: https://blog.youtube/news-and-events/youtube-empowering-learning-tools/ ; https://air.io/en/youtube-hacks/the-most-watched-educational-youtube-channels-and-what-makes-them-successful ;
https://blog.youtube/news-and-events/multi-language-audio/ ; https://techcrunch.com/2025/09/10/youtubes-multi-language-audio-feature-for-dubbing-videos-rolls-out-to-all-creators/ ;
https://thenextweb.com/news/youtube-ai-slop-crackdown-faceless-creators-collateral-damage

---------------------------------------------------------------------------------------------------------------------------------------------

## 3. Short-form creators: TikTok, Reels, Shorts (facts, storytime, news recaps, quotes/motivation, photo carousels, slideshow + voice-over)

**Who.** The largest group by far, mostly solo, phone-first, unpaid or lightly paid. Shorts average 200 billion daily views (YouTube, Jun 2025)
[stat, company]. 37% of US adults use TikTok (Pew, 2025) [stat]; 52% of US adult TikTok users have ever posted a video, 40% publicly, and the
top 25% of posters produce 98% of public videos (Pew, survey Aug 2023) [stat]. Patreon 2025: 35.4% of surveyed creators full-time, 43.4%
part-time, 21.2% hobby [stat]. Linktree: 46% of full-time creators earn under USD 1,000 a year [stat, older].

**Videos and frequency.**
* Frequency: Buffer, 11.4 million TikTok posts from 150,000+ accounts: versus 1 post a week, 2-5 a week gives +17% views per post, 6-10 gives
  +29%, 11+ gives +34%; median views stay near 500; best gain per extra post is at 2-5 a week (2025 data) [stat]. Popular TikTok creators post
  several times a week, the least popular about once (Pew, Feb 2025) [stat]. Cross-platform average rose from 2.74 to 3.34 posts a week
  2024-2025 while reach per post fell 31%; Reels average 1.88 a week (NetInfluencer, 2025) [stat, method not checked].
* Length: Shorts allow up to 3 min; average Short is about 33 s and most viral ones 25-35 s (Piktochart, 2026) [stat, secondary]; retention
  highest at 15-30 s (Opus, 2025) [stat, vendor]. Reels: Buffer's 2.7 million Reels show 90 s-3 min gets the most reach (2025-2026) [stat],
  while general guides still advise 15-30 s [observed]. TikTok pays only for 60 s+ (see section 0).
* Aspect: 9:16 everywhere; 4:5 or 3:4 for Instagram feed/carousels.
* Formats named: "3 facts about X", storytime over b-roll, Reddit-story with gameplay background, quote/stoic clips with text on screen,
  "day in photos" slideshows with voice-over, news-in-60-seconds.
* Carousel versus video: evidence conflicts. Fanpage Karma, about 700,000 posts Jan-May 2025: TikTok carousels about 81% higher engagement,
  reach +3% [stat]. Buffer 45 million posts (2026): TikTok video median engagement 3.39%, 77% above carousels/photos [stat]. Metricool 2026:
  video gets 5x views of images [stat].

**What makes them succeed.** Hook in the first seconds (65% of people who watch 3 s watch at least 10 s; Facebook research, old) [stat];
burned-in captions (most viewing is muted: 69-92% depending on study, all older; caption lift 5-12% view time in controlled tests) [stat, old];
fast cuts, one idea per video, trending audio (which an outside tool cannot supply).

**Workflow and pain.** Shoot or collect, edit in CapCut/Edits/in-app, add captions and sound. About an hour of editing per short (vendor
estimate) [observed]. Pain is volume and idea fatigue: creative fatigue cited by 40% of creators, heavy workload by 31% (Billion Dollar Boy,
Jul 2025) [stat]. Adobe Express (384 US video creators, Dec 2025): 71% have used AI video tools, 41% weekly; 56% save 30+ min per video; AI
used for editing 58%, effects 42%, thumbnails 37%, music 37%, voice-over 36%; 79% had no AI policy problem; 31% said viewers noticed AI and
did not mind, 2% saw a negative reaction [stat, vendor survey].

**Tools.** CapCut (300+ million monthly users in 2024 [stat]; US downloads fell 22% as Instagram's Edits app arrived, 2025 [stat]), Edits,
Canva, InShot, Captions, revid.ai, Crayo, Opus Clip. Mostly free or USD 8-25 a month.

**Editing accepted.** Low. They want post-ready output from the phone and will change a caption or a clip, not rebuild a timeline.

**Fit.** STRONG for facts, explainer shorts, news recaps, photo-slideshow-with-voice-over, quote/motivation (format fit) at 15-60 s 9:16 with
captions. WEAK for trend/audio-led, face-led, lip-sync, comedy and reaction content. Risk: quote/motivation and Reddit-story formats are the
most named demonetisation targets (2026) [observed]; do not market those use cases. Note that TikTok Photo Mode posts earn nothing in Creator
Rewards, so "photos turned into a 60 s+ narrated video" is a real advantage [inference from the programme rules].

Sources: https://www.tubefilter.com/2025/06/18/youtube-shorts-200-billion-daily-views-google-veo-3-ai-neal-mohan/ ; https://www.pewresearch.org/internet/2024/02/22/how-u-s-adults-use-tiktok ;
https://www.pewresearch.org/short-reads/2025/02/06/what-we-know-about-tiktok-content-creators/ ; https://buffer.com/resources/how-often-should-you-post-on-tiktok/ ;
https://www.netinfluencer.com/?p=41465 ; https://piktochart.com/blog/how-long-youtube-shorts/ ; https://opus.pro/blog/ideal-youtube-shorts-length-format-retention ;
https://buffer.com/resources/instagram-reels-length ; https://www.fanpagekarma.com/insights/carousel-vs-video-performance-tiktok-instagram/ ;
https://buffer.com/resources/data-best-content-format-social-media/ ; https://metricool.com/tiktok-study/ ; https://www.3playmedia.com/blog/studies-find-captions-improve-engagement ;
https://www.adobe.com/express/learn/blog/ai-video-tools ; https://www.agilitypr.com/pr-agency-news/burnout-emerges-as-a-barrier-to-growth-in-the-creator-economy-with-half-of-creators-suffering/ ;
https://www.scmp.com/tech/big-tech/article/3275336/bytedances-capcut-doubao-top-global-ai-app-downloads-outpacing-chatgpt-report ;
https://appfigures.com/resources/insights/20251017 ; https://www.vice.com/en/article/reddit-stories-tiktok/ ; https://www.subsub.io/blog/inauthentic-content-why-so-many-creators-are-getting-demonetized

---------------------------------------------------------------------------------------------------------------------------------------------

## 4. Commentary, news-recap and trend channels

**Who.** Independent "news influencers" and recap channels, usually one person. 21% of US adults regularly get news from news influencers,
38% of under-30s (Pew, 2025) [stat]; 77% of news influencers have no news-organisation background (Pew, 2024) [stat]. Reuters Institute 2025:
creators often get more attention than news brands on social/video networks; biggest effect in the US, Brazil, Mexico, Indonesia, Philippines,
Thailand [stat/observed]. Social media overtook TV as the top US news source (2025) [stat].

**Videos.** Daily or several-a-week 60-180 s vertical recaps; weekly 8-15 min "what happened" videos; trend explainers. Speed matters more
than polish: the value is being early and having an opinion.

**Workflow and pain.** Read sources, write a script, record voice or face, find clips and screenshots, caption, post within hours. Pain:
turnaround time and finding legal visuals for a story that happened today.

**Tools.** CapCut, Descript, Canva, screen capture, in-app editors.

**Editing accepted.** Minimal, but they need to insert specific screenshots, headlines and clips.

**Fit.** PARTIAL. Good for data-led recaps and explainers (charts, maps, text scenes: "the week in markets", "what the new law changes").
Weak for breaking news and pop-culture commentary, because stock footage cannot show today's event and reused clips need the creator's own
commentary to be monetisable (section 0). Commentary with the creator's own voice recording plus generated visuals would be the best version.
Accuracy risk: an AI script about current events may be out of date.

Sources: https://www.pewresearch.org/journalism/fact-sheet/news-influencers-fact-sheet/ ; https://reutersinstitute.politics.ox.ac.uk/digital-news-report/2025/overview-and-key-findings-2025-digital-news-report ;
https://reutersinstitute.politics.ox.ac.uk/news-creators-influencers/2025/mapping-news-creators-and-influencers-social-and-video-networks ;
https://www.niemanlab.org/2025/06/for-the-first-time-social-media-overtakes-tv-as-americans-top-news-source/

---------------------------------------------------------------------------------------------------------------------------------------------

## 5. Podcasters and audio creators

**Who.** Solo and two-person shows up to networks. YouTube is the most-used podcast service for 33% of US weekly listeners (Edison Infinite
Dial 2025) [stat]; half of US consumers have watched a video podcast, 37% monthly (Edison, 2025) [stat]. 71% of active podcast creators now
include video (Sounds Profitable, The Creators 2025) [stat]; 51% record some video and 63% of those say it grew the audience (RSS.com, 195
podcasters, 2025) [stat, small].

**Videos.** Full video episode (camera), 30-90 s vertical clips, audiograms (waveform plus captions), quote cards. Clips drive discovery:
84% of clip viewers say clips at least sometimes make them regular listeners (Sounds Profitable Podcast Atlas, 5,000+ US consumers, 2024-2025)
[stat]; 75% discover shows through social clips (Edison/SXM, 2025) [stat].

**Workflow and pain.** Record in Riverside/Zencastr/Squadcast, edit in Descript, clip with Opus Clip or Riverside Magic Clips, audiograms in
Headliner. Pain: audio-only shows have nothing to show on YouTube and Shorts. AI use: transcripts 35%, show notes 33% (RSS.com 2025) [stat].
No reliable tool market-share figures found.

**Editing accepted.** They want automatic clips; they correct captions and pick moments.

**Fit.** WEAK for the core job. Their need starts from existing audio (transcribe, pick moments, show the waveform or the speakers); a
text-first tool that writes and voices its own script does not clip an episode. POSSIBLE niche: audio-only shows that want an illustrated
trailer, an episode summary video, or (if the tool accepts the creator's own recording as narration) pictures over their own audio.

Sources: https://podnews.net/press-release/edison-research-infinite-dial-2025 ; https://www.tubefilter.com/2025/08/11/youtube-podcast-connected-tv-listener-stats/ ;
https://podnews.net/press-release/creators-2025-sounds-profitable ; https://rss.com/blog/podcaster-insights-survey/ ; https://podnews.net/press-release/podcast-atlas ;
https://www.edisonresearch.com/new-podcast-consumers-actively-engage-with-video-content/ ; https://colemaninsights.com/wp-content/uploads/2025/04/The-State-of-Video-Podcasting-2025-Slide-Deck.pdf22.pdf

---------------------------------------------------------------------------------------------------------------------------------------------

## 6. Course creators, coaches and consultants (LinkedIn, Instagram)

**Who.** Solo experts selling courses, coaching, consulting; time-poor, not editors, revenue comes from the offer, not from views. Kajabi's
2025 survey (1,717 creators): "entrepreneurial" creators earn about 25% more than social-first ones [stat, vendor]. Latin America: Hotmart
says 74% of growing producers have under 50,000 followers (2026) [stat, vendor]. No reliable count of the segment found.

**Videos.** 30-90 s vertical tips, frameworks, myth-busting, client-story posts; course lessons from slides (5-15 min, 16:9); webinar promos;
LinkedIn carousels turned into video. LinkedIn video uploads grew 34% year on year and video viewing 36% (LinkedIn/Microsoft, FY2025) [stat];
video creation growing at twice the rate of other formats (LinkedIn, 2025) [stat]. But for personal profiles, carousels beat video on
engagement: LinkedIn PDF carousels median 21.77% engagement, 196% above video (Buffer, 2026) [stat]; AuthoredUp (3 million+ posts, Mar 2025
to Feb 2026) says video works best alongside text and carousels, and most LinkedIn video is watched muted [stat/observed]. Length advice:
30-90 s (agency guides, 2026) [observed, weak].

**Workflow and pain.** They have the knowledge and the slide decks, not the editing skill. Talking-head filming is the default advice;
many dislike being on camera or have no time. Weekly AI video tool use is highest among LinkedIn video creators: 58% (Adobe Express, Dec 2025)
[stat, small subgroup].

**Tools.** Canva, CapCut, Descript, Loom, Opus Clip, HeyGen/Synthesia avatars, Kajabi/Teachable hosting. Typical spend USD 15-60 a month per tool.

**Editing accepted.** They care about brand (colours, logo, their wording) and will tweak text; they do not want a timeline.

**Fit.** STRONG for slide-deck-to-lesson, tip/framework explainers, whiteboard-style teaching, promos; 9:16, 1:1 and 4:5 for LinkedIn and
Instagram. LIMIT: personal brand needs the person's face and voice; a generic narrator weakens trust. Their own voice recording or own
clips mixed in would close most of that gap.

Sources: https://techcrunch.com/2025/02/04/linkedin-amps-up-vertical-video-tools-as-uploads-jump-36 ; https://digiday.com/media/linkedins-video-push-appears-to-be-working-in-2025/ ;
https://buffer.com/resources/data-best-content-format-social-media/ ; https://authoredup.com/blog/linkedin-video-posts ; https://kajabi.com/state-of-creator-commerce-25 ;
https://www.netinfluencer.com/creator-commerce-rises-as-platform-dependency-declines-kajabi-report-shows/ ; https://dplnews.com/74-productores-crecen-tienen-50k-seguidores-hotmart/ ;
https://www.adobe.com/express/learn/blog/ai-video-tools

---------------------------------------------------------------------------------------------------------------------------------------------

## 7. Newsletter and blog writers turning articles into video

**Who.** Writers on Substack, beehiiv, Ghost, Medium, WordPress; strong at text, weak at video. Among Substack's 250 top-earning writers the
share publishing audio or video went from "over half" (Apr 2024) to 82% (Feb 2025) [stat, company]; posts with embedded video reached about
6% of all posts in Mar 2025, an all-time high, +135% year on year from a low base [stat]. Substack claims audio/video users grew revenue 50%
faster [stat, company, disputed]. Effect on small writers varies widely (Digiday, 2025) [observed].

**Videos.** 60-90 s summary of the article for Shorts/Reels/LinkedIn; 3-8 min narrated version for YouTube; teaser for the next issue.

**Workflow and pain.** Paste the article or URL into Pictory or Lumen5, get scenes with stock footage and captions, fix scenes. Pain: time,
generic visuals, no vertical/story size in some tools (a Lumen5 tutorial notes no story-sized output) [observed].

**Tools.** Pictory (article-to-video; one reviewer: "the only tool that turned my blog and script into a finished video with voiceover and
captions"), Lumen5, InVideo, Descript, Canva [observed, 2025-2026].

**Editing accepted.** Low to medium; they will correct wording because the words are their product.

**Fit.** STRONG. The input they already have is exactly what a text-to-video tool takes; charts and text scenes suit analysis pieces; their
script is original, which also keeps them clear of the "inauthentic" rule. Missing piece to check: paste-a-URL or paste-full-article input.

Sources: https://digiday.com/media/substacks-video-push-sees-modest-bump-but-a-long-road-remains-to-win-over-creators/ ; https://techcrunch.com/2025/02/20/substack-now-lets-creators-monetize-videos-and-post-them-directly-from-its-app ;
https://descript.com/blog/article/best-article-to-video-tools ; https://pictory.ai/blog/pictory-vs-lumen5-2026-best-ai-video-generator-for-blog-to-video-content (vendor) ;
https://www.beehiiv.com/blog/repurpose-newsletter-content-for-social-media-success

---------------------------------------------------------------------------------------------------------------------------------------------

## 8. Hobbyists and personal-life video makers (travel, family events, weddings, birthdays, school projects, tributes, annual recaps)

**Who.** Private people making a handful of videos a year, each one emotionally important and often on a deadline (a funeral in three days,
a birthday on Saturday). No reliable figure found for how many consumers make photo videos. CapCut's 2025 review says use was "not limited to
professional creators" and "billions of projects" were made [observed, company].

**Videos.**
* Memorial/tribute: 3-8 min, 16:9 for a room screen. Guides: 20-30 photos for 3 min, 35-45 for 5 min, 50-60 for 8 min; 3-5 s per photo;
  a UK provider's typical is 4 min from 50 photos; tributes at services run 5-15 min [observed, 2025-2026]. DIY takes 1-3 h [observed].
  Paid alternative: UK crematoria charge about GBP 40-85 for a 25-photo slideshow [stat, price lists].
* Wedding, anniversary, birthday, retirement: 3-6 min photo story with music; no reliable length data found.
* Travel recap: 30-90 s vertical for Reels/TikTok or 3-5 min for family.
* Annual recap: phones make these automatically (Google Photos, Apple Memories); no usage figures found.
* School projects: Canva for Education is free for K-12 and has AI voice, captions and video tools [observed, company]. No statistics found.

**What "succeeds".** Photos shown whole (no cropped faces), right order, names and dates correct, music that fits, a few spoken or written
lines that are personal. Nobody judges the hook or retention.

**Workflow and pain.** Collect and scan photos, order them, pick music, time to the song. Pain: time, music licensing for public showing,
aspect mix of old photos, writing the words.

**Tools.** Animoto, Smilebox, Canva, CapCut templates, iMovie, Google Photos, Movavi, FlexClip, VEED, Tribute.co (collects video messages),
funeral-home services, Fiverr freelancers [observed].

**Editing accepted.** They need control over photo order and captions, and nothing else. Stock footage is unwanted here; an AI voice may feel
wrong for a memorial, so music-only or the family's own recorded voice matters.

**Fit.** STRONG where the tool takes the user's own photos and clips and writes the narration or captions from a short description
(up to 12 min covers every case above). Low frequency means pay-per-video, not subscription, fits this group [inference]. School projects fit
the explainer format well, but an 18+ account rule would exclude pupils themselves (parents and teachers only).

Sources: https://animoto.com/k/memorial-video ; https://blog.tribute.co/how-to-make-a-funeral-video/ ; https://blog.partingstone.com/how-to-make-a-slideshow-for-a-funeral/ ;
https://www.funeralprints.com/t/video-tribute-faq ; https://www.obitus.com/our-services/tributes ; https://www.capcut.com/resource/funeral-slideshow-makers ;
https://www.capcut.com/newsroom/revealing-the-creative-trends-on-capcut-in-2025 ; https://www.canva.com/design-school/resources/create-videos-for-the-classroom

---------------------------------------------------------------------------------------------------------------------------------------------

## 9. Kids' content creators and storytellers

**Who.** Parents, teachers, illustrators and many automation channels making bedtime stories, fairy tales, nursery rhymes, simple lessons.

**Videos.** 3-10 min animated or illustrated stories with narration, 16:9; episodes in a series with recurring characters; Shorts versions.

**Rules and risk (the highest of any segment).** "Made for kids" videos get no personalised ads, no comments, no notifications, no
memberships (YouTube help) [observed]; one 2026 article puts the revenue loss at about 80% [stat, unverified]. Low-quality kids' content has
been demonetisable since 2021. In Apr 2026 over 200 groups asked YouTube to ban AI content from YouTube Kids; Fairplay estimated top AI kids
channels earn over USD 4.25 million a year; a New York Times investigation found over 40% of Shorts recommended after preschool videos
contained AI content, and YouTube suspended the five cited channels from the Partner Programme [stat/observed, 2026]. YouTube's CEO named
cutting AI slop and improving kids' content as 2026 priorities [observed].

**Workflow and tools.** AI images/animation (Renderforest, Mootion, Clippie, general image models), often with the creator's own recorded
narration; consistency of characters across episodes is the craft problem [observed, vendor guides].

**Editing accepted.** Storytellers want full control of words and pictures.

**Fit.** PARTIAL and sensitive. A cartoon-character look with narration can make a story video, but recurring characters must stay
consistent across episodes, and this is the segment where platforms and the press are harshest on AI output. Private use (a story for one's
own child, a class) is a safer use than a monetised kids' channel. Not a segment to target in marketing at MVP.

Sources: https://support.google.com/youtube/answer/9528076 ; https://support.google.com/youtube/answer/9684541 ; https://fortune.com/2026/04/01/ai-slop-200-organizations-letter-youtube-google/ ;
https://www.tubefilter.com/2026/04/01/youtube-fairplay-kids-ai-open-letter/ ; https://digitaltrends.com/social-media/investigation-finds-youtube-is-serving-mindless-ai-slop-to-toddlers-and-preschoolers ;
https://www.techtimes.com/articles/320340/20260713/ai-kids-cartoon-gold-rush-has-hidden-tax-coppa-cuts-revenue-80.htm ; https://techcrunch.com/2021/10/25/youtube-warns-creators-it-will-start-to-demonetize-low-quality-kids-videos-next-month ;
https://www.renderforest.com/blog/how-to-create-fairytale-videos (vendor)

---------------------------------------------------------------------------------------------------------------------------------------------

## 10. Gaming and entertainment (fit check only)

* Needs are capture-based: long recordings, facecam, highlight detection, 60/120 fps, reframing to vertical; tools are OBS, Medal, Eklipse,
  CapCut, Filmora, Premiere (vendor pages, 2025) [observed]. No source states a share-of-content figure.
* [inference] NOT a fit: the product does not capture or cut gameplay, and comedy, reaction, vlog and music content depend on the creator's
  face, timing and trending audio. Only edge cases fit: game lore or history explainers, "top 10" lists, patch-note summaries, which are
  really segment 1.

Sources: https://www.capcut.com/create/ai-video-editing-tools-for-gaming-creators ; https://blog.eklipse.gg/tools/best-ai-game-highlight-tools-tsai.html

---------------------------------------------------------------------------------------------------------------------------------------------

## 11. Non-English creators (Spanish first; other European languages)

**Scale.** Spanish-speaking Latin America is an audience of over 400 million for YouTube (YouTube executive, 2025) [stat, company]. Latin
American creator economy: USD 10.8 billion in 2024, forecast about USD 98 billion by 2033 (Grand View Research via El Financiero, 2026)
[stat, forecast]; Hotmart reports influencer income up 40% in a year (2026) [stat, vendor, unverified]. Reuters Institute names Mexico and
Brazil among markets where news creators have "very significant impact" (2025) [observed].

**Money.** Ad rates are far lower than in English: AIR Media-Tech (3,000+ channels, 12 months to May 2026) gives CPM about USD 5.61 Spain,
USD 1.82 Mexico, USD 9.79 Germany; US Hispanic audiences above USD 14 [stat, vendor; other tables disagree, Spain USD 2.8-4.0]. So Spanish
creators depend more on volume, sponsors and selling their own products, and are more price-sensitive [inference].

**AI content already heavy.** Spain's trending list held 8 AI-slop channels with 20.22 million subscribers, the highest subscriber total of
any country in Kapwing's study (Nov 2025) [stat]. Spanish-language viewers already see a lot of low-grade AI video; quality and a natural
Spanish voice are the differentiator [inference].

**Language tools.** YouTube multi-language audio for all creators since Sep 2025 and auto-dubbing in 27 languages; dubbed tracks brought over
25% of watch time on average for channels that used them [stat, company]. A creator can publish in Spanish and reach English, or the
reverse. Complaints about weak non-English output exist for competitors (a Trustpilot review of InVideo: "Worst arabic content EVER", 2025)
[observed, single review].

**Other European languages.** German has the highest CPM in the AIR table; no reliable creator counts or tool-use data found for German,
French, Italian or Portuguese creators. TikTok Creator Rewards is reported open in Germany, France and Brazil; Spain and Mexico unconfirmed.

**Fit.** STRONG if Spanish script, voice and captions are native-quality (regional accents: Spain versus Mexico/neutral Latin American), with
lower price points. Same formats as segments 1, 2, 3, 6, 8.

Sources: https://worldscreen.com/?p=338847 ; https://www.elfinanciero.com.mx/opinion/colaborador-invitado/2026/06/01/la-economia-de-creadores-se-consolida-como-motor-economico-en-america-latina/ ;
https://www.que.es/2026/06/19/economia-creadores-latam-hotmart/ ; https://air.io/en/audience-growth/what-are-the-most-popular-languages-on-youtube ;
https://tubeanalytics.net/benchmarks/spain ; https://2btube.com/en/?p=16957 (gated report) ; https://www.kapwing.com/blog/ai-slop-report-the-global-rise-of-low-quality-ai-videos/ ;
https://blog.youtube/news-and-events/multi-language-audio/ ; https://www.flipflow.io/en/blog/20-years-of-youtube-spain/

---------------------------------------------------------------------------------------------------------------------------------------------

## Cross-segment numbers: frequency, length, aspect, "good enough"

| Question | Best evidence | Tag |
|---|---|---|
| Posts per week, short-form | 2-5 a week is the efficient range on TikTok; average creator about 3.3 posts a week across platforms | [stat 2025] Buffer; NetInfluencer |
| Posts per week, long-form | No reliable survey found; practice guides say 1-2 a week for faceless channels | gap |
| Short length | 15-35 s for retention; 60 s+ for TikTok pay; 90 s-3 min best reach on Reels | [stat 2025-2026] Opus, Piktochart, Buffer |
| Long length | 8+ min for mid-rolls; 10-20 min common target; typical 22 min in one sample | [stat 2025-2026] Descript, AIR, SociaVault |
| Aspect | 9:16 for Shorts/Reels/TikTok/LinkedIn feed; 16:9 for YouTube and rooms; 4:5 and 1:1 for feeds | [observed] |
| Time per video today | About 1 h per short; 3-4 h editing or 6+ h total per 10-min video | [observed/stat, weak] |
| AI use among creators | 86% use generative AI (Adobe, 16,000 creators, 2025); 71% of US video creators used AI video tools (Adobe Express, 2025); 63% of video marketers made video with AI (Wyzowl 2026) | [stat] |
| Viewer attitude | 83% have seen a video they suspected was AI; tells are robotic gestures, unnatural voice, flat emotion; 36% say an AI video lowers their view of a brand; about 78% trust videos with real people (Animoto, Sep 2025) | [stat, vendor] |

"Good enough" [inference from the above]: (1) the voice does not sound robotic; (2) each picture matches the sentence; (3) accurate burned-in
captions; (4) a hook in the first 2-3 s for shorts; (5) no factual errors; (6) the video does not look like the previous one from the same
channel. Polish beyond this matters less than speed for short-form, and matters more for long-form YouTube and for personal keepsakes.

Sources for the table: https://news.adobe.com/news/2025/10/adobe-max-2025-creators-survey ; https://wyzowl.com/video-marketing-statistics-2020 (State of Video Marketing 2026) ;
https://www.adweek.com/adweek-wire/83-of-consumers-can-spot-ai-videos-36-say-it-hurts-brand-trust-new-animoto-report/ ; others as listed in the segments.

---------------------------------------------------------------------------------------------------------------------------------------------

## Signals for a text-to-video product

1. **Originality is now the entry ticket, not a nice extra.** YouTube, Meta, Instagram and TikTok all moved in 2025-2026 against templated,
   mass-produced and re-read content, and faceless narrated video is the format under most suspicion. Product features that push variety
   (different structure, looks, music and pacing per video) and that start from the user's own idea, photos, clips, slides or voice are a
   compliance feature as much as a quality feature. "Automate a daily channel" is the wrong promise.
2. **Strongest matches** (same video, little editing): written-first people with something to say and no editing skill: newsletter and blog
   writers (7), course creators/coaches with decks (6), educators doing concept explainers (2), fact/explainer shorts (3), finance, science
   and history explainers with charts and maps (1), and personal photo stories (8).
3. **Weak or no match:** gaming and entertainment (10), trend/face/audio-led short-form (part of 3), podcast clipping (5), breaking-news and
   pop-culture commentary that needs today's footage (4), software tutorials (2), monetised kids' channels (9, high platform risk).
4. **Two length bands cover almost everything:** 20-60 s vertical with captions, and 8-12 min 16:9 narrated. The 60 s mark matters on TikTok
   (pay starts there, and Photo Mode earns nothing). The 8 min mark matters on YouTube (mid-roll ads). A 12 min ceiling covers tributes too.
5. **Visual relevance and voice are where current tools get complaints**: generic stock, scene mismatch, robotic voice, credit pricing. A tool
   that picks the right picture for each sentence and has a natural voice in English and Spanish has a real opening.
6. **Tell users the label rules in plain words.** Stock/own photos plus charts plus AI narrator: usually no YouTube label needed, and a label
   does not hurt monetisation anyway; on TikTok and Meta, label when anything looks or sounds realistically synthetic. Writing Content
   Credentials (C2PA) into exports would let platforms label automatically; whether that is wanted is a product decision.
7. **Spanish market:** big audience, low ad rates, heavy low-grade AI content already. Win on natural Spanish voice and lower price, and on
   use cases that earn outside ads (courses, coaching, local business, personal videos).
8. **Private users buy per occasion.** Tribute, wedding and birthday videos are rare, urgent and emotional; the user's own photos shown whole,
   music-only or own-voice options, and a one-off price fit better than a subscription.
9. **Own voice and own face remain the trust anchor.** Surveys and the 2026 enforcement both favour a real human presence. Accepting the
   creator's own recording as the narration (with pictures built around it) answers the biggest objection of coaches, commentators and
   podcasters.

## Gaps in the evidence

* No reliable count of faceless channels, educator channels, course creators, or consumers who make photo videos.
* No independent survey of long-form upload frequency; no dataset on weddings/birthdays/school-project videos.
* TikTok and Meta official help pages could not be opened; their rules here come from search snippets and secondary guides. TikTok Creator
  Rewards country list (Spain, Mexico) unconfirmed.
* Whether a generic AI narrator voice alone triggers Meta's "realistic-sounding audio" label, or YouTube's disclosure, is not stated by either.
* YouTube Partner Programme changes for Feb 2027 appeared in snippets only; verify.
* RPM/CPM figures and most "faceless" cost and time figures come from tool vendors and disagree with each other.
* Sound-off and caption statistics are old (2016-2019); no 2025-2026 study found.
* Reddit and forum threads were not reachable through search; user complaints come from Trustpilot, Capterra, Product Hunt and press quotes.
* No data on German, French, Italian or Portuguese creators' tools or volumes; kids' revenue loss figure (80%) unverified.
* Viewer-attitude surveys on AI video come from a video vendor (Animoto); no large independent study found.
