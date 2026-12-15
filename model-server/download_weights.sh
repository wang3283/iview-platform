#!/usr/bin/env bash
# Download the model weights into the installed model service.
#
#   bash download_weights.sh [install-folder] [zenodo-record]
#
# The iView organelle and cell-wall weights come from Zenodo
# (doi:10.5281/zenodo.25184360) and are checked against the record's SHA256SUMS.
# SAM 2.1 weights come from the official release.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET="${1:-$HERE/X-AnyLabeling-Server}"
RECORD="${2:-25184360}"
BASE="https://zenodo.org/records/$RECORD/files"

mkdir -p "$TARGET/weights/iview" "$TARGET/weights/sam2"
cd "$TARGET/weights/iview"
curl -fL -o SHA256SUMS "$BASE/SHA256SUMS?download=1"
for name in organelle7_yolo26m_1280.pt cell_wall_yolo26m_1280.pt; do
  [ -f "$name" ] || curl -fL -o "$name" "$BASE/$name?download=1"
done
if command -v sha256sum >/dev/null; then sha256sum -c SHA256SUMS; else shasum -a 256 -c SHA256SUMS; fi

SAM2_BASE="https://dl.fbaipublicfiles.com/segment_anything_2/092824"
for f in sam2.1_hiera_tiny.pt sam2.1_hiera_base_plus.pt; do
  [ -f "$TARGET/weights/sam2/$f" ] || curl -fL -o "$TARGET/weights/sam2/$f" "$SAM2_BASE/$f"
done
echo "Weights are in $TARGET/weights"
