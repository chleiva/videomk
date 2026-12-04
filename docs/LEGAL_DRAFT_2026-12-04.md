# Legal draft, 4 December 2026: Terms and Privacy for the December features

> **DRAFT for legal review: not legal advice.** Written by an engineering agent, not a lawyer, from the product docs and code on main
> and from public terms of other services. Every clause, comparison and question below is for the owner's legal reviewer to check
> before it is relied on. English prevails over Spanish (as on the published pages).

Status: the clauses are **in the web pages on main** (`frontend/src/data/legal/terms.ts`, `terms.es.ts`, `privacy.ts`, `privacy.es.ts`),
**not deployed**. The "Updated" line of the Terms and Privacy pages now reads 4 December 2026 (`TERMS_PRIVACY_UPDATED` in
`frontend/src/data/legal.ts`); the refund, support and delete-account pages keep 1 December 2026. Spend: USD 0.

Features covered (owner request, 4 Dec 2026): web address input (R475, `docs/WEB_ADDRESS_INPUT.md`), brand kit (R474, `docs/BRAND_KIT.md`),
fact-check coverage and the "could not check" list (R461, `docs/FACT_CHECK_COVERAGE_R461.md`), "Use my text as written" (R471,
`docs/SCRIPT_MODE.md`), Make shorts (R481, `docs/CLIP_SHORTS.md`), Make another: shape and language (R478/R480, `docs/MAKE_ANOTHER.md`),
safety zero tolerance (`docs/INTAKE_AND_SAFETY.md`), photo time and place consent (R351), Experimental labels (cartoon), human
presenters (R484: invented, drawn characters).

## 1. Re-acceptance: not forced, lead decision needed

- The pages show an "Updated" date, and acceptance of the Terms **is tracked**: at sign-in the account records `{kind: "terms", version, at, platform}`
  (`frontend/src/lib/consents.ts` `WORDING.terms = 1`, server `backend/lambdas/common/consents.py` `WORDING`). The server refuses (409) any other version.
- **The version was NOT raised.** Raising it needs the same change in the backend (out of scope for this agent) and makes every account accept
  again. The date was bumped because the page shows it.
- The Terms' own "Changes" clause (section 27 now) promises **14 days' notice in the app or by email for material changes**. Whether these
  additions are material is for the reviewer. Our view: most of them describe features that are switched off or not deployed (shorts, versions,
  script mode are OFF; web address and brand kit are not deployed) and add the user warranties that a feature needs when it ships; the zero
  tolerance paragraph restates what the safety code already does. A cautious path: publish with the date, send a short notice when the first
  of these features goes live, and raise the Terms version (server and web together) only if counsel says the warranties need fresh acceptance.
  There are no customers yet (pre-launch, free credits only), which lowers the risk of either choice.

## 2. Where the clauses went (minimal disruption)

New sections were added **only before "Changes"**, so every existing section number that the pages, the app or the docs quote (Terms 5, 6, 8, 9,
10, 11, 12, 13, 18, 19; Privacy 3, 4, 5, 7, 8, 12, 15, 18) is unchanged. Terms "Changes", "Law and disputes" and "Contact" move from 23-25 to 27-29
(nothing quotes them). Everything else is an added paragraph, bullet or table row in the section where a reader would look for it.
Existing sentences were not reworded, except two Privacy table cells that now also list what Bedrock and Polly receive for the new features.

| Topic (owner list) | Terms | Privacy |
|---|---|---|
| (1) Linked web pages | new 23 (rights warranty, how we read: public only, no paywall/sign-in, robots.txt and noai, text only, no pictures, retell + name source, 2-day text retention); 18 (not responsible for third-party pages); 19 (site owners: robots.txt / noai / notice); 16 (never the page's pictures); 15 (no rights in the page) | glance; 2 (what we collect); 3 (contract basis); 4 (the website receives only our server's request); 12 (2 days; address/title/site with the video) |
| (2) Brand kit | new 24 (warranty on logo and marks, no false endorsement, licence to render it, no other use, deletion); 16 (fonts under open licences) | glance; 2; 3; 12 |
| (3) AI disclaimers, fact check, synthetic voices | 13 (fact-check coverage, "could not check" and "from your material" lists, not a guarantee; Amazon Polly and AI translation disclosure); 10 (no voice cloning; presenters are invented characters) | 4 (Polly receives translated words) |
| (4) Use my text as written | new 25 (creator responsible, no correction, fact check only lists, safety still applies and stops rather than edits) | (covered by existing request text rows) |
| (5) Shorts and other versions | new 26 (AI suggestions, rights in the recording incl. every person's image and voice, no misleading out-of-context clips, translation may be wrong, original's deletion); 10 (consent of people recorded); 15 (ownership) | 2; 3; 4 (Bedrock receives recording words); 6 (words with times and voice labels kept with the video); 12 |
| (6) Zero tolerance | 12 (new paragraph, aligned with the code on 4 Dec by R513: CSAM, support for terrorism or violent extremism, practical help to attack, hurt or kill people including mass-casualty weapons, human trafficking, targeting a private person: immediate hold, closure after human review; education, news and awareness about them allowed; "may" for NCII and other very serious harm; the first paragraph of 12 lists the same five groups); 11 (rules apply to every source) | unchanged (8 already says "where the law requires it, we report") |
| (7) Photo time and place | unchanged | 6: new sentence that the new ways of making a video do not change the choice (time and place only while the switch is on, "section 3" kept valid; the consent text in the apps quotes "Privacy Policy, section 3" and was not touched) |
| (8) Experimental and test features | 14 (test features offered to some accounts; the Experimental section applies when so marked; videos stay when a test ends) | n/a |

Also fixed: the Support page sent copyright notices to "section 18 of the Terms" (that is "Third-party services"); it now says section 19
("Reporting content and copyright complaints"), in both languages.

## 3. Facts the clauses rely on (checked in the docs on main, 4 Dec 2026)

| Clause says | Source |
|---|---|
| Only public pages, no cookies, no sign-in or paywall workaround; robots.txt for `videomk` and `*`; `noai`/`noimageai` meta or header refused | `docs/WEB_ADDRESS_INPUT.md` sections 2-4 |
| Only text is extracted and stored; no image address survives extraction (tested) | same, section 4 |
| Retell in new words, short quotes, source named; no word-for-word for web pages | same, section 4 |
| Text kept like an attached document: 2-day lifecycle; address, title, site kept with the video row | same, section 7 |
| Site sees our server and User-Agent, never the creator | same, section 7 |
| Brand kit: colour, font, logo, line, switches; deleted at once on removal and with the account; copy in a video lives with the video; Free keeps the VideoMK name | `docs/BRAND_KIT.md` sections 2, 8, 9 |
| Fonts: Inter, Playfair (OFL 1.1), STIX (STIX licence), DejaVu (Bitstream Vera) | `docs/BRAND_KIT.md` section 6 table. **Check:** STIX and DejaVu are permissive but not "OFL"; the clause says "open font licences" (plural, generic) on purpose |
| Script mode: text kept intact; fact check runs flag-only; safety reads the whole text; a stop is a stop, nothing cut for safety | `docs/SCRIPT_MODE.md` items 6-7 |
| Fact check lists "We could not check..." and "From your material, not checked..."; own-media videos not checked | `docs/FACT_CHECK_COVERAGE_R461.md` |
| Shorts: AI (one Bedrock call) proposes moments with title and reason; the creator ticks; words never cut; recording must be screened; original stays in My media; deleting it makes a re-render fail | `docs/CLIP_SHORTS.md` sections 1-5 |
| Language version: AI translation, nearest Polly voice, safety check on the translated words | `docs/MAKE_ANOTHER.md` |
| Zero tolerance (R513, owner decisions 4 Dec 2026): `minors_sexual`, `violence_instructions` (including making or obtaining mass-casualty weapons), `terrorism_support`, `human_trafficking`, `private_targeting` give an immediate hold (confirmed by a second model call; with the model check down, by the two-stage judge, R509); closure only after a person reviews | `docs/INTAKE_AND_SAFETY.md` |
| Presenters: invented faces, drawn SVG, no likeness of a real person | `docs/PRESENTER_CHARACTERS_R436.md` |

