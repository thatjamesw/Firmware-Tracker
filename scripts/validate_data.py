"""Run offline validation against the checked-out device data."""

from domain.models import list_tracked_devices
from infrastructure.validation import DATA_FILE, parse_data


if __name__ == "__main__":
    data = parse_data(DATA_FILE.read_bytes())
    print(f"Validated {len(list_tracked_devices(data))} tracked devices.")
