"""A synthetic world of Buyers, Suppliers and the people around them.

Nothing here is real: every institution, company, person, address, school and ID number is
made up, and no record is attached to a real Buyer or Supplier (ADR-0001). The records
stand in for what oversight institutions could read from the registries:

- who runs or works for a company: the Central Registry and the Employment Service Agency;
- who heads a Buyer: the anti-corruption commission's register; who is its procurement
  officer: the notice; who sits on its evaluation committee: the Buyer's decision;
- who is whose parent, spouse or sibling: the civil registry;
- who lives at which address: the Ministry of Interior;
- who finished which school or faculty, and when: the Ministry of Education.

Every synthetic personal ID number (ЕМБГ) has a deliberately wrong check digit, so none of
them can be a real person's. People are joined across registries by that number, as the
institutions would: two people with the same name stay two people.

The world comes from a fixed seed, so every build gives the same people. A few cases are
planted (see `PLANTED`); the rest is random background.
"""

import hashlib
import hmac
import itertools
import random
from collections import defaultdict
from dataclasses import dataclass, field, replace
from datetime import date, timedelta
from functools import cache
from typing import Literal

Sex = Literal["f", "m"]
OrgKind = Literal["buyer", "supplier"]

BUYER_ROLES = ("head", "procurement_officer", "committee_member")
SUPPLIER_ROLES = ("owner", "director", "manager", "employee")

# Which registry each record would come from in production.
ROLE_SOURCES = {
    "head": "anticorruption_register",
    "procurement_officer": "procurement_notice",
    "committee_member": "buyer_decision",
    "owner": "central_registry",
    "director": "central_registry",
    "manager": "employment_agency",
    "employee": "employment_agency",
}
TIE_SOURCES = {
    "parent": "civil_registry",
    "spouse": "civil_registry",
    "sibling": "civil_registry",
    "same_address": "interior_ministry",
    "school_class": "education_ministry",
    "faculty_class": "education_ministry",
}

# The key behind the sandbox's Person Keys. In production the key is a secret kept out of
# the database and git (ADR-0004); here the ID numbers are synthetic, so it need not be.
_PERSON_KEY_SECRET = b"argos-sandbox-synthetic"

SEED = 20261212


@dataclass
class School:
    name: str
    year: int  # Year of graduation


@dataclass(eq=False)  # One person per record: compared by identity, never by value
class Person:
    id: str
    name: str
    sex: Sex
    birth_year: int
    embg: str
    city: str
    address: str
    school: School | None = None
    faculty: School | None = None

    @property
    def person_key(self) -> str:
        """The keyed hash of the ID number that joins records across registries."""
        digest = hmac.new(_PERSON_KEY_SECRET, self.embg.encode(), hashlib.sha256)
        return digest.hexdigest()[:12]


@dataclass(frozen=True)
class Organisation:
    id: str
    name: str
    kind: OrgKind
    city: str
    sector: str | None = None  # Suppliers only


@dataclass(frozen=True)
class Role:
    person_id: str
    organisation_id: str
    role: str

    @property
    def source(self) -> str:
        return ROLE_SOURCES[self.role]


@dataclass(frozen=True)
class Tie:
    """A tie between two people. For `parent`, `a` is the parent of `b`."""

    a: str
    b: str
    kind: str
    detail: str | None = None  # The shared address, school or faculty and year

    @property
    def source(self) -> str:
        return TIE_SOURCES[self.kind]


@dataclass(frozen=True)
class Award:
    """All the Contracts one Buyer signed with one Supplier."""

    buyer_id: str
    supplier_id: str
    contracts: int
    value_without_vat: float


@dataclass(frozen=True)
class Tender:
    """One synthetic Tender: its Buyer, the companies that bid and the one that won."""

    id: str
    number: str  # Marked "СИН-" so it can never be mistaken for a real notice number
    subject: str
    buyer_id: str
    bidders: tuple[str, ...]  # The winner first
    winner_id: str
    value_without_vat: float
    published: str  # ISO date


