# Synthetic sports-event test dataset

These CSVs contain synthetic data for testing the authentication, sports
registration, event scheduling, ticket booking, and ticket validation flows.
They contain no real personal information or passwords.

Generate or regenerate the CSV files from the repository root:

```powershell
python test_data\generate_dataset.py
```

The generated files have these row counts:

| File | Rows | Notes |
|---|---:|---|
| `users.csv` | 50 | Includes admin, volunteer, captain, coach, and student roles. |
| `sports.csv` | 10 | Ten sports referenced by registrations and events. |
| `events.csv` | 50 | Includes scheduled, completed, and cancelled events. Paired events at the same venue and time exercise overlap detection. |
| `registrations.csv` | 50 | One registration per user, with valid sport references. |
| `bookings.csv` | 50 | One confirmed, single-ticket booking per user and event. |
| `tickets.csv` | 50 | Includes issued, used, and no-show tickets. |
| `fines.csv` | 10 | One fine for each no-show ticket; includes paid and unpaid examples. |
| `match_results.csv` | 20 | Results for the completed events. |

Foreign-key relationships use stable keys such as `user_key`, `sport_key`,
`event_key`, `booking_key`, and `ticket_key`, not database primary keys. Map
these keys to the corresponding rows when importing; import parent files
(`users.csv`, `sports.csv`, `events.csv`, `bookings.csv`) before dependent
files. User rows intentionally omit passwords. Use a test-only password when
creating test accounts.

The dataset is not loaded into Neon automatically. Review the target database
before importing these synthetic records.