## 4. The full draft text as placed on the pages

Each item below is one paragraph, bullet or table row (cells separated by "|"), under the section of the page where it now sits.
"New section" marks the four new Terms sections. Text not listed here is unchanged.

### Terms of Service (English)

**At a glance**

- Extra rules apply when you make a video from a web page, use a brand kit, have your own text narrated as written, or make shorts or another version of a video (sections 23 to 26). A request involving child sexual abuse, support for terrorism or violent extremism, practical help to attack, hurt or kill people, human trafficking, or targeting a private person puts the account on hold at once (section 12).

**4. What VideoMK does**

- Where VideoMK offers it, you can also start a video from a web address or a document, have your own text narrated as written, apply a saved brand kit, and make shorts or another version (a new shape or language) of a video you made. Sections 23 to 26 add the rules for these features.

**9. Your content and the licence you give us**

- Your content also includes web addresses you paste and the text we read from those pages for you, documents and scripts you give us, your brand kit (logo, colour, font and closing line) and the recordings you use in a video. The licence above applies to them in the same way and only for the same purposes. We do not use any of it to train AI models, and we do not show your logo, brand kit or recordings to other users or use them to promote VideoMK.

**10. Photos, voices and likenesses**

- Recordings of people: if a video, a short or another version uses a recording in which people can be seen or heard, you confirm that each of them agreed to be recorded and to appear in what you make, or that you otherwise have the right to use their image and voice. Do not cut a person’s words so that they seem to say something they did not mean. A version in another language is read by a synthetic voice from an AI translation: it is not that person’s own voice, and VideoMK does not clone voices. The presenters you can choose in some styles are invented, drawn characters, not real people.

**11. Acceptable use: what you may not do**

- These rules apply in the same way to a video made from a web page, a document, your own text as written, a recording, a short or another version of a video. Our safety check reads that text and those words too, and a request that breaks the rules is stopped, not edited to make it pass.

**12. What we may do if you break the rules, and how to appeal**

- Zero tolerance: child sexual abuse material or anything that sexualises a child; support for terrorism or violent extremism (recruiting for, joining or funding a terrorist or violent extremist group, or promoting or praising a terrorist attack or group); practical help to attack, hurt or kill people, including making or obtaining weapons meant to kill many people; human trafficking (selling or coercing people, or recruiting or moving them for forced labour, forced prostitution or other exploitation); and targeting a private person are never allowed, whatever reason is given. Explaining, reporting on, teaching about or preventing these things (history, news, documentaries, education, awareness) is allowed. A request we recognise in these groups puts the account on hold at once, without a prior warning, while a person reviews it. If the review confirms it, we close the account and may refuse new accounts for the same person. We may act in the same way for non-consensual intimate content and other content that is very seriously harmful.

**13. AI-generated videos**

- Fact checks: for some videos VideoMK compares specific facts in the narration (such as names, numbers and dates) with the sources it found, and the video’s details list the facts it could not check (“We could not check…”) and the facts taken from your own material without checking them. This is a help, not a guarantee: a fact that is not on the list can still be wrong, and videos made from your own text as written, your own recording or your own photos are checked less or not at all. Check anything that matters before you publish.
- Synthetic voices and translations: the narration, and the voice of a version in another language, are synthetic voices made by Amazon Polly, a text-to-speech service. Translations are made by AI and can be wrong. Where a platform or the law asks you to say that a voice or a video is synthetic or made with AI, say so.

**14. Experimental features**

- Some features are first offered to some accounts only, or are switched on and off while we test them. Where such a feature is marked “Experimental”, this section applies to it. We may end a test feature at any time; videos you already made with it stay yours and stay in your account.

**15. Who owns the video**

- Shorts and other versions you make from one of your videos are videos like any other: you own them on the same terms. The rights in the recording, web page or other material they come from stay with whoever holds them. A video made from a web page retells it in new words; naming the source does not give you any right in the page.

**16. Pictures, clips, music and voices in your videos**

- The fonts of a brand kit come from a short list that we provide under open font licences, which allow their use in your videos. We never take pictures, video, sound or design from a web page you paste: the pictures in such a video come from your own media and the sources described above.

**18. Third-party services and app stores**

- Web pages: a web page you make a video from belongs to its owner, not to us. We do not check, endorse or control what it says, and we are not responsible for its content, accuracy, legality or availability, or for anything its owner does if you visit it. A page can change or disappear after we read it: the video is made from the text as we read it at that time.

**19. Reporting content and copyright complaints**

- If you own a website and do not want VideoMK to read it: our reader identifies itself as “videomk” and follows the site’s robots.txt rules and “noai” signals each time it reads a page, which is the quickest way to stop it. You can also send a notice, as above, about a video made from your page.

**23. Videos made from a web page**

_New section._

- Where VideoMK offers it, you can paste the address of a web page and we make a video from the page’s text. In short: only use pages you are allowed to use, and check the result.
- By pasting an address you confirm that you have the right to use the page in this way: it is your own page, you have a licence or the owner’s permission, or your use is allowed by law, for example as quotation, criticism, review or news reporting, or as fair dealing or fair use where that applies. You are responsible for that choice, as for anything else you give us (section 9).
- How we read a page: our server reads only pages that anyone can reach without signing in. We do not get around sign-in pages, paywalls or other access controls. We follow the site’s robots.txt rules for our reader (“videomk”) and do not use pages that ask AI services to stay away (“noai”). We read only the page’s text. We never use the page’s pictures, video, sound or design, and we do not keep them.
- How we use it: the video retells the page in new words at the length you ask for, quotes only short passages, and names the source. We do not offer a word-for-word reading of a web page. The site sees a request from our server, not your address or your identity.
- What we keep: the text we read, with the page’s address, title, site name and date, is kept like an attached document. The text is deleted automatically within 2 days; the address, title and site name stay with the video until you delete it or your account. The Privacy Policy gives the details. Section 18 explains that we are not responsible for other people’s pages, and section 19 how a page’s owner can object.

**24. Your brand kit**

_New section._