@dataclass
class World:
    organisations: list[Organisation] = field(default_factory=list)
    persons: list[Person] = field(default_factory=list)
    roles: list[Role] = field(default_factory=list)
    ties: list[Tie] = field(default_factory=list)
    tenders: list[Tender] = field(default_factory=list)
    awards: list[Award] = field(default_factory=list)  # The Tenders won, per pair


BUYERS = [
    ("b1", "Општина Алфа", "Алфа"),
    ("b2", "Општина Бета", "Бета"),
    ("b3", "ЈЗУ Општа болница Гама", "Гама"),
    ("b4", "ЈП Комунална хигиена Делта", "Делта"),
    ("b5", "Агенција за патишта Епсилон", "Епсилон"),
    ("b6", "ЈП Водовод Зета", "Зета"),
]
# Each Supplier: id, name, city and sector. Tenders are drawn from the winner's sector.
SUPPLIERS = [
    ("s1", "Тау Патишта ДООЕЛ", "Алфа", "roads"),
    ("s2", "Сигма Медикал ДОО", "Гама", "medical"),
    ("s3", "Омега Градба ДООЕЛ", "Бета", "construction"),
    ("s4", "Ро Чистота ДОО", "Делта", "cleaning"),
    ("s5", "Пи Информатика ДООЕЛ", "Епсилон", "it"),
    ("s6", "Ламбда Трејд ДОО", "Бета", "office"),
    ("s7", "Капа Енерџи ДООЕЛ", "Зета", "energy"),
    ("s8", "Ми Опрема ДОО", "Алфа", "office"),
    ("s9", "Ни Принт ДООЕЛ", "Зета", "print"),
    ("s10", "Кси Консалтинг ДОО", "Епсилон", "consulting"),
    ("s11", "Фи Хидро ДООЕЛ", "Зета", "water"),
    ("s12", "Хи Санитарија ДОО", "Гама", "medical"),
    ("s13", "Ета Електро ДООЕЛ", "Зета", "energy"),
    ("s14", "Тета Патна Градба ДОО", "Епсилон", "roads"),
    ("s15", "Јота Бау ДООЕЛ", "Алфа", "construction"),
    ("s16", "Пси Хигиена ДОО", "Делта", "cleaning"),
    ("s17", "Ипсилон Медика ДООЕЛ", "Гама", "medical"),
    ("s18", "Омикрон Софт ДОО", "Бета", "it"),
    ("s19", "Хидро Ламбда ДООЕЛ", "Зета", "water"),
    ("s20", "Ета Принт Сервис ДОО", "Алфа", "print"),
]
SUBJECTS = {
    "roads": [
        "Одржување на локални патишта", "Санација на ударни дупки", "Хоризонтална сигнализација",
    ],
    "medical": ["Медицински потрошен материјал", "Лабораториски реагенси", "Санитетски материјал"],
    "construction": ["Реконструкција на училиште", "Изградба на тротоари", "Адаптација на објект"],
    "cleaning": [
        "Чистење на јавни површини", "Собирање и транспорт на отпад", "Хемиски средства за чистење",
    ],
    "it": ["Компјутерска опрема", "Одржување на информациски систем", "Софтверски лиценци"],
    "office": ["Канцелариски материјал", "Канцелариски мебел", "Тонери и кертриџи"],
    "energy": ["Електрична енергија", "Јавно осветлување", "Горива за возниот парк"],
    "print": ["Печатење на обрасци", "Печатење на промотивни материјали"],
    "consulting": [
        "Консултантски услуги", "Изработка на студија", "Ревизија на проектна документација",
    ],
    "water": ["Цевки и фитинзи", "Водомери", "Одржување на водоводна мрежа"],
}  # fmt: skip

