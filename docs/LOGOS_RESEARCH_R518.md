# Company logos in videos: research and recommendation (R518)

Date: 4 Dec 2026. Asked by the owner: a row of company logos (Amazon, Apple, Google, Microsoft, OpenAI, Anthropic) in explainer and news
videos, fetched fresh from each company, only when the user switches it on (default off), with a "your responsibility" message and an audit
record. Research only: USD 0, no code, no deploy, no paid call. Written by an agent, not a lawyer. Everything marked **counsel** needs a
UK solicitor (trade marks and copyright) before we ship real logos; customers are worldwide, so US and EU points matter too.

## 0. Short answer

* **Right in the proposal:** naming and showing the companies a video is about is normal editorial practice; default OFF; the user decides;
  a consent and audit record; a typeset name when anything fails; "the user is the publisher".
* **Wrong or risky in the proposal:**
  1. **"Fetch fresh from the company itself" is the riskiest source, not the safest.** Apple's website terms forbid any "robot, spider or other
     automatic device" to "access, acquire, copy" any content, and allow reproduction only with Apple's written consent. There is no official
     machine-readable logo endpoint for any of the six. Favicons and touch icons are small app icons, not the logo, and change without notice.
     Scraping company sites at render time breaks site terms and adds SSRF surface. Fresh does not reduce legal risk either: the video keeps the
     logo for ever, so every video is a frozen copy anyway.
  2. **The brand owners' own guidelines say no to logos, case by case.** Apple: "You may not use the Apple Logo ... [except] pursuant to an
     express written trademark license". Microsoft: "Don't use Microsoft's logos, icons, or designs, in any manner" and "Don't alter, animate,
     distort" them. Google: logo use only after a permission request is approved. Amazon (affiliate and ad guidance): the Amazon logo needs
     approval in all cases. Anthropic: marks only "as specifically permitted by us and only in materials we approve beforehand", no alterations.
     OpenAI: "Use the logo only when it directly relates to OpenAI services", exactly as provided. These guidelines do not override the law
     (news and commentary have their own defences), but they show what each owner will complain about, and **all six would object to
     their logo being animated** the way our renderer animates every picture.
  3. **The toggle does not move our own risk to the user.** If VideoMK finds, downloads and places the logo, VideoMK is arguably *using* the
     sign itself (EU: Louboutin v Amazon, C-148/21, 2022, about a platform that presents things as part of its own offer) and is at least a
     contributor. A consent click and an indemnity help (they evidence the choice and give us a contractual claim back), but they do not stop a
     brand owner suing or complaining to us, and an indemnity from a consumer is weak in the UK (Consumer Rights Act 2015 fairness test).
  4. **"Any YouTube video can show a small logo" is too broad.** It is broadly true for news and commentary that identifies the company and does
     not suggest a link. It is not true for an advert, a promo for the user's own product ("works with Apple, Google..."), a video that mocks or
     attacks the brand using its logo, or any altered logo. Many of our users make promos, not news. YouTube's trade mark policy removes videos on
     a confusion complaint and forwards it to the uploader; it lists no news exception.
* **Recommendation: PARK real logos; SHIP the typeset "company name chip" now (1 to 2 days, no legal question).** Revisit logos only after a
  one-hour counsel review, and then as an editorial-only feature behind the toggle with a **curated, reviewed list of official files** (not
  live scraping), monochrome or exact-colour, never animated or recoloured, with a refuse list.

## 1. The law, in plain words

### 1.1 Trade mark (the main issue)

* **UK** (Trade Marks Act 1994 s.11(2)(c), and EU Directive 2015/2436 Art. 14(1)(c), same wording): a mark owner cannot stop a third party
  using the mark "for the purpose of identifying or referring to goods or services as those of the proprietor", **provided** the use is "in
  accordance with honest practices in industrial or commercial matters" (Art. 14(2)). CJEU cases read honest practice as: no impression of a
  commercial connection, no unfair advantage from or harm to the mark's reputation, no discrediting or denigration, no presenting goods as
  imitations. Also: infringement needs use "in the course of trade"; a private person's non-commercial news commentary may not be use in trade
  at all, but a monetised channel or a business promo probably is (**counsel**).
  Sources: https://www.legislation.gov.uk/ukpga/1994/26/section/11 ;
  https://legislation.gov.uk/eudr/2015/2436/article/14 ; https://brandwrites.twobirds.com/post/102nqfm/how-grilles-and-giftcards-brought-some-clarity-to-referential-use-of-trade-mar ;
  https://cms.law/en/gbr/legal-updates/pre-branded-spare-parts-cjeu-has-its-say-in-audi-trade-mark-case
