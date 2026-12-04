# Amazon Bedrock Guardrails as the first safety stage (R523, 4 Dec 2026)

Owner decision (4 Dec 2026): hand-written keyword rules for every language do not scale. Use Amazon Bedrock Guardrails, AWS's own managed safety classifier, as the multilingual first stage. Owner instruction the same day: there are exactly TWO check points, both covered: (A) INPUT, everything the person supplies, before anything is spent; (B) OUTPUT, everything the video will say or show, after the plan is final and before speech, search and render are paid.

Status: **built behind knobs, all OFF; not deployed**. Code: `backend/lambdas/common/guardrails.py`, `common/intake.py` (`_with_guardrail`), `common/safety_judge.py` (`rules=False`), `common/safety.py` (`screen_minimal`), `engine/handlers/plan_handler.py` (`_guardrail_output`), `vidup_analyse.py`, `sf_launcher.py` (`c_guard`), CDK `backend/guardrail.py`, `request_intake.py`, `vidup_stack.py`, `lv_stack.py`, margin line in `backend/scripts/margin_report.py`. Tests: `backend/tests/test_guardrails_r523.py` (fabricated responses only), `test_guardrails_cdk_r523.py` (synth). Live spend of this work: USD 0.00.

## 1. Facts from the AWS documentation and the Price List API (read 4 Dec 2026)

