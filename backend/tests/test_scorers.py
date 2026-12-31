"""The eval's graders need tests too: a grader that is too lenient hides regressions,
and one that is too strict reports failures that aren't real."""
from evals.scorers import contains, digits_equal, fuzzy, pan_equal, same_date, same_gender, within


def test_income_tolerance_is_one_percent():
    assert within(0.01)(1_500_000, 1_510_000)
    assert not within(0.01)(1_500_000, 1_265_000)  # picked Gross Total Income instead of Gross Salary
    assert not within(0.01)(1_500_000, None)


def test_ids_ignore_spacing_but_not_digits():
    assert digits_equal("987654321012", "9876 5432 1012")
    assert not digits_equal("987654321012", "987654321013")
    assert pan_equal("ABCPK1234F", "abcpk1234f")
    assert not pan_equal("ABCPK1234F", "ABCPK1234E")


def test_lenient_fields():
    assert fuzzy(0.9)("Aarav Kumar", "AARAV KUMAR")
    assert not fuzzy(0.9)("Aarav Kumar", "Madhur Jain")
    assert contains("Infosys Ltd.", "Infosys Ltd., Electronics City, Bengaluru 560100")
    assert not contains("Infosys Ltd.", "")
    assert same_date("1990-05-15", "15/05/1990")
    assert same_gender("male", "M")