* **US** (Lanham Act): nominative fair use (New Kids on the Block, 9th Cir. 1992; Playboy v Welles 2002): (1) the company is not readily
  identifiable without the mark, (2) "only so much of the mark ... as is reasonably necessary", (3) nothing suggests sponsorship. Practitioners
  note the second factor is often read as **words yes, logos doubtful**: a stylised logo is more than is needed and more likely to suggest a link.
  Dilution law excludes news reporting and commentary (15 U.S.C. 1125(c)(3)), and the First Amendment protects editorial content, but since
  Jack Daniel's v VIP (2023) that protection weakens where the mark is used as a source identifier (from memory; **counsel**).
  Sources: https://en.wikipedia.org/wiki/Nominative_use ; https://law.justia.com/cases/federal/appellate-courts/F3/279/796/506072 ;
  https://www.dmlp.org/node/1542 ; https://www.fr.com/third-party-trademarks-fair-use-or-foul/
* **Limits, in every system:** implying endorsement or partnership (logo row next to the user's own brand or call to action is the classic
  case); use in an advert or comparative advert (UK CAP Code and Business Protection from Misleading Marketing Regulations add their own rules);
  altering, recolouring, animating or cropping the logo; putting it next to disparaging content (tarnishment); making it the most prominent
  thing on screen.

### 1.2 Copyright (separate from trade mark)

* A logo is also an artistic work. **US threshold is high**: plain text and simple shapes are not protected (Commons tags these "PD-textlogo").
  **UK threshold is much lower**: Wikimedia Commons warns that "the creativity needed for copyright protection in the UK ... is much lower".
  So: Microsoft's four squares or the Google "G" may be free of copyright in the US and protected in the UK; the Apple apple, the OpenAI blossom
  and the Anthropic mark are likely protected almost everywhere. Source: https://commons.wikimedia.org/wiki/Commons:Threshold_of_originality
* Defences: UK fair dealing for criticism, review, quotation and **reporting current events** (CDPA 1988 s.30; s.30(2) excludes photographs
  only, so a logo can qualify; needs "sufficient acknowledgement" in most cases), US fair use. An explainer that is not news may fall outside
  "current events" (**counsel**). https://www.legislation.gov.uk/ukpga/1988/48/section/30
* This is why our code refuses logos today: `engine/wiki_media.py` drops any public-domain file tagged `logo`, `textlogo`, `ineligible` or
  `trademark`, and any file with a `Restrictions` value; `engine/stock.py` rejects photos with "visible text, logos, watermarks or brand names";
  `docs/IMAGE_CATALOG.md` keeps the house rule "no recognisable people, no logos, no text". A "PD-textlogo" tag on Commons is a US copyright
  view only and says nothing about trade mark or UK copyright.

### 1.3 Who is responsible: the tool or the user

* The user is the publisher and the main target. But if our planner chooses the companies, our servers fetch the files and our renderer places
  and animates them, a court could see VideoMK as using the sign itself (Louboutin v Amazon, C-148/21: a platform that presents third-party
  content as part of its own offer can be a user of the mark) or as a contributor (US: contributory infringement needs knowledge and
  continued supply). The more automatic and "ours" the feature is ("VideoMK adds company logos"), the more it is our use.
  Sources: https://www.managingip.com/article/2bcah77qtiiqh5qil65ts/expert-analysis/local-insights/louboutin-v-amazon-direct-liability-of-online-platforms-for-third-party-trademark-infringement ;
  https://www.traverssmith.com/knowledge/knowledge-container/louboutin-v-amazon-direct-liability-for-online-platforms-where-third-parties-advertise-counterfeit-goods/
* What the toggle and the record genuinely do: show the user made an informed choice per video; support a notice-and-takedown answer ("the user
  chose this, here is the record, we have removed / blocked"); give a contractual warranty and indemnity (strong against business users, weak
  against consumers). What they do not do: make our own fetching and inserting lawful, or stop a complaint.
* **Terms would need** (new clause next to the brand kit clause 24 in `docs/LEGAL_DRAFT_2026-12-04.md`): third-party logos are shown only when
  you switch them on; use them only to identify the companies your video talks about, in news, commentary, education or review; not in adverts
  or promotion of your own products, not to suggest a connection, sponsorship or endorsement, not next to content that mocks or attacks the
  company; the marks belong to their owners; you are responsible for your published video and its compliance with the owners' rules and
  platform rules; we may refuse a mark, remove it on a complaint, or switch the feature off; we keep a record of your choice. A cautious lawyer
  would also want: editorial-only enforced by product (not only words), no alteration or animation, a takedown route, a refuse list honoured
  on request, a "trademarks belong to their owners" line in the video description, and a Terms version bump with re-acceptance (**counsel**).

