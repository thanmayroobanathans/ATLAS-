# Extraction evaluation on labelled snapshots

Cases: 15 ({'synthetic-fixture': 15}). **Live validation: NO** - every case is a synthetic or saved fixture; these numbers say nothing about real websites.

| field | TP | FP | FN | precision | recall |
|---|---|---|---|---|---|
| academic_year | 7 | 0 | 0 | 1.0 | 1.0 |
| graduation_year | 1 | 0 | 0 | 1.0 | 1.0 |
| citizenship | 3 | 0 | 0 | 1.0 | 1.0 |
| cgpa | 3 | 0 | 0 | 1.0 | 1.0 |
| work_authorisation | 2 | 1 | 1 | 0.667 | 0.667 |
| deadline | 6 | 0 | 0 | 1.0 | 1.0 |
| duration | 3 | 0 | 0 | 1.0 | 1.0 |

Posting detection: 12/12 found, 0 missed, 0 false postings, 1 failed retrievals (nothing to read).

## False positives (invented or mis-valued claims)
- `12_no_sponsorship` work_authorisation: gold=[{'l': 'mandatory', 'v': {'countries': [], 'regions': [], 'sponsorship': False}}, {'l': 'mandatory', 'v': {'countries': ['india'], 'regions': [], 'sponsorship': None}}] got={'l': 'mandatory', 'v': {'countries': ['india'], 'regions': [], 'sponsorship': False}} excerpt='We are unable to sponsor visas.'

## False negatives (missed claims)
- `12_no_sponsorship` work_authorisation: gold={'l': 'mandatory', 'v': {'countries': [], 'regions': [], 'sponsorship': False}} got=[{'l': 'mandatory', 'v': {'countries': ['india'], 'regions': [], 'sponsorship': False}}, {'l': 'mandatory', 'v': {'countries': ['india'], 'regions': [], 'sponsorship': None}}]