# Each Buyer's Contracts: the planted pairs first, the rest spread at random.
BUYER_CONTRACTS = {"b1": 12, "b2": 11, "b3": 14, "b4": 12, "b5": 15, "b6": 13}
PLANTED_AWARDS = {
    ("b1", "s1"): 9,
    ("b3", "s2"): 7,
    ("b2", "s3"): 5,
    ("b4", "s4"): 8,
    ("b5", "s5"): 5,
    ("b6", "s11"): 4,
    ("b2", "s6"): 3,
    ("b6", "s7"): 4,
}
# Two Bidders whose owners are brothers, both bidding in every Tender one of them wins here.
COVER_BIDS = ("b6", "s7", "s13")
# Pairs that must never have an Award: a strong tie with no money between the two sides.
NO_AWARD = {("b6", "s9")}

# What the planted cases are, for the tests and the docs. Each is a (Buyer, Supplier) pair.
PLANTED = {
    "spouse": ("b1", "s1"),  # The procurement officer's husband is the Supplier's manager
    "parent": ("b3", "s2"),  # The hospital director's father owns the Supplier
    "same_address": ("b2", "s3"),  # A committee member lives with the Supplier's director
    "two_ties": ("b4", "s4"),  # The head's sister is married to the Supplier's owner
    "same_person": ("b5", "s5"),  # A committee member is also the Supplier's employee
    "faculty_class": ("b6", "s11"),  # The procurement officer studied with the director
    "namesake": ("b2", "s6"),  # Same name on both sides, two different people: no tie
    "no_award": ("b6", "s9"),  # The head's brother owns the Supplier, which never bid there
}

MALE_NAMES = [
    "Александар", "Бојан", "Горан", "Драган", "Зоран", "Игор", "Марко", "Никола", "Петар",
    "Стефан", "Трајче", "Влатко", "Дејан", "Филип", "Илија", "Кире", "Методија", "Благоја",
    "Тони", "Васил",
]  # fmt: skip
FEMALE_NAMES = [
    "Ана", "Билјана", "Весна", "Елена", "Ивана", "Јасмина", "Марија", "Наташа", "Сашка",
    "Тања", "Катерина", "Снежана", "Ирена", "Милица", "Даниела", "Верица", "Лидија", "Софија",
]  # fmt: skip
SURNAMES = [
    ("Петровски", "Петровска"), ("Николовски", "Николовска"), ("Јовановски", "Јовановска"),
    ("Стојанов", "Стојанова"), ("Трајков", "Трајкова"), ("Димитриевски", "Димитриевска"),
    ("Илиевски", "Илиевска"), ("Георгиев", "Георгиева"), ("Ристов", "Ристова"),
    ("Велков", "Велкова"), ("Костовски", "Костовска"), ("Атанасов", "Атанасова"),
    ("Митрески", "Митреска"), ("Ангеловски", "Ангеловска"), ("Таневски", "Таневска"),
    ("Спасов", "Спасова"), ("Здравковски", "Здравковска"), ("Марковски", "Марковска"),
    ("Лазаревски", "Лазаревска"), ("Пешев", "Пешева"), ("Бошковски", "Бошковска"),
    ("Цветков", "Цветкова"), ("Јакимовски", "Јакимовска"), ("Наумов", "Наумова"),
]  # fmt: skip
STREETS = ["ул. Липа", "ул. Бор", "ул. Јавор", "ул. Даб", "ул. Бреза", "бул. Центар", "ул. Круша"]
SCHOOLS = [
    "Гимназија „Јавор“", "СОУ „Липа“", "СУГС „Бреза“", "СОУ „Даб“", "Гимназија „Бор“",
    "СЕУ „Круша“", "СОУ „Топола“", "Гимназија „Елка“",
]  # fmt: skip
FACULTIES = [
    "Градежен факултет, Универзитет „Алфа“",
    "Економски факултет, Универзитет „Алфа“",
    "Правен факултет, Универзитет „Бета“",
    "Медицински факултет, Универзитет „Бета“",
    "Факултет за информатика, Универзитет „Гама“",
    "Машински факултет, Универзитет „Гама“",
]


