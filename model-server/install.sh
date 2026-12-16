#!/usr/bin/env bash
# Install the iView model service: X-AnyLabeling-Server at a pinned commit plus the
# iView models and settings in overlay/.
#
#   bash install.sh [target-folder]        (default: ./X-AnyLabeling-Server)
#
# Then download the weights (see README.md) and start the service with run.sh.
set -euo pipefail

UPSTREAM_URL="https://github.com/CVHub520/X-AnyLabeling-Server.git"
UPSTREAM_COMMIT="754887f8bc5632fec3f157972d3543724232faee"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TARGET="${1:-$HERE/X-AnyLabeling-Server}"

if [ ! -d "$TARGET/.git" ]; then
  git clone "$UPSTREAM_URL" "$TARGET"
fi
git -C "$TARGET" fetch --quiet origin "$UPSTREAM_COMMIT" || true
git -C "$TARGET" checkout --quiet "$UPSTREAM_COMMIT"

# iView models, configurations and the patched prediction endpoint
cp -R "$HERE/overlay/." "$TARGET/"
mkdir -p "$TARGET/weights/iview" "$TARGET/weights/sam2" "$TARGET/weights/sam3"

# Upstream SAM 2 loader reads .type from the device string when no CUDA GPU is present
python - "$TARGET/app/models/segment_anything_2.py" <<'PYEOF'
import sys
path = sys.argv[1]
text = open(path, encoding="utf-8").read()
text = text.replace('elif device.type == "mps":', 'elif self.device.type == "mps":')
open(path, "w", encoding="utf-8").write(text)
PYEOF

python -m pip install -e "$TARGET[ultralytics]"
python -m pip install "hydra-core>=1.3.2" "iopath>=0.1.10"

echo "Installed into $TARGET"
echo "Next: download the model weights (README.md), then: bash run.sh $TARGET"