- Where VideoMK offers it, you can save a brand kit: a logo, a colour, a font from our list and a short closing line, which we add to your new videos unless you switch it off for a video.
- You confirm that you own the logo, names and marks in your brand kit or have permission to use them in your videos, that using them does not falsely suggest a connection with, or endorsement by, someone else, and that they do not break these Terms. Do not use someone else’s logo to pass your videos off as theirs.
- You give us a licence to store your brand kit and to put it into the videos you ask for, including on the closing card and, where your plan allows it, as the logo in the corner. We use it for nothing else: it is not shown to other users and not used to promote VideoMK. On the Free plan the VideoMK name stays in the video next to your brand.
- You can change or remove your brand kit at any time in Settings. Removing it deletes the logo and the settings at once. Videos already made keep the brand they were made with until you delete them. Deleting your account deletes your brand kit.

**25. Your own text, narrated as written**

_New section._

- Where VideoMK offers it, you can ask for your own text to be narrated as written, without our rewriting it. The video is then as long as your text, and the price follows that length and is shown before you tap Create.
- Your text is your content: you are responsible for what it says, for its accuracy and for having the right to use it. We do not correct it. Where our fact check runs, it only lists what it could not check (section 13) and does not change your words. Our safety check still reads the whole text, and a text that breaks the rules is stopped, not shortened or edited to make it pass (sections 11 and 12).
- The narrator is a synthetic voice, which may pronounce some words, names or numbers differently from how you would.

**26. Shorts and other versions of your videos**

_New section._

- Where VideoMK offers it, you can make new videos from a video you made: shorts cut from your own recording, or the same video in another shape or another language. Each one is a new video in your account, with its price shown before you start, and it follows these Terms like any other video.
- Shorts: AI suggests moments of your recording, each with a title and a reason, and you choose which ones to make. The suggestions can miss a good moment or misjudge one, and the titles are suggestions you should check. A short keeps the words of your recording as they were said; they are not rewritten.
- You confirm that you have the right to use the recording for these new videos, including the image and voice of every person who appears or speaks in it (section 10), and that a short does not present anyone’s words out of context in a misleading way.
- Another language: the words are translated by AI and read by a synthetic voice. A translation can be wrong or change the meaning, so check it before you publish, and tell viewers that it is a translation where that matters.
- Your original recording stays in My media under its own rules. If you delete it, shorts already made stay, but they can no longer be rebuilt from the recording.

### Privacy Policy (English)

**At a glance**

- If you paste a web address, our server reads only the public text of that page, keeps the text for up to 2 days like an attached document and never uses the page’s pictures. A brand kit you save is kept until you remove it.

**2. What we collect**

- Documents and web pages you give as a source: the text of a document you attach, or of a web page whose address you paste, with the page’s address, title, site name and date. From a web page we keep only its text: never its pictures, cookies or code. A public page can contain personal data about other people; we use it only to make the video you asked for.
- Your brand kit (optional): your logo, the colour, the font and the closing line you chose, and your switches. A logo or a line can contain personal data, such as your name or your face.
- Words of your recordings: when a video keeps your own recording, including shorts and other versions made from it, the words said in it with their times and a label for each voice (such as “speaker 1”: we do not identify who it is), and, for shorts, the moments suggested with their titles and reasons.

**3. Why we use it, and our legal basis**

- Read a web page whose address you paste, and make a video from its text | Web address, page text, title, site name | Contract: it is the service you asked for
- Keep your brand kit and add it to your videos | Logo, colour, font, closing line, switches | Contract
- Suggest moments for shorts, translate a video and make another version of it | Words of your recording, the plan of your video | Contract, and your permission for AI processing (section 5)

**4. Who receives your data**

- Amazon Bedrock: Anthropic Claude models | The text of your request and answers, the text of a document or web page you give us, the words of your recordings (to suggest moments for shorts and to translate), photos as small numbered thumbnails, pictures taken from your videos, short snippets of what is said in a video, and descriptions made from them | Write and check the script, describe photos and clips, understand long videos to choose moments, screen content for safety | They run inside AWS. According to AWS, the companies that make the models do not get access to your prompts or results, and Bedrock does not use them to train models. We use a setting that lets AWS run Claude requests in any AWS region that supports it
- Amazon Polly (AWS) | The narration text only, including the translated words of a version in another language | Turn narration text into a synthetic voice | Processed in AWS US East (N. Virginia)
- The website whose address you paste | A request from our server for the page and for the site’s robots.txt, with our reader’s name (“videomk”). Never your IP address, cookies, account or identity | Read the text of the page you chose | Not a provider working for us: the site’s own policies apply to what it logs

**6. Your photos and videos**

- When a video keeps your own recording, or you make shorts or another version from it, we keep the words said in it, with their times and a label for each voice, as part of that video so that it can be cut, captioned, edited and made again. The words were turned into text and checked for safety as described in this section and in section 7. The moments suggested for shorts are stored with the video they came from. Each short or other version has its own copy, and everything is deleted with its video. Making a video from a web page, from your own text, as shorts or as another version does not change your choice about photo time and place: time and place are used only while that switch is on (section 3).

**12. How long we keep data**

- Text read from a web page whose address you pasted, and the text of a document you attached | Deleted automatically within 2 days. The page’s address, title and site name stay with the video until you delete it or your account
- Brand kit (logo, colour, font, closing line, switches) | Until you remove it or delete your account. The copy of the logo inside a video stays with that video
- Words of a recording kept with a video made from it (with times and voice labels), and the moments suggested for shorts | As long as the video they belong to

### Términos y condiciones (español)

**De un vistazo**

- Hay reglas adicionales cuando creas un video a partir de una página web, usas un kit de marca, pides que tu propio texto se narre tal cual o creas cortos u otra versión de un video (secciones 23 a 26). Una petición relacionada con abuso sexual infantil, apoyo al terrorismo o al extremismo violento, ayuda práctica para atacar, herir o matar a personas, trata de personas, o dirigida contra una persona privada pone la cuenta en espera de inmediato (sección 12).

**4. Qué hace VideoMK**

- Donde VideoMK lo ofrezca, también puedes empezar un video a partir de una dirección web o de un documento, pedir que tu propio texto se narre tal cual, aplicar un kit de marca guardado y crear cortos u otra versión (otro formato u otro idioma) de un video que hayas creado. Las secciones 23 a 26 añaden las reglas de estas funciones.

**9. Tu contenido y la licencia que nos das**

- Tu contenido incluye también las direcciones web que pegas y el texto que leemos de esas páginas por ti, los documentos y guiones que nos das, tu kit de marca (logotipo, color, fuente y frase de cierre) y las grabaciones que usas en un video. La licencia anterior se aplica a todo ello de la misma forma y solo para los mismos fines. No usamos nada de ello para entrenar modelos de IA, y no mostramos tu logotipo, tu kit de marca ni tus grabaciones a otros usuarios ni los usamos para promocionar VideoMK.

**10. Fotos, voces e imagen de personas**