def surname(family: int, sex: Sex) -> str:
    male, female = SURNAMES[family]
    return male if sex == "m" else female


def synthetic_embg(rng: random.Random, birth_year: int, sex: Sex) -> str:
    """A 13-digit ЕМБГ in the real layout (birth date, region, sex and serial), with a check
    digit that is deliberately wrong, so that it can never be a real person's."""
    day, month = rng.randint(1, 28), rng.randint(1, 12)
    region = rng.randint(41, 49)
    serial = rng.randint(0, 499) + (500 if sex == "f" else 0)
    digits = f"{day:02d}{month:02d}{birth_year % 1000:03d}{region:02d}{serial:03d}"
    weights = [7, 6, 5, 4, 3, 2, 7, 6, 5, 4, 3, 2]
    remainder = 11 - sum(w * int(d) for w, d in zip(weights, digits, strict=True)) % 11
    valid = 0 if remainder > 9 else remainder
    return digits + str((valid + 1 + rng.randint(0, 8)) % 10)


def is_valid_embg(embg: str) -> bool:
    """Whether the ID number's check digit is right: never true for a synthetic one."""
    if len(embg) != 13 or not embg.isdigit():
        return False
    weights = [7, 6, 5, 4, 3, 2, 7, 6, 5, 4, 3, 2]
    remainder = 11 - sum(w * int(d) for w, d in zip(weights, embg, strict=False)) % 11
    return (0 if remainder > 9 else remainder) == int(embg[12])


