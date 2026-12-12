"""Country and region lookup used to check whether you can work from where a job is open."""
import re

REGION_OF: dict[str, list[str]] = {}
for region, names in {
    "Europe": "albania andorra austria belarus belgium bosnia-and-herzegovina bulgaria croatia cyprus czechia denmark estonia finland france germany greece hungary iceland ireland italy kosovo latvia liechtenstein lithuania luxembourg malta moldova monaco montenegro netherlands north-macedonia norway poland portugal romania russia serbia slovakia slovenia spain sweden switzerland ukraine united-kingdom turkey georgia armenia azerbaijan".split(),
    "North America": "united-states canada".split(),
    "Latin America": "mexico brazil argentina chile colombia peru uruguay costa-rica panama ecuador venezuela bolivia paraguay dominican-republic guatemala el-salvador honduras".split(),
    "Middle East": "iran iraq israel jordan lebanon saudi-arabia united-arab-emirates qatar kuwait bahrain oman turkey syria yemen egypt palestine".split(),
    "Asia": "india pakistan bangladesh sri-lanka nepal china japan south-korea taiwan hong-kong singapore malaysia indonesia thailand vietnam philippines kazakhstan uzbekistan georgia armenia azerbaijan".split(),
    "Africa": "nigeria kenya south-africa egypt morocco ghana ethiopia tunisia algeria tanzania uganda rwanda senegal".split(),
    "Oceania": "australia new-zealand".split(),
}.items():
    for n in names:
        REGION_OF.setdefault(n.replace("-", " "), []).append(region)

ALIASES = {
    "usa": "united states", "us": "united states", "u.s.": "united states", "u.s.a.": "united states", "america": "united states",
    "uk": "united kingdom", "england": "united kingdom", "scotland": "united kingdom", "wales": "united kingdom", "great britain": "united kingdom",
    "uae": "united arab emirates", "dubai": "united arab emirates", "czech republic": "czechia", "korea": "south korea",
    "turkiye": "turkey", "türkiye": "turkey", "persia": "iran", "holland": "netherlands",
}
SANCTIONED = {"iran", "russia", "syria", "cuba", "north korea", "belarus"}

REGION_WORDS: list[tuple[str, list[str]]] = [
    (r"\b(europe|european|eu)\b", ["Europe"]),
    (r"\bemea\b", ["Europe", "Middle East", "Africa"]),
    (r"\b(north america)\b", ["North America"]),
    (r"\bamericas\b", ["North America", "Latin America"]),
    (r"\b(latam|latin america)\b", ["Latin America"]),
    (r"\b(middle east|mena|gulf)\b", ["Middle East"]),
    (r"\b(asia|apac)\b", ["Asia"]),
    (r"\bafrica\b", ["Africa"]),
    (r"\b(oceania|anz)\b", ["Oceania"]),
]


def canon(name: str) -> str:
    n = re.sub(r"\s+", " ", name.strip().lower())
    return ALIASES.get(n, n)


def regions_of_countries(countries: set[str]) -> set[str]:
    return {r for c in countries for r in REGION_OF.get(c, [])}


def countries_in(text: str) -> set[str]:
    low = text.lower()
    found = set()
    for name in list(REGION_OF) + list(ALIASES):
        if re.search(rf"(?<![a-z]){re.escape(name)}(?![a-z])", low):
            found.add(canon(name))
    return found


def region_words_in(text: str) -> set[str]:
    low = text.lower()
    return {r for pat, regs in REGION_WORDS if re.search(pat, low) for r in regs}
