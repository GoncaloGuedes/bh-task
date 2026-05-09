from app.data.normalize import fold


def test_fold_strips_diacritics():
    assert fold("ÖSTERREICH") == "osterreich"
    assert fold("São João da Madeira") == "sao joao da madeira"


def test_fold_collapses_punctuation_and_spaces():
    assert fold("Avenida da Liberdade,  100,  Lisboa!") == "avenida da liberdade 100 lisboa"


def test_fold_handles_mixed_case():
    assert fold("aMsTeRdAm") == "amsterdam"


def test_fold_empty():
    assert fold("") == ""
    assert fold("   ") == ""