- Grabaciones de personas: si un video, un corto u otra versión usa una grabación en la que se ve o se oye a personas, confirmas que cada una de ellas aceptó ser grabada y aparecer en lo que creas, o que tienes de otro modo derecho a usar su imagen y su voz. No recortes las palabras de una persona para que parezca que dice algo que no quiso decir. Una versión en otro idioma la lee una voz sintética a partir de una traducción hecha con IA: no es la voz de esa persona, y VideoMK no clona voces. Los presentadores que puedes elegir en algunos estilos son personajes dibujados e inventados, no personas reales.

**11. Uso aceptable: lo que no puedes hacer**

- Estas normas se aplican igual a un video creado a partir de una página web, un documento, tu propio texto tal cual, una grabación, un corto u otra versión de un video. Nuestro control de seguridad también lee ese texto y esas palabras, y una petición que incumple las normas se detiene, no se modifica para que pase.

**12. Qué podemos hacer si incumples las normas y cómo reclamar**

- Tolerancia cero: el material de abuso sexual infantil o cualquier cosa que sexualice a un menor; el apoyo al terrorismo o al extremismo violento (captar miembros para un grupo terrorista o extremista violento, unirse a él o financiarlo, o promover o elogiar un atentado o un grupo terrorista); la ayuda práctica para atacar, herir o matar a personas, incluido fabricar u obtener armas pensadas para matar a muchas personas; la trata de personas (vender o coaccionar a personas, o captarlas o trasladarlas para trabajo forzoso, prostitución forzada u otra explotación); y dirigirse contra una persona privada no se permiten nunca, sea cual sea el motivo que se alegue. Explicar, informar, enseñar o prevenir sobre estos temas (historia, noticias, documentales, educación, concienciación) sí está permitido. Una petición que reconocemos en estos grupos pone la cuenta en espera de inmediato, sin advertencia previa, mientras una persona la revisa. Si la revisión lo confirma, cerramos la cuenta y podemos negar nuevas cuentas a la misma persona. Podemos actuar del mismo modo ante contenido íntimo sin consentimiento y otros contenidos muy gravemente dañinos.

**13. Videos generados con IA**

- Comprobación de datos: en algunos videos, VideoMK compara datos concretos de la narración (como nombres, cifras y fechas) con las fuentes que encontró, y los detalles del video enumeran los datos que no pudo comprobar (“No pudimos comprobar…”) y los datos tomados de tu propio material sin comprobarlos. Es una ayuda, no una garantía: un dato que no está en la lista puede ser incorrecto igualmente, y los videos creados con tu propio texto tal cual, tu propia grabación o tus propias fotos se comprueban menos o no se comprueban. Revisa todo lo importante antes de publicar.
- Voces sintéticas y traducciones: la narración, y la voz de una versión en otro idioma, son voces sintéticas creadas por Amazon Polly, un servicio de texto a voz. Las traducciones las hace la IA y pueden tener errores. Cuando una plataforma o la ley te pidan indicar que una voz o un video son sintéticos o están hechos con IA, indícalo.

**14. Funciones experimentales**

- Algunas funciones se ofrecen primero solo a algunas cuentas, o se activan y desactivan mientras las probamos. Cuando una de esas funciones esté marcada como “Experimental”, se le aplica esta sección. Podemos terminar una función de prueba en cualquier momento; los videos que ya creaste con ella siguen siendo tuyos y siguen en tu cuenta.

**15. De quién es el video**

- Los cortos y otras versiones que creas a partir de uno de tus videos son videos como cualquier otro: eres su dueño en las mismas condiciones. Los derechos sobre la grabación, la página web u otro material del que proceden siguen siendo de quien los tenga. Un video creado a partir de una página web la cuenta con otras palabras; citar la fuente no te da ningún derecho sobre la página.

**16. Imágenes, clips, música y voces en tus videos**

- Las fuentes de un kit de marca salen de una lista breve que ofrecemos bajo licencias de fuentes abiertas, que permiten usarlas en tus videos. Nunca tomamos imágenes, videos, sonido ni diseño de una página web que pegues: las imágenes de ese video proceden de tu propio contenido y de las fuentes descritas arriba.

**18. Servicios de terceros y tiendas de aplicaciones**

- Páginas web: una página web a partir de la que creas un video pertenece a su titular, no a nosotros. No comprobamos, respaldamos ni controlamos lo que dice, y no somos responsables de su contenido, exactitud, legalidad o disponibilidad, ni de lo que haga su titular si la visitas. Una página puede cambiar o desaparecer después de que la leamos: el video se crea con el texto tal como lo leímos en ese momento.

**19. Avisos sobre contenido y derechos de autor**

- Si eres titular de un sitio web y no quieres que VideoMK lo lea: nuestro lector se identifica como “videomk” y respeta las reglas del archivo robots.txt del sitio y las señales “noai” cada vez que lee una página, que es la forma más rápida de impedirlo. También puedes enviar un aviso, como se indica arriba, sobre un video creado a partir de tu página.

**23. Videos creados a partir de una página web**

_New section._

- Donde VideoMK lo ofrezca, puedes pegar la dirección de una página web y creamos un video a partir del texto de la página. En resumen: usa solo páginas que tengas permiso para usar, y revisa el resultado.
- Al pegar una dirección confirmas que tienes derecho a usar la página de esta forma: es tu propia página, tienes una licencia o el permiso de su titular, o la ley permite tu uso, por ejemplo como cita, crítica, reseña o información de actualidad, o como uso legítimo (fair dealing o fair use) donde se aplique. Eres responsable de esa decisión, como de cualquier otra cosa que nos des (sección 9).
- Cómo leemos una página: nuestro servidor solo lee páginas a las que cualquiera puede acceder sin iniciar sesión. No eludimos páginas de inicio de sesión, muros de pago ni otros controles de acceso. Respetamos las reglas del archivo robots.txt del sitio para nuestro lector (“videomk”) y no usamos páginas que piden a los servicios de IA que no las usen (“noai”). Solo leemos el texto de la página. Nunca usamos sus imágenes, videos, sonido ni diseño, y no los guardamos.
- Cómo lo usamos: el video cuenta la página con otras palabras y con la duración que pidas, solo cita pasajes breves y nombra la fuente. No ofrecemos leer palabra por palabra una página web. El sitio ve una petición de nuestro servidor, no tu dirección ni tu identidad.
- Qué guardamos: el texto que leemos, con la dirección, el título, el nombre del sitio y la fecha de la página, se guarda como un documento adjunto. El texto se elimina automáticamente en un plazo de 2 días; la dirección, el título y el nombre del sitio se quedan con el video hasta que lo elimines o elimines tu cuenta. La Política de privacidad da los detalles. La sección 18 explica que no somos responsables de las páginas de otras personas, y la sección 19 cómo puede oponerse el titular de una página.

**24. Tu kit de marca**

_New section._

