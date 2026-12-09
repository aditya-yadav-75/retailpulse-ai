# RETAILPULSE AI — Data Dictionary & KPI Formulas

## 1. Operational Datasets

### 1.1 Sales (`sales.csv`)
| Column | Type | Validation Rule |
| :--- | :--- | :--- |
| `transaction_id` | string | Required, non-null, unique (duplicates rejected) |
| `transaction_date` | date | Required, valid parseable date |
| `product_id` | string | Required |
| `product_name` | string | Required |
| `category` | string | Product category |
| `quantity` | int | Required, `> 0` |
| `unit_price` | float | Required, `>= 0` |
| `discount` | float | Required, `>= 0` |
| `total_amount` | float | Required, `>= 0`, must match `quantity * unit_price - discount` within `±0.05` |
| `payment_method` | string | Card, UPI, Cash, Wallet, etc. |

### 1.2 Inventory (`inventory.csv`)
| Column | Type | Validation Rule |
| :--- | :--- | :--- |
| `product_id` | string | Required, unique |
| `product_name` | string | Required |
| `category` | string | Product category |
| `available_stock` | int | Required, `>= 0` (missing stock is rejected, never treated as 0) |
| `reorder_level` | int | Required, `>= 0` |
| `maximum_stock` | int | Required, `> 0` |
| `unit_cost` | float | Required, `>= 0` |
| `last_updated` | datetime | Required, checked against `stale_threshold_hours` |

### 1.3 Workforce (`staffing.csv`)
| Column | Type | Validation Rule |
| :--- | :--- | :--- |
| `employee_id` | string | Required; unique per `(employee_id, scheduled_date, shift)` |
| `employee_name` | string | Required |
| `department` | string | Required |
| `shift` | string | Morning, Afternoon, Evening |
| `scheduled_date` | date | Required, valid date |
| `attendance_status` | string | `Present`, `Absent`, `Late`, `Half-Day`, `Unknown` (Unknown is never counted as Absent) |
| `check_in` / `check_out` | string | Optional shift timestamps |
| `hours_worked` | float | Numeric between `0` and `24` |

### 1.4 Customer Feedback (`feedback.csv`)
| Column | Type | Validation Rule |
| :--- | :--- | :--- |
| `feedback_id` | string | Required, unique |
| `feedback_date` | date | Required, valid date |
| `customer_rating` | float/int | Required, `1 <= rating <= 5` |
| `feedback_text` | string | Required; treated as untrusted data for AI prompt safety |
| `product_id` | string | Referenced SKU |
| `category` | string | Product category |
| `channel` | string | In-Store, Online, App |

## 2. Programmatic KPI Formulas

- **Total Revenue**: $\sum \text{total\_amount}$ across validated transactions on `reporting_date`.
- **Total Units Sold**: $\sum \text{quantity}$ across validated transactions on `reporting_date`.
- **Total Transactions**: Count of unique validated `transaction_id` on `reporting_date`.
- **Average Transaction Value (ATV)**: $\frac{\text{Total Revenue}}{\text{Total Transactions}}$ (returns `null` if denominator is 0).
- **Average Selling Price (ASP)**: $\frac{\text{Total Revenue}}{\text{Total Units Sold}}$ (returns `null` if denominator is 0).
- **Revenue Growth (%)**: $\frac{\text{Current Revenue} - \text{Previous Revenue}}{\text{Previous Revenue}} \times 100$ (computed only when valid previous-period revenue $> 0$).
- **Low-Stock Alert**: `0 < available_stock <= reorder_level`.
- **Out-of-Stock Alert**: `available_stock == 0`.
- **Attendance (%)**: $\frac{\text{Present Employees}}{\text{Scheduled Employees}} \times 100$.
- **Average Customer Rating**: Arithmetic mean of validated `customer_rating` on `reporting_date`.
- **Negative Feedback (%)**: $\frac{\text{Negative Feedback Count}}{\text{Total Feedback Count}} \times 100$.