class _Builder:
    def __init__(self, seed: int) -> None:
        self.rng = random.Random(seed)
        self.world = World()
        self._ids = itertools.count(1)
        self._house_numbers = itertools.count(3, 4)
        self.roles_filled: set[tuple[str, str]] = set()
        self.staff: dict[str, list[Person]] = defaultdict(list)  # Role holders by org

    # People and households

    def address(self, city: str) -> str:
        return f"{self.rng.choice(STREETS)} бр. {next(self._house_numbers)}, {city}"

    def person(
        self,
        first: str,
        family: int,
        sex: Sex,
        birth_year: int,
        city: str,
        *,
        address: str | None = None,
        educated: bool = True,
        faculty: bool | None = None,
    ) -> Person:
        person = Person(
            id=f"p{next(self._ids):03d}",
            name=f"{first} {surname(family, sex)}",
            sex=sex,
            birth_year=birth_year,
            embg=synthetic_embg(self.rng, birth_year, sex),
            city=city,
            address=address or self.address(city),
        )
        if educated:
            person.school = School(self.rng.choice(SCHOOLS), birth_year + 19)
            if faculty if faculty is not None else self.rng.random() < 0.6:
                person.faculty = School(self.rng.choice(FACULTIES), birth_year + 23)
        self.world.persons.append(person)
        return person

    def random_person(self, sex: Sex, city: str, birth_year: int | None = None) -> Person:
        first = self.rng.choice(MALE_NAMES if sex == "m" else FEMALE_NAMES)
        family = self.rng.randrange(len(SURNAMES))
        year = birth_year or self.rng.randint(1962, 1994)
        return self.person(first, family, sex, year, city)

    def tie(self, a: Person, b: Person, kind: str, detail: str | None = None) -> None:
        self.world.ties.append(Tie(a.id, b.id, kind, detail))

    def marry(self, a: Person, b: Person) -> None:
        self.tie(a, b, "spouse")
        b.address = a.address
        self.tie(a, b, "same_address", a.address)

    def parents_of(self, *children: Person, family: int | None = None) -> tuple[Person, Person]:
        child = children[0]
        family = family if family is not None else self.rng.randrange(len(SURNAMES))
        year = min(c.birth_year for c in children) - self.rng.randint(24, 32)
        father = self.person(
            self.rng.choice(MALE_NAMES), family, "m", year, child.city, educated=False
        )
        mother = self.person(
            self.rng.choice(FEMALE_NAMES), family, "f", year + 2, child.city, educated=False
        )
        self.marry(father, mother)
        for c in children:
            self.tie(father, c, "parent")
            self.tie(mother, c, "parent")
        for older, younger in itertools.combinations(children, 2):
            self.tie(older, younger, "sibling")
        return father, mother

    def give_role(self, person: Person, org: str, role: str) -> None:
        self.world.roles.append(Role(person.id, org, role))
        self.roles_filled.add((org, role))
        if person not in self.staff[org]:
            self.staff[org].append(person)

    # The planted cases

    def plant(self) -> None:
        # Spouse: Ana, procurement officer at Alfa, is married to Marko, a manager at Tau.
        marko = self.person("Марко", 0, "m", 1978, "Алфа", faculty=True)
        ana = self.person("Ана", 0, "f", 1981, "Алфа", faculty=True)
        self.marry(marko, ana)
        self.give_role(ana, "b1", "procurement_officer")
        self.give_role(marko, "s1", "manager")

        # Parent: Elena, director of the Gama hospital, is the daughter of Trajche, who owns
        # Sigma Medical. Her married name hides it.
        elena = self.person("Елена", 22, "f", 1975, "Гама", faculty=True)
        elena.faculty = School(FACULTIES[3], 1998)
        trajche, _ = self.parents_of(elena, family=4)
        trajche.name = "Трајче Трајков"
        elena.name = "Елена Цветкова"  # Took her husband's surname; born Трајкова
        self.give_role(elena, "b3", "head")
        self.give_role(trajche, "s2", "owner")
        self.give_role(trajche, "s2", "director")

        # Same address: Igor, on Beta's evaluation committee, lives with Biljana, Omega's
        # director. They are not married, so only the address joins them.
        igor = self.person("Игор", 3, "m", 1983, "Бета")
        biljana = self.person("Билјана", 1, "f", 1985, "Бета")
        biljana.address = igor.address
        self.tie(igor, biljana, "same_address", igor.address)
        self.give_role(igor, "b2", "committee_member")
        self.give_role(biljana, "s3", "director")

        # Two ties: Zoran, head of Delta, is the brother of Vesna, married to Petar, who owns
        # Ro Chistota.
        zoran = self.person("Зоран", 6, "m", 1970, "Делта")
        vesna = self.person("Весна", 6, "f", 1973, "Делта")
        self.parents_of(zoran, vesna, family=6)
        petar = self.person("Петар", 8, "m", 1971, "Делта")
        self.marry(petar, vesna)
        vesna.name = "Весна Ристова"
        self.give_role(zoran, "b4", "head")
        self.give_role(petar, "s4", "owner")
        self.give_role(petar, "s4", "director")

        # Same person: Dejan sits on Epsilon's evaluation committee and is registered as an
        # employee of Pi Informatika. Only the ID number shows it is one person.
        dejan = self.person("Дејан", 9, "m", 1987, "Епсилон", faculty=True)
        self.give_role(dejan, "b5", "committee_member")
        self.give_role(dejan, "s5", "employee")

        # Faculty class: Ivana, procurement officer at Zeta, studied in the same year at the
        # same faculty as Filip, director of Phi Hydro. A weak tie.
        ivana = self.person("Ивана", 10, "f", 1984, "Зета")
        filip = self.person("Филип", 11, "m", 1984, "Зета")
        ivana.faculty = School(FACULTIES[0], 2007)
        filip.faculty = School(FACULTIES[0], 2007)
        self.give_role(ivana, "b6", "procurement_officer")
        self.give_role(filip, "s11", "director")

        # Namesake: Beta's procurement officer and Lambda Trade's director share a name and
        # nothing else. Matching on names would link them; the ID numbers do not.
        self.give_role(self.person("Никола", 7, "m", 1979, "Бета"), "b2", "procurement_officer")
        self.give_role(self.person("Никола", 7, "m", 1988, "Бета"), "s6", "director")

        # No Award: Zeta's head and Ni Print's owner are brothers, but Ni Print never won
        # anything at Zeta. A tie with no money between the sides is no indicator.
        vlatko = self.person("Влатко", 12, "m", 1968, "Зета")
        brother = self.person("Тони", 12, "m", 1972, "Зета")
        self.parents_of(vlatko, brother, family=12)
        self.give_role(vlatko, "b6", "head")
        self.give_role(brother, "s9", "owner")
        self.give_role(brother, "s9", "director")

        # Cover bids: Kapa Energy's and Eta Elektro's owners are brothers, and Eta bids, and
        # loses, in every Tender Kapa wins at Zeta (see COVER_BIDS).
        kapa = self.person("Горан", 13, "m", 1966, "Зета")
        eta = self.person("Илија", 13, "m", 1969, "Зета")
        self.parents_of(kapa, eta, family=13)
        self.give_role(kapa, "s7", "owner")
        self.give_role(kapa, "s7", "director")
        self.give_role(eta, "s13", "owner")

    # The random background

    def sex(self, male_share: float = 0.5) -> Sex:
        return "m" if self.rng.random() < male_share else "f"

    def holders(self, org: str, role: str) -> int:
        return sum(1 for r in self.world.roles if r.organisation_id == org and r.role == role)

    def staff_everyone(self) -> None:
        for org, _, city in BUYERS:
            for role in BUYER_ROLES:
                wanted = 2 if role == "committee_member" else 1
                for _ in range(wanted - self.holders(org, role)):
                    self.give_role(self.random_person(self.sex(), city), org, role)
        for org, _, city, _ in SUPPLIERS:
            if (org, "owner") not in self.roles_filled:
                owner = self.random_person(self.sex(0.7), city)
                self.give_role(owner, org, "owner")
                if self.rng.random() < 0.6:
                    self.give_role(owner, org, "director")
            if (org, "director") not in self.roles_filled:
                self.give_role(self.random_person(self.sex(), city), org, "director")
            for _ in range(self.rng.randint(0, 2)):
                role = self.rng.choice(["manager", "employee"])
                self.give_role(self.random_person(self.sex(), city), org, role)

    def families(self) -> None:
        """Spouses, parents and siblings for the role holders the plants left alone."""
        planted = {t.a for t in self.world.ties} | {t.b for t in self.world.ties}
        holders = [p for people in self.staff.values() for p in people]
        for person in list(dict.fromkeys(holders)):
            if person.id in planted:
                continue
            if self.rng.random() < 0.55:
                sex: Sex = "f" if person.sex == "m" else "m"
                spouse = self.random_person(
                    sex, person.city, person.birth_year + self.rng.randint(-4, 4)
                )
                husband, wife = (person, spouse) if person.sex == "m" else (spouse, person)
                wife.name = f"{wife.name.split()[0]} {_female_of(husband.name.split()[1])}"
                self.marry(person, spouse)
            if self.rng.random() < 0.3:
                family = _family_of(person)
                siblings = [person]
                if self.rng.random() < 0.5:
                    sex = self.sex()
                    first = self.rng.choice(MALE_NAMES if sex == "m" else FEMALE_NAMES)
                    year = person.birth_year + self.rng.randint(-6, 6)
                    siblings.append(self.person(first, family, sex, year, person.city))
                self.parents_of(*siblings, family=family)

    def classmates(self) -> None:
        """A tie between every two people who finished the same school or faculty in the
        same year."""
        for attribute, kind in (("school", "school_class"), ("faculty", "faculty_class")):
            classes: dict[tuple[str, int], list[Person]] = defaultdict(list)
            for person in self.world.persons:
                place: School | None = getattr(person, attribute)
                if place:
                    classes[(place.name, place.year)].append(person)
            for (name, year), people in classes.items():
                for a, b in itertools.combinations(people, 2):
                    self.tie(a, b, kind, f"{name}, {year}")

    def contracts(self) -> None:
        """Each Buyer's Tenders: who won (the planted pairs first, the rest at random) and who
        else bid (mostly companies of the same sector). The Awards add the wins up."""
        sectors = {org: sector for org, _, _, sector in SUPPLIERS}
        supplier_ids = list(sectors)
        drafts: list[tuple[str, str, str]] = []  # Buyer, winner, subject
        for buyer, total in BUYER_CONTRACTS.items():
            winners: list[str] = []
            for (b, supplier), n in PLANTED_AWARDS.items():
                if b == buyer:
                    winners += [supplier] * n
            candidates = [
                s
                for s in supplier_ids
                if (buyer, s) not in NO_AWARD and (buyer, s) not in PLANTED_AWARDS
            ]
            others = self.rng.sample(candidates, 3)
            winners += [self.rng.choice(others) for _ in range(total - len(winners))]
            self.rng.shuffle(winners)
            for winner in winners:
                drafts.append((buyer, winner, self.rng.choice(SUBJECTS[sectors[winner]])))

        days = sorted(self.rng.sample(range(5, 330), len(drafts)))
        self.rng.shuffle(days)
        for n, ((buyer, winner, subject), day) in enumerate(zip(drafts, days, strict=True), 1):
            barred = {s for b, s in NO_AWARD if b == buyer} | {winner}
            same_sector = [s for s in supplier_ids if sectors[s] == sectors[winner]]
            pool = [s for s in same_sector if s not in barred] + self.rng.sample(
                [s for s in supplier_ids if s not in barred and s not in same_sector], 2
            )
            losers = self.rng.sample(pool, min(len(pool), self.rng.randint(0, 3)))
            cover_buyer, cover_winner, cover_bidder = COVER_BIDS
            if buyer == cover_buyer and winner == cover_winner and cover_bidder not in losers:
                losers.append(cover_bidder)
            published = date(2026, 1, 1) + timedelta(days=day)
            self.world.tenders.append(
                Tender(
                    id=f"t{n:03d}",
                    number=f"СИН-{n:03d}/2026",
                    subject=subject,
                    buyer_id=buyer,
                    bidders=(winner, *losers),
                    winner_id=winner,
                    value_without_vat=round(self.rng.uniform(300_000, 12_000_000), -3),
                    published=published.isoformat(),
                )
            )
        # Numbered in the order they were published.
        self.world.tenders = [
            replace(tender, id=f"t{n:03d}", number=f"СИН-{n:03d}/2026")
            for n, tender in enumerate(sorted(self.world.tenders, key=lambda t: t.published), 1)
        ]

        won: dict[tuple[str, str], list[Tender]] = defaultdict(list)
        for tender in self.world.tenders:
            won[(tender.buyer_id, tender.winner_id)].append(tender)
        for (buyer, supplier), tenders in sorted(won.items()):
            value = round(sum(t.value_without_vat for t in tenders), -3)
            self.world.awards.append(Award(buyer, supplier, len(tenders), value))

    def build(self) -> World:
        for org, name, city in BUYERS:
            self.world.organisations.append(Organisation(org, name, "buyer", city))
        for org, name, city, sector in SUPPLIERS:
            self.world.organisations.append(Organisation(org, name, "supplier", city, sector))
        self.plant()
        self.staff_everyone()
        self.families()
        self.classmates()
        self.contracts()
        return self.world


def _family_of(person: Person) -> int:
    """The index of the person's surname, read as their birth family's."""
    last = person.name.split()[-1]
    for index, forms in enumerate(SURNAMES):
        if last in forms:
            return index
    return 0


def _female_of(male_surname: str) -> str:
    for male, female in SURNAMES:
        if male == male_surname:
            return female
    return male_surname


def build_world(seed: int = SEED) -> World:
    """The synthetic world for a seed: the same seed always gives the same world."""
    return _Builder(seed).build()


@cache
def default_world() -> World:
    return build_world()