## 2. Official sources, per company

| Company | Official brand page (read 4 Dec 2026) | What it says about third parties and logos | Machine-readable source? |
|---|---|---|---|
| Apple | https://www.apple.com/legal/intellectual-property/guidelinesfor3rdparties.html | "You may not use the Apple Logo or any other Apple-owned graphic symbol, logo, or icon" without an express written licence; no variations; word marks may be used in a referential phrase. No editorial clause. Site terms (https://www.apple.com/legal/internet-services/terms/site.html): no "robot, spider or other automatic device ... to access, acquire, copy" content; no reproduction without written consent | No. Favicon / apple-touch-icon only; automated fetching forbidden by site terms |
| Microsoft | https://www.microsoft.com/en-us/legal/intellectualproperty/trademarks | "Don't use Microsoft's logos, icons, or designs, in any manner" without an express licence; "Don't alter, animate, distort"; word marks fine in truthful references and "in the title of news articles, when truthful and not misleading" | No public API; press assets on news.microsoft.com under their own terms (not read) |
| Google | https://partnermarketinghub.withgoogle.com/brands/google/trademarks-and-terms/terms-and-conditions/ (about.google brand terms redirect here) | Logo use only "if Google approves your request"; permission request form; notice of ownership required; Google can withdraw | No |
| Amazon | https://affiliate-program.amazon.com/help/operating/amazonmarks/ ; https://advertising.amazon.com/resources/ad-policy/brand-usage | Logo not for publishers/influencers; stand-alone logo use needs approval; in ads "must be approved and reviewed in all cases". No press-use page found (the general trade mark help page returned 503) | No |
| OpenAI | https://openai.com/brand/ | "Use the logo only when it directly relates to OpenAI services"; "exactly as provided"; no modification; not more prominent than your own name; permission non-transferable and revocable. Download link on the page | Download link (manual), no API |
| Anthropic | https://www.anthropic.com/legal/trademark-guidelines ; newsroom press kit https://www.anthropic.com/news | "only as specifically permitted by us and only in materials we approve beforehand"; "No alterations ... color, font, proportion"; no implied endorsement; contact marketing@anthropic.com; press kit download | Press kit zip (manual), no API |

**Generic method for any company:** there is no standard. Options and verdict:

* `/favicon.ico`, `/apple-touch-icon.png`, `<link rel=icon>`, web app manifest icons: small (16 to 512 px), often a glyph, not the logo; fetching
  them automatically may break site terms (Apple explicitly); not "the logo". **Not suitable.**
* Press kit zip or brand page: the right human source, but URLs change, zips need manual choice of the right file and colour; usually "for
  editorial use" with conditions. **Suitable for a curated, human-reviewed list, not for render-time fetching.**
* Wikidata `logo image` (P154) pointing to Wikimedia Commons: stable and machine-readable, with licence metadata, but Commons only hosts files it
  considers free in the US (text logos as PD-textlogo); complex logos are on English Wikipedia as non-free fair-use files, which are not for
  reuse in a commercial product; Commons marks the trademark restriction separately. Also not "the company itself". https://www.wikidata.org/wiki/Property:P2910
  (sister property page) ; https://en.wikipedia.org/wiki/Wikipedia:Logos . **Usable for discovery; our code already refuses these by rule.**
