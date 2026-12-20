import csv
from datetime import datetime, timedelta, timezone
from pathlib import Path


OUTPUT_DIR = Path(__file__).resolve().parent
SPORTS = [
    ("SP001", "Football"),
    ("SP002", "Basketball"),
    ("SP003", "Cricket"),
    ("SP004", "Volleyball"),
    ("SP005", "Badminton"),
    ("SP006", "Table Tennis"),
    ("SP007", "Kabaddi"),
    ("SP008", "Athletics"),
    ("SP009", "Tennis"),
    ("SP010", "Chess"),
]
ROLES = ["SPORTS_ADMIN", "VOLUNTEER", "CAPTAIN", "COACH"] + ["STUDENT"] * 46
VENUES = ["Main Ground", "Indoor Stadium", "Court A", "Court B", "Sports Complex"]


def write_csv(filename, fieldnames, rows):
    with (OUTPUT_DIR / filename).open("w", newline="", encoding="utf-8") as output:
        writer = csv.DictWriter(output, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def main():
    now = datetime.now(timezone.utc).replace(second=0, microsecond=0)

    users = [
        {
            "user_key": "U{:03d}".format(i),
            "srn": "DEMO{:04d}".format(i),
            "email": "demo{:03d}@example.test".format(i),
            "full_name": "Demo User {:03d}".format(i),
            "role": ROLES[i - 1],
            "is_verified": "true",
        }
        for i in range(1, 51)
    ]
    sports = [
        {"sport_key": key, "name": name, "description": "Synthetic test data for {}.".format(name)}
        for key, name in SPORTS
    ]

    events = []
    for i in range(50):
        if i < 20:
            status = "SCHEDULED"
            group = i // 2
            start_at = now + timedelta(days=14, hours=group * 3)
        elif i < 40:
            status = "COMPLETED"
            group = (i - 20) // 2
            start_at = now - timedelta(days=14, hours=group * 3)
        else:
            status = "CANCELLED"
            group = (i - 40) // 2
            start_at = now - timedelta(days=30, hours=group * 3)

        events.append(
            {
                "event_key": "E{:03d}".format(i + 1),
                "sport_key": SPORTS[i % len(SPORTS)][0],
                "title": "Demo {} Event {:03d}".format(SPORTS[i % len(SPORTS)][1], i + 1),
                "venue": VENUES[group % len(VENUES)],
                "start_at": start_at.isoformat(),
                "end_at": (start_at + timedelta(hours=2)).isoformat(),
                "capacity": 100,
                "status": status,
                "created_by_user_key": "U001",
            }
        )

    registrations = [
        {
            "user_key": "U{:03d}".format(i),
            "sport_key": SPORTS[(i - 1) % len(SPORTS)][0],
            "branch": ["CSE", "ECE", "ISE", "ME", "CV"][((i - 1) // 10) % 5],
            "year": str(((i - 1) % 4) + 1),
            "is_team_member": "true" if i % 3 == 0 else "false",
            "past_experience": "Synthetic registration record {}".format(i),
        }
        for i in range(1, 51)
    ]

    bookings = []
    booking_event_indices = {}
    for i in range(1, 51):
        event_index = i if i <= 40 else i - 30
        is_team_member = i % 3 == 0
        if is_team_member:
            if i <= 20:
                lower, upper = 1, 20
            elif i <= 30:
                lower, upper = 21, 30
            elif i <= 40:
                lower, upper = 31, 40
            else:
                lower, upper = 11, 20
            event_index += -1 if event_index == upper else 1

        bookings.append(
            {
                "booking_key": "B{:03d}".format(i),
                "user_key": "U{:03d}".format(i),
                "event_key": "E{:03d}".format(event_index),
                "quantity": 1,
                "status": "CONFIRMED",
            }
        )
        booking_event_indices[i] = event_index

    tickets = []
    fines = []
    for i in range(1, 51):
        if i <= 20 or i > 40:
            status = "ISSUED"
            verified_at = ""
            verified_by = ""
        elif i <= 30:
            status = "USED"
            event_start = datetime.fromisoformat(
                events[booking_event_indices[i] - 1]["start_at"]
            )
            verified_at = (event_start + timedelta(minutes=15)).isoformat()
            verified_by = "U002"
        else:
            status = "NO_SHOW"
            verified_at = ""
            verified_by = ""
            fines.append(
                {
                    "user_key": "U{:03d}".format(i),
                    "ticket_key": "T{:03d}".format(i),
                    "amount": "20.00",
                    "is_paid": "true" if i % 2 == 0 else "false",
                    "paid_at": (now - timedelta(days=1)).isoformat() if i % 2 == 0 else "",
                }
            )

        tickets.append(
            {
                "ticket_key": "T{:03d}".format(i),
                "booking_key": "B{:03d}".format(i),
                "ticket_code": "D{:03d}".format(i),
                "status": status,
                "verified_at": verified_at,
                "verified_by_user_key": verified_by,
            }
        )

    results = []
    for i in range(21, 41):
        team_a_score = (i * 3) % 6
        team_b_score = (i * 2) % 6
        results.append(
            {
                "event_key": "E{:03d}".format(i),
                "team_a_name": "Demo Eagles",
                "team_b_name": "Demo Tigers",
                "team_a_score": str(team_a_score),
                "team_b_score": str(team_b_score),
                "winner": (
                    "Draw" if team_a_score == team_b_score
                    else "Demo Eagles" if team_a_score > team_b_score
                    else "Demo Tigers"
                ),
                "remarks": "Synthetic match result for testing.",
                "published_by_user_key": "U001",
            }
        )

    write_csv("users.csv", users[0].keys(), users)
    write_csv("sports.csv", sports[0].keys(), sports)
    write_csv("events.csv", events[0].keys(), events)
    write_csv("registrations.csv", registrations[0].keys(), registrations)
    write_csv("bookings.csv", bookings[0].keys(), bookings)
    write_csv("tickets.csv", tickets[0].keys(), tickets)
    write_csv("fines.csv", fines[0].keys(), fines)
    write_csv("match_results.csv", results[0].keys(), results)


if __name__ == "__main__":
    main()
