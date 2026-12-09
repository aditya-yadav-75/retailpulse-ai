"""Data ingestion and INR-denominated synthetic demonstration dataset generator.

Supports:
- Safe parsing of uploaded CSV, XLSX, and XLS files
- Distinguishing 0-byte empty files from valid 0-row files with headers
- Generating a consistent 7-day synthetic demonstration dataset denominated in
  Indian Rupees (INR) covering all 10 required retail operations scenarios.
"""

from __future__ import annotations

import io
import random
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Dict, Optional, Tuple

import pandas as pd

from config.settings import DEMO_DATA_DIR
from core.models import SourceName
from core.security import validate_upload_file

CATEGORIES = [
    "Electronics",
    "Accessories",
    "Home Appliances",
    "Personal Care",
    "Grocery",
    "Lifestyle",
]

# Realistic Indian retail catalog priced in INR (₹)
# (sku, name, category, unit_price_inr, unit_cost_inr, reorder_level, max_stock)
CATALOG = [
    ("SKU-101", "Wireless Noise-Cancelling Headphones", "Electronics", 4999.00, 2850.00, 15, 60),
    ("SKU-102", "4K USB-C Hub Adapter", "Electronics", 2499.00, 1180.00, 12, 50),
    ("SKU-103", "Smart LED Desk Lamp", "Electronics", 1899.00, 920.00, 10, 45),
    ("SKU-104", "Portable SSD 1TB", "Electronics", 7499.00, 4650.00, 10, 40),
    ("SKU-201", "Braided USB-C Cable 2m", "Accessories", 499.00, 160.00, 25, 120),
    ("SKU-202", "MagSafe Leather Wallet", "Accessories", 1499.00, 610.00, 15, 60),
    ("SKU-203", "Laptop Neoprene Sleeve 14in", "Accessories", 1199.00, 480.00, 12, 55),
    ("SKU-204", "Aluminum Phone Stand", "Accessories", 899.00, 340.00, 18, 70),
    ("SKU-301", "Espresso Pod Brewer", "Home Appliances", 12499.00, 7400.00, 8, 30),
    ("SKU-302", "HEPA Compact Air Purifier", "Home Appliances", 8999.00, 5100.00, 10, 35),
    ("SKU-303", "Electric Kettle 1.7L", "Home Appliances", 1450.00, 680.00, 12, 45),
    ("SKU-304", "Handheld Garment Steamer", "Home Appliances", 2299.00, 1080.00, 10, 40),
    ("SKU-401", "Botanical Facial Cleanser", "Personal Care", 599.00, 230.00, 20, 80),
    ("SKU-402", "Sonic Electric Toothbrush", "Personal Care", 2999.00, 1420.00, 12, 45),
    ("SKU-403", "Mineral Sunscreen SPF 50", "Personal Care", 549.00, 210.00, 18, 75),
    ("SKU-501", "Single-Origin Arabica Beans 500g", "Grocery", 650.00, 310.00, 25, 100),
    ("SKU-502", "Organic Matcha Ceremonial Tin", "Grocery", 1150.00, 540.00, 15, 60),
    ("SKU-503", "Cold-Pressed Olive Oil 750ml", "Grocery", 950.00, 475.00, 18, 70),
    ("SKU-504", "Artisan Almond Granola", "Grocery", 449.00, 195.00, 22, 90),
    ("SKU-601", "Insulated Steel Flask 1L", "Lifestyle", 1299.00, 540.00, 15, 65),
    ("SKU-602", "Canvas Everyday Tote Bag", "Lifestyle", 999.00, 390.00, 14, 60),
    ("SKU-603", "Cork Yoga Mat 6mm", "Lifestyle", 2499.00, 1150.00, 10, 40),
]

