"""Aggregate PLFS 2023-24 first-visit earnings. See research/stage5/calibrate.py.

Source: https://microdata.gov.in/NADA/index.php/catalog/213
No person records or individual salary adjustments.
"""

from typing import Any

_GROUPS: dict[str, dict[str, Any]] = {
    "122": {
        "occupation": "Sales, marketing and development managers",
        "sample_size": 348,
        "monthly_p25_inr": 25000,
        "monthly_median_inr": 35000,
        "monthly_p75_inr": 50000,
    },
    "214": {
        "occupation": "Engineering professionals excluding electrical engineering",
        "sample_size": 436,
        "monthly_p25_inr": 28000,
        "monthly_median_inr": 38000,
        "monthly_p75_inr": 55000,
    },
    "216": {
        "occupation": "Architects, planners, surveyors and designers",
        "sample_size": 129,
        "monthly_p25_inr": 22000,
        "monthly_median_inr": 30000,
        "monthly_p75_inr": 45000,
    },
    "241": {
        "occupation": "Finance professionals",
        "sample_size": 728,
        "monthly_p25_inr": 15000,
        "monthly_median_inr": 23500,
        "monthly_p75_inr": 35000,
    },
    "242": {
        "occupation": "Administration professionals",
        "sample_size": 164,
        "monthly_p25_inr": 25000,
        "monthly_median_inr": 32500,
        "monthly_p75_inr": 45000,
    },
    "243": {
        "occupation": "Sales, marketing and public relations professionals",
        "sample_size": 340,
        "monthly_p25_inr": 16000,
        "monthly_median_inr": 22000,
        "monthly_p75_inr": 30000,
    },
    "251": {
        "occupation": "Software and application developers and analysts",
        "sample_size": 1039,
        "monthly_p25_inr": 38400,
        "monthly_median_inr": 48000,
        "monthly_p75_inr": 65000,
    },
}

# Exact catalog title -> (NCO 2015 group, indirect match).
_ROLES = {
    "Software Engineer": ("251", False),
    "Product Manager": ("122", True),
    "UX/UI Designer": ("216", True),
    "Machine Learning Engineer": ("251", True),
    "Financial Analyst": ("241", False),
    "Management Consultant": ("242", False),
    "Digital Marketing Manager": ("243", True),
    "Mobile App Developer": ("251", False),
    "Biomedical Engineer": ("214", True),
    "Full Stack Developer": ("251", False),
    "Robotics Engineer": ("214", True),
}


def india_reference(title: str) -> dict[str, Any] | None:
    match = _ROLES.get(title)
    if match is None:
        return None
    code, proxy = match
    return {"nco": code, "proxy": proxy, **_GROUPS[code]}
