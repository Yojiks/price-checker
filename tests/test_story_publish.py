from pathlib import Path

from app.story_publish import _privacy_rules, _select_story_paths


class _Types:
    class InputPrivacyValueAllowAll:
        pass

    class InputPrivacyValueAllowContacts:
        pass

    class InputPrivacyValueAllowCloseFriends:
        pass

    class InputPrivacyValueDisallowAll:
        pass


def test_story_privacy_rules_are_mapped_from_config_names():
    assert isinstance(_privacy_rules("all", _Types)[0], _Types.InputPrivacyValueAllowAll)
    assert isinstance(_privacy_rules("contacts", _Types)[0], _Types.InputPrivacyValueAllowContacts)
    assert isinstance(_privacy_rules("close_friends", _Types)[0], _Types.InputPrivacyValueAllowCloseFriends)
    assert isinstance(_privacy_rules("nobody", _Types)[0], _Types.InputPrivacyValueDisallowAll)


def test_select_story_paths_ordered_and_limited():
    paths = [Path("story_1.png"), Path("story_2.png"), Path("story_3.png")]

    assert _select_story_paths(paths, "ordered", 2) == paths[:2]


def test_select_story_paths_specific_story_ignores_count():
    paths = [Path("story_1.png"), Path("story_2.png"), Path("story_3.png")]

    assert _select_story_paths(paths, "2", 3) == [paths[1]]


def test_select_story_paths_random_uses_count():
    paths = [Path("story_1.png"), Path("story_2.png"), Path("story_3.png")]

    selected = _select_story_paths(paths, "random", 1)

    assert len(selected) == 1
    assert selected[0] in paths