* Commercial logo APIs:
  * **Brandfetch Logo API** (https://docs.brandfetch.com/logo-api/guidelines): free, no attribution, about 1,000,000 requests a month, but
    "logo links must be directly embedded", images "must be hotlinked rather than stored", and "Programmatic access to logo images is not
    permitted". A server-side render that downloads the file and burns it into a video is exactly what this forbids. Storing needs the
    Enterprise plan ("custom licensing terms, and self-hosted logos", price on request). **Not usable as is.**
  * **Logo.dev** (https://www.logo.dev/pricing ; https://www.logo.dev/docs/platform/attribution): free Community plan 500,000 requests a month,
    but commercial projects must show "Logos provided by Logo.dev"; Startup USD 50 a month (USD 400 a year), 1,000,000 requests, no attribution;
    Pro USD 180 a month. FAQ: "you can store anything the Logo.dev API returns, logo files included". Use inside generated videos is not
    mentioned (ask them). It licenses the file delivery, **not the trade mark**: the marks stay their owners'.
  * Clearbit's free logo API was retired into HubSpot (FAQ https://help.clearbit.com/hc/en-us/articles/6987867587607-Logo-API-I-FAQ, not read in full).
  None of these is the company itself; all are third-party copies.

## 3. Freshness and file hygiene (only if logos are ever built)

* Fresh at render time is the wrong target. Better: a curated list (domain, file, colour variant, source URL, licence note, brand rule, date
  checked, sha256) reviewed by a person, refreshed by a monthly job that re-downloads from the recorded official source (manually allowed
  sources only) and flags any hash change for review. The video embeds the logo permanently, which is normal for news footage of its date and
  is not a problem in itself; the delivery record says when it was taken.
* On any failure (not on the list, refused brand, fetch or check failed): typeset the company name in our neutral font. Never fall back to a
  generated or redrawn logo (that is an altered mark).
* Hygiene if any file is fetched: only allow-listed hosts, through `engine/netsafe` (the R475 strict pinned fetcher: no internal addresses,
  limited redirects, size cap); PNG or SVG only; SVG parsed and re-serialised with a strict allow-list (no `script`, no event handlers, no
  `foreignObject`, no external `href`, no entities), then rasterised at a fixed size; size cap about 1 MB; content hash stored.
* Rendering rules: no recolour except to the owner's official monochrome; no animation of the logo itself (fade the whole row in at most;
  Microsoft forbids animating); clear space around each; same height for all; never bigger than the subject; never on the closing card next to
  the user's own brand kit.

## 4. Opt-in design (for later; built only after counsel)

* **Where:** Create > Extras, per video, "Company logos" switch, OFF by default; available only when the plan is a news or explainer
  topic and the brief is not a promo (the planner already knows the format). An account default may remember "on", but the confirmation is
  shown again on the first video after any Terms version change.
* **Wording (EN):** "Show company logos? We add the official logos of the companies your video talks about, to identify them. The logos belong
  to their owners. You are choosing to use them and are responsible for how your video uses them: only to identify the companies, not to
  suggest they support you, and not in adverts. Some companies do not allow it; we show their name instead." Buttons: "Allow logos" / "Not now".
* **Wording (ES):** "¿Mostrar logotipos de empresas? Añadimos los logotipos oficiales de las empresas de las que habla tu video, para
  identificarlas. Los logotipos pertenecen a sus dueños. Eres tú quien decide usarlos y eres responsable de cómo los usa tu video: solo para
  identificar a las empresas, no para sugerir que te apoyan, y no en anuncios. Algunas empresas no lo permiten; en ese caso mostramos su
  nombre." Botones: "Permitir logotipos" / "Ahora no".
* **Audit record**, same pattern as the photo time-and-place consent (`docs/gdpr/01_RECORD_OF_PROCESSING.md` A4 and section on consent proof;
  `docs/gdpr/06_MARKETING_AND_CONSENT_RECORDS.md`): user id, time (UTC), wording version and language, Terms version, video id, then per logo:
  company, domain, source URL, file sha256, list entry date. Legal basis: legitimate interest / legal claims (not GDPR consent; this is a
  contractual choice, not personal-data consent). Retention: with the video, and 6 years after deletion for legal claims (limitation period;
  same proposal as the consent proof, **counsel** to confirm). Add a line to `docs/gdpr/03_RETENTION_SCHEDULE.md`.
* **Delivery record line:** "Logos shown: Amazon, Google, OpenAI, from their official brand files; Apple and Microsoft shown by name only. You
  allowed this on 4 Dec 2026. The marks belong to their owners." Add "Trademarks belong to their respective owners" to the suggested video
  description.
* **Refuse by rule (name only):** any brand whose guidelines forbid third-party logo use without a licence, today Apple, Microsoft, Google,
  Amazon (all four, by their own pages), plus any owner who asks us; OpenAI and Anthropic also require prior approval in their wording. Honest
  conclusion: **on today's guidelines, all six of the owner's example logos would end up as names.** A logos feature that cannot show the six
  logos the owner wants is the strongest argument to park it.

## 5. Cost, effort, risk

* **Typeset name chips (recommended now):** a "company row" visual that shows names in our font with neutral colour pills, from the
  entities the planner already extracts (`engine/query_rewrite.py`). About 1 to 2 engineering days with tests; USD 0 per video; no credit
  change (no paid path). No Terms change (word marks used to name a company are plainly allowed: Microsoft, Apple pages say so).
* **Real logos behind the toggle (later):** curated list and refresh job 2 days; fetch and SVG sanitising on netsafe 1 to 2 days; renderer
  rules 1 day; UI switch, wording, record and delivery line in web and both apps 2 to 3 days; Terms and Privacy text 0.5 day; tests 1 day.
  **About 8 to 10 days**, plus counsel (one review, order of GBP 300 to 1,000, estimate). Cost per video: under USD 0.001 with a curated
  list (S3 read); with Logo.dev Startup a fixed USD 50 a month (USD 0.05 a video at 1,000 videos a month), which under R358 is about a third
  of a credit and must be priced into the Extras price and reported in `backend/scripts/margin_report.py`; Brandfetch is not usable without
  an Enterprise contract.
* **Risks:** a brand complaint or takedown against us or the user (most likely outcome: a polite letter; damages unlikely for truthful editorial
  identification, but the cost of answering is real); YouTube strikes for users; app store review (Apple reviewers can reject apps that
  display Apple marks; showing the Apple logo inside our own app's previews is a separate risk, **check before any iOS release**); a promo
  video with competitor logos (comparative advertising); planner places a logo next to negative news (tarnishment).

## 6. Decisions for the owner

1. **Logos now or name chips now?** Recommendation: park real logos; build the typeset company-name row now (1 to 2 days, USD 0).
2. **If logos later, which source?** Recommendation: a curated, human-reviewed list of official press-kit files with a monthly hash check,
   not live fetching from company sites (Apple's terms forbid it) and not Brandfetch (forbids storing); Logo.dev only if a lawyer is happy
   and the USD 50 a month is priced in.
3. **Counsel review before any real logo ships?** Recommendation: yes, one short review of section 1 and the Terms clause, combined with the
   pending legal draft review (`docs/LEGAL_DRAFT_2026-12-04.md`) to save cost.

## Sources (all read or searched 4 Dec 2026)

* Apple trade mark guidelines: https://www.apple.com/legal/intellectual-property/guidelinesfor3rdparties.html
* Apple website terms: https://www.apple.com/legal/internet-services/terms/site.html
* Microsoft trade mark and brand guidelines: https://www.microsoft.com/en-us/legal/intellectualproperty/trademarks
* Google brand terms: https://partnermarketinghub.withgoogle.com/brands/google/trademarks-and-terms/terms-and-conditions/
* Amazon: https://affiliate-program.amazon.com/help/operating/amazonmarks/ ; https://advertising.amazon.com/resources/ad-policy/brand-usage ; https://developer.amazon.com/support/legal/tuabg
* OpenAI brand: https://openai.com/brand/
* Anthropic trade mark guidelines: https://www.anthropic.com/legal/trademark-guidelines ; newsroom https://www.anthropic.com/news
* YouTube trade mark policy: https://support.google.com/youtube/answer/6154218
* Brandfetch: https://docs.brandfetch.com/logo-api/guidelines ; https://docs.brandfetch.com/logo-api/overview ; https://brandfetch.com/terms (not read in full)
* Logo.dev: https://www.logo.dev/pricing ; https://www.logo.dev/docs/platform/attribution
* UK TMA 1994 s.11: https://www.legislation.gov.uk/ukpga/1994/26/section/11 ; Directive 2015/2436 Art. 14: https://legislation.gov.uk/eudr/2015/2436/article/14
* UK CDPA 1988 s.30: https://www.legislation.gov.uk/ukpga/1988/48/section/30
* Referential use commentary: https://brandwrites.twobirds.com/post/102nqfm/how-grilles-and-giftcards-brought-some-clarity-to-referential-use-of-trade-mar
* Louboutin v Amazon: https://www.managingip.com/article/2bcah77qtiiqh5qil65ts/expert-analysis/local-insights/louboutin-v-amazon-direct-liability-of-online-platforms-for-third-party-trademark-infringement ; https://www.traverssmith.com/knowledge/knowledge-container/louboutin-v-amazon-direct-liability-for-online-platforms-where-third-parties-advertise-counterfeit-goods/
* US nominative use: https://en.wikipedia.org/wiki/Nominative_use ; https://law.justia.com/cases/federal/appellate-courts/F3/279/796/506072 ; https://www.dmlp.org/node/1542 ; https://www.fr.com/third-party-trademarks-fair-use-or-foul/
* Copyright threshold: https://commons.wikimedia.org/wiki/Commons:Threshold_of_originality ; Wikipedia logos guideline https://en.wikipedia.org/wiki/Wikipedia:Logos

Not verified this session (from memory, check before relying): Jack Daniel's v VIP (US Supreme Court 2023) effect; the Clearbit retirement
details; press-kit terms of Microsoft, Amazon and Apple newsrooms; UK CAP Code comparative advertising rules.
