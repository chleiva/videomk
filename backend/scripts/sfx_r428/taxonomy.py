"""R428: the taxonomy of the sound-effects library, built by us (no online list was downloaded): from (a) what our own saved plans show on screen (scene types, topics: docs/SFX_LIBRARY_R428.md section 2)
and (b) general sound-design knowledge. Pure data.

RESTRAINT IS THE RULE (owner, 3 Dec 2026): the library is large so that the RIGHT sound can be found for a concept, not so that more sound is played. Every concept below is a plain, recognisable, pleasant
everyday sound. Nothing shrill, harsh, distorted, glitchy, creepy, cartoonish, tonal (no bells, chimes, dings, sparkles) and nothing musical. A clip that is not clean and recognisable is dropped later by the
quality filter (select.py), so a concept may end up with no clip at all: that is fine.

Line format (one concept per line, fields separated by "|"):
  id | name | source (what makes the sound, in the words a sound designer would use) | on-screen event or idea it stands for | intensity soft/medium/firm | mood tags | duration in seconds
`tier` of a group: "core" = the sounds the sparse default policy may place on director events (docs section 5); "content" = sounds that exist to match a thing the narration is about, played only when a scene
is marked for it and never by default.
"""
from typing import Any, Dict, List

# group id -> (name, tier, production clause appended to the prompts: what the recording is like and what it must NOT be)
GROUPS: Dict[str, Any] = {
    "ui": ("Interface taps and ticks", "core", "close microphone, dry, dead room, very fast decay, atonal, no ring, no pitch, no beep"),
    "transition": ("Whooshes and swipes", "core", "smooth, clean, soft broadband air, no pitch, no tone, no impact at the end, gentle fade in and out"),
    "impact": ("Soft impacts and thuds", "core", "muffled, rounded, short tail, close microphone, no boom, no distortion, no pitch"),
    "riser": ("Subtle risers", "core", "soft, quiet, no pitch, no tone, no music, ends cleanly in silence"),
    "paper": ("Paper and stationery", "core", "close microphone foley, dry, quiet room, no reverb"),
    "drawing": ("Drawing and writing", "core", "close microphone foley, dry, quiet room, no music, no voice"),
    "pop": ("Pops, drops and snaps", "core", "dry, short, soft, very fast decay, atonal, no pitch glide, not cartoonish"),
    "counting": ("Counting and time", "core", "tiny, dry, soft, even, atonal, no ring, no echo"),
    "camera": ("Camera and photo", "core", "close microphone, dry, mechanical, atonal, no electronic beep"),
    "typing": ("Typing and office", "core", "close microphone foley, dry, quiet room, soft"),
    "confirm": ("Soft completion", "core", "dry, muted, atonal, quiet, never a bell or chime"),
    "household": ("Home and household", "content", "natural close-microphone foley, dry, quiet room"),
    "kitchen": ("Kitchen and food", "content", "natural close-microphone foley, clean, quiet room"),
    "tools": ("Tools and workshop", "content", "natural foley, clean, controlled, not loud, not harsh"),
    "transport": ("Vehicles and travel", "content", "natural field or foley recording, clean, gentle, not loud"),
    "nature": ("Nature and weather", "content", "natural quiet field recording, clean, calm, no wind noise on the microphone, no music"),
    "animals": ("Animals", "content", "natural clean recording of a single animal, calm, no music, no background noise"),
    "people": ("People and crowd", "content", "natural clean recording, calm, no speech, no words, no laughter"),
    "sport": ("Sport and play", "content", "natural clean foley, short, single event, no crowd, no voice"),
    "money": ("Money and shopping", "content", "close microphone foley, dry, clean, no bell, no ding, no chime"),
    "comms": ("Messages and communication", "content", "close microphone foley, dry, soft, atonal, no ringtone, no beep"),
    "tech": ("Digital and devices", "content", "soft, clean, atonal, close microphone, no beep, no glitch, no distortion"),
    "emotion": ("Emotional beats", "content", "very soft, rounded, natural, quiet, no pitch, no music, nothing scary"),
    "percussive": ("Soft percussive one-shots", "content", "close microphone, dry, soft, short, single hit, no pitch, no music"),
    "science": ("Lab and science", "content", "close microphone foley, dry, clean, gentle, no tone"),
    "travel": ("Luggage and journeys", "content", "close microphone foley, dry, clean, quiet room"),
}

