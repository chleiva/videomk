> [Video creation with VideoMK: the complete guide](../VIDEO_CREATION_GUIDE.md) · baseline 3 Dec 2026 · [previous](ch07_voice_music_sound.md) · [next](ch09_plans_credits.md)

# Chapter 8. After the first render: the editor, retry, outputs

When a video is finished you can watch it, download it, share it, change it, or remove it. What you can change depends on which app you use: the three editors offer different things, and several changes exist only in the server's API.

## 8.1 What you get when a video is finished

| Output | What it is | Status |
|---|---|---|
| The video file | One MP4 (H.264 video, AAC audio, 30 frames a second) in the shape and size you chose at Create: 16:9, 9:16, 1:1 or 4:5; 720p, 1080p or 4K. 4K uses a higher-grade encode with a ceiling of 24 Mbit/s (a 12-minute 4K file is at most about 2.2 GB). No other file sizes are stated anywhere. | LIVE |
| Poster | A still taken from the finished video with the title on it, in the video's shape, plus a 1200x630 card for link previews. You cannot choose it. | AUTO, LIVE in code |
| Preview GIF | Three frames of the video crossfading in a loop, 320 pixels wide. Shown in the video list when there is no poster. | AUTO, LIVE |
| Description text | Ready to paste under the video: the description, YouTube chapters (only with 3 or more chapters at least 10 seconds apart), image credits and sources. Up to 4,800 characters. | AUTO, LIVE |
| Watch and download | The apps play the video through a private address valid for one hour. Download saves the MP4. | LIVE |
| Share | iPhone and Android share the MP4 file through the system share sheet. A share LINK (a public watch-only page you can switch off at any time, which dies with the video) is built; the web shows it only when the site was built with the share address. | file sharing LIVE; share link prod: unconfirmed (the tracker says not live) |
| Watermark and closing card | Drawn last, on the finished video, according to your plan (see the plans chapter). If drawing it fails, you still get the video. | LIVE |
| Draft preview | Only inside the editor (8.3). The first render of a video is always full quality; there is no draft step at Create. | LIVE |

## 8.2 Which videos can be edited
- **Editable:** videos made from a prompt, photos, clips or a presentation that have a saved plan (the list shows the Edit action).
- **Not editable:** videos that keep your own recording as the video (message: not editable). They only get "A word or name is wrong" (8.5).
- **Not editable:** videos made with the previous engine ("This video was made with the previous engine and can't be edited").

## 8.3 How editing works
You change a working copy. Nothing happens to the video until you press Preview or Publish.

### Preview (`mode: "preview"`)
**What it does:** makes a quick draft of your changes: half size (a 1080p or 4K video previews at about 540p), rougher quality. **Always free.**
**How you set it:** Preview button on web, iPhone, Android.
**Status:** LIVE.

### Publish (`mode: "final"`)
**What it does:** renders the changes at full quality in the video's own size (a 4K video stays 4K) and **replaces** the video you and others watch.
**How you set it:** Publish button. On web you must make a preview first, then publish it. On iPhone and Android you can publish directly.
**Limits and interactions:** only what changed is made again: the voice of changed lines, the pictures of changed scenes, the parts of the picture that differ. The sound mix is always remade. If the render fails, your current video stays as it was and the edit shows as failed. The shape, size, language, look, pacing, watermark and Music Off of the video are kept.
**Status:** LIVE.

### Limits
| Limit | Value | What you see |
|---|---|---|
| Edits per day | 60 per account; each preview and each publish counts as one | "Daily edit limit reached." |
| One render at a time | a second edit must wait (a stuck render unlocks after 45 minutes) | "An edit is already rendering. Wait for it to finish." |
| Editing an old copy | refused | "This video changed since you loaded it. Reload to continue." |
| Changes per submit | 40 | refused |
| Scenes per video | 90 | refused |
| Words per scene | 6 to 70 | "narration needs at least 6 words" / "limited to 70 words per beat; split it into two beats" |
| Title | 1 to 60 characters | "title cannot be empty" |

