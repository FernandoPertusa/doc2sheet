from verify_rates import collect_figures, missing_figures, spanish_forms


def test_spanish_forms_groups_thousands_and_trims_zeros() -> None:
    assert spanish_forms("5101.20") == ["5.101,20", "5.101,2"]
    assert spanish_forms("5.50") == ["5,50", "5,5"]
    assert spanish_forms("14.00") == ["14,00", "14"]


def test_collect_figures_ignores_non_decimal_values() -> None:
    config = {"year": 2026, "url": "https://x/1.2", "a": {"b": ["4.70", {"c": "0.15"}]}, "d": None}
    assert collect_figures(config) == {"4.70", "0.15"}


def test_missing_figures_reports_derived_values() -> None:
    text = "el 1,46 por ciento a la parte que supere los 7.651,80 euros"
    config = {"over": "7651.80", "derived": "7651.81", "rate": "1.46"}
    assert missing_figures(config, text) == ["7651.81"]