# fmt: off
CONCEPTS = """
ui|ui_soft_tick|a tiny plastic tap with a very fast decay|a list item or bullet appears|soft|neutral,clean,light|0.25
ui|ui_wood_tap|a muted finger tap on a smooth wooden desk|a list item appears (warm)|soft|warm,natural|0.25
ui|ui_felt_click|a felt-covered soft mechanical switch pressed once|a chip or option is selected|soft|neutral,quiet|0.25
ui|ui_ceramic_tick|a ceramic pen cap touching a table once|a short label appears|soft|light,crisp|0.2
ui|ui_rubber_tap|a soft rubber button pressed once|a button is pressed|soft|neutral,gentle|0.25
ui|ui_toggle_click|a small plastic toggle switch flipped once|a setting is turned on|soft|neutral,precise|0.25
ui|ui_toggle_off|a small plastic toggle switch flipped back once|a setting is turned off|soft|neutral,precise|0.25
ui|ui_touch_tap|a fingertip touching a glass screen once|a tap on a phone screen|soft|light,clean|0.2
ui|ui_double_tap|two quick soft fingertip taps on a desk|a double tap or a double step|soft|light,quick|0.4
ui|ui_card_flip_tap|a playing card tapped once on a felt table|a card appears|soft|neutral,soft|0.25
ui|ui_checkbox_tick|a soft dry click of a pen ticking a box on paper|a checklist item is ticked|soft|neutral,tidy|0.3
ui|ui_slider_click|three tiny plastic clicks of a small dial turned slowly|a slider or dial moves|soft|neutral,precise|0.6
ui|ui_swipe_soft|a fingertip swiping lightly across a glass screen|a swipe between cards|soft|light,smooth|0.4
ui|ui_scroll_tick|four very soft ratchet ticks of a scroll wheel|a list scrolls|soft|neutral,steady|0.7
ui|ui_select_thock|a soft low wooden thock of a block set on a table|an option is chosen|medium|warm,solid|0.3
ui|ui_page_dot_tap|a tiny soft tap of a fingernail on plastic|a page indicator moves|soft|light,tiny|0.2
ui|ui_drawer_slide_tick|a small drawer slid shut with a soft click|a panel closes|soft|neutral,smooth|0.4
ui|ui_press_release|a soft button pressed and released, two tiny clicks|a button press|soft|neutral,precise|0.3
ui|ui_snap_in|a plastic part snapping softly into place|a piece locks in|soft|neutral,satisfying|0.3
ui|ui_magnet_click|a small magnet clicking onto a metal plate|a card snaps to a grid|soft|neutral,tidy|0.25
ui|ui_velcro_soft|a short soft hook-and-loop strip pulled open a little|a tab opens|soft|neutral,textured|0.4
ui|ui_wood_block_tick|a small wooden block tapped once on a wood table|a marker lands|soft|warm,dry|0.25
ui|ui_pencil_tap|a pencil tapped once on a notebook|a note is added|soft|warm,light|0.25
ui|ui_glass_touch|a fingertip tapping a thick glass pane once|a window appears|soft|light,clean|0.25
ui|ui_keycap_tap|a single soft keycap tap on a quiet keyboard|a keystroke accent|soft|neutral,quiet|0.2
transition|whoosh_cloth_short|a sheet of fabric swung quickly through the air|a quick cut between scenes|soft|light,quick,airy|0.5
transition|whoosh_cloth_medium|a large cloth swung through the air with a smooth swell|a scene change|soft|smooth,airy|0.9
transition|whoosh_cloth_long|a large banner pulled slowly through the air, long smooth swell|a slow scene or chapter change|soft|calm,airy|1.5
transition|whoosh_air_short|a quick clean air swish from left to right|a quick whip|soft|clean,quick|0.5
transition|whoosh_air_medium|a clean air swish across the stereo field, swell and fade|a scene change|soft|clean,smooth|0.9
transition|whoosh_air_long|a long clean air sweep gliding across the stereo field|a map move or camera travel|soft|calm,wide|1.5
transition|whoosh_wind_short|a hand waved fast past a microphone|a quick move|soft|light,natural|0.45
transition|whoosh_wind_medium|a gentle sweep of wind passing a microphone|a gentle scene change|soft|calm,natural|0.9
transition|whoosh_wind_long|a calm long breath of wind passing a microphone|a slow transition|soft|calm,natural|1.5
transition|whoosh_left_to_right|a soft air pass moving from the left speaker to the right|an element slides in from the left|soft|smooth,directional|0.7
transition|whoosh_right_to_left|a soft air pass moving from the right speaker to the left|an element slides in from the right|soft|smooth,directional|0.7
transition|whoosh_up|a soft air pass rising upward|an element rises|soft|smooth,light|0.7
transition|whoosh_down|a soft air pass falling downward|an element drops|soft|smooth,soft|0.7
transition|swipe_paper_slide|a sheet of paper slid quickly across a table|a card slides in|soft|dry,tactile|0.5
transition|swipe_sleeve|a coat sleeve brushed through the air once|a swipe|soft|soft,natural|0.4
transition|swipe_curtain|a light curtain pulled aside on a rail|a reveal|soft|calm,smooth|1.0
transition|swish_brush|a soft broom brush swept once through the air|a wipe transition|soft|soft,airy|0.6
transition|whoosh_page_wind|a gust of air that ruffles a few pages|a section change in a story|soft|calm,natural|1.0
transition|whoosh_hand_pass|a hand passed quickly over a microphone windscreen|a fast wipe|soft|light,quick|0.4
transition|whoosh_bag_swing|a lightweight nylon bag swung once through the air|a bouncy cut|soft|light,playful|0.5
transition|whoosh_breath_in|a soft slow breath of air drawn in, no voice|a scene opens|soft|calm,intimate|0.9
transition|whoosh_distant_pass|a soft distant air pass that fades far away|a scene drifts away|soft|calm,far|1.4
transition|slide_door_soft|a sliding wooden door gliding shut softly|a section closes|soft|calm,solid|1.0
transition|zoom_air_in|a soft air swell that rushes gently toward the listener|a zoom in|soft|smooth,forward|0.8
transition|zoom_air_out|a soft air swell that gently recedes away|a zoom out|soft|smooth,backward|0.8
transition|wipe_cloth_snap|a cloth pulled taut and snapped lightly|a hard cut with a snap|medium|crisp,clean|0.4
transition|rush_soft_noise|a soft filtered noise rush with a smooth round end|a fast cut montage|soft|quick,smooth|0.6
transition|glide_long_soft|a very long soft glide of air in the room|a long camera drift|soft|calm,wide|2.0
transition|flip_book_riffle|the pages of a small book riffled quickly with a thumb|a quick sequence of pictures|soft|light,quick|0.8
impact|thud_soft_low|a muffled low impact with a short tail|a title lands|medium|solid,rounded|0.8
impact|thud_book_drop|a heavy book dropped flat on a wooden table|a big number or fact lands|medium|dull,solid|0.7
impact|thud_mallet_drum|a padded low drum hit with a soft mallet|a chapter title lands|medium|warm,round|0.8
impact|thud_sub_air|a soft low-frequency hit with a little air|a title card hit|medium|deep,subtle|0.9
impact|thud_pillow|a pillow dropped on a bed|a soft landing|soft|soft,gentle|0.5
impact|thud_cardboard_box|a cardboard box set down on a floor|an object arrives|soft|dull,natural|0.5
impact|thud_wood_block|a wooden block dropped on a carpet|an object lands|soft|dull,warm|0.4
impact|thud_door_close_soft|a heavy wooden door closed gently|an ending or a closing|medium|solid,final|0.9
impact|thud_cabinet|a kitchen cabinet door closed softly|a small closing|soft|neutral,domestic|0.5
impact|thud_leather_bag|a leather bag set down on a table|an object arrives|soft|warm,heavy|0.6
impact|thud_sandbag|a small sand bag dropped on the ground|a weight lands|medium|dull,heavy|0.6
impact|thud_soft_double|two soft muffled low hits, one after the other|two beats|medium|solid,measured|1.0
impact|knock_wood_single|a single knuckle knock on a wooden door|a knock, an arrival|medium|natural,clear|0.4
impact|knock_wood_triple|three polite knuckle knocks on a wooden door|someone arrives|medium|natural,polite|1.2
impact|knock_table_soft|a soft knock on a table with a knuckle|a point is made|soft|natural,warm|0.4
impact|stamp_rubber|a rubber stamp pressed firmly on paper|approved, a stamp lands|medium|firm,office|0.5
impact|stamp_date|a hand date stamp pressed once on a notepad|a date marked|medium|firm,office|0.4
impact|hit_felt_hammer|a felt-covered hammer tapping a wooden board once|a point is driven home|medium|soft,firm|0.5
impact|impact_stone_soft|a small stone set down on a stone floor|a landmark placed|soft|natural,dry|0.5
impact|impact_sofa_sit|a person sitting down on a sofa, soft cushion sound|someone settles|soft|soft,domestic|0.7
impact|impact_foot_step|one soft footstep on a wooden floor|a step|soft|natural,calm|0.4
impact|impact_hand_on_table|an open hand set flat on a wooden table|emphasis, hands on the table|medium|firm,natural|0.4
impact|impact_book_close|a thick hardcover book closed with a soft thump|a chapter ends|medium|calm,final|0.6
impact|impact_suitcase_set|a suitcase set down on a floor|arrival|medium|dull,solid|0.6
impact|impact_cushion_punch|a fist pressed into a soft cushion once|a soft emphasis|soft|soft,muffled|0.4
impact|impact_wooden_crate|a small wooden crate set down on a floor|delivery|medium|hollow,dry|0.6
impact|impact_gym_mat|a sports bag dropped on a mat|a soft landing|soft|dull,soft|0.5
impact|impact_snow_pat|a pat of a hand on a pile of soft snow|a soft landing|soft|muffled,soft|0.4
impact|impact_leaf_pile|an armful of dry leaves dropped on the ground|a soft landing|soft|natural,soft|0.8
riser|riser_air_soft|filtered air noise slowly swelling over one and a half seconds then ending cleanly|a chapter is about to start|soft|subtle,calm|1.6
riser|riser_wind_swell|a gentle swell of wind building quiet tension|a title is about to appear|soft|subtle,calm|1.6
riser|riser_reverse_noise|a very quiet reversed soft noise swell without pitch|a reveal is coming|soft|subtle,soft|1.4
riser|riser_rumble_low|a quiet low rounded rumble that grows softly|a heavy topic begins|soft|deep,calm|1.8
riser|riser_cloth_pull|a cloth pulled slowly across a table that picks up speed|a slow build before a reveal|soft|natural,subtle|1.4
riser|riser_paper_shuffle|a stack of paper riffled slowly then faster|a list builds up|soft|dry,light|1.4
riser|riser_breath_in|a soft slow intake of air without voice|a thoughtful pause before a point|soft|calm,intimate|1.2
riser|riser_brush_roll|a soft brush rolling slowly over a drum skin, growing a little|a soft build|soft|warm,subtle|1.6
riser|riser_distant_train|a distant soft train rumble growing a little|a journey begins|soft|calm,far|2.0
riser|riser_wave_swell|a gentle sea wave swelling quietly on sand|a calm opening|soft|calm,natural|2.0
riser|riser_room_tone_up|a quiet room tone slowly growing then cut to silence|the moment before a statement|soft|subtle,calm|1.5
riser|riser_soft_sweep_up|a very soft airy upward sweep with no pitch|a section rises|soft|light,subtle|1.0
paper|paper_page_turn_thick|a single page of a thick paper book turned slowly|a page turns, a sketch page changes|soft|calm,tactile|1.0
paper|paper_page_flip_quick|a crisp quick flip of a notebook page|a quick page change|soft|crisp,light|0.5
paper|paper_sheets_slide|a few sheets of paper slid across a wooden table|papers move|soft|dry,soft|0.9
paper|paper_sketch_lift|a sheet of sketch paper lifted and set down on a desk|a new board starts|soft|dry,soft|1.0
paper|paper_rustle_light|light rustle of a single sheet held in two hands|a card appears|soft|dry,light|0.7
paper|paper_crumple_small|a small piece of paper crumpled slowly in one hand|an idea discarded|soft|dry,natural|0.9
paper|paper_tear_slow|a sheet of paper torn slowly in half|a break, a split|medium|dry,firm|0.9
paper|paper_tear_small|a small strip torn quickly from a page|a small cut|soft|dry,quick|0.4
paper|paper_fold|a sheet of paper folded once with a crease|something is folded|soft|dry,tidy|0.6
paper|paper_stack_tap|a stack of papers tapped upright on a desk|papers gathered|soft|dry,tidy|0.6
paper|paper_shuffle|a stack of papers shuffled in two hands|papers sorted|soft|dry,busy|0.9
paper|paper_newspaper_flip|a newspaper page flipped open|a news item opens|soft|dry,crisp|0.8
paper|paper_newspaper_fold|a newspaper folded and set down|news is over|soft|dry,calm|1.0
paper|paper_envelope_slide|an envelope slid across a table|a letter arrives|soft|dry,smooth|0.6
paper|paper_envelope_open|an envelope opened with a finger|a letter opens|soft|dry,tactile|0.7
paper|paper_cardstock_flip|a stiff card flipped over on a table|a card turns|soft|crisp,firm|0.4
paper|paper_sticky_peel|a sticky note peeled from a pad|a note is added|soft|dry,light|0.5
paper|paper_sticky_press|a sticky note pressed onto a wall|a note is stuck|soft|dry,soft|0.4
paper|paper_tape_pull|a strip of adhesive tape pulled from a roll|something is taped|soft|dry,textured|0.8
paper|paper_stapler|a desktop stapler pressed once|a document is stapled|medium|firm,office|0.4
paper|paper_hole_punch|a two-hole paper punch pressed once|a document filed|medium|firm,office|0.5
paper|paper_clip_drop|a metal paper clip dropped on a desk|a small item lands|soft|light,tiny|0.3
paper|paper_binder_snap|a ring binder closed with a snap|a folder closes|medium|firm,office|0.5
paper|paper_folder_slide|a manila folder slid across a desk|a file is handed over|soft|dry,smooth|0.7
paper|paper_book_open|a hardcover book opened and the cover laid flat|a story begins|soft|calm,warm|0.9
paper|paper_book_pages_fan|the pages of a paperback fanned once with a thumb|time passes|soft|dry,light|0.8
paper|paper_notebook_close|a notebook closed softly|a note ends|soft|calm,soft|0.5
paper|paper_brown_bag|a brown paper bag opened with a rustle|something is revealed|soft|dry,natural|0.8
paper|paper_tissue|a tissue paper sheet unfolded softly|a gentle reveal|soft|airy,soft|0.8
paper|paper_card_deal|a playing card dealt across a table|a card dealt|soft|crisp,light|0.4
paper|paper_card_shuffle|a deck of cards shuffled once|a mix, a reshuffle|soft|crisp,busy|1.2
drawing|marker_scribble_fast|a felt-tip marker drawing quick scribbled lines on paper|something is sketched quickly|soft|lively,dry|1.2
drawing|marker_underline|a thick marker underlining a word with one smooth stroke|a word is underlined|soft|confident,smooth|0.8
drawing|marker_circle|a marker drawing one round circle around a word on paper|a word is circled|soft|confident,smooth|0.8
drawing|marker_arrow|a marker drawing a short straight line and two quick strokes|an arrow is drawn|soft|quick,confident|0.8
drawing|marker_dot|a single marker dot pressed onto paper|a point is marked|soft|neat,small|0.25
drawing|marker_whiteboard_stroke|a dry-erase marker making one smooth stroke on a whiteboard|a line is drawn on the board|soft|smooth,light|0.8
drawing|marker_whiteboard_write|a dry-erase marker writing a short word on a whiteboard|a word is written|soft|neat,light|1.2
drawing|marker_cap_click|a marker cap pressed back on with a small click|drawing ends|soft|tidy,small|0.3
drawing|marker_cap_pop|a marker cap pulled off with a small pop|drawing starts|soft|tidy,small|0.3
drawing|pencil_shade_fast|a pencil shading fast strokes on rough paper|an area is shaded|soft|scratchy,light|1.2
drawing|pencil_line|a pencil drawing one long straight line along a ruler|a line is drawn|soft|smooth,light|0.8
drawing|pencil_write|a pencil writing a short sentence on paper|a note is written|soft|scratchy,light|1.5
drawing|pencil_sharpen|a pencil twisted in a small sharpener|preparing to draw|soft|natural,small|1.2
drawing|pencil_tap_paper|a pencil tapping twice on a notebook|thinking, a point|soft|light,thoughtful|0.4
drawing|chalk_line|a stick of chalk drawing one line on a blackboard|a line on the blackboard|soft|dry,textured|0.9
drawing|chalk_write|a stick of chalk writing a few letters on a blackboard|words on the blackboard|soft|dry,textured|1.3
drawing|chalk_tap|a stick of chalk tapped once on a blackboard|a point on the board|soft|dry,light|0.2
drawing|chalk_eraser|a felt eraser wiped across a blackboard|the board is cleaned|soft|dry,soft|1.2
drawing|brush_paint_stroke|a wet paintbrush stroke across thick paper|a stroke of paint|soft|wet,smooth|1.0
drawing|brush_dab|a wet brush dabbed on paper|a spot of paint|soft|wet,soft|0.4
drawing|eraser_rub|a rubber eraser rubbed on paper|something is erased|soft|dry,natural|0.9
drawing|highlighter_stroke|a highlighter pen drawn along a line of text|a phrase is highlighted|soft|smooth,light|0.8
drawing|ruler_slide|a plastic ruler slid on paper|measuring|soft|dry,light|0.5
drawing|pen_ballpoint_write|a ballpoint pen signing a signature on paper|a signature|soft|scratchy,small|1.0
drawing|pen_click|a retractable ballpoint pen clicked once|a pen is ready|soft|neat,small|0.2
drawing|pen_gel_scribble|a gel pen scribbling a small doodle on paper|a doodle|soft|light,lively|1.0
drawing|crayon_scribble|a wax crayon scribbling on rough paper|a child draws|soft|textured,playful|1.2
drawing|stylus_glass|a stylus drawing a quick line on a glass tablet|a digital line is drawn|soft|smooth,light|0.8
pop|pop_bubble_soft|a soft dry bubble pop with a very fast decay|a sticker or chip appears|soft|light,small|0.3
pop|pop_cork|a cork gently pulled from a bottle neck|a pop of attention|soft|small,natural|0.3
pop|pop_felt_tap|a muffled tap landing on a felt cloth|a sticker lands|soft|soft,dull|0.3
pop|pop_pin_cork|a pin pressed into a cork board with a soft thud and a tiny click|a pin drops on a map|soft|precise,small|0.35
pop|pop_pin_map_firm|a push pin pressed firmly into a thick paper map|a place is marked|medium|precise,firm|0.35
pop|pop_suction|a small rubber suction cup pressed on glass and released|a sticker pressed|soft|light,small|0.3
pop|pop_cheek_soft|a soft pop of air from a finger in a cheek, no voice|a light surprise|soft|playful,small|0.2
pop|pop_bubble_wrap_single|a single bubble wrap bubble popped|a small point|soft|light,crisp|0.25
pop|pop_blister|a single soft blister pack press|an item appears|soft|light,crisp|0.25
pop|pop_water_drop|a single water drop falling into a bowl of water|a drop appears|soft|calm,natural|0.5
pop|pop_water_bloop|a small round bloop of a finger dipped in water|a droplet lands|soft|light,natural|0.35
pop|pop_wood_clack|a single wooden clack of two blocks|a marker placed|soft|dry,clear|0.25
pop|snap_fingers_single|a single finger snap|a quick point|soft|crisp,human|0.3
pop|snap_fingers_double|two quick finger snaps|a call to attention|soft|crisp,human|0.5
pop|snap_twig|a thin dry twig snapped once|a break|medium|natural,dry|0.3
pop|snap_peg|a wooden clothes peg snapped onto a rope|a clip attaches|soft|dry,small|0.3
pop|snap_button|a coat button snapped shut|a fastener closes|soft|small,tidy|0.3
pop|snap_press_stud|a metal press stud snapped together|a fastener closes|soft|crisp,small|0.3
pop|snap_lid|a plastic lid snapped onto a tub|a lid closes|soft|tidy,small|0.4
pop|click_pen_cap_pop|a pen cap pushed into place with a soft pop|a pen is capped|soft|tidy,small|0.3
counting|tick_clock_slow|a single soft tick of a slow wall clock|a second passes|soft|tiny,calm|0.25
counting|tick_clock_pair|a soft tick and tock of a mechanical clock|time passes|soft|tiny,steady|0.5
counting|tick_counter_hand|a single click of an old mechanical hand counter|a counter goes up|soft|muted,small|0.25
counting|tick_odometer|a single tiny plastic ratchet click of a rolling odometer wheel|a number changes|soft|small,even|0.2
counting|tick_odometer_run|six quiet even clicks of a rolling odometer in one second|a number counts up|soft|small,steady|1.0
counting|tick_counter_run_fast|a fast run of tiny soft clicks of a small mechanical counter|a number counts up fast|soft|small,quick|1.0
counting|tick_stopwatch|a single soft click of a mechanical stopwatch button|a timer starts|soft|crisp,small|0.2
counting|tick_stopwatch_run|a stopwatch ticking softly for one second|a timer runs|soft|tiny,steady|1.0
counting|tick_wrist_watch|a wrist watch ticking softly close to the microphone|time passes|soft|tiny,calm|1.0
counting|tick_kitchen_timer|a wind-up kitchen timer ticking softly|a countdown|soft|natural,small|1.2
counting|tick_calendar_flip|a page of a wall calendar flipped over|a date changes|soft|dry,tidy|0.5
counting|tick_flip_board|a single flap of a split-flap display turning|a number or a name flips|soft|mechanical,crisp|0.3
counting|tick_flip_board_run|several flaps of a split-flap display turning|a value updates|soft|mechanical,busy|1.0
counting|tick_abacus_bead|a single wooden bead slid on an abacus|a count|soft|dry,small|0.25
counting|tick_abacus_run|five wooden beads slid on an abacus|counting|soft|dry,steady|0.9
counting|tick_dial_turn|a rotary dial wheel turning with soft ratchet clicks|a dial moves|soft|mechanical,steady|0.8
counting|tick_comb_flick|a thumb flicking along the teeth of a plastic comb|a quick count|soft|light,quick|0.5
counting|tick_metronome_wood|a single wooden click of a mechanical beat keeper, no pitch|a beat|soft|dry,steady|0.25
camera|camera_dslr_shutter|a single clean mechanical shutter click-clack of a DSLR camera|a photograph is shown|medium|crisp,clean|0.4
camera|camera_film_shutter|a soft mechanical snap of a vintage film SLR shutter|a photograph is shown, old photo|soft|warm,crisp|0.4
camera|camera_compact_shutter|a short soft click of a compact camera shutter|a photograph appears|soft|light,clean|0.3
camera|camera_film_advance|a film camera advance lever turned once|the next photo|soft|mechanical,warm|0.6
camera|camera_film_rewind|a film camera rewind crank turning slowly|a series of photos ends|soft|mechanical,calm|1.2
camera|camera_polaroid_eject|an instant camera ejecting a photo|a snapshot appears|soft|mechanical,light|1.2
camera|camera_slide_projector|a slide projector advancing to the next slide with a click|the next picture|soft|mechanical,warm|0.6
camera|camera_lens_cap|a lens cap pressed on a camera lens|a camera put away|soft|small,tidy|0.3
camera|camera_zoom_motor|a soft camera lens motor zooming in a little|a zoom|soft|mechanical,small|0.8
camera|camera_focus_tick|a soft camera autofocus motor adjusting once|focus|soft|mechanical,small|0.4
camera|camera_burst_short|three quick soft camera shutter clicks|several photos|soft|crisp,quick|0.7
camera|camera_card_door|a camera memory card door closed with a click|a camera set up|soft|small,tidy|0.3
camera|camera_tape_deck_click|a cassette tape deck button pressed down|a recording starts|soft|mechanical,warm|0.4
camera|camera_clapperboard|a film clapperboard clapped once|a film scene begins|firm|crisp,clear|0.4
typing|typing_laptop_burst|a burst of eight fast soft keystrokes on a laptop keyboard|text is typed|soft|busy,quiet|1.3
typing|typing_mech_soft_burst|a short burst of keystrokes on a mechanical keyboard with soft switches|text is typed|soft|busy,warm|1.3
typing|typing_membrane_slow|slow thoughtful typing of a few soft keystrokes on a quiet keyboard|a word is typed slowly|soft|calm,quiet|1.5
typing|typing_single_key|a single soft key press on a mechanical keyboard|a keystroke|soft|neutral,small|0.2
typing|typing_enter_key|the enter key pressed once on a keyboard|a line is entered|soft|firm,small|0.25
typing|typing_space_bar|the space bar pressed once on a keyboard|a word break|soft|dull,small|0.25
typing|typing_typewriter_key|a single key strike of a manual typewriter|a typed letter|medium|mechanical,warm|0.3
typing|typing_typewriter_burst|a burst of manual typewriter key strikes|a typed line|medium|mechanical,busy|1.2
typing|typing_typewriter_return|a typewriter carriage pushed back to the start of the line, no bell|a new line|medium|mechanical,warm|0.9
typing|typing_mouse_click|a single soft computer mouse click|a click|soft|neutral,small|0.15
typing|typing_mouse_double|two quick soft computer mouse clicks|a double click|soft|neutral,quick|0.4
typing|typing_trackpad_click|a laptop trackpad pressed once|a click|soft|dull,small|0.2
typing|typing_calculator_keys|five soft keypresses on a desktop calculator|a calculation|soft|office,busy|1.2
typing|typing_adding_machine|an old adding machine printing a short line|a total|medium|mechanical,office|1.2
typing|typing_phone_keys|three soft taps on a phone screen keyboard|a message is typed|soft|light,quick|0.8
typing|typing_printer_run|a small office printer printing one page|a document prints|medium|office,steady|2.0
typing|typing_desk_drawer|a desk drawer opened and closed|a file is stored|soft|natural,office|1.0
typing|typing_pen_drop|a pen dropped on a desk|a small drop|soft|light,small|0.3
typing|typing_office_chair|an office chair rolled a little and creaking softly|someone sits down|soft|natural,quiet|1.0
typing|typing_laptop_close|a laptop lid closed softly|work done|soft|calm,final|0.5
typing|typing_laptop_open|a laptop lid opened|work begins|soft|calm,small|0.6
typing|typing_usb_plug|a USB stick plugged into a laptop port with a small click|a device connects|soft|precise,small|0.3
typing|typing_scanner_pass|a flatbed scanner moving once across a page|a document is scanned|soft|steady,mechanical|1.8
typing|typing_headphones_set|headphones set down on a desk|a pause|soft|soft,small|0.4
confirm|confirm_latch_close|a quiet latch closing smoothly with one soft click|a task is done|soft|calm,satisfying|0.5
confirm|confirm_thump_click|a gentle low felt thump followed by a tiny soft click|a step is completed|soft|calm,satisfying|0.6
confirm|confirm_air_tap|a gentle air puff and a muted tap|a step is completed (light)|soft|light,calm|0.5
confirm|confirm_box_lid|a wooden box lid closed softly|a section is complete|soft|warm,solid|0.5
confirm|confirm_lock_turn|a key turned once in a door lock|unlocked, solved|medium|precise,natural|0.6
confirm|confirm_safe_door|a heavy safe door closed with a soft clunk|secured, done|medium|solid,final|0.8
confirm|confirm_click_double|two soft precise clicks of a pen|checked and confirmed|soft|neat,small|0.5
confirm|confirm_seal_press|a soft press that seals a plastic bag|sealed|soft|tidy,small|0.5
confirm|confirm_ratchet_lock|a ratchet strap locking with two soft clicks|fixed in place|soft|precise,solid|0.6
confirm|confirm_book_tap|a closed book tapped flat once with a hand|that is that|soft|calm,final|0.4
confirm|confirm_cabinet_click|a cabinet door magnet catching with a soft click|put away|soft|tidy,small|0.4
confirm|confirm_cap_screw|a bottle cap screwed shut with a few soft ticks|closed|soft|small,tidy|0.7
household|home_door_open|a wooden interior door opened with a soft latch click|someone enters|soft|natural,calm|1.0
household|home_door_close|a wooden interior door closed gently|someone leaves|soft|natural,calm|0.9
household|home_front_door_close|a front door closed firmly|arriving home|medium|solid,natural|1.0
household|home_keys_jingle_soft|a small bunch of keys set down on a table without ringing|arriving home|soft|natural,small|0.7
household|home_key_lock|a house key turned in a lock|locking up|medium|precise,natural|0.8
household|home_light_switch|a wall light switch flicked once|a light goes on|soft|crisp,small|0.2
household|home_drawer_open|a wooden drawer pulled open|a drawer opens|soft|natural,calm|0.8
household|home_drawer_close|a wooden drawer pushed shut|a drawer closes|soft|natural,calm|0.7
household|home_curtain_pull|a curtain pulled across its rail|a room darkens|soft|calm,smooth|1.2
household|home_window_open|a wooden window sash opened|fresh air|soft|natural,calm|1.0
household|home_faucet_run|a kitchen faucet running water into a sink for two seconds|washing up|soft|natural,steady|2.0
household|home_faucet_drip|a single drip of a faucet into a sink|a quiet kitchen|soft|natural,quiet|0.5
household|home_kettle_boil|an electric kettle coming to the boil|tea time|medium|natural,warm|2.0
household|home_kettle_click|an electric kettle switching off with a click|water is hot|soft|crisp,small|0.3
household|home_cup_saucer|a ceramic cup set on a saucer|a cup of tea|soft|warm,small|0.4
household|home_cup_table|a ceramic mug set on a wooden table|a coffee break|soft|warm,small|0.4
household|home_chair_pull|a wooden chair pulled out from a table|sitting down|soft|natural,calm|0.9
household|home_bed_sheet|a bed sheet shaken out and settled|morning|soft|soft,calm|1.2
household|home_vacuum_far|a vacuum cleaner running quietly in a far room|housework|soft|steady,far|2.0
household|home_pendulum_clock|a slow wooden pendulum clock ticking|a quiet living room|soft|calm,steady|1.5
household|home_fridge_door|a refrigerator door opened and shut|looking for food|soft|natural,domestic|1.2
household|home_microwave_door|a microwave door closed with a click|reheating|soft|natural,small|0.4
household|home_washing_machine_start|a washing machine starting its soft hum|laundry|soft|steady,domestic|2.0
household|home_slippers_walk|soft slippers walking on a wooden floor|a quiet morning|soft|calm,soft|1.5
household|home_toothbrush|a toothbrush brushing teeth, quiet|morning routine|soft|small,domestic|1.5
household|home_zipper_short|a short jacket zipper pulled up|getting dressed|soft|small,natural|0.7
household|home_shoe_laces|a shoelace pulled tight|getting ready|soft|small,natural|0.6
household|home_hanger_slide|a metal clothes hanger slid along a rail|choosing clothes|soft|small,natural|0.7
household|home_tap_water_glass|water poured into a glass|a drink of water|soft|natural,calm|1.5
kitchen|kitchen_pour_water|water poured steadily from a jug into a glass|a drink is poured|soft|natural,calm|1.5
kitchen|kitchen_pour_coffee|coffee poured into a ceramic cup|morning coffee|soft|warm,natural|1.5
kitchen|kitchen_pour_milk|milk poured into a bowl of cereal|breakfast|soft|natural,calm|1.5
kitchen|kitchen_chop_veg|a knife chopping a carrot on a wooden board, five even chops|cooking|medium|natural,busy|1.5
kitchen|kitchen_chop_single|a single knife chop on a wooden board|a cut|medium|natural,crisp|0.3
kitchen|kitchen_sizzle_pan|vegetables sizzling softly in a pan|cooking|medium|natural,warm|2.0
kitchen|kitchen_boil_pot|water boiling gently in a pot|cooking|soft|natural,steady|2.0
kitchen|kitchen_stir_pot|a wooden spoon stirring soup in a pot|cooking|soft|natural,calm|1.5
kitchen|kitchen_ice_glass|ice cubes dropped in a glass|a cold drink|soft|crisp,light|0.8
kitchen|kitchen_fizz_soda|a can of soda opened with a soft fizz|a drink is opened|medium|crisp,light|1.2
kitchen|kitchen_cork_wine|a cork drawn from a wine bottle, then a quiet pour|a celebration begins|medium|natural,warm|1.2
kitchen|kitchen_cutlery_plate|a fork set down on a ceramic plate|a meal|soft|small,natural|0.4
kitchen|kitchen_cutlery_clink_soft|two spoons touched lightly in a bowl|a meal, laying the table|soft|small,natural|0.4
kitchen|kitchen_plate_stack|ceramic plates stacked on a counter|clearing the table|soft|natural,domestic|0.8
kitchen|kitchen_egg_crack|an egg cracked on the edge of a bowl|cooking|soft|small,natural|0.4
kitchen|kitchen_whisk|a whisk beating in a metal bowl|cooking|soft|busy,natural|1.5
kitchen|kitchen_oven_door|an oven door opened and closed|baking|soft|natural,domestic|1.2
kitchen|kitchen_toaster_pop|a toaster lever pushed down then toast popping up|breakfast|soft|natural,warm|1.5
kitchen|kitchen_crunch_apple|a bite into a crisp apple|eating|soft|crisp,natural|0.7
kitchen|kitchen_crunch_cereal|cereal crunching in a bowl|breakfast|soft|crisp,natural|1.2
kitchen|kitchen_peel_orange|an orange peeled slowly|a fruit is peeled|soft|natural,fresh|1.2
kitchen|kitchen_salt_shake|a salt shaker shaken twice over a plate|seasoning|soft|light,natural|0.7
kitchen|kitchen_pepper_mill|a pepper mill turned a few times|seasoning|soft|mechanical,natural|1.2
kitchen|kitchen_jar_open|a glass jar lid twisted open with a soft pop|a jar opens|soft|natural,small|0.6
kitchen|kitchen_tin_open|a metal food can opened with a ring pull|a can opens|medium|natural,crisp|0.8
kitchen|kitchen_bread_slice|a bread knife slicing a loaf|bread|soft|natural,calm|1.5
kitchen|kitchen_butter_spread|a knife spreading butter on toast|breakfast|soft|natural,small|1.0
kitchen|kitchen_honey_drip|honey dripping slowly from a spoon into a jar|sweetness|soft|calm,soft|1.5
kitchen|kitchen_wine_glass_set|a wine glass set on a table|a toast ends|soft|small,natural|0.4
kitchen|kitchen_dish_wash|dishes being washed in a sink, soft water and ceramic|after dinner|soft|calm,domestic|2.0
kitchen|kitchen_popcorn|popcorn popping in a pot, softly|a film night|medium|natural,playful|2.0
kitchen|kitchen_blender_short|a small blender running for one second|a smoothie|medium|steady,domestic|1.2
tools|tools_hammer_nail|a hammer driving a nail into a wooden board, three strikes|building|medium|natural,firm|1.2
tools|tools_hammer_single|a single hammer strike on a wooden board|building|medium|natural,firm|0.3
tools|tools_saw_wood|a hand saw cutting through a wooden plank|carpentry|medium|natural,steady|1.8
tools|tools_sanding|sandpaper rubbed on a wooden board|finishing|soft|natural,steady|1.5
tools|tools_screwdriver|a screwdriver turning a screw into wood|fixing|soft|natural,steady|1.2
tools|tools_drill_short|a cordless drill running for one second|drilling|medium|mechanical,short|1.0
tools|tools_ratchet|a ratchet wrench clicking through a few turns|repair|soft|mechanical,steady|1.0
tools|tools_wrench_set|a metal wrench set down on a workbench|repair|medium|solid,small|0.4
tools|tools_toolbox_open|a metal toolbox opened with a latch click|starting a job|medium|natural,solid|0.8
tools|tools_tape_measure|a tape measure pulled out and locked|measuring|soft|mechanical,crisp|1.0
tools|tools_tape_measure_retract|a tape measure retracting|measuring done|soft|mechanical,quick|0.8
tools|tools_shovel_dirt|a shovel digging into soft earth|gardening|medium|natural,steady|1.0
tools|tools_rake_leaves|a rake dragged over dry leaves|autumn garden|soft|natural,calm|1.5
tools|tools_watering_can|water poured from a watering can onto soil|gardening|soft|natural,calm|2.0
tools|tools_garden_shears|garden shears snipping twice|pruning|medium|crisp,natural|0.6
tools|tools_scissors_paper|scissors cutting once through paper|a cut|soft|crisp,small|0.4
tools|tools_glue_squeeze|a glue bottle squeezed once|crafting|soft|small,natural|0.5
tools|tools_wood_plane|a hand plane shaving a wooden board|carpentry|soft|natural,smooth|1.2
tools|tools_chisel_tap|a chisel tapped once with a wooden mallet|carving|medium|natural,firm|0.4
tools|tools_nail_box_shake|a small box of nails shaken once|supplies|soft|natural,small|0.6
tools|tools_wheelbarrow|a wheelbarrow rolled over gravel|moving materials|soft|natural,steady|1.5
tools|tools_ladder_set|an aluminium ladder set down on gravel|a job starts|medium|natural,solid|0.8
transport|transport_car_pass_soft|a car passing by on a quiet road|a street scene|soft|calm,natural|2.0
transport|transport_car_door|a car door closed firmly|arriving by car|medium|solid,natural|0.7
transport|transport_car_start|a car engine starting and idling quietly|a trip starts|medium|natural,steady|2.0
transport|transport_indicator_tick|a car indicator ticking four times|turning|soft|steady,small|1.8
transport|transport_seatbelt_click|a car seat belt clicked in|setting off|soft|crisp,small|0.4
transport|transport_train_pass|a train passing at a distance on a railway|a train journey|medium|natural,steady|3.0
transport|transport_train_door|a train door closing with a soft hiss|boarding a train|medium|natural,crisp|1.2
transport|transport_train_tracks_loop|a train rolling gently over tracks, inside a carriage|a journey|soft|calm,steady|3.0
transport|transport_bicycle_pass|a bicycle riding past on a road, tyres only, no bell|a cyclist|soft|calm,natural|1.8
transport|transport_bicycle_chain|a bicycle chain ticking while freewheeling|cycling|soft|steady,natural|1.5
transport|transport_boat_water|a small boat hull lapping on calm water|a boat trip|soft|calm,natural|2.5
transport|transport_boat_oars|oars dipping into water, two strokes|rowing|soft|calm,natural|2.0
transport|transport_plane_cabin|an aeroplane cabin with a soft steady engine hum|a flight|soft|calm,steady|3.0
transport|transport_plane_overhead|a distant aeroplane passing high overhead|travel|soft|far,calm|3.0
transport|transport_bus_door|a bus door opening with a soft hiss|boarding a bus|medium|natural,crisp|1.2
transport|transport_tram_pass|a tram passing slowly with soft rails|city travel|medium|natural,steady|2.5
transport|transport_footsteps_street|slow footsteps on a quiet pavement|walking in a city|soft|calm,natural|2.0
transport|transport_horse_cart|a horse and cart on a cobbled road, slow|old times|soft|calm,natural|2.5
transport|transport_motorbike_far|a motorbike passing far away on a road|a road|soft|far,natural|2.0
transport|transport_trolley_station|a trolley bag rolling on a station floor|a station|soft|natural,steady|1.5
transport|transport_gravel_car|tyres rolling slowly over a gravel drive|arriving|soft|calm,natural|2.0
nature|nature_rain_light|light rain falling on leaves|a rainy scene|soft|calm,natural|3.0
nature|nature_rain_window|rain tapping softly on a window|indoors on a rainy day|soft|calm,cosy|3.0
nature|nature_rain_puddle|a single footstep in a shallow puddle|rain, walking|soft|natural,small|0.6
nature|nature_wind_trees|a gentle wind moving through leafy trees|a forest|soft|calm,natural|3.0
nature|nature_wind_grass|a soft breeze moving through tall grass|a meadow|soft|calm,natural|3.0
nature|nature_thunder_distant|a soft distant rumble of thunder rolling away|a storm far away|soft|deep,far|3.0
nature|nature_waves_gentle|small waves washing softly onto a sandy beach|the sea|soft|calm,natural|3.0
nature|nature_wave_single|one wave rolling up a sandy shore and retreating|the sea|soft|calm,natural|2.5
nature|nature_stream|a small stream running over stones|a mountain stream|soft|calm,natural|3.0
nature|nature_waterfall_far|a waterfall heard from a distance|a waterfall|soft|calm,natural|3.0
nature|nature_fire_crackle|a small campfire crackling softly|a camp fire|soft|warm,cosy|3.0
nature|nature_fire_pop|a single soft pop of a burning log|a fire|soft|warm,small|0.4
nature|nature_leaves_rustle|dry leaves rustled by a hand|autumn|soft|dry,natural|1.2
nature|nature_footsteps_gravel|slow footsteps on a gravel path|a walk|soft|natural,calm|2.0
nature|nature_footsteps_grass|soft footsteps on dewy grass|a walk in a park|soft|natural,calm|2.0
nature|nature_footsteps_snow|slow footsteps on crunchy snow|winter|soft|natural,crisp|2.0
nature|nature_footsteps_forest|footsteps on a forest floor with twigs and leaves|a forest walk|soft|natural,calm|2.0
nature|nature_footsteps_sand|soft footsteps on dry sand|a beach walk|soft|natural,calm|2.0
nature|nature_snow_crunch|a single boot stepping into fresh snow|winter|soft|crisp,natural|0.5
nature|nature_ice_crack_small|a thin sheet of ice cracking softly|a freezing morning|soft|crisp,natural|0.8
nature|nature_stone_toss_water|a small stone dropped into a still pond|a ripple|soft|calm,natural|0.8
nature|nature_pebbles_beach|pebbles rolling in a retreating wave|a pebble beach|soft|calm,natural|2.0
nature|nature_branch_creak|a tree branch creaking softly in the wind|a forest|soft|natural,quiet|1.5
nature|nature_meadow_quiet|the soft quiet air of a meadow with a faint breeze|a calm outdoor place|soft|calm,natural|3.0
nature|nature_river_boat_wash|small waves of a river lapping against a bank|a river|soft|calm,natural|3.0
nature|nature_rain_roof|steady rain on a tin roof|a rainy night|soft|calm,cosy|3.0
nature|nature_hail_light|light hail pattering on a window|a shower|soft|natural,busy|2.0
nature|nature_wind_mountain|a soft wind over open mountain ground|the mountains|soft|calm,wide|3.0
nature|nature_desert_wind|a soft dry wind over sand|a desert|soft|dry,calm|3.0
nature|nature_cave_drip|slow water drips echoing in a cave|a cave|soft|calm,quiet|2.5
nature|nature_swamp_quiet|soft water and quiet insects at dusk|a wetland|soft|calm,natural|3.0
nature|nature_morning_birds_soft|a few small birds singing softly far away in the morning|morning outdoors|soft|calm,fresh|3.0
nature|nature_crickets_soft|soft crickets in a summer night|a summer night|soft|calm,warm|3.0
nature|nature_bee_pass|a bee flying past a flower|a garden|soft|light,natural|1.5
nature|nature_frog_pond|a single frog croak at a quiet pond|a pond|soft|natural,small|1.0
nature|nature_owl_soft|an owl calling softly far away at night|a night forest|soft|calm,far|2.0
animals|animal_dog_bark_single|a single friendly dog bark|a dog|medium|natural,friendly|0.7
animals|animal_dog_pant|a dog panting softly|a dog at rest|soft|natural,calm|1.5
animals|animal_dog_paws|a dog's paws walking on a wooden floor|a dog at home|soft|natural,small|1.5
animals|animal_cat_meow_soft|a cat meowing once softly|a cat|soft|natural,gentle|0.8
animals|animal_cat_purr|a cat purring quietly|a calm cat|soft|natural,calm|2.0
animals|animal_horse_hooves_walk|a horse walking slowly on a dirt road|a horse|soft|natural,calm|2.0
animals|animal_horse_snort|a horse snorting softly|a horse|soft|natural,calm|0.8
animals|animal_cow_far|a cow lowing far away in a field|a farm|soft|natural,far|2.0
animals|animal_sheep_flock|a flock of sheep bleating softly in a field|a pasture|soft|natural,calm|2.0
animals|animal_hen_cluck|a hen clucking softly|a farm|soft|natural,small|1.0
animals|animal_rooster_far|a rooster crowing far away in the morning|morning on the farm|medium|natural,far|2.0
animals|animal_bird_wings|a bird flapping its wings once while taking off|a bird|soft|natural,light|0.8
animals|animal_pigeon_coo|a pigeon cooing softly|a city square|soft|natural,calm|1.5
animals|animal_seagull_far|a seagull calling far away over the sea|the coast|soft|natural,far|1.5
animals|animal_horse_whinny_soft|a horse whinnying softly|a horse|soft|natural,gentle|1.2
people|people_footsteps_two|two people walking in step on a pavement|a walk together|soft|natural,calm|2.0
people|people_clap_single|a single clap of two hands|a point is made|medium|crisp,human|0.3
people|people_applause_small|a small group applauding politely|a small success|medium|warm,human|2.5
people|people_applause_light|light applause from a few people, short|a success|soft|warm,human|1.8
people|people_crowd_murmur|a quiet murmur of a small crowd with no clear words|a public place|soft|calm,natural|3.0
people|people_cafe_ambience|a quiet cafe with cups, distant chatter without words|a cafe|soft|calm,cosy|3.0
people|people_breath_out|a soft exhale of air through the nose, no voice|relief|soft|calm,intimate|0.9
people|people_exhale_calm|a soft slow exhale of air|a calm moment|soft|calm,intimate|1.2
people|people_hands_rub|two hands rubbed together|anticipation|soft|natural,small|0.8
people|people_cloth_rustle|clothing rustling as someone moves|a person moves|soft|natural,soft|1.0
people|people_chair_creak|a wooden chair creaking softly as someone leans back|thinking|soft|natural,quiet|0.9
people|people_high_five|two palms meeting in a high five|a success together|medium|crisp,human|0.3
people|people_door_knock_small|a polite knock on an office door|a visitor|soft|natural,polite|0.7
people|people_handshake|two hands shaking with a soft cloth rustle|a deal, a greeting|soft|natural,human|0.8
people|people_pat_back|a friendly pat on a shoulder|encouragement|soft|natural,human|0.4
sport|sport_ball_bounce|a basketball bouncing three times on a wooden court|basketball|medium|natural,steady|1.5
sport|sport_ball_bounce_single|a single bounce of a basketball on a court|a ball|medium|natural,crisp|0.5
sport|sport_tennis_hit|a tennis ball hit once with a racket|tennis|medium|crisp,natural|0.4
sport|sport_tennis_bounce|a tennis ball bouncing once on a court|tennis|soft|crisp,natural|0.4
sport|sport_football_kick|a football kicked once on grass|football|medium|natural,firm|0.5
sport|sport_golf_putt|a golf ball tapped by a putter|golf|soft|crisp,natural|0.4
sport|sport_ping_pong_rally|a table tennis ball rallying a few strokes|table tennis|soft|crisp,quick|1.5
sport|sport_swing_creak|a playground swing creaking back and forth|a playground|soft|natural,calm|2.0
sport|sport_skateboard_roll|a skateboard rolling on pavement|skating|soft|natural,steady|1.5
sport|sport_running_steps|running footsteps on a track|running|soft|natural,steady|1.5
sport|sport_swim_stroke|a swimmer's arm entering water twice|swimming|soft|natural,steady|1.5
sport|sport_water_splash_small|a small splash of a hand in a pool|swimming|soft|natural,light|0.8
sport|sport_jump_rope|a skipping rope turning on the ground three times|exercise|soft|natural,steady|1.2
sport|sport_dumbbell_set|a dumbbell set down on a gym floor|training|medium|solid,natural|0.6
sport|sport_arrow_release|a bow string released with a soft thwip|archery|medium|crisp,natural|0.5
money|money_coins_drop|a few coins dropped onto a wooden table|money|soft|natural,light|0.8
money|money_coin_single|a single coin dropped on a table, no ring|a coin|soft|natural,small|0.4
money|money_coin_stack|a stack of coins pushed across a table|saving|soft|natural,light|0.8
money|money_coins_jar|coins dropped into a glass jar|savings|soft|natural,light|0.8
money|money_banknotes_count|banknotes counted between fingers|counting money|soft|dry,busy|1.5
money|money_banknote_flick|a single banknote flicked taut|a payment|soft|crisp,small|0.4
money|money_drawer_open|a cash drawer sliding open with a soft clunk, no bell|a sale|medium|mechanical,office|0.8
money|money_card_swipe|a payment card swiped through a reader|a payment|soft|crisp,small|0.6
money|money_card_tap_table|a plastic card set down on a table|a purchase|soft|small,dry|0.3
money|money_shopping_bag|a paper shopping bag rustled and set down|shopping|soft|dry,natural|1.0
money|money_receipt_tear|a till receipt torn off a printer|a receipt|soft|dry,small|0.6
money|money_wallet_snap|a leather wallet snapped shut|a payment done|soft|natural,small|0.4
money|money_piggy_bank|a single coin dropped into a ceramic piggy bank|saving|soft|natural,small|0.5
comms|comms_envelope_drop|a letter dropped into a metal mail box|a letter is sent|soft|natural,small|0.6
comms|comms_phone_table_vibrate|a phone vibrating once on a wooden table|a message arrives|soft|natural,small|0.8
comms|comms_phone_set_down|a phone set down on a wooden table|a call ends|soft|natural,small|0.3
comms|comms_phone_pickup|a handset lifted from a desk phone cradle|a call starts|soft|natural,small|0.5
comms|comms_phone_hangup|a handset set back in the cradle|a call ends|soft|natural,small|0.4
comms|comms_message_swish|a soft air swish with a tiny tap|a message is sent|soft|light,quick|0.5
comms|comms_letter_seal|an envelope flap licked and pressed down|a letter is sealed|soft|dry,small|0.6
comms|comms_stamp_postage|a postage stamp pressed onto an envelope|a letter is sent|soft|dry,small|0.4
comms|comms_parcel_set|a parcel set down on a doorstep|a delivery|medium|dull,natural|0.6
comms|comms_door_taps|two taps on a front door|a visitor|soft|natural,polite|0.6
comms|comms_radio_dial|a radio dial turned with soft clicks|tuning in|soft|mechanical,warm|1.2
comms|comms_walkie_click|a walkie talkie button pressed once, no beep|a message|soft|crisp,small|0.3
comms|comms_device_pocket|a small device dropped in a pocket|received|soft|dull,small|0.4
comms|comms_mailbox_flap|a mail slot flap clapped shut|post arrives|soft|natural,small|0.5
tech|tech_hdd_click|a single soft click of a hard drive|a file saves|soft|small,mechanical|0.3
tech|tech_relay_clunk|a small electric relay clunking once|a switch engages|soft|small,mechanical|0.3
tech|tech_fan_spin_up|a small computer fan spinning up softly|a device starts|soft|steady,soft|1.5
tech|tech_power_button|a computer power button pressed once|a device starts|soft|small,crisp|0.3
tech|tech_loading_ticks|ten soft even ticks like a small progress wheel|loading|soft|steady,tiny|1.5
tech|tech_data_ticks_fast|many tiny soft ticks in fast sequence|data processing|soft|busy,tiny|1.2
tech|tech_cable_plug|an audio cable plugged into a jack|connecting|soft|small,crisp|0.3
tech|tech_cable_unplug|an audio cable unplugged from a jack|disconnecting|soft|small,crisp|0.3
tech|tech_sd_card|a memory card pushed into a slot|storage|soft|small,crisp|0.3
tech|tech_case_snap|a hard plastic case snapped shut|a device closes|soft|small,crisp|0.3
tech|tech_battery_snap|a battery pushed into a compartment|power|soft|small,crisp|0.3
tech|tech_servo_short|a small servo motor turning briefly|a robot moves|soft|small,mechanical|0.6
tech|tech_motor_hum_soft|a small electric motor humming softly|a machine runs|soft|steady,soft|2.0
tech|tech_record_sleeve|a record sleeve slid out of a cardboard cover|music begins|soft|dry,small|0.8
tech|tech_headphone_jack|a headphone jack plugged in with a soft click|listening|soft|small,crisp|0.3
tech|tech_drive_open|a disc tray sliding out softly|a device opens|soft|mechanical,small|1.0
tech|tech_touchscreen_swipe|a finger swiping on a phone screen twice|swiping|soft|light,smooth|0.6
tech|tech_keycard_tap|a plastic key card tapped on a reader|access|soft|small,crisp|0.3
tech|tech_switch_panel|three rocker switches flipped one after another|a panel powers up|soft|small,mechanical|0.9
tech|tech_server_room_soft|a quiet room of computers with soft steady fans|data centre|soft|steady,far|3.0
emotion|emotion_swell_low|a very soft low rounded swell that fades away|a serious point|soft|serious,calm|1.8
emotion|emotion_exhale_release|a long soft exhale of air, relief|relief|soft|calm,gentle|1.5
emotion|emotion_heartbeat_soft|two soft heartbeats, rounded and quiet|suspense, a heartbeat|soft|serious,quiet|1.2
emotion|emotion_curtain_reveal|a heavy curtain pulled aside smoothly|a reveal|soft|calm,smooth|1.5
emotion|emotion_breath_catch|a soft sharp intake of air, no voice|a mild surprise|soft|light,small|0.5
emotion|emotion_page_settle|a book page settling flat after a turn|a quiet pause|soft|calm,quiet|0.8
emotion|emotion_room_hush|the soft air of a quiet room after sound ends|a silence|soft|calm,quiet|1.5
emotion|emotion_cloth_drop|a soft cloth dropped on a floor|an ending|soft|soft,calm|0.7
emotion|emotion_wind_empty|a soft slow breath of wind through an empty hall|loneliness|soft|calm,wide|2.0
emotion|emotion_footstep_slow|two slow soft footsteps on a wooden floor|a thoughtful walk|soft|calm,serious|1.5
emotion|emotion_candle_blow|a soft breath blowing out a candle|a quiet end|soft|calm,intimate|0.8
emotion|emotion_match_strike|a match struck and lit|a beginning, an idea|soft|warm,small|1.0
percussive|perc_kick_soft|a very soft muffled felt-mallet kick drum single hit|a beat lands|soft|warm,round|0.5
percussive|perc_brush_snare|a brush sweeping once across a snare drum skin|a soft swipe|soft|warm,soft|0.6
percussive|perc_shaker_single|a single soft egg shaker shake|a light accent|soft|light,small|0.3
percussive|perc_wood_block_dull|a dull hollow wooden block hit, no pitch|a beat|soft|dry,warm|0.3
percussive|perc_cardboard_tap|a cardboard box tapped with a finger|a light beat|soft|dry,small|0.25
percussive|perc_table_tap_two|two soft finger taps on a table|a rhythm|soft|dry,small|0.5
percussive|perc_book_slap|a hand slapping a closed book|a light emphasis|medium|dry,crisp|0.3
percussive|perc_leg_pat|a soft hand pat on a thigh|a light beat|soft|natural,small|0.3
percussive|perc_hand_drum_muted|a muted hand drum single hit, no pitch|a drumbeat|soft|warm,round|0.5
percussive|perc_foot_tap|a foot tapping once on a wooden floor|a beat|soft|natural,small|0.3
science|sci_glass_set|a glass test tube set into a wooden rack|a lab|soft|small,clean|0.4
science|sci_liquid_drip|a single liquid drop into a glass beaker|an experiment|soft|calm,small|0.5
science|sci_bubbling_soft|a liquid bubbling softly in a beaker|a reaction|soft|steady,natural|2.0
science|sci_pipette|a pipette squeezed and released|an experiment|soft|small,clean|0.5
science|sci_pour_flask|a liquid poured into a glass flask|an experiment|soft|calm,natural|1.2
science|sci_scale_set|a small object set down on a lab balance|measuring|soft|small,clean|0.3
science|sci_microscope_knob|a microscope focus knob turned slowly|observation|soft|mechanical,calm|0.9
science|sci_stir_rod|a glass rod stirring a liquid in a beaker|mixing|soft|small,calm|1.2
science|sci_lab_door|a lab fridge door opened and closed|a lab|soft|natural,domestic|1.0
science|sci_notebook_write|a pencil making a quick note on a lab notebook|recording|soft|small,light|0.8
science|sci_sand_pour|fine sand poured through a funnel onto a table|time or geology|soft|calm,natural|1.5
science|sci_magnet_stick|a magnet attaching to a steel plate|magnetism|soft|small,crisp|0.3
travel|travel_suitcase_zip|a suitcase zipper pulled around|packing|soft|natural,busy|1.2
travel|travel_suitcase_wheels|a suitcase rolled on a tiled floor|travelling|soft|natural,steady|1.5
travel|travel_suitcase_latch|a suitcase latch snapped shut|packed|soft|crisp,small|0.4
travel|travel_backpack_zip|a backpack zip pulled shut|ready to go|soft|natural,small|0.8
travel|travel_passport_stamp|a passport stamped once|border crossing|medium|firm,office|0.5
travel|travel_ticket_punch|a paper ticket punched once|a ticket is checked|medium|crisp,small|0.4
travel|travel_boarding_printer|a boarding pass printed on a small printer|checking in|soft|mechanical,small|1.2
travel|travel_hotel_key|a hotel key card tapped on a door lock, no beep|checking in|soft|small,crisp|0.4
travel|travel_map_unfold|a paper road map unfolded|planning a route|soft|dry,natural|1.5
travel|travel_map_fold|a paper map folded back|route planned|soft|dry,natural|1.0
travel|travel_camera_strap|a camera strap pulled over a shoulder|a tourist|soft|natural,small|0.6
travel|travel_boots_laces|hiking boots laced tight|a hike|soft|natural,small|0.8
"""
# fmt: on


