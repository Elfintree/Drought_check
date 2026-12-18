from drought import texts as T
from drought.regions import _adj, district_genitive_short


def summary(**kw):
    s = {"assessed_years": 35, "drought_years_main": [2003, 2007, 2012, 2020, 2024],
         "severe_rank": [2020, 2007, 2024, 2012, 2003], "drought_first_half": [2003, 2007],
         "drought_second_half": [2012, 2020, 2024], "first_half": [1991, 2008], "years": [1991, 2026],
         "spring_years": [2003, 2020], "summer_years": [2007, 2010, 2012, 2015, 2024, 2025],
         "prelim_years": [], "gtk_norm": 0.65, "yields": None,
         "districts": [{"number": 1, "name_uk": "Баштанський", "drought_years": 7},
                       {"number": 2, "name_uk": "Вознесенський", "drought_years": 4}]}
    s.update(kw)
    return s


def test_plural():
    assert T.dry_years_phrase(1) == "1 посушливий рік"
    assert T.dry_years_phrase(3) == "3 посушливі роки"
    assert T.dry_years_phrase(5) == "5 посушливих років"
    assert T.dry_years_phrase(11) == "11 посушливих років"
    assert T.dry_years_phrase(22) == "22 посушливі роки"


def test_cases():
    assert _adj("Миколаївська", "ої") == "Миколаївської"
    assert district_genitive_short("Баштанський") == "Баштанського"


def test_join_and_numbers():
    assert T.join_list([2007, 2012, 2020]) == "2007, 2012 і 2020"
    assert T.num(-0.456, 2) == "−0,46"
    assert T.pct(-12.4, signed=True) == "−12 %"


def test_titles_follow_data():
    s = summary()
    assert T.slide1_title(s) == "5 посушливих років із 35, найсильніші — 2007, 2020 і 2024"
    assert "влітку" in T.slide3_title(s)
    s2 = summary(spring_years=[1, 2, 3, 4, 5, 6], summer_years=[1])
    assert "навесні" in T.slide3_title(s2)
    s3 = summary(drought_years_main=[], severe_rank=[])
    assert "жодного разу" in T.slide1_title(s3)
    assert T.slide4_title(s) == "Баштанський район сохне найчастіше: 7 сезонів із 35"
    tie = summary(districts=[{"number": 1, "name_uk": "А", "drought_years": 7},
                             {"number": 2, "name_uk": "Б", "drought_years": 4},
                             {"number": 3, "name_uk": "В", "drought_years": 7}])
    assert T.slide4_title(tie) == "Райони №1 і 3 сохнуть найчастіше: по 7 сезонів із 35"
    even = summary(districts=[{"number": 1, "name_uk": "А", "drought_years": 7},
                              {"number": 2, "name_uk": "Б", "drought_years": 6}])
    assert "однаково" in T.slide4_title(even)
    assert "усі райони" in T.slide2_title(even, [0.9, 1.0])


def test_tips_are_three_and_data_driven():
    tips = T.tips(summary())
    assert len(tips) == 3
    joined = " ".join(h + b for h, b in tips)
    assert "6 із 35" in joined               # літня посуха
    humid = T.tips(summary(gtk_norm=1.4, drought_years_main=[2015], spring_years=[], summer_years=[],
                           drought_first_half=[], drought_second_half=[2015],
                           districts=[{"number": 1, "name_uk": "А", "drought_years": 1}]))
    assert len(humid) == 3
    assert any("рідкісна" in h for h, _ in humid)


def test_yield_title():
    s = summary(yields={"crops": [{"crop": "Соняшник", "loss_pct": 31.0}, {"crop": "Пшениця", "loss_pct": 22.0}]})
    assert T.slide4_title(s) == "У посушливі роки урожайність нижча до 31 % (соняшник)"