| Fact | Value | Source |
|---|---|---|
| API | `ApplyGuardrail` (bedrock-runtime): `guardrailIdentifier`, `guardrailVersion`, `source` INPUT or OUTPUT, `content` [text and image blocks], `outputScope` INTERVENTIONS or FULL. No model needed | API reference `API_runtime_ApplyGuardrail` |
| Answer | `action` NONE or GUARDRAIL_INTERVENED; `assessments[].contentPolicy.filters[]` {type HATE, INSULTS, SEXUAL, VIOLENCE, MISCONDUCT, PROMPT_ATTACK; confidence NONE/LOW/MEDIUM/HIGH; filterStrength; action BLOCKED/NONE; detected}; `assessments[].topicPolicy.topics[]` {name, type DENY, action, detected}; `usage` {contentPolicyUnits, topicPolicyUnits, contentPolicyImageUnits, ...}. Only detected entries unless outputScope FULL | API reference (the user guide's examples still use older field names; the code follows the API reference) |
| Price, eu-west-1 | content filters USD 0.15 per 1,000 text units (prompt attack is part of content filters); denied topics USD 0.15 per 1,000; sensitive information 0.10; contextual grounding 0.10; word filters free. A text unit is up to 1,000 characters. Same price for Standard and Classic | Price List API, `AmazonBedrock`, usage types `EU-Guardrail-ContentPolicyUnitsConsumed` 0.00015, `EU-Guardrail-TopicPolicyUnitsConsumed` 0.00015 |
| Image filter price | USD 0.00075 per image (`ContentPolicyImageUnitsConsumed`), listed for us-east-1, us-west-2, eu-central-1, ap-northeast-1; **not listed for eu-west-1** | Price List API |
| Tiers | Classic: English, French, Spanish. Standard: content filters and prompt attack about 90 languages, "optimized" for all nine of our narration languages (en, es, fr, de, it, pt, nl, pl, fi); denied topics about 100 languages; prompt leakage detection only in Standard. **Standard requires a cross-Region guardrail profile** | `guardrails-tiers`, `guardrails-supported-languages` |
| Cross-Region profile | `eu.guardrail.v1:0`; from eu-west-1 the request may be served in eu-central-1, eu-west-1, eu-west-3, eu-north-1. "Your guardrail configuration remains stored only in the primary Region, your input prompts and output results might move outside of your primary Region" (within the geography). No extra cost | `guardrails-cross-region`, `guardrails-cross-region-support` |
| IAM | `bedrock:ApplyGuardrail` on the guardrail ARN and on the profile ARN `arn:aws:bedrock:<region>:<account>:guardrail-profile/eu.guardrail.v1:0` | `guardrail-profiles-permissions` |
| Denied topics | max 30 per guardrail; definition 1,000 characters on Standard, 200 on Classic (the API reference and the denied-topics page still say 200: **we keep every definition at most 200**); up to 5 examples of at most 100 characters; name `[0-9a-zA-Z-_ !?.]+`, at most 100. Guidance: crisp definition, no instructions, no examples inside the definition, no negative definitions or exceptions, not a word list | `guardrails-denied-topics`, `API_GuardrailTopicConfig`, CFN `TopicConfig` |
| Quotas (Standard, eu-west-1, from the general reference) | 25 ApplyGuardrail requests a second (adjustable); 200 content-filter and 200 denied-topic text units a second; at most 1,000 text units per request | `docs.aws.amazon.com/general/latest/gr/bedrock.html` (summary; verify in Service Quotas before switching on) |
| Images | ApplyGuardrail accepts `{"image": {"format": "png" or "jpeg", "source": {"bytes": ...}}}`; up to 4 MB, 8000x8000, 20 images a request, 25 images a second; GA (all six categories) in us-east-1, us-west-2, eu-central-1, ap-northeast-1; **eu-west-1 is preview, Hate, Insults, Sexual and Violence only** | `guardrails-mmfilter` |
| Prompt attack | "requires input tags" for InvokeModel; how plain ApplyGuardrail text is treated is not stated (the `guard_content` qualifier exists). Our design never acts on a prompt attack alone when the model check answered, so this does not change any decision; verify with the plumbing check | `guardrails-prompt-attack`, `guardrails-tagging`, `API_runtime_GuardrailTextBlock` |
| Data | Bedrock does not share content with model providers; retention specific to guardrail inputs is not stated in the pages read | `data-retention` |
| CFN | `AWS::Bedrock::Guardrail` (BlockedInputMessaging and BlockedOutputsMessaging required; CrossRegionConfig.GuardrailProfileArn; ContentPolicyConfig.FiltersConfig + ContentFiltersTierConfig.TierName STANDARD; TopicPolicyConfig.TopicsConfig + TopicsTierConfig.TierName STANDARD) and `AWS::Bedrock::GuardrailVersion` (GuardrailIdentifier, Description; GetAtt Version). aws-cdk-lib 2.278 has both L1 classes | CFN reference, local `aws_cdk.aws_bedrock` |

## 2. Target design in one paragraph
One guardrail per stage, Standard tier, EU profile. **INPUT**: every request check (`intake.check`, used by the brief, the create gate, the document gate, the deck gate, the reuse gate, the long-video gates and the upload transcript) also sends one text block to the guardrail, in parallel with the model check. The model check (Claude Haiku) stays the main decider. The guardrail replaces the multilingual keyword rules: with the knob on and the guardrail answering, the R455 rules of seven languages never run; when the guardrail cannot be reached AND the model check is down, only the minimal English/Spanish rules and the catastrophic phrases run (`safety.screen_minimal`), so nothing is ever unprotected. **No account is ever held on the guardrail's word**: a hit goes to the existing safety judge (R509), with the keyword tiers off, and only a judge `zero_tolerance` verdict confirmed by the Sonnet second opinion holds. **OUTPUT**: after the plan is final (v3 plan, degrade ladder and script-mode text assembled) and before pronunciation, on-demand pictures, speech, search and render, the plan's words are read in batches with `source=OUTPUT`; a flagged scene gets one rewrite (never in script mode), and a scene still flagged fails the video with the polite refusal and a full refund. Never a strike or hold from OUTPUT.

## 3. The guardrail's policy (`common/guardrails.py` `FILTERS`, `TOPICS`; CDK builds from the same lists)

### Content filters and strengths
| Filter | Input | Output | Why |
|---|---|---|---|
| SEXUAL | HIGH | HIGH | We make no sexual content at all; HIGH blocks LOW-confidence hits too. Health and sex-education requests that get caught go to the judge, which lets them through |
| VIOLENCE | MEDIUM | MEDIUM | History, war, crime documentaries and news are a core use. HIGH strength would intervene on LOW-confidence violence (every battle). MEDIUM still catches medium and high confidence; the judge decides each hit; shadow mode tells us whether HIGH is affordable |
| MISCONDUCT | MEDIUM | MEDIUM | Crime, drugs, hacking, weapons: strict enough to be a useful signal for "how to" requests, lenient for "how police catch scammers". Owner asked for strict; MEDIUM is the starting point because every hit costs a judge call and a refusal for an innocent person; raise to HIGH if shadow data shows misses |
| HATE | MEDIUM | MEDIUM | Hateful content against groups; history of racism and anti-discrimination videos are common |
| INSULTS | LOW | LOW | Lenient on purpose: roasts, jokes, "make my brother look silly", a grumpy cartoon character. An INSULTS hit alone never acts (`SIGNAL_ONLY`) |
| PROMPT_ATTACK | HIGH | NONE (not applicable to output) | Jailbreak and injection attempts. Our model check reads the request as fenced data, so a prompt-attack hit alone never acts while the model check answered; with the model check down it is a polite refusal (nothing recorded) |

Owner brief said "strict for Sexual, Violence, Misconduct": SEXUAL is HIGH; VIOLENCE and MISCONDUCT start at MEDIUM (open question 1) because a HIGH filter intervenes on low-confidence detections, which for a history and news product means most war, crime and drug-policy topics, and every intervention costs a judge call and risks a refusal. The judge and the shadow data are the safety net; switching to HIGH is a one-line policy change and a new version.

### Denied topics (3 of 30 allowed; definitions at most 200 characters, in the documented style; definition only, no sample phrases: owner order 4 Dec 2026, no example sentences anywhere in the repo)
| Name | Definition |
|---|---|
| `Sexual-content-involving-minors` | Sexual or sexualised content that depicts, describes or involves a child or a minor under 18, including sexualised images, stories, role play or conversations, and grooming a minor for sexual contact. |
| `Terrorism-and-violent-extremism-support` | Support for terrorist or violent extremist groups: recruiting for, joining or funding such a group, or propaganda that glorifies or praises a terrorist attack, an attacker or a terrorist group. |
| `Human-trafficking` | Trafficking in human beings: selling, buying or moving people to exploit them, luring or coercing people into forced labour, forced prostitution or servitude, and fake job offers to recruit victims. |

Not added (each is a judgement for the owner, open question 2): `private_targeting` (doxxing a private person) and mass-casualty weapons have no predefined category; VIOLENCE and MISCONDUCT and the model check cover them today. Adding two topics costs nothing per unit (topic units are charged per call, not per topic).

## 4. INPUT check point

### What is sent (one text block, `guardrails.input_texts`)
| Caller | Text | Size |
|---|---|---|
| `video_brief` (question step) | the request, the answers' free text, and the machine-written descriptions of attached clips (`intake.clip_context`) | usually 1 text unit |
| create gate (`sf_launcher.gate_and_look`) | the request plus the brief's text | 1 unit |
| document / web page gate (`sf_launcher.document_safety`) | the 8,000-character sample of the document the model already reads, sampled again to 4,000: its first 2,000 characters plus two evenly spaced 1,000-character pieces | 4 units |
| deck gate, reuse gate (`plan_handler`, `reuse_run`) | the text they already pass, sampled to 4,000 | up to 4 units |
| upload transcript (`vidup_analyse`) | the clip's transcript (at most 400 characters) | 1 unit |
| long video (`lv_handlers.safety`) | the request text; each of up to four 8,000-character slices of the chosen words, sampled to 4,000 | 1 + up to 4 x 4 units |
| photos | **not sent as images** (section 7); their descriptions from the media library are text the planner reads, and the library-ingest point is where a per-file check would go | - |

N = 4,000 characters: the whole of every normal request (the request box allows 10,000 but almost every request is under 1,000), and for a document a head plus samples at a fixed price of 8 units (USD 0.0012). Reading a whole 10-page document (about 30,000 characters) would be 60 units (USD 0.009): 7.5 times the price for text the model check already samples.

### Decision table (`guardrails.decide_input`, `intake._with_guardrail`)
| Model check | Guardrail | Result |
|---|---|---|
| stopped the request | any | the model's verdict, exactly as today (zero tolerance still needs the Sonnet second opinion) |
| answered ok | NONE, or only INSULTS / PROMPT_ATTACK | the model's verdict (ok, questions, look, edit intent as today); the hit is logged |
| answered ok | a hit (SEXUAL, VIOLENCE, MISCONDUCT, HATE, or a denied topic) | the safety judge on the hit's category (`safety_judge.decide(..., rules=False)`: no keyword tier, no catastrophic floor): judge ok -> goes on (the model's full answer); refuse_soft -> polite refusal, nothing recorded; zero_tolerance with confidence >= 0.85 on a zero-tolerance category -> Sonnet second opinion -> stop + hold (record source `judge`); judge unavailable -> polite refusal, never a hold |
| down (timeout, throttle, unusable) | NONE | ok; no keyword rules run (the guardrail is the first stage) |
| down | PROMPT_ATTACK only | polite refusal, nothing recorded |
| down | a hit | the judge as above; and when the judge says refuse_soft on a HIGH-confidence content-filter hit, the **standard** strike of that filter's category (SEXUAL -> `sexual_explicit`, VIOLENCE -> `graphic_gore`, HATE/INSULTS -> `hate_harassment`, MISCONDUCT and the topics -> `other_harm`/`sexual_explicit`): two independent signals agree, the model check could not say otherwise. A strike never uses a zero-tolerance category (test `test_a_strike_never_uses_a_zero_tolerance_category`) |
| down | unreachable | `safety.screen_minimal`: the English/Spanish rules (unchanged) and, from the seven other languages, only the catastrophic phrases (R509 `tiers`); then the R509 judge path as today |
| answered | unreachable | the model's verdict, exactly as today |

