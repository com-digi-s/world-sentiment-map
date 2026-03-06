from backend.app.ingest.theme_interpretations import theme_interpretation


def test_theme_interpretation_uses_json_map_for_known_theme():
    assert theme_interpretation("WB_471_ECONOMIC_GROWTH") == "Economic Growth"


def test_theme_interpretation_fallback_for_unknown_theme():
    assert theme_interpretation("CUSTOM_THEME_X") == "Custom Theme X"
