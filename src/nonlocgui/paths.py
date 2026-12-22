"""Resources are installed next to this module in wheels and portable builds."""

from pathlib import Path

RESOURCES = Path(__file__).resolve().with_name("resources")
