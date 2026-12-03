"""MediPulse 360 | Step 12F: generate fictional patient feedback.

Reads data/synthetic/appointments_synthetic.csv and writes
 data/synthetic/patient_feedback_synthetic.csv.
No database connections or modifications. All feedback is simulated.
"""
from __future__ import annotations

from pathlib import Path
import numpy as np
import pandas as pd

SEED = 36012
FEEDBACK_RATE = 0.62  # modeled response rate among completed appointments
ROOT = Path(__file__).resolve().parents[1]
INPUT = ROOT / "data" / "synthetic" / "appointments_synthetic.csv"
OUTPUT = ROOT / "data" / "synthetic" / "patient_feedback_synthetic.csv"


def main() -> None:
    if not INPUT.exists():
        raise FileNotFoundError(f"Missing appointments CSV: {INPUT}")
    appointments = pd.read_csv(INPUT, dtype={"appointment_id": str, "patient_id": str})
    needed = {"appointment_id", "patient_id", "appointment_date", "status"}
    missing = needed - set(appointments.columns)
    if missing:
        raise ValueError(f"Missing required appointment columns: {sorted(missing)}")
    if appointments.appointment_id.isna().any() or appointments.appointment_id.duplicated().any():
        raise ValueError("Appointment IDs must be non-null and unique")
    completed = appointments.loc[appointments.status.eq("Completed")].copy()
    if completed.empty:
        raise ValueError("No completed appointments to provide feedback")
    dates = pd.to_datetime(completed.appointment_date, errors="coerce")
    if dates.isna().any():
        raise ValueError("Invalid completed appointment dates")
    completed["_date"] = dates
    rng = np.random.default_rng(SEED)
    chosen = rng.random(len(completed)) < FEEDBACK_RATE
    selected = completed.loc[chosen].sort_values("appointment_id").reset_index(drop=True)
    if selected.empty:
        raise ValueError("No feedback rows selected; adjust FEEDBACK_RATE")

    ratings = rng.choice([1, 2, 3, 4, 5], size=len(selected), p=[0.06, 0.09, 0.19, 0.38, 0.28])
    categories = {
        1: [("Waiting Time", "The waiting time was much longer than expected."),
            ("Communication", "I needed clearer explanations during my visit."),
            ("Overall Experience", "My overall visit experience was disappointing.")],
        2: [("Waiting Time", "The wait could have been shorter."),
            ("Staff Support", "Staff assistance could be improved."),
            ("Communication", "Some information was difficult to understand.")],
        3: [("Overall Experience", "The visit was satisfactory overall."),
            ("Waiting Time", "The waiting time was acceptable."),
            ("Communication", "The consultation was reasonably clear.")],
        4: [("Doctor Care", "The doctor explained the next steps clearly."),
            ("Staff Support", "The staff were helpful and courteous."),
            ("Overall Experience", "The appointment went smoothly.")],
        5: [("Doctor Care", "Excellent attention and clear guidance from the doctor."),
            ("Staff Support", "The staff provided excellent support."),
            ("Overall Experience", "Very satisfied with the overall experience.")],
    }
    choices = [categories[int(r)][int(rng.integers(0, 3))] for r in ratings]
    # Submit feedback 1–72 hours after the appointment, in IST (+05:30).
    hours = rng.integers(1, 73, size=len(selected))
    minutes = rng.integers(0, 60, size=len(selected))
    if "appointment_time" in selected.columns:
        time_text = selected.appointment_time.fillna("12:00:00").astype(str)
    else:
        time_text = pd.Series("12:00:00", index=selected.index)
    appointment_at = pd.to_datetime(
        selected.appointment_date.astype(str) + " " + time_text,
        errors="coerce",
    )
    if appointment_at.isna().any():
        raise ValueError("Invalid appointment time values")
    submitted = (appointment_at + pd.to_timedelta(hours, unit="h") +
                 pd.to_timedelta(minutes, unit="m")).dt.tz_localize("Asia/Kolkata")

    output = pd.DataFrame({
        "feedback_id": [f"SF{i:07d}" for i in range(1, len(selected) + 1)],
        "appointment_id": selected.appointment_id,
        "patient_id": selected.patient_id,
        "rating": ratings.astype(int),
        "feedback_category": [c[0] for c in choices],
        "comments": [c[1] for c in choices],
        "submitted_at": submitted.dt.strftime("%Y-%m-%d %H:%M:%S%z"),
        "source_type": "Synthetic",
    })
    if output.feedback_id.duplicated().any() or output.appointment_id.duplicated().any():
        raise AssertionError("Duplicate feedback/appointment IDs")
    if not output.rating.between(1, 5).all():
        raise AssertionError("Ratings outside 1–5")
    if not output.appointment_id.isin(completed.appointment_id).all():
        raise AssertionError("Feedback linked to non-completed appointment")
    if output.patient_id.isna().any():
        raise AssertionError("Null patient IDs")
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    output.to_csv(OUTPUT, index=False, encoding="utf-8")
    print(f"Created {OUTPUT} — {len(output):,} feedback records")
    print(f"Completed appointments: {len(completed):,}")
    print(f"Feedback response rate: {len(output)/len(completed):.2%}")
    print("Ratings:")
    print(output.rating.value_counts().sort_index().to_string())
    print(f"Average rating: {output.rating.mean():.2f} / 5")
    print("Duplicate feedback IDs: 0")
    print("Duplicate feedback appointments: 0")
    print("Invalid appointment references: 0")
    print("Note: All feedback is simulated, not collected from real patients.")
    print("No PostgreSQL tables were modified.")


if __name__ == "__main__":
    main()