def concepts() -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    seen = set()
    for line in CONCEPTS.strip().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        g, cid, source, event, intensity, mood, dur = [x.strip() for x in line.split("|")]
        assert g in GROUPS, (g, cid)
        assert cid not in seen, cid
        assert intensity in ("soft", "medium", "firm"), (cid, intensity)
        seen.add(cid)
        out.append({"id": cid, "group": g, "tier": GROUPS[g][1], "name": cid.replace("_", " "), "source": source, "event": event, "intensity": intensity, "mood": [m for m in mood.split(",") if m], "seconds": float(dur)})
    return out


def phrasings(c: Dict[str, Any]) -> List[str]:
    """Three prompt wordings per concept (the model answers differently to each): a plain description, the sound designer's brief with the group's production clause, and an isolated one-shot request."""
    clause = GROUPS[c["group"]][2]
    src = c["source"]
    cap = src[0].upper() + src[1:]
    return [
        f"{cap}, {clause}.",
        f"A clean, natural, well-recorded sound effect of {src}. {clause}. TrackType: SFX.",
        f"{cap}. A single isolated sound, no music, no speech, no background noise, {clause}.",
    ]


def jobs(seeds: int = 4) -> List[Dict[str, Any]]:
    out = []
    for i, c in enumerate(concepts()):
        for pi, p in enumerate(phrasings(c)):
            for k in range(seeds):
                out.append({"id": f"{c['id']}__p{pi + 1}_s{k + 1}", "concept": c["id"], "group": c["group"], "prompt": p, "prompt_index": pi + 1, "seed": 100000 + i * 100 + pi * 10 + k, "seconds": c["seconds"]})
    return out