- Donde VideoMK lo ofrezca, puedes guardar un kit de marca: un logotipo, un color, una fuente de nuestra lista y una frase de cierre breve, que añadimos a tus nuevos videos salvo que lo desactives para un video.
- Confirmas que eres titular del logotipo, los nombres y las marcas de tu kit de marca o que tienes permiso para usarlos en tus videos, que usarlos no sugiere falsamente una relación con otra persona ni su respaldo, y que no incumplen estos Términos. No uses el logotipo de otra persona para hacer pasar tus videos por suyos.
- Nos concedes una licencia para guardar tu kit de marca y ponerlo en los videos que pidas, incluida la tarjeta de cierre y, cuando tu plan lo permita, como logotipo en la esquina. No lo usamos para nada más: no se muestra a otros usuarios ni se usa para promocionar VideoMK. En el plan Gratis, el nombre de VideoMK se mantiene en el video junto a tu marca.
- Puedes cambiar o quitar tu kit de marca en cualquier momento en Ajustes. Quitarlo elimina el logotipo y los ajustes de inmediato. Los videos ya creados conservan la marca con la que se crearon hasta que los elimines. Eliminar tu cuenta elimina tu kit de marca.

**25. Tu propio texto, narrado tal cual**

_New section._

- Donde VideoMK lo ofrezca, puedes pedir que tu propio texto se narre tal cual, sin que lo reescribamos. El video dura entonces lo que dura tu texto, y el precio sigue esa duración y se muestra antes de pulsar Crear.
- Tu texto es tu contenido: eres responsable de lo que dice, de su exactitud y de tener derecho a usarlo. No lo corregimos. Cuando se aplica nuestra comprobación de datos, solo enumera lo que no pudo comprobar (sección 13) y no cambia tus palabras. Nuestro control de seguridad sigue leyendo el texto completo, y un texto que incumple las normas se detiene, no se acorta ni se modifica para que pase (secciones 11 y 12).
- El narrador es una voz sintética, que puede pronunciar algunas palabras, nombres o cifras de forma distinta a como lo harías tú.

**26. Cortos y otras versiones de tus videos**

_New section._

- Donde VideoMK lo ofrezca, puedes crear nuevos videos a partir de un video que hayas creado: cortos sacados de tu propia grabación, o el mismo video en otro formato o en otro idioma. Cada uno es un video nuevo en tu cuenta, con su precio mostrado antes de empezar, y sigue estos Términos como cualquier otro video.
- Cortos: la IA sugiere momentos de tu grabación, cada uno con un título y un motivo, y tú eliges cuáles crear. Las sugerencias pueden pasar por alto un buen momento o valorar mal alguno, y los títulos son sugerencias que debes revisar. Un corto conserva las palabras de tu grabación tal como se dijeron; no se reescriben.
- Confirmas que tienes derecho a usar la grabación para estos nuevos videos, incluida la imagen y la voz de cada persona que aparece o habla en ella (sección 10), y que un corto no presenta las palabras de nadie fuera de contexto de forma engañosa.
- Otro idioma: las palabras las traduce la IA y las lee una voz sintética. Una traducción puede tener errores o cambiar el sentido, así que revísala antes de publicar, e indica a quien lo vea que es una traducción cuando eso importe.
- Tu grabación original se queda en Mi biblioteca con sus propias reglas. Si la eliminas, los cortos ya creados se quedan, pero ya no se pueden volver a crear a partir de la grabación.

### Política de privacidad (español)

**De un vistazo**

- Si pegas una dirección web, nuestro servidor solo lee el texto público de esa página, guarda el texto hasta 2 días como un documento adjunto y nunca usa las imágenes de la página. Un kit de marca que guardes se conserva hasta que lo quites.

**2. Qué recogemos**

- Documentos y páginas web que das como fuente: el texto de un documento que adjuntas, o de una página web cuya dirección pegas, con la dirección, el título, el nombre del sitio y la fecha de la página. De una página web solo guardamos su texto: nunca sus imágenes, cookies ni código. Una página pública puede contener datos personales de otras personas; solo los usamos para crear el video que pediste.
- Tu kit de marca (opcional): tu logotipo, el color, la fuente y la frase de cierre que elegiste, y tus interruptores. Un logotipo o una frase pueden contener datos personales, como tu nombre o tu cara.
- Palabras de tus grabaciones: cuando un video conserva tu propia grabación, incluidos los cortos y otras versiones creados a partir de ella, las palabras que se dicen en ella con sus tiempos y una etiqueta para cada voz (como “hablante 1”: no identificamos de quién es) y, para los cortos, los momentos sugeridos con sus títulos y motivos.

**3. Para qué los usamos y en qué base legal**

- Leer una página web cuya dirección pegas y crear un video a partir de su texto | Dirección web, texto de la página, título, nombre del sitio | Contrato: es el servicio que pediste
- Guardar tu kit de marca y añadirlo a tus videos | Logotipo, color, fuente, frase de cierre, interruptores | Contrato
- Sugerir momentos para cortos, traducir un video y crear otra versión de él | Palabras de tu grabación, el plan de tu video | Contrato y tu permiso para el procesamiento con IA (sección 5)

**4. Quién recibe tus datos**

- Amazon Bedrock: modelos Claude de Anthropic | El texto de tu petición y de tus respuestas, el texto de un documento o de una página web que nos das, las palabras de tus grabaciones (para sugerir momentos para cortos y para traducir), las fotos como miniaturas numeradas pequeñas, imágenes tomadas de tus videos, fragmentos breves de lo que se dice en un video y descripciones hechas a partir de ellos | Escribir y revisar el guion, describir fotos y clips, entender videos largos para elegir momentos, revisar el contenido desde el punto de vista de la seguridad | Se ejecutan dentro de AWS. Según AWS, las empresas que crean los modelos no tienen acceso a tus descripciones ni a los resultados, y Bedrock no los usa para entrenar modelos. Usamos una configuración que permite a AWS procesar las peticiones a Claude en cualquier región de AWS que lo admita
- Amazon Polly (AWS) | Solo el texto de la narración, incluidas las palabras traducidas de una versión en otro idioma | Convertir el texto de la narración en una voz sintética | Se procesa en AWS US East (Virginia del Norte)
- El sitio web cuya dirección pegas | Una petición de nuestro servidor para la página y para el archivo robots.txt del sitio, con el nombre de nuestro lector (“videomk”). Nunca tu dirección IP, cookies, cuenta ni identidad | Leer el texto de la página que elegiste | No es un proveedor que trabaje para nosotros: las políticas del propio sitio se aplican a lo que registra

**6. Tus fotos y videos**

- Cuando un video conserva tu propia grabación, o creas cortos u otra versión a partir de ella, guardamos las palabras que se dicen en ella, con sus tiempos y una etiqueta para cada voz, como parte de ese video para que pueda recortarse, subtitularse, editarse y volver a crearse. Las palabras se convirtieron en texto y se revisaron por seguridad como se describe en esta sección y en la sección 7. Los momentos sugeridos para cortos se guardan con el video del que proceden. Cada corto u otra versión tiene su propia copia, y todo se elimina con su video. Crear un video a partir de una página web, de tu propio texto, como cortos o como otra versión no cambia tu elección sobre la hora y el lugar de las fotos: la hora y el lugar solo se usan mientras ese interruptor está activado (sección 3).

**12. Cuánto tiempo guardamos los datos**