### Cost of edits
**Today edits are free**, previews and publishes alike. Status: LIVE (free); the paid model is OFF (switch `edit_pricing_on`, off by default; prod: unconfirmed, it is a runtime switch).
What is built for later: a publish would cost credits by what changed (2 reference credits per re-made scene, 0.5 for a voice-only change, added seconds; never more than 60 % of a new video; minimum 1 credit; free: title, description, chapters, reorder, delete, sound effects, music), shown as a quote before you confirm, refunded if the edit fails. A length rule (OFF, `edit_length_rule_on`) would stop an edit from growing the video beyond the original plus 25 % or beyond your plan's maximum. Previews stay free in every case.

## 8.4 Everything that can be changed, and where

"API only" means the server accepts it but no app has a control for it today.

| Change (`operation`) | What changes in the video | Limits | Web | iPhone | Android | Status |
|---|---|---|---|---|---|---|
| Scene words (`set_narration`) | What the voice says in that scene; captions follow. On a pause scene it adds a voice. | 6-70 words | yes | yes | yes | LIVE |
| Scene visual (`set_scene`) | The scene's layout and its content | web forms for 8 kinds only: title, bullets, diagram, chart, timeline, stat (big number), quote, image. The other ~35 kinds (clip, gallery, map, whiteboard, cartoon...) show a read-only label: you can change their words, move or delete them, not their picture. | yes | no | no | LIVE |
| Another photo (`pick_image`) | Swaps the photo of an image scene for one of up to 8 alternatives found when the video was made (Unsplash, Openverse) | image scenes only; no upload, no new search results beyond changing the search words on web | yes | yes | yes | LIVE |
| Add a scene (`insert`) | A new scene after the selected one | web always adds an empty Title scene; 90 scenes max | yes | no | no | LIVE |
| Delete a scene (`delete`) | Removes it at once, no confirmation | one scene must remain | yes | yes (swipe) | yes (reorder mode) | LIVE |
| Reorder (`move`) | Scene order | none | up/down | drag | up/down | LIVE |
| Title (`set_meta title`) | The video's title | 60 characters | yes | yes | yes | LIVE |
| Subtitles on/off (`set_meta captions`) | Shows or hides captions in the whole video | none | no | yes | yes | LIVE |
| Colour theme (`set_meta theme`) | `midnight`, `paper` or `sunrise`: backgrounds and text colours of the whole video | re-renders everything | yes | no | no | LIVE |
| Mood (`set_meta mood`) | `calm`, `bright`, `tense`. The web labels it "Music mood". **It does not change the music** (see Known gaps). | none | yes | no | no | LIVE (no audible effect found) |
| Chapter title (`set_chapter`) | Starts a chapter at a scene; used for YouTube chapters in the description | 60 characters | yes | no | no | LIVE |
| Description (`set_meta description`) | The description text | 400 characters | no | no | no | LIVE (API only) |
| Pause length (`set_hold`) | How long a silent pause scene is held | 2.5-8 s | no | no | no | LIVE (API only) |
| Music track (`set_music`) | Another of the 40 library tracks, up to two changes, or no music | sound only, picture not re-rendered | no | no | no | LIVE (API only) |
| Sound effect (`set_sfx`) | The sound at a scene's start: whoosh, click, impact, shutter, typing, swipe, none | sound only | no | no | no | LIVE (API only) |
| Voice (`set_voice`) | Another voice for the narrator or one speaker | must be a voice of the video's language; two speakers cannot share one | no | no | no | LIVE (API only) |
| Who says a line (`set_speaker`) | Gives a line to another speaker of the same video | speaker must exist | no | no | no | LIVE (API only) |
| Undo | Steps back through your unsaved changes | web: 50 steps, Cmd/Ctrl+Z, no redo. Phones: only "discard changes". | yes | no | no | LIVE |

**Cannot be changed after the first render, by any route:** the shape (aspect) and size (resolution), the length you asked for, the language, the look (sketch, cartoon, real footage) and presenter, the watermark, the motion style, transitions, caption style, the poster. There is no "regenerate this scene with AI": a scene changes only through its words, its form fields or another candidate photo. To change any of these, create a new video.

