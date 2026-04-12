from chemconsensus.config import Config
from chemconsensus.experiment_modes import build_config_for_mode


def test_build_config_preserves_disable_external_search():
    config = Config()
    config.disable_external_search = True

    mode_config = build_config_for_mode(config, "full_system")

    assert mode_config.disable_external_search is True


def test_build_config_allows_disable_external_search_override():
    config = Config()
    config.disable_external_search = True

    mode_config = build_config_for_mode(
        config,
        "full_system",
        disable_external_search=False,
    )

    assert mode_config.disable_external_search is False