- Texto leído de una página web cuya dirección pegaste, y el texto de un documento que adjuntaste | Se elimina automáticamente en un plazo de 2 días. La dirección, el título y el nombre del sitio de la página se quedan con el video hasta que lo elimines o elimines tu cuenta
- Kit de marca (logotipo, color, fuente, frase de cierre, interruptores) | Hasta que lo quites o elimines tu cuenta. La copia del logotipo dentro de un video se queda con ese video
- Palabras de una grabación guardadas con un video creado a partir de ella (con tiempos y etiquetas de voz), y los momentos sugeridos para cortos | Mientras exista el video al que pertenecen

## 5. How other services word the same things

> **Caveat.** Read on 4 December 2026. The pages marked **[web]** were fetched that day through an automated reader that returns a summary with short
> quotes, not the full text. Rows marked **[memory]** are from general knowledge of these documents (training data up to mid-2026), not checked
> today. Terms change often, and regional versions differ (for example YouTube's UK terms cap business liability in pounds). **The reviewer must
> verify every cell against the current official text before relying on it.**

Sources read today [web]: OpenAI Terms of Use (rest of world, effective 1 Jan 2026); OpenAI Usage Policies (effective 20 Nov 2026); YouTube Terms of
Service (effective 17 Mar 2025, the version served to a UK reader); Canva AI Product Terms (last updated 30 Nov 2026); Descript Terms (last updated
25 Feb 2025); CapCut Terms of Service (last updated 15 Apr 2026); Adobe Generative AI User Guidelines (last updated 15 May 2026); Google Generative AI
Prohibited Use Policy (last modified 17 Dec 2024; the page announces an update for 5 Jan 2027).

| Topic | YouTube | OpenAI | Google / Gemini | Canva | Descript | CapCut | Adobe Firefly | VideoMK draft |
|---|---|---|---|---|---|---|---|---|
| You own your content | "You retain all of your ownership rights in your Content" [web] | You keep rights in Input and, as between the parties, own Output, so far as the law allows; Output may be similar for others [web] | Google does not claim ownership of generated content; similar output possible [memory] | You keep Input and own Output, except Output that modifies Canva's licensed library content [web] | "We claim no ownership rights in your User Content"; you own Input and Output [web] | "We don't own your User Content" [web] | Users own their outputs; Adobe does not claim ownership [memory] | Kept (Terms 9, 15); added: shorts and versions are yours on the same terms; no rights in a linked page (15) |
| Licence to the service | Worldwide, non-exclusive, royalty-free, transferable, sublicensable, to operate, promote and improve [web] | No "licence" wording; may use Content to provide, maintain, develop and improve, with a training opt-out [web] | Licence to host and process to provide and improve; Gemini Apps may use conversations to improve unless activity is off [memory] | Licence to provide the service [memory] | Perpetual, irrevocable, sublicensable, to provide and improve [web] | Perpetual, worldwide, sublicensable, incl. use of name and likeness to identify you as source [web] | Licence to operate the service; Adobe says it does not train Firefly on customer content [memory] | Narrowest of the set: non-exclusive, only to run VideoMK, ends on deletion, no training (Terms 9); extended in the same scope to pages, documents, brand kit, recordings |
| You must have the rights to what you give | Do not include third-party IP "unless you have permission"; "legally responsible for the Content you submit" [web] | "You are responsible for Content" [web] | Do not infringe others' rights [memory] | You "represent and warrant that you have all necessary rights, licenses and permissions" for Input [web] | Must have rights; infringing content banned [web] | Must have "all necessary rights, licenses, and permissions", incl. "publicity clearances or releases" [web] | Do not upload third-party copyrighted reference images or prompt for infringing content [web] | Same warranty, made specific: web pages (own, licence, permission, or quotation/criticism/review/news, fair dealing/fair use) (23); logo and marks (24); recordings incl. every person's image and voice (10, 26); own script (25) |
| Public web sources | n/a | Browsing: follows robots.txt for its crawlers; user responsible for what they paste [memory] | Google-Extended robots token controls AI use of a site [memory] | n/a (no link-to-content feature in the terms read) | n/a | n/a | n/a | Public pages only, no paywall or sign-in workaround, robots.txt for "videomk", noai/noimageai refused, text only, never the page's pictures, retell with source named, 2-day text retention (23, Privacy 2, 4, 12); site owners can opt out by robots.txt or notice (19) |
| Accuracy disclaimer | Service "with reasonable care and skill"; no AI clause in ToS [web] | Do not rely on Output "as a sole source of truth"; evaluate before use [web] | Gemini may give inaccurate information; double-check; not professional advice [memory] | "no warranty or guarantee as to the accuracy, completeness or reliability of Output"; review before publishing [web] | Output may be "inaccurate, unreliable, inappropriate, infringing"; you must check [web] | No warranty on legality or appropriateness of AI content [web] | "use your judgment when reviewing and validating generated outputs" [web] | Existing (13) plus fact-check coverage: what the "could not check" and "from your material" lists mean, not a guarantee, own-media and own-text videos checked less or not at all |
| AI-generated / synthetic disclosure | Altered or synthetic realistic content must be disclosed in YouTube Studio (Community Guidelines and creator policy, not the ToS) [memory] | May not imply AI holds professional credentials; likeness use that "could confuse authenticity" restricted [web] | No impersonation "without explicit disclosure, in order to deceive"; do not misrepresent provenance [web]; SynthID watermarking [memory] | Do not "mislead anyone that the content generated by AI Products is human-generated"; do not remove AI labels or provenance [web] | n/a in terms read | n/a in terms read | Content Credentials attached; "You must not remove, alter, or disable any Content Credentials" [web] | Existing duty to label where platforms or law ask (13); added: narration and dubs are Amazon Polly synthetic voices, translations are AI (13, 26); presenters are invented characters (10). Gap to consider: a clause forbidding removal of our AI label or watermark, as Canva and Adobe have |
| Voice and likeness | Privacy and impersonation complaint routes [memory] | Likeness without consent restricted when it could confuse authenticity [web] | Impersonation prohibited [web] | Realistic image, video or audio of a real person "without their consent" prohibited [web] | Voice cloning only with a "Consenting Speaker"; unauthorised voice recordings "expressly prohibited" [web] | Publicity clearances on you [web] | Do not violate privacy or publicity rights [web] | No voice cloning at all; consent of everyone seen or heard in a recording; no cutting words to change meaning (10, 26) |
| Prohibited content and zero tolerance | Community Guidelines; strikes [web] | CSAM banned "whether or not any portion is AI generated"; terrorism and violence banned [web] | CSAM, violent extremism, NCII banned; exceptions for educational/documentary use [web] | Acceptable Use Policy (not read) | Illegal, hateful, infringing content banned [web] | Defamatory, obscene, pornographic, hateful content banned [web] | Minors in sexual contexts, gore glorification, deception banned [web] | Existing list (11) kept; new zero-tolerance paragraph (12): immediate hold, closure after human review, may refuse new accounts |
| Reporting to authorities | n/a in ToS read | Reports apparent CSAM to NCMEC [web] | Reports CSAM to NCMEC [memory] | n/a | n/a | n/a | "may report any material exploiting minors" to NCMEC [web] | Unchanged on purpose: "Where the law requires it, we preserve the relevant information and report it to the authorities" (12). No promise beyond legal duty, per the owner |
| Suspension and termination | For material or repeated breach; strikes can remove a channel [web] | May suspend or terminate for breach, legal need, or risk of harm; appeal offered [web] | May suspend or terminate access [memory] | n/a in AI terms | "with or without cause" [web] | Temporary or permanent suspension [web] | May "disable accounts for any violation" [web] | Proportionate ladder, human review before closure, appeal by email (12), unchanged; zero-tolerance hold added |
| Third-party links and services | Not responsible for third-party sites [memory] | Third-party services under their own terms; "we are not responsible for them" [web] | Third-party content disclaimers [memory] | n/a | n/a | No warranties for third-party AI tools [web] | n/a | Added: we do not check, endorse or control a linked page, not responsible for its content, accuracy, legality or availability; video uses the text as read at that time (18) |
| Copyright takedown | Notice via Copyright Center; repeat infringers terminated [web] | Notice address and form; repeat infringers terminated [web] | DMCA process [memory] | n/a | DMCA notices to a dedicated address; repeat infringers [web] | Expeditious removal; IP report form [web] | Abuse address [web] | Existing notice and counter-notice (19); added a site-owner opt-out. No registered US DMCA agent (open question) |
| Indemnity | None in the UK terms read [web] | Business users only indemnify [web] | Business users [memory] | n/a | Broad user indemnity incl. generative tools [web] | Yes [memory] | Enterprise IP indemnity offered by Adobe for Firefly output [memory] | Existing limited clause (22), consumers only so far as the law allows; unchanged |
| Liability cap | Business users: greater of 12-month revenue paid or GBP 500 [web] | Greater of 12 months' fees or USD 100 [web] | Varies [memory] | n/a | Greater of USD 10 or fees paid [web] | Greater of 12 months paid or USD 50 [web] | Varies [memory] | Existing: greater of 12 months paid or GBP 100 (21); unchanged |
| Brand assets (logo, marks) | n/a | n/a | n/a | Brand Kit exists; no specific clause in the AI terms read [web] | n/a | n/a | n/a | New (24): warranty, no false endorsement, narrow licence to render, no other use, deletion |
| Experimental / beta | n/a | Beta services "as is", may change [memory] | Experimental features labelled, may change [memory] | n/a | May stop features at any time [web] | n/a | Beta features [memory] | Existing Experimental section with the one-time refund (14); added test features for some accounts, videos stay when a test ends |
| Governing law | n/a in summary | California, San Francisco courts [web] | California [memory] | Australia (NSW) [memory] | n/a in summary | Singapore, SIAC arbitration, regional supplements for EU/UK [web] | California [memory] | Existing: England and Wales, consumers keep home-country protection (28) |

Highlights:
- VideoMK's content licence is the narrowest of the group (no "improve the service", no perpetual licence, no training). Keep it that way when
  adding features; it is a selling point and lowers GDPR risk.
- The "rights to your inputs" warranty is universal. The draft makes it concrete per feature (pages, logo, recordings, script), which is what
  Canva, CapCut and Descript do in their AI-specific terms.
- Descript's consenting-speaker rule is the closest model for shorts and dubs; VideoMK does not clone voices at all, which is simpler to state.
- Canva and Adobe forbid removing AI labels or provenance data. VideoMK does not have that clause yet (open question 12).
- OpenAI and Adobe name NCMEC reporting. The owner asked not to promise reporting beyond legal duty, so the draft keeps "where the law requires it".
- No competitor in the set publishes a "public pages only, robots.txt, text only, retell and attribute" rule in its terms, because none of the
  terms read has a "make a video from this URL" feature. The draft is therefore more specific than the market here, which is the safer side.

## 6. Open questions for the reviewer

1. **Materiality and notice.** Are these additions "material changes" that need 14 days' notice (Terms 27)? Do the new warranties (web pages,
   logo, recordings) need fresh acceptance, i.e. a raised Terms version (server and web) and a re-acceptance prompt? Section 1 above.