**Versions.** Every edit is saved as a new revision and every publish keeps its file, but no app lists old versions or lets you go back. The only "undo" of a published change is in fix-a-word.

## 8.5 A word or name is wrong (`fix_word`)
**What it does:** replaces one word or name everywhere it is shown as text: captions, board text, titles, cards, and the script. It finds whole words, ignores accents and capitals when searching, and writes your correction exactly as typed (a word shown in capitals stays in capitals). Only the parts whose text changed are made again; a spoken line is re-voiced only if it would sound different. Works on videos that keep your own recording too (your sound is not touched).
**How you set it:** the video's menu on web: "A word or name is wrong", fields Wrong and Right, "See what will change", then "Fix it". Optional switch "Remember this spelling for my future videos" (off by default). "Undo this fix" brings the old text back, free. iPhone and Android contain the code for it; whether released builds show it is unconfirmed.
**Limits and interactions:** one fix per request; up to 40 characters; refused if the word is not found or the new text does not fit on screen (nothing is changed then). 3 fixes per video are free; later ones would cost the edit minimum once edit pricing is on.
**Status:** LIVE on QA; prod: unconfirmed (the feature doc says "not on prod", the code is on main).

## 8.6 Try again, cancel, delete
| Action | When | What happens | What is kept |
|---|---|---|---|
| Try again | a video that failed or was cancelled | The same video is made again from the stored prompt and settings. Charged like a new video (the failed attempt was already refunded). Up to 3 times per video. | Your photos and settings. Not offered for refused (safety) videos or presentation videos. |
| Cancel | a video being made | Stops it; credits come back in full, once. (A free 10-second cancel window after Create and "pay for work started" rules are built but apply only to apps that ask for them: see the credits chapter.) | Your photos. Working files are cleared. |
| Delete | a finished, failed, cancelled or refused video | Removes the video, its files, previews, posters, and switches off its share link. A finished video is not refunded. A video being made must be cancelled first; a video with an edit rendering must wait. | Your uploads and My media library are never touched. |
While an edit renders, the editor shows its own progress ("only the scenes you changed").

## 8.7 Your first video
For a new account's first video VideoMK applies special rules (on for QA and, by the stage settings, for production).
| Rule | What happens | Status |
|---|---|---|
| What counts | You have no other video finished or in the making (a failed one does not count), and the request is plain: no photos, clips or presentation, no look or cast chosen, length of 45 s or less. | LIVE |
| Length | 30 seconds unless you chose a length. | LIVE |
| Look | The Sketch (whiteboard) look unless you chose or asked for another. | LIVE |
| Speed-ups | No web research, no extra planning step, no questions back. Watermark kept. | LIVE |
| Starters | 5 ready ideas in English and Spanish to tap instead of typing. | LIVE |
| Second video | One tap: "see it in the other look" makes the same idea as real footage (or as a sketch). | LIVE |
| Free length cap | Free accounts: 45 seconds at most per video. | LIVE |
| Quality check | Your first video is checked automatically before you see it (length, sound, black frames, motion at the start, captions). If it fails it is made once more; if that fails too you get "We could not make this one good enough. Your free video is back" and the credit returns. | LIVE |
| Daily budget | First videos of all new accounts share a budget of 100 free credits a day; when it is used up, new first videos wait until midnight UTC. | LIVE (switch value prod: unconfirmed) |
| Shape | Vertical 9:16 on phones is the apps' default (see the Create chapter). | LIVE |
| Sound | Same as any video: default voice of your language and region, Music Auto, whooshes. | AUTO |
You must be signed in to create any video.