EMPLOYEES = [
    ("EMP-01", "Aarav Mehta", "Sales Floor", "Morning"),
    ("EMP-02", "Priya Nair", "Sales Floor", "Morning"),
    ("EMP-03", "Rohan Kulkarni", "Checkout", "Morning"),
    ("EMP-04", "Sneha Iyer", "Inventory", "Morning"),
    ("EMP-05", "Vikram Joshi", "Customer Desk", "Morning"),
    ("EMP-06", "Ananya Deshmukh", "Sales Floor", "Afternoon"),
    ("EMP-07", "Kabir Sharma", "Sales Floor", "Afternoon"),
    ("EMP-08", "Meera Krishnan", "Checkout", "Afternoon"),
    ("EMP-09", "Siddharth Rao", "Inventory", "Afternoon"),
    ("EMP-10", "Divya Menon", "Customer Desk", "Afternoon"),
    ("EMP-11", "Karan Malhotra", "Sales Floor", "Evening"),
    ("EMP-12", "Neha Bansal", "Checkout", "Evening"),
    ("EMP-13", "Arjun Verma", "Checkout", "Evening"),
    ("EMP-14", "Pooja Kapoor", "Inventory", "Evening"),
    ("EMP-15", "Rahul Sengupta", "Customer Desk", "Evening"),
    ("EMP-16", "Tara Chatterjee", "Sales Floor", "Evening"),
]


def load_uploaded_dataframe(
    file_bytes: bytes,
    file_name: str,
    max_mb: int = 25,
) -> Tuple[Optional[pd.DataFrame], bool, Optional[str]]:
    """Safely validate and read CSV, XLSX, or XLS bytes into a DataFrame."""
    ok, val_err = validate_upload_file(file_bytes, file_name, max_mb=max_mb)
    if not ok:
        return None, False, val_err

    if not file_bytes or len(file_bytes.strip()) == 0:
        return None, True, None

    lower_name = file_name.lower()
    bio = io.BytesIO(file_bytes)
    try:
        if lower_name.endswith(".csv"):
            try:
                df = pd.read_csv(bio)
            except pd.errors.EmptyDataError:
                return None, True, None
        elif lower_name.endswith(".xlsx"):
            df = pd.read_excel(bio, engine="openpyxl")
        elif lower_name.endswith(".xls"):
            df = pd.read_excel(bio, engine="xlrd")
        else:
            return None, False, f"Unsupported file format '{file_name}'. Allowed: CSV, XLSX, XLS."
        return df, False, None
    except Exception as exc:
        return None, False, f"Failed to parse '{file_name}': {exc}"


def load_csv_from_path(path: Path) -> Tuple[Optional[pd.DataFrame], bool, Optional[str]]:
    """Load a local CSV/XLSX/XLS file safely."""
    if not path.exists():
        return None, False, None
    try:
        raw = path.read_bytes()
        return load_uploaded_dataframe(raw, path.name)
    except Exception as exc:
        return None, False, f"Unable to read '{path.name}': {exc}"


