"""Create with photos or videos and no description (owner, 30 Nov 2026): the media is the brief, the launcher fills a neutral request in the person's language."""
import sf_launcher
from common import i18n


def test_media_alone_counts_as_own_media():
    assert sf_launcher._has_own_media({"media": ["a"]})
    assert sf_launcher._has_own_media({"library_media": ["a"]})
    assert sf_launcher._has_own_media({"video_assets": ["a"]})
    assert not sf_launcher._has_own_media({})
    assert not sf_launcher._has_own_media({"media": []})
    assert not sf_launcher._has_own_media({"media": "a"})


def test_the_default_request_exists_in_both_languages_and_passes_the_prompt_check():
    for loc in ("en", "es"):
        text = i18n.t("intake.default_media_prompt", loc)
        assert text != "intake.default_media_prompt"
        assert sf_launcher.validate_prompt({"prompt": text}) == text
    assert i18n.t("intake.default_media_prompt", "es") != i18n.t("intake.default_media_prompt", "en")


def test_a_request_without_media_still_needs_a_description():
    import pytest
    with pytest.raises(sf_launcher.BadRequest):
        sf_launcher.validate_prompt({"prompt": ""})