## At a glance
| Variable | Where you set it | Default | Status |
|---|---|---|---|
| Preview (draft) | editor, all apps | none | LIVE, free |
| Publish | editor, all apps (web after a preview) | none | LIVE, free today |
| Scene words | editor, all apps | as made | LIVE |
| Scene visual (8 form kinds) | web editor | as made | LIVE |
| Another photo | editor, all apps | AI's pick | LIVE |
| Add scene | web editor | none | LIVE |
| Delete / reorder scene | editor, all apps | as made | LIVE |
| Title | editor, all apps | AI's title | LIVE |
| Subtitles on/off | iPhone, Android editor | as chosen at Create | LIVE |
| Theme (`midnight`, `paper`, `sunrise`) | web editor | as made | LIVE |
| Mood (`calm`, `bright`, `tense`) | web editor | as made | LIVE (no audible effect) |
| Chapter title | web editor | AI's chapters | LIVE |
| Description, pause length, music track, sound effect, voice, speaker | API only | as made | LIVE (API only) |
| Fix a word (`fix_word`) | video menu (web) | none | QA; prod: unconfirmed |
| Remember this spelling | fix-a-word sheet | off | QA; prod: unconfirmed |
| Edits per day | not settable | 60 | LIVE |
| Edit pricing (`edit_pricing_on`) | server switch | off (free) | OFF |
| Edit length rule (`edit_length_rule_on`) | server switch | off | OFF |
| Try again | video card | up to 3 | LIVE |
| Cancel / Delete | video card | none | LIVE |
| Download MP4 | watch page / apps | none | LIVE |
| Share link | web watch page | off per video | prod: unconfirmed |
| Poster, GIF, description text | not settable | automatic | AUTO |
| First-video rules | automatic | 30 s, Sketch | LIVE |

## Combinations
- Web needs Preview before Publish; phones do not. Both count against the same 60 edits a day.
- A new scene form on web replaces the scene's old content; picking a photo is dropped if you then change the scene.
- Typing words into a pause scene turns it into a spoken scene.
- Music Off stays off through edits, except when a track is set through the API.
- Changing the theme re-renders the whole video; changing music or a sound effect re-renders no picture.
- Fix-a-word cannot be combined with other changes in one request.
- After every edit the voice guard runs again: a voice that does not match the video's language is replaced.
- A first video with photos, clips, a chosen look or a length over 45 s is treated as a normal video (no first-video rules).
- Delete is refused while the video is being made (cancel first) or while an edit renders.

## Known gaps in this area
- **Three different editors.** Web has scene forms, theme, mood, chapters, add scene and undo but no subtitles switch; phones have the subtitles switch but none of those. A creator switching devices finds different abilities.
- **"Music mood" on web does nothing you can hear.** It stores a mood; the track is not chosen again.
- **Voice, music track, sound effects, speaker, description and pause length cannot be changed in any app**, although the server supports all of them and already sends the list of 40 tracks to the editor.
- **Edit pricing would break Publish if switched on today:** no app asks for or sends the price confirmation the server would require.
- **Most scene kinds cannot be edited visually** (only 8 of about 43 on web, none on phones), and there is no "make this scene again".
- **Deleting a scene is instant and, on phones, cannot be undone** short of discarding all changes.
- **No version history.** Old versions are stored but cannot be seen or restored.
- **Web "Add scene" always adds an empty Title scene** that blocks Preview until six words are typed.
- **Shape, size, language and look can never be changed after creation**; nothing in the apps says so before you create.
- **Share link and fix-a-word status on production is unclear** from the repository; phones still share the file, not a link.
- **Internal status tracker is behind the code** for several of these features (it says "not merged" for things that are on main), so it cannot be used to tell what is live.

## Try it
1. Open a finished explainer on web, change one scene's words, press Preview, then Publish. Expect: only that scene's voice and picture are remade; draft first, then full quality; no credits taken.
2. On iPhone or Android, turn Subtitles off and press Publish. Expect: the whole video is rendered again without captions, same size and voice.
3. On web, select an image scene and choose another of the offered photos. Expect: that scene shows the new photo; its credit line changes in the description.
4. Video menu on web, "A word or name is wrong": Wrong "Matías", Right "Mattia", "See what will change", "Fix it". Expect: captions and on-screen text change everywhere; the voice is kept if it sounds the same; "Undo this fix" restores it.
5. New account, first prompt "Why is the sky blue?" with no settings touched. Expect: a 30-second Sketch video, default voice, music on, checked automatically before it appears.

Evidence: notes/F_audio_and_editing.md