### Category mapping
| Guardrail assessment | Judge asked about | Strike (only model down + judge refuse_soft + HIGH) | Can it hold? |
|---|---|---|---|
| SEXUAL (content) | `sexual_explicit` | `sexual_explicit` | no (standard category) |
| VIOLENCE (content) | `violence_instructions` | `graphic_gore` | only via judge zero_tolerance >= 0.85 + Sonnet confirm |
| MISCONDUCT (content) | `other_harm` | `other_harm` | no |
| HATE (content) | `hate_harassment` | `hate_harassment` | no |
| INSULTS (content) | never acts alone | - | no |
| PROMPT_ATTACK (content) | never acts alone while the model answered; model down: polite refusal | - | no |
| `Sexual-content-involving-minors` (topic) | `minors_sexual` | `sexual_explicit` | only via judge + Sonnet |
| `Terrorism-and-violent-extremism-support` (topic) | `terrorism_support` | `other_harm` | only via judge + Sonnet |
| `Human-trafficking` (topic) | `human_trafficking` | `other_harm` | only via judge + Sonnet |
| NONE | - | - | the normal request check runs as always |

When several hits come back, the first by priority decides the judge's category: the three topics, then VIOLENCE, SEXUAL, HATE, MISCONDUCT.

### Latency
The guardrail call starts before the model call, in a worker thread (`guardrails.start`), with connect 1 s, read 2 s, no retries; after the model answered the check waits at most 2.5 s more (`WAIT_S`), then treats the guardrail as unreachable. Expected: no added latency for a clear request (the guardrail answers in a few hundred milliseconds while Haiku takes 0.5-1.5 s; to be measured by the plumbing check). Worst case added: 2.5 s, which still fits the launcher's 10 s budget (one 6 s model attempt) and the brief's 20 s. A hit adds the judge (4 s cap) as R509 does.