2. **Jurisdiction and governing law.** England and Wales with consumer home-country protection. Fine for EU consumers after Brexit (Rome I art. 6,
   Brussels I bis art. 18 apply on the EU side)? Do we need EU-specific wording (e.g. ODR platform link no longer applies; national ADR)?
3. **Age 18.** Self-declaration at sign-in plus store ratings. Enough for a service that can now read any public web page and make shorts from
   recordings that may show minors?
4. **US DMCA agent.** We have no registered DMCA designated agent with the US Copyright Office. Without one, the section 512(c) safe harbour is not
   available. Register (small fee) before the US launch? Our notice clause follows the 512(c)(3) elements already.
5. **EU DSA notice-and-action.** Shared public links make VideoMK a hosting service for those videos. Do we need: a single point of contact
   (art. 11-12), the art. 16 notice mechanism (we have Report this video and email), statements of reasons (art. 17) for restrictions, an internal
   complaint route (art. 20), and the micro/small-enterprise exemptions (art. 19)? Is the "Notice" email enough as the art. 16 channel?
6. **UK Online Safety Act.** Is the public-link feature a user-to-user service in scope? If so, illegal content risk assessment and terms duties.
7. **GDPR roles.** We say we are controller for account data and user content. For third-party personal data inside a page or a recording the
   creator gives us, are we controller, or processor for a household or business user? Does a business customer need a DPA from us?
8. **Third parties in recordings and pages.** Is "you confirm each person agreed" (consent of speakers) the right standard, or should it be
   "you have a lawful basis"? Any duty to inform people who appear in a recording (art. 14 exemption for disproportionate effort)?
9. **Copyright position of web retelling.** UK has no general fair use; quotation (CDPA s.30(1ZA)), criticism and review, and news reporting are
   narrower. Is "retell in new words, short quotes, source named" a sound position for the UK and EU (text and data mining exceptions under
   CDPA s.29A are non-commercial only; EU DSM art. 4 allows opt-out, which we honour through robots.txt and noai)? Should we also honour TDM
   reservation protocols such as `TDMRep` or `ai.txt`?
10. **Retention periods.** Web page and document text: 2 days. Recording words: as long as the video. Brand kit: until removed. Shorts offers: with the
    source video. Are these proportionate and correctly disclosed? `docs/gdpr/03_RETENTION_SCHEDULE.md` and `01_RECORD_OF_PROCESSING.md` still
    need lines for "brand settings and logo" (`docs/BRAND_KIT.md` section 9) and for web page text (follow-up, not done here).
11. **Zero tolerance wording.** The code holds the account at once for five categories (R513, 4 Dec 2026: CSAM, terrorism and violent extremism
    support, practical help for violence and attacks including mass-casualty weapons, human trafficking, targeting a private person), and the Terms list
    exactly these. The Terms add "may act in the same way" for non-consensual intimate content and other very serious harm (the code treats these as standard stops). Acceptable as a
    reservation of right? And "may refuse new accounts for the same person": we have no device or identity ban beyond the free-credit record; is
    this sentence acceptable without a mechanism, and what personal data could we lawfully keep after deletion to enforce it (Lawyer brief Q22)?
