from mc_api.convert import to_api


def test_a_valve_close_time_reaches_the_app_as_a_date():
    """Every `*_at` number becomes an ISO string, also inside a device's diagnostics (`closes_at` of a valve)."""
    out = to_api({"diagnostics": {"closes_at": 1790000000, "volume_l": 3, "closes_in_s": 5}})
    assert out["diagnostics"]["closes_at"] == "2026-09-21T14:13:20Z"
    assert out["diagnostics"]["volume_l"] == 3 and out["diagnostics"]["closes_in_s"] == 5
    assert to_api({"diagnostics": {"closes_at": None}}) == {"diagnostics": {"closes_at": None}}