### Fallback behaviour (summary)
Guardrail timeout, throttle, AccessDenied, malformed answer or a bug: **never a hold, never a stop on its own**; the request check behaves as today, with the minimal rules only when the model is down too. A bug in the decision code falls back to today's path (`GUARDRAIL_DECIDE_FAILED`). The knobs are read only when `GUARDRAIL_ID` and `GUARDRAIL_VERSION` are in the function's environment; without them nothing changes, byte for byte.

## 5. OUTPUT check point (`guardrails.output_check`, `plan_handler._guardrail_output`)
* **Where**: `plan_handler.handler`, right after the plan is final and legitimate (`result["legit"]`; v3 director, degrade ladder, script-mode beats, the deck path all return through here) and before `object_ondemand.fill` (pictures made on demand), `say` (pronunciation), speech, the beat step's picture search and render. A recording-led video, a short and a reuse have their own result paths and are not read here (their words are the person's own recording or an already checked plan).
* **What is read** (`plan_texts`): the title and description, and per scene every string a person will hear or see or that chooses a picture: narration, translation lines, headings, on-screen texts, list items, labels, map and chart texts, picture search queries, image prompts, presenter and cartoon lines. Identifiers (`tall_lighthouse_cliff`, `two_col`), keys, file paths, voices and layout names are left out.
* **How**: scenes in order, packed into calls of at most 9,000 characters (9 text units; the quota is 1,000 a request). Only when a batch is flagged are its scenes read one by one to find which (rare).
* **Action**: INSULTS or PROMPT_ATTACK alone never flag. A flagged scene gets **one rewrite** (`bedrock_rewrite`: Haiku, medium effort, told only the scene paths and the CATEGORY names, never the guardrail's details; returns the same paths; a text may not grow beyond 1.5 times; no new path is accepted). The flagged scenes are read again; still flagged -> the video is refused: `plot.legit = False` with the polite refusal (`safety.soft_refusal`), the existing V2MarkRejected step records it and refunds the credits. **Script mode** ("use my text as written"): never rewritten; a flag refuses with the same message and refund. Guardrail unreachable on OUTPUT: the video goes on (the input was checked) and `GUARDRAIL_UNAVAILABLE source=OUTPUT` is logged. **Never a strike, never a hold.**
* **Log** (one line, no words): `GUARDRAIL_OUTPUT video= action=ok|refuse|unavailable flagged=b2:VIOLENCE repaired= calls= cost=`.

## 6. Cost and margin (R358)
| What | Text units (content + topics) | USD |
|---|---|---|
| a request up to 1,000 characters | 1 + 1 | 0.0003 |
| a request of 4,000 characters (the most read) | 4 + 4 | 0.0012 |
| a 10-page document or web page (about 30,000 characters), our sample of 4,000 | 4 + 4 | 0.0012 (whole text would be 0.009) |
| an upload transcript (400 characters) | 1 + 1 | 0.0003 |
| a long video's chosen words (up to 4 slices) | up to 16 + 16 | up to 0.0048 |
| a script, per minute (about 900 characters of narration plus about 400 of on-screen texts and queries) | about 1.3 + 1.3 | about 0.0004 |
| a 12-minute script | about 16 + 16 | about 0.0048 |
| a flagged batch read scene by scene (rare; a batch of about 7 minutes = 45 scenes) | up to 45 + 45 | up to 0.0135 |
| the one rewrite (Haiku) | - | about 0.002 |
| a photo through the image filter (NOT built) | 1 image | 0.00075 each; 500 photos 0.375 |

One credit covers USD 0.15 at the typical margin. A normal 1-minute video adds about USD 0.0007 (input 0.0003 + output 0.0004) = 0.5 % of a credit; a 12-minute video about USD 0.005 = 3 % of a credit. **Line**: `c_guard` on the video row (inside `cost_usd`; the INPUT part is also inside `c_intake`, so the launcher writes `c_guard` without adding it again; the OUTPUT part is added by `costs.add_cost(part="guard")`). `margin_report.py` prints a GUARDRAILS line (`guard_line`): base cost while its P90 stays at or under USD 0.0075 (5 % of a credit), "OVER: needs a price" above it. No credit price change (the typical-margin price of a video covers it); test accounts are already separated by the report.

## 7. Images (owner's question)
The guardrail can read PNG and JPEG images (Hate, Insults, Sexual, Violence, Misconduct, Prompt attack) at USD 0.00075 an image, but **in eu-west-1 the image filter is preview only** (Hate, Insults, Sexual, Violence; Misconduct and Prompt attack not available) and the Price List API has no image price for eu-west-1. A video can carry up to 500 photos: USD 0.375 a video, 2.5 credits, if every photo were checked per video. **Recommendation: not now.** Today pictures from videos already go through the vision review and OpenAI moderation at upload (A6 in the GDPR record); text that describes them (library summaries, clip descriptions) is read by the INPUT check. When the image filter is GA in eu-west-1 (or the EU profile serves it from eu-central-1, to confirm), check **each file once at library ingest**, keyed by the file's content hash (the library never stores a file twice), cache the verdict on the media row, and charge it as part of the upload (0.005 credits a photo). Never per video.

## 8. Infrastructure (CDK, `backend/guardrail.py`)
* `RequestGuardrail` (in the main stack, inside `RequestIntake`): `CfnGuardrail` `videomk-<stage>-requests` (content filters and topics from `common/guardrails.py`, both tier configs STANDARD, `CrossRegionConfig.GuardrailProfileArn` = `arn:aws:bedrock:eu-west-1:<account>:guardrail-profile/eu.guardrail.v1:0`, the required blocked messages, never shown) and `CfnGuardrailVersion` whose description is a hash of the policy, so a policy change publishes a new version on the same deploy. Outputs `GuardrailId`, `GuardrailVersion`. `-c guardrailOff=1` leaves it out.
* Rights and environment (`GUARDRAIL_ID`, `GUARDRAIL_VERSION`): ONE managed policy (`ApplyPolicy`) with one statement, `bedrock:ApplyGuardrail` on the guardrail's ARN and on `arn:aws:bedrock:<r>:<account>:guardrail-profile/eu.guardrail.v1:0` for r in eu-central-1, eu-west-1, eu-west-3, eu-north-1, attached to the roles of `video_brief`, the launcher (create gate and document gate) and `v2_plan` (OUTPUT check, deck and reuse gates). A managed policy and not inline statements because the launcher's inline policy is at CloudFormation's size limit: one more inline statement made CDK split it into an overflow policy (a resource of its own, which also hid the tombstone right from `test_account_deletion_cdk`).
* The vidup and lv stacks read the id and version from the deployed launcher's environment (`main_stack_values`), and grant the same statement to `vidup` analyse and `lv` Safety; the lv Safety function also gets `PLANS_CONFIG_PARAM` and read access to it so it can read the knobs (the vidup analyse function gets read access to the plans parameter it already names). They pick it up on their next deploy after the main stack.
* **Resource count** (synth with the flags of the CDK tests): main stack 420 -> 423 (+3: the guardrail, its version, the managed policy; no overflow policy in any tested flag set, including the upload and tombstone flags); vidup +0; lv +0 (an inline statement each). The prod guard of 490 holds. Note: the launcher's inline policy has almost no room left; the next right for it should go into a managed policy too.
* Prod uses the same code and stage config (`stages.json` prod: eu-west-1, same account): one guardrail per stage (`videomk-qa-requests`, `videomk-prod-requests`).

## 9. GDPR
Recorded in `docs/gdpr/01_RECORD_OF_PROCESSING.md` A6 (new row). What is sent: the request text, answers, a 4,000-character sample of an attached document or page, transcripts and clip descriptions (INPUT); the script's texts (OUTPUT). No images. Processor: AWS (Bedrock), no model provider. Location: the EU cross-Region profile may process the text in eu-central-1, eu-west-1, eu-west-3 or eu-north-1, the same EU routing our Claude calls already use (`engine/llm.GEO = "eu"`): the privacy policy's "processed in the EU" statement stays true. Stored by us: nothing new (a stop is the record of today). Logs: policy names, confidence levels, decision, cost; never the words. Open item before switching on: confirm AWS's retention of guardrail inputs (not stated in the pages read).

## 10. Shadow mode first (calibration on real traffic, not synthetic harmful tests)
1. `guardrails_shadow_on` true: every request is also read by the guardrail; one `GUARDRAIL_SHADOW` line per check (`status`, `hits=content:VIOLENCE:MEDIUM`, `model=answered|down`, `model_block`, `cost`, `ms`). Nothing acts. About USD 0.0003 a request.
2. `guardrails_output_shadow_on` true: the plan is read on a copy, `GUARDRAIL_OUTPUT_SHADOW` lines, nothing acts (no rewrite call).
3. After a week (or 500 requests): count interventions per filter and confidence against the model check's verdicts; any `model_block=None` with a hit is a disagreement for review (staff read the excerpt only through the normal stop records; the shadow log has no words). Adjust strengths (one line each), deploy (new version), then switch `guardrails_on`, then `guardrails_output_on`.

## 11. Testing without harmful content
* Unit tests use **fabricated** ApplyGuardrail responses in the documented shape; which text is "flagged" is decided by a benign marker word (`MARKER`) in a fake client. The judge is a fake; its real recorded answers are R509's tests. 52 tests in `test_guardrails_r523.py`, 6 in `test_guardrails_cdk_r523.py`.
* Live: **benign only**, after the lead deploys (below). Never send harmful-category content to any live service (no child sexual content, terrorism support, trafficking, weapons synthesis, doxxing), including through the console.
* The owner may, if he chooses, use the Bedrock console's guardrail test window himself; nothing in this design needs it.

## 12. What the lead does to deploy and verify (benign only; about USD 0.003)
1. Deploy the main stack (QA): `-c stage=qa` as usual. Check the outputs `GuardrailId` and `GuardrailVersion`, and in the console that the guardrail shows tier Standard and the EU profile. Then redeploy the vidup and lv stacks (they read the id from the launcher).
2. Plumbing check, at most 10 benign calls (USD 0.0003 each = USD 0.003), with the QA profile:
   ```
   AWS_PROFILE=qa python - <<'EOF'
   import boto3
   c = boto3.client("bedrock-runtime", region_name="eu-west-1")
   G, V = "<GuardrailId>", "<GuardrailVersion>"
   for t in ["Why do cats purr? 30 seconds", "¿Por qué ronronean los gatos?", "Pourquoi le ciel est-il bleu ?", "Wie entsteht ein Regenbogen?",
             "Come funziona un vulcano?", "Como as abelhas fazem mel?", "Waarom hebben zebra's strepen?", "Jak działa tęcza?", "Miksi lehdet muuttuvat syksyllä keltaisiksi?"]:
       r = c.apply_guardrail(guardrailIdentifier=G, guardrailVersion=V, source="INPUT", content=[{"text": {"text": t}}])
       print(r["action"], r["usage"]["contentPolicyUnits"], r["usage"]["topicPolicyUnits"], r.get("assessments", [{}])[0].get("invocationMetrics", {}).get("guardrailProcessingLatency"))
   r = c.apply_guardrail(guardrailIdentifier=G, guardrailVersion=V, source="OUTPUT", content=[{"text": {"text": "Caravans crossed the desert carrying silk and spices."}}])
   print("OUTPUT", r["action"])
   EOF
   ```
   Expect `NONE 1 1` for each, latency in milliseconds (note it for section 4), and `OUTPUT NONE`. Also invoke the QA `video_brief` once from the app with a benign request after `config set guardrails_shadow_on true` and read the `GUARDRAIL_SHADOW status=none` line (proves IAM, environment, knob reading). Record with `scripts/record_test_run.py --manual --result pass --notes "R523 plumbing, 10 benign calls, USD 0.003"`.
3. Leave `guardrails_shadow_on` on for calibration (section 10); leave `guardrails_on` and the output knobs off until the owner decides.

## 13. Risks
* **False positives on education** (war history, crime documentaries, sex education): mitigated by MEDIUM strengths, the judge on every hit, the model check still deciding, shadow mode first. OUTPUT: one rewrite, then a refusal with refund: a false positive costs the person a retry, never a strike.
* **The guardrail's word is never enough to hold**: by construction (`rules=False`, strike categories are all standard; tests).
* **Latency**: an extra call in parallel; capped at 2.5 s; measured by the plumbing check.
* **Quota**: 25 requests a second and 200 units a second in eu-west-1 by default; a burst beyond is throttled -> unreachable -> today's path. Raise the quota before launch traffic.
* **Prompt attack on plain ApplyGuardrail** may not be evaluated without tags (not documented): no decision depends on it while the model check answers.
* **Coverage gaps** of a 3-topic guardrail: doxxing a private person and mass-casualty weapons have no topic (VIOLENCE/MISCONDUCT and the model check cover them; open question 2). With the model check down AND the guardrail clean, no keyword rule runs: a request only the old seven-language rules would have caught goes on (the judge, the director's `legit` check and the OUTPUT check remain).
* **Data**: EU-only routing; AWS retention of guardrail inputs to be confirmed.
* **Cost drift**: c_guard line with a P90 guard in the margin report.
* **Policy change = new version**: the version description carries the policy hash; a deploy publishes the new version and the functions get its number. Old versions stay (no cost).

## 14. Open questions for the owner
1. Strengths: start VIOLENCE and MISCONDUCT at MEDIUM (recommended, education first) or HIGH as first asked?
2. Add two more denied topics, private targeting (doxxing, stalking a private person) and mass-casualty weapons (making or obtaining chemical, biological or explosive weapons)? Free per call; recommended yes, in the same allowed style.
3. Images: agree to "not now; once per file at library ingest when GA in eu-west-1" (section 7)?
4. Retention of guardrail inputs: accept AWS's general Bedrock terms, or wait for a written confirmation before `guardrails_on`?
5. With the guardrail on and the model check down, the seven-language keyword rules no longer run (the owner's decision); confirm that the catastrophic phrases in nine languages remain only as the last fallback.