def generate_demo_datasets(
    end_date: Optional[date] = None,
    output_dir: Path = DEMO_DATA_DIR,
    seed: int = 175,
) -> Dict[str, Path]:
    """Generate 7 consecutive days of realistic INR-denominated synthetic demo data."""
    rng = random.Random(seed)
    output_dir.mkdir(parents=True, exist_ok=True)
    ref_end = end_date or date.today()
    days = [ref_end - timedelta(days=6 - i) for i in range(7)]

    tx_counts_by_day = [16, 18, 20, 22, 26, 28, 17]
    payment_methods = ["UPI", "Card", "Cash", "Wallet"]
    payment_weights = [0.46, 0.34, 0.12, 0.08]

    sales_rows = []
    tx_seq = 1001
    for day_idx, d in enumerate(days):
        count = tx_counts_by_day[day_idx]
        for _ in range(count):
            sku = rng.choice(CATALOG)
            pid, pname, cat, price, _cost, _reord, _max = sku
            qty = rng.choices([1, 2, 3, 4], weights=[0.55, 0.28, 0.12, 0.05] if day_idx < 4 else [0.40, 0.35, 0.18, 0.07])[0]
            discount = round(rng.choice([0.0, 0.0, 0.0, 100.0, 250.0]), 2)
            if discount >= qty * price:
                discount = 0.0
            total = round(qty * price - discount, 2)
            pm = rng.choices(payment_methods, weights=payment_weights)[0]
            sales_rows.append(
                {
                    "transaction_id": f"TX-{d.strftime('%m%d')}-{tx_seq}",
                    "transaction_date": d.isoformat(),
                    "product_id": pid,
                    "product_name": pname,
                    "category": cat,
                    "quantity": qty,
                    "unit_price": price,
                    "discount": discount,
                    "total_amount": total,
                    "payment_method": pm,
                    "currency": "INR",
                    "is_synthetic_demo": True,
                }
            )
            tx_seq += 1

    # Scenario 9: Inject 2 duplicate transaction_id records on latest day
    sales_rows.append(dict(sales_rows[-1]))
    sales_rows.append(dict(sales_rows[-3]))

    # Scenario 10: Inject 2 invalid sales records (negative quantity, inconsistent total)
    sales_rows.append(
        {
            "transaction_id": f"TX-{ref_end.strftime('%m%d')}-9901",
            "transaction_date": ref_end.isoformat(),
            "product_id": "SKU-101",
            "product_name": "Wireless Noise-Cancelling Headphones",
            "category": "Electronics",
            "quantity": -2,
            "unit_price": 4999.00,
            "discount": 0.0,
            "total_amount": -9998.00,
            "payment_method": "Card",
            "currency": "INR",
            "is_synthetic_demo": True,
        }
    )
    sales_rows.append(
        {
            "transaction_id": f"TX-{ref_end.strftime('%m%d')}-9902",
            "transaction_date": ref_end.isoformat(),
            "product_id": "SKU-201",
            "product_name": "Braided USB-C Cable 2m",
            "category": "Accessories",
            "quantity": 2,
            "unit_price": 499.00,
            "discount": 0.0,
            "total_amount": 3500.00,  # deliberately inconsistent
            "payment_method": "UPI",
            "currency": "INR",
            "is_synthetic_demo": True,
        }
    )
    sales_df = pd.DataFrame(sales_rows)

    # Inventory dataset (INR unit_cost)
    inv_rows = []
    stock_overrides = {
        "SKU-101": 0,   # Out of stock
        "SKU-501": 0,   # Out of stock
        "SKU-102": 5,   # Low stock
        "SKU-301": 3,   # Low stock
        "SKU-402": 7,   # Low stock
        "SKU-601": 10,  # Low stock
        "SKU-204": 68,  # Excess stock near maximum (70)
    }
    for idx, (pid, pname, cat, _price, cost, reord, max_stk) in enumerate(CATALOG):
        avail = stock_overrides.get(pid, rng.randint(reord + 6, max_stk - 5))
        upd_dt = datetime.combine(ref_end, datetime.min.time()) + timedelta(hours=18, minutes=(idx * 3) % 55)
        inv_rows.append(
            {
                "product_id": pid,
                "product_name": pname,
                "category": cat,
                "available_stock": avail,
                "reorder_level": reord,
                "maximum_stock": max_stk,
                "unit_cost": cost,
                "last_updated": upd_dt.strftime("%Y-%m-%d %H:%M:%S"),
                "currency": "INR",
                "is_synthetic_demo": True,
            }
        )
    inv_rows.append(
        {
            "product_id": "SKU-999",
            "product_name": "Corrupted Test Sensor Item",
            "category": "Electronics",
            "available_stock": -4,
            "reorder_level": 5,
            "maximum_stock": 20,
            "unit_cost": 450.00,
            "last_updated": datetime.combine(ref_end, datetime.min.time()).strftime("%Y-%m-%d 18:00:00"),
            "currency": "INR",
            "is_synthetic_demo": True,
        }
    )
    inventory_df = pd.DataFrame(inv_rows)

    # Staffing dataset
    staff_rows = []
    for day_idx, d in enumerate(days):
        for emp_idx, (eid, ename, dept, shift) in enumerate(EMPLOYEES):
            if shift == "Morning":
                ci, co = "08:55", "17:05"
            elif shift == "Afternoon":
                ci, co = "12:55", "21:00"
            else:
                ci, co = "15:55", "23:55"

            status = "Present"
            hrs = 8.0
            if day_idx == 6 and eid in {"EMP-08", "EMP-14"}:
                status = "Absent"
                ci, co, hrs = "", "", 0.0
            elif day_idx == 6 and eid == "EMP-16":
                status = "Unknown"
                ci, co, hrs = "", "", 0.0
            elif day_idx == 5 and eid == "EMP-04":
                status = "Absent"
                ci, co, hrs = "", "", 0.0
            elif day_idx in {2, 4} and emp_idx == 11:
                status = "Absent"
                ci, co, hrs = "", "", 0.0

            staff_rows.append(
                {
                    "employee_id": eid,
                    "employee_name": ename,
                    "department": dept,
                    "shift": shift,
                    "scheduled_date": d.isoformat(),
                    "attendance_status": status,
                    "check_in": ci,
                    "check_out": co,
                    "hours_worked": hrs,
                    "is_synthetic_demo": True,
                }
            )
    staffing_df = pd.DataFrame(staff_rows)

    # Feedback dataset
    positive_comments = [
        ("Quick UPI checkout and helpful staff at the counter.", "SKU-102", "Accessories", "In-Store"),
        ("Product quality exceeded expectations; packaging was solid.", "SKU-301", "Home Appliances", "Online"),
        ("Store display was well organized and pricing felt fair.", "SKU-601", "Lifestyle", "In-Store"),
        ("Smooth pickup experience and friendly support team.", "SKU-402", "Personal Care", "App"),
    ]
    neutral_comments = [
        ("Item works as described, nothing extraordinary.", "SKU-201", "Accessories", "Online"),
        ("Decent product quality though billing queue took 10 minutes.", "SKU-502", "Grocery", "In-Store"),
    ]
    negative_delivery_comments = [
        ("Order arrived two days late due to courier delivery delay.", "SKU-101", "Electronics", "Online"),
        ("Delivery delay ruined our weekend plans; tracking was not updated.", "SKU-302", "Home Appliances", "Online"),
        ("Still waiting on express delivery; shipping delay without notice.", "SKU-104", "Electronics", "App"),
        ("Delivery was delayed by 48 hours and support gave vague replies.", "SKU-501", "Grocery", "Online"),
    ]
    negative_other_comments = [
        ("Wireless headphones were out of stock on the shelf again.", "SKU-101", "Electronics", "In-Store"),
        ("Coffee beans out of stock and staff seemed overwhelmed at billing.", "SKU-501", "Grocery", "In-Store"),
        ("Price felt slightly steep compared to last month.", "SKU-401", "Personal Care", "App"),
    ]

    fb_rows = []
    fb_seq = 501
    for day_idx, d in enumerate(days):
        if day_idx <= 3:
            day_ratings = [5, 5, 4, 4, 5, 4, 3, 4]
        elif day_idx == 4:
            day_ratings = [4, 4, 3, 3, 2, 4, 5, 3]
        elif day_idx == 5:
            day_ratings = [4, 3, 2, 2, 1, 3, 4, 2]
        else:
            day_ratings = [4, 2, 1, 2, 1, 3, 2, 4]

        for r in day_ratings:
            if r >= 4:
                txt, pid, cat, ch = rng.choice(positive_comments)
            elif r == 3:
                txt, pid, cat, ch = rng.choice(neutral_comments)
            else:
                if rng.random() < 0.65:
                    txt, pid, cat, ch = rng.choice(negative_delivery_comments)
                else:
                    txt, pid, cat, ch = rng.choice(negative_other_comments)

            fb_rows.append(
                {
                    "feedback_id": f"FB-{d.strftime('%m%d')}-{fb_seq}",
                    "feedback_date": d.isoformat(),
                    "customer_rating": r,
                    "feedback_text": txt,
                    "product_id": pid,
                    "category": cat,
                    "channel": ch,
                    "is_synthetic_demo": True,
                }
            )
            fb_seq += 1

    fb_rows.append(
        {
            "feedback_id": f"FB-{ref_end.strftime('%m%d')}-9999",
            "feedback_date": ref_end.isoformat(),
            "customer_rating": 9,
            "feedback_text": "Corrupted rating score test row.",
            "product_id": "SKU-101",
            "category": "Electronics",
            "channel": "Online",
            "is_synthetic_demo": True,
        }
    )
    feedback_df = pd.DataFrame(fb_rows)

    paths = {
        SourceName.SALES.value: output_dir / "sales.csv",
        SourceName.INVENTORY.value: output_dir / "inventory.csv",
        SourceName.STAFFING.value: output_dir / "staffing.csv",
        SourceName.FEEDBACK.value: output_dir / "feedback.csv",
    }
    sales_df.to_csv(paths["sales"], index=False)
    inventory_df.to_csv(paths["inventory"], index=False)
    staffing_df.to_csv(paths["staffing"], index=False)
    feedback_df.to_csv(paths["feedback"], index=False)
    return paths
