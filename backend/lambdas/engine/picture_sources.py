"""R521 (docs/PICTURES_CHOICE_BUILD_R521.md, the R519 design 4.4): the ONE allow-list of the places a picture of a video may come from, and the ladder that ends in a picture.

Owner, 4 Dec 2026: "web search may also bring photos if they are safe to use, from sources we have identified as safe". Safe = a machine-readable licence we already accept (CC0, CC BY, CC BY-SA
with attribution, US federal public domain), the attribution shown, the existing review (engine/stock.py) passed, and never a logo, a news photographer's picture, a screenshot of a site or the
face of a private person. A general web image search (Google, Bing, DuckDuckGo images, a search API's `include_images`) carries no licence: it is NOT on the list, and a test
(tests/test_pictures_choice_r521.py) reads every host the engine calls and fails on any image host outside this list. Real company logos are descoped (owner, 4 Dec 2026): Commons logos stay
refused (engine/wiki_media.py) and no logo service is ever called.

The ladder of a picture beat (each rung keeps the existing guards: R487 no repeat, R492 meaning, labels from the record, no face crops, no logos):
  1. the creator's own media (curate / own_media)
  2. stock photographs and archives: Openverse (CC), Wikimedia Commons, Pexels, Pixabay, Unsplash (last), NASA Images, the Smithsonian Open Access, the Library of Congress (engine/stock.py waterfall)
  3. our own catalog (engine/catalog_pick.py), free reuse
  4. a GENERIC stock clip (allowed again in a web-researched video with pictures On, labelled "Illustrative footage", never the event itself)
  5. ONE generated illustration for an abstract idea (engine/image_ondemand.py: catalog check first; at most 3 per video with the picture rule; labelled "Illustration"; kept in the catalog;
     Max and test accounts only; priced by its own line, common/pictures_choice.illustration_ref)
  6. only then a text scene over the video's own blurred picture (engine/backdrop_plan.py), and the beat is recorded as a shortfall ("partial: no safe picture"), never filled with a wrong picture.
"""
from typing import Dict, Tuple

# host -> (what it is, licence basis). Hosts of PICTURE files and picture APIs the engine may call. Anything else that serves pictures is not a source.
ALLOWED: Dict[str, Tuple[str, str]] = {
    "api.openverse.org": ("Openverse search (CC-licensed works)", "the licence of each result: CC0, the public-domain mark, CC BY, CC BY-SA behind its knob (engine/stock.py)"),
    "commons.wikimedia.org": ("Wikimedia Commons", "the file page's licence (logos refused: engine/wiki_media.py)"),
    "upload.wikimedia.org": ("Wikimedia Commons files", "as commons.wikimedia.org"),
    "en.wikipedia.org": ("Wikipedia page images (their Commons files)", "as commons.wikimedia.org"),
    "www.wikidata.org": ("Wikidata (which Commons file shows an entity)", "data CC0; the picture's own Commons licence"),
    "api.pexels.com": ("Pexels stock photos and clips", "the Pexels licence"),
    "www.pexels.com": ("Pexels pages", "the Pexels licence"),
    "pixabay.com": ("Pixabay stock photos and clips", "the Pixabay content licence"),
    "api.unsplash.com": ("Unsplash (last resort)", "the Unsplash licence, download tracked"),
    "unsplash.com": ("Unsplash pages", "the Unsplash licence"),
    "images-api.nasa.gov": ("NASA Image and Video Library", "US federal public domain (NASA media guidelines)"),
    "images-assets.nasa.gov": ("NASA image files", "US federal public domain"),
    "images.nasa.gov": ("NASA image pages", "US federal public domain"),
    "www.nasa.gov": ("NASA", "US federal public domain"),
    "api.si.edu": ("Smithsonian Open Access", "CC0 items only"),
    "ids.si.edu": ("Smithsonian image files", "CC0 items only"),
    "www.loc.gov": ("Library of Congress", "no known restrictions items only"),
    "api.openai.com": ("our generated illustrations (engine/image_ondemand.py)", "ours (common/ownership.py); labelled Illustration"),
}
# hosts the engine calls that are NOT picture sources (text research, models, licence pages, XML namespaces, examples)
NOT_PICTURES = frozenset({"api.tavily.com", "generativelanguage.googleapis.com", "creativecommons.org", "www.w3.org", "example.com", "127.0.0.1", "upload"})
# never a picture source: general web image search and logo services (no licence; logos descoped)
REFUSED = ("images.google", "google.com/images", "bing.com/images", "api.bing.microsoft.com", "duckduckgo.com", "serpapi.com", "logo.clearbit.com", "brandfetch", "logo.dev")


def allowed(host: str) -> bool:
    h = str(host or "").lower().strip()
    return h in ALLOWED and not any(r in h for r in REFUSED)
