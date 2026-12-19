"""
Generate a realistic 400-guest winter wedding: hall, guests, and family rules.

    python -m data.generate_sample          (run from backend/)

Writes sample_hall.json, sample_guests.json, sample_rules.json next to this file.
A fixed random seed keeps the data identical on every machine, so the demo
video and the tests always see the same wedding.
"""
from __future__ import annotations

import json
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from solver.models import Hall, Heater, Opening, Table  # noqa: E402
from solver.warmth import table_warmth  # noqa: E402

rng = random.Random(2026)
TOTAL_GUESTS = 400

FIRST_M = ["Ramesh", "Suresh", "Mahesh", "Rajesh", "Anil", "Sunil", "Vijay", "Ajay", "Sanjay",
           "Deepak", "Amit", "Rohit", "Vikas", "Manoj", "Ashok", "Prakash", "Kiran", "Nitin",
           "Arjun", "Karan", "Rahul", "Aditya", "Varun", "Kunal", "Yash", "Harsh", "Pranav"]
FIRST_F = ["Sunita", "Anita", "Kavita", "Rekha", "Meena", "Seema", "Neha", "Pooja", "Priya",
           "Anjali", "Shweta", "Nisha", "Ritu", "Swati", "Divya", "Sneha", "Komal", "Payal",
           "Isha", "Riya", "Tanvi", "Aarti", "Shalini", "Vandana", "Madhuri"]
ELDER_M = ["Ramprasad", "Shivnarayan", "Govind", "Hariram", "Brijmohan", "Jagdish"]
ELDER_F = ["Kamla", "Shanti", "Savitri", "Pushpa", "Vimla", "Sharda", "Kaushalya"]
KIDS = ["Aarav", "Vivaan", "Ananya", "Diya", "Ishaan", "Myra", "Kabir", "Saanvi", "Reyansh", "Kiara"]
SURNAMES = ["Sharma", "Verma", "Gupta", "Agarwal", "Joshi", "Kulkarni", "Deshpande", "Patil",
            "Mehta", "Shah", "Iyer", "Nair", "Reddy", "Rao", "Malhotra", "Kapoor", "Chopra",
            "Bansal", "Saxena", "Mishra", "Pandey", "Tiwari", "Jain", "Khanna", "Bhatia"]


def make_hall() -> Hall:
    """40 m x 30 m shamiana. Entrance at the bottom-centre, stage at the top.

    48 table positions in 6 rows x 8 columns; columns 0-3 are the bride's side,
    4-7 the groom's. The 8 tables on the centre aisle are wheelchair-accessible.
    """
    tables = []
    xs = [4.0, 8.5, 13.0, 17.5, 22.5, 27.0, 31.5, 36.0]
    ys = [4.0, 8.0, 12.0, 16.0, 20.0, 24.0]
    n = 0
    for r, y in enumerate(ys):
        for c, x in enumerate(xs):
            if r == 5 and c in (3, 4):     # keep space in front of the stage
                continue
            if r == 0 and c in (3, 4):     # keep the entrance aisle clear
                continue
            n += 1
            tables.append(Table(
                id=f"T{n:02d}", x=x, y=y, capacity=10,
                accessible=(c in (3, 4) and 1 <= r <= 4) or (r == 1 and c in (2, 5)),
                zone="bride" if c <= 3 else "groom",
            ))
    hall = Hall(
        name="Shree Lawns - Winter Shamiana",
        width=40, height=30, tables=tables,
        heaters=[Heater(id="H1", x=2, y=22, power=1.0), Heater(id="H2", x=38, y=22, power=1.0),
                 Heater(id="H3", x=10.5, y=18, power=1.2), Heater(id="H4", x=29.5, y=18, power=1.2),
                 Heater(id="H5", x=20, y=14, power=1.0)],
        openings=[Opening(id="Main gate", x=20, y=0, draught=1.6),
                  Opening(id="Catering door", x=40, y=8, draught=1.0),
                  Opening(id="Open side (garden)", x=0, y=6, draught=1.1)],
        stage={"x": 20, "y": 28, "w": 10, "h": 3},
        neighbour_radius=6.0,
    )
    # Core phase uses hand-style tags; derive them from the warmth model so the
    # two modes agree roughly (the family would tag "near gate = cold").
    w = table_warmth(hall)
    for t in hall.tables:
        t.warmth = "warm" if w[t.id] >= 0.6 else "cold" if w[t.id] < 0.3 else "neutral"
    return hall


