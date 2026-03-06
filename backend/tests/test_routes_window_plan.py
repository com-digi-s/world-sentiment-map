from backend.app.api.routes import _window_plan


def test_window_plan_short_window_uses_hourly_only():
    tmin, full_day_start, today_start, use_daily_marts = _window_plan(24)
    assert use_daily_marts is False
    assert tmin <= full_day_start
    assert full_day_start <= today_start


def test_window_plan_long_window_can_use_daily_marts():
    tmin, full_day_start, today_start, use_daily_marts = _window_plan(720)
    assert use_daily_marts is True
    assert tmin < full_day_start
    assert full_day_start < today_start
