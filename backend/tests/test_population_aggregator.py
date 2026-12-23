from app.integrations.population.aggregator import aggregate_population_rows, validate_sigungu_total


def test_population_age_boundaries_and_100_plus():
    rows = [
        {
            "시도": "테스트도",
            "시군구": "테스트시",
            "읍면동": "경계동",
            "행정기관코드": "1",
            "총인구수": "1,000",
            "남자인구수": 500,
            "여자인구수": 500,
            "남자19세": 999,
            "여자19세": 999,
            "남자20세": 20,
            "여자20세": 21,
            "남자64세": 64,
            "여자64세": 65,
            "남자65세": 66,
            "여자65세": 67,
            "100세이상 남자": 3,
            "100세이상 여자": 4,
        }
    ]
    [dong] = aggregate_population_rows(rows)
    assert dong.male_20_64 == 84
    assert dong.female_20_64 == 86
    assert dong.male_65_plus == 69
    assert dong.female_65_plus == 71
    assert dong.total_population == 1000


def test_population_removes_summary_rows_and_validates_sigungu_total():
    rows = [
        {"시도": "A", "시군구": "B", "읍면동": "1동", "총인구수": 10, "남자인구수": 5, "여자인구수": 5},
        {"시도": "A", "시군구": "B", "읍면동": "합계", "총인구수": 999},
    ]
    population = aggregate_population_rows(rows)
    assert len(population) == 1
    validation = validate_sigungu_total(population, 12)
    assert validation.status == "mismatch"
    assert validation.difference == -2


def test_population_accepts_mois_exact_age_file_api_columns():
    row = {
        "시도명": "경상북도",
        "시군구명": "경산시",
        "읍면동명": "하양읍",
        "행정기관코드": 4729025000,
        "기준연월": "202605",
        "계": 1000,
        "남자": 500,
        "여자": 500,
        "19세남자": 999,
        "19세여자": 999,
        "20세남자": 20,
        "20세여자": 21,
        "64세남자": 64,
        "64세여자": 65,
        "65세남자": 66,
        "65세여자": 67,
        "109세남자": 2,
        "109세여자": 3,
        "110세이상 남자": 4,
        "110세이상 여자": 5,
    }

    [dong] = aggregate_population_rows([row])

    assert dong.dong == "하양읍"
    assert dong.admin_code == "4729025000"
    assert dong.reference_month == "202605"
    assert dong.male_20_64 == 84
    assert dong.female_20_64 == 86
    assert dong.male_65_plus == 72
    assert dong.female_65_plus == 75
    assert dong.total_population == 1000