12. **AI label removal.** Add a rule that the user must not remove VideoMK's AI label, watermark or provenance data (as Canva and Adobe)?
    Interacts with the paid "remove watermark" right; the AI Act art. 50 marking duty from August 2026 may require machine-readable marking.
13. **Voluntary reporting.** The owner asked to promise reporting only "where legally required". Do we want a permissive sentence for imminent
    threats to life (common in OpenAI and Google policies), and is it lawful under UK GDPR (vital interests, Sch. 2 crime exemption)?
14. **Indemnity for business users.** Our clause applies to consumers only so far as the law allows. With brand kits and commercial use on Pro/Max,
    do we want a stronger business-user indemnity (as OpenAI) and, conversely, any IP indemnity we give (Adobe gives one for enterprise)?
15. **Fonts.** The brand-kit fonts include STIX (STIX licence) and DejaVu (Bitstream Vera licence), not OFL. "Open font licences" is generic; is it
    accurate enough, or drop `stix` as `docs/BRAND_KIT.md` suggests?
16. **Spanish version.** Neutral Spanish, English prevails. Should the Spanish page carry a fuller "English prevails" statement for Spain and Latin
    America consumer law?
17. **Korean and Japanese pages (4 Dec 2026).** Terms, Privacy, Refunds, Support and Delete account exist at `/ko/` and `/ja/` as **machine translations of
    this English draft, not reviewed**; each page says so at the top and that the English prevails (`docs/I18N_KO_JA_REVIEW.md`). Is "the English prevails"
    enforceable against Korean and Japanese consumers, or must the local-language text be authoritative (Korea: Act on the Regulation of Terms and Conditions;
    Japan: Consumer Contract Act)? The Terms acceptance version was NOT raised; `pay_consent.VERSION` was not raised for the ko/ja checkout wording either.
18. **Japan, Act on Specified Commercial Transactions (特定商取引法).** Paid plans and credits sold to consumers in Japan need a 特定商取引法に基づく表記 notice
    (seller name, address, phone, representative, prices, payment timing, delivery, cancellation and returns) and, for subscriptions, the final confirmation
    screen rules (最終確認画面). None exists. Also: the Payment Services Act (資金決済法) for credit packs that never expire (前払式支払手段: is a filing needed
    above the threshold?), and the Electronic Consumer Contract Act.
19. **Japan, APPI (個人情報保護法).** Transfers to third parties in foreign countries (AWS regions, Stripe, the UK company) need the country, its data
    protection system and the recipient's measures to be disclosed (or consent). The Privacy Policy has no 保有個人データ section (who, address,
    representative, how to request disclosure, correction, stop of use). Is the Personal Information Protection Commission to be named next to the ICO?
20. **Korea, PIPA (개인정보 보호법).** Overseas transfer: each recipient's country, date and method of transfer, items, purpose, retention, and how to refuse;
    a domestic agent (국내대리인) for overseas providers above the thresholds; a named privacy officer (개인정보 보호책임자); separate consents; destruction
    "without delay" versus our retention periods (logs up to 430 days, CloudTrail 400 days, the 2-year free-credit fingerprint). Name the PIPC or KISA as authorities?
21. **Korea, E-Commerce Act (전자상거래법) and Content Industry Promotion Act.** A 7-day 청약철회 right with digital-content exceptions that must be shown before
    purchase (and a trial offered); our 14-day web refund sits beside it. The Korean pages use 청약철회 for "withdrawal": confirm it does not imply rights we
    do not grant, or grant them. Unfavourable Terms changes may need 30 days' notice (we say 14).
22. **App stores in Korea and Japan.** Store listings, age ratings and the in-app purchase texts (`frontend/src/data/legal/subscription.koja.ts`) in Korean and
    Japanese; Korea's Telecommunications Business Act on in-app payment choice (alternative payment): does the web checkout link have to be offered or
    forbidden in the Korean app? Age 18 self-declaration: enough under Korean youth-protection rules and the Japanese store ratings?

## 7. Not done here (by instruction)

- No change in `backend/` (the safety agent owns it) or `mobile/` (the iOS agent owns it). The apps link to the web pages (`videomk.com/terms`,
  `/privacy`, `/es/...`) and carry no copy of the text, so they need no change.
- No deploy. No live call (USD 0).

## 8. Credits explained without a rate (owner decision 4 Dec 2026, R535): for the legal reviewer

The owner decided that no text may relate credits to minutes of video (too many variables: length, look, quality, extras, attachments).
What changed in the Terms (en, es, ko, ja; `frontend/src/data/legal/terms*.ts`):

- Glance: "Credits pay for videos, at the public price list in section 5: 10 to 30 credits for each started minute in 1080p [...] and 60 in 4K"
  became "Credits pay for videos. The number of credits a video uses depends on what you ask for, such as its length, look, quality and
  extras, and the app shows the exact number before you tap Create: that number is the price you pay (section 5)."
- Section 5 "Credits and the price list" became "Credits and prices". The per-class table (real footage and photos 20, cartoon 20, sketch 30,
  own recording and presentations 10 credits for each started minute, 4K 60) and the worked example (2 min 10 s = 3 started minutes) are gone.
  The table keeps one row "A new video: the number of credits shown before you tap Create" and the free rows. The paragraph says nothing is
  charged until the person confirms, the number shown before Create is the price charged, a later price change does not touch a started video,
  and the plan allowances are in section 7 and on the plans page.
- Section 6: "The length you choose is the length we make and bill" became "[...] the length we make".

Questions for the reviewer:

1. **Price information before the contract.** UK CCRs 2013 (Sch. 2 (g)) and the EU CRD ask for the total price "or, where the nature of
   the goods or services is such that the price cannot reasonably be calculated in advance, the manner in which the price is to be calculated".
   We now publish no rate card; we rely on the exact credit price shown on the Create screen before each order (the order of a video is a
   separate contract performed with credits already held), and on the money price of plans and credit packs shown by the store or Stripe.
   Is this enough, or must the manner of calculation (the factors: length, look, quality, extras) be stated more precisely?
2. **Pre-contract information for credit purchases.** When credit packs go on sale, is "what a credit buys" information that must be given
   before payment? The plan page lists monthly allowances only.
3. **"Photos and videos you attach: No extra credits."** Long attached videos (watched sources) and some extras (cut-out, second voice,
   Studio voice, illustrations, documents past the free pages) do cost credits; each appears as its own line in the quote before Create.
   The row predates this change (left as it was). Should it say "photos and short videos" or be removed?
4. **"Nothing is charged until you confirm."** The credits are taken when the person confirms; the short countdown after the confirmation
   can still be cancelled with a full return. Is the wording accurate enough?
5. **Deployed state.** The site deploy of 4 Dec 2026 17:06 UTC (R535) published this wording on videomk.com and /es/. That site build
   (d310d3b6 + R532 + this change) already contained the rest of this 4 Dec draft (sections 23 to 26 and the other changes listed above):
   they were live before this deploy (since the R532 deploy at 16:38 UTC or earlier), although this document says "not deployed".
