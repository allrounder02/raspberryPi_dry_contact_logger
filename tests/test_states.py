from main import read_fridge_states

def test_read_fridge_states():
    fridge_pins = {"f1": 17, "f2": 22}
    result = read_fridge_states(fridge_pins)

    assert isinstance(result, dict)
    assert "f1" in result
    assert "f2" in result
    assert result["f1"] in (0, 1)
