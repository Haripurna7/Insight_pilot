
from pathlib import Path
import kagglehub

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DATASET_DIR = PROJECT_ROOT / "data" / "raw" / "olist"

DATASET_DIR.mkdir(parents=True, exist_ok=True)

print("Downloading Olist Brazilian E-Commerce dataset...")
print(f"Destination: {DATASET_DIR}")

downloaded_path = kagglehub.dataset_download(
    "olistbr/brazilian-ecommerce",
    output_dir=str(DATASET_DIR)
)

print("\nDownload completed.")
print(f"KaggleHub returned: {downloaded_path}")

csv_files = sorted(DATASET_DIR.rglob("*.csv"))

print(f"\nCSV files found: {len(csv_files)}")

for file in csv_files:
    print(f"{file.name} | {file.stat().st_size / (1024 * 1024):.2f} MB")

if not csv_files:
    raise RuntimeError(
        "Download finished, but no CSV files were found. "
        "Check the KaggleHub output and dataset structure."
    )

print("\nDataset verification successful.")