def make_guests() -> list[dict]:
    guests: list[dict] = []
    fam_no = 0

    def add(name, fam, side, age, relation="", wheelchair=False, tags=None):
        guests.append({"id": f"G{len(guests) + 1:03d}", "name": name, "family_id": fam,
                       "side": side, "age_group": age, "wheelchair": wheelchair,
                       "relation": relation, "tags": tags or []})

    def family(size: int, side: str, joint: bool = False, surname: str | None = None):
        nonlocal fam_no
        fam_no += 1
        fam = f"F{fam_no:03d}"
        sn = surname or rng.choice(SURNAMES)
        n_elder = rng.choice([1, 2]) if joint else rng.choices([0, 1, 2], [0.6, 0.3, 0.1])[0]
        n_kids = rng.randint(2, 4) if joint else rng.choices([0, 1, 2], [0.5, 0.3, 0.2])[0]
        n_elder = min(n_elder, size)
        n_kids = min(n_kids, size - n_elder)
        n_adults = size - n_elder - n_kids
        for i in range(n_elder):
            female = i % 2 == 0
            add(f"{rng.choice(ELDER_F if female else ELDER_M)} {sn}", fam, side,
                rng.choice(["elder", "senior"]),
                "dadi" if female else "dada",
                wheelchair=(rng.random() < 0.12))
        for i in range(n_adults):
            female = i % 2 == 1
            add(f"{rng.choice(FIRST_F if female else FIRST_M)} {sn}", fam, side, "adult",
                rng.choice(["chachi", "mami", "bua", "masi"] if female else
                           ["chacha", "mama", "fufa", "mausa", "cousin"]))
        for _ in range(n_kids):
            add(f"{rng.choice(KIDS)} {sn}", fam, side, "child", "kid")
        return fam

    # Named characters used by the sample rules (and the demo video).
    fam_no += 1
    add("Mohan Sharma", f"F{fam_no:03d}", "groom", "adult", "chacha")
    add("Leela Sharma", f"F{fam_no:03d}", "groom", "adult", "chachi")
    fam_no += 1
    add("Raju Verma", f"F{fam_no:03d}", "groom", "adult", "chacha")
    add("Geeta Verma", f"F{fam_no:03d}", "groom", "adult", "chachi")
    add("Bunty Verma", f"F{fam_no:03d}", "groom", "child", "kid")
    fam_no += 1
    add("Kamla Devi Agarwal", f"F{fam_no:03d}", "bride", "elder", "dadi", wheelchair=True)
    add("Shyam Agarwal", f"F{fam_no:03d}", "bride", "adult", "papa")
    add("Sunita Agarwal", f"F{fam_no:03d}", "bride", "adult", "mummy")
    fam_no += 1
    add("Savitri Iyer", f"F{fam_no:03d}", "bride", "elder", "nani")
    add("Venkat Iyer", f"F{fam_no:03d}", "bride", "elder", "nana")
    fam_no += 1
    add("Pinky Bansal", f"F{fam_no:03d}", "groom", "adult", "bua")
    # Bride's college gang: five separate "families" of one, side = both
    for nm in ["Tanya Kapoor", "Mehak Arora", "Zoya Khan", "Rhea D'Souza", "Ishita Rao"]:
        fam_no += 1
        add(nm, f"F{fam_no:03d}", "bride", "adult", "college friend", tags=["college"])

    # Three big joint families that will NOT fit on one 10-seat table.
    family(14, "groom", joint=True, surname="Malhotra")
    family(13, "bride", joint=True, surname="Kulkarni")
    family(12, "groom", joint=True, surname="Reddy")

    # Fill the rest with normal families of 1-8.
    while len(guests) < TOTAL_GUESTS:
        left = TOTAL_GUESTS - len(guests)
        size = min(left, rng.choices([1, 2, 3, 4, 5, 6, 7, 8],
                                     [8, 18, 16, 22, 14, 10, 7, 5])[0])
        family(size, rng.choice(["bride", "groom"]))
    return guests


def make_rules(guests: list[dict]) -> list[dict]:
    by_name = {g["name"]: g["id"] for g in guests}
    college = [g["id"] for g in guests if "college" in g["tags"]]
    return [
        {"id": "R1", "type": "apart", "guests": [by_name["Mohan Sharma"], by_name["Raju Verma"]],
         "hard": True, "weight": 100,
         "source_text": "Mohan chacha aur Raju chacha ko alag tables pe rakhna"},
        {"id": "R2", "type": "warm_seat", "guests": [by_name["Kamla Devi Agarwal"]],
         "hard": True, "weight": 100,
         "source_text": "Dadi ko heater ke paas bithana, thand nahi lagni chahiye"},
        {"id": "R3", "type": "together", "guests": college, "hard": False, "weight": 60,
         "source_text": "Bride's college gang should sit together"},
        {"id": "R4", "type": "near_stage",
         "guests": [by_name["Savitri Iyer"], by_name["Venkat Iyer"]],
         "hard": False, "weight": 40,
         "source_text": "Nana-nani ko stage ke paas, pheras dikhne chahiye"},
        {"id": "R5", "type": "avoid_table", "guests": [by_name["Pinky Bansal"]],
         "table": "T44", "hard": True, "weight": 100,
         "source_text": "Pinky bua ko DJ speaker wali table (T44) pe mat bithana"},
    ]


def main() -> None:
    hall = make_hall()
    guests = make_guests()
    rules = make_rules(guests)
    (HERE / "sample_hall.json").write_text(json.dumps(hall.model_dump(), indent=2))
    (HERE / "sample_guests.json").write_text(json.dumps(guests, indent=2, ensure_ascii=False))
    (HERE / "sample_rules.json").write_text(json.dumps(rules, indent=2, ensure_ascii=False))
    seats = sum(2 if g["wheelchair"] else 1 for g in guests)
    print(f"{len(hall.tables)} tables / {sum(t.capacity for t in hall.tables)} seats, "
          f"{len(guests)} guests needing {seats} seat units, "
          f"{len({g['family_id'] for g in guests})} families, "
          f"{sum(g['wheelchair'] for g in guests)} wheelchair users, {len(rules)} rules")


if __name__ == "__main__":
    main()
