# iView model service

The AI features of iView (whole-image organelle and cell-wall segmentation, interactive
SAM 2 segmentation, serial-section segmentation) run on a separate model service based on
[X-AnyLabeling-Server](https://github.com/CVHub520/X-AnyLabeling-Server) (AGPL-3.0).
This folder contains only what iView adds; `install.sh` fetches upstream at a pinned commit
and copies these files in.

| Path in `overlay/` | Purpose |
|---|---|
| `app/models/emview_yolo26_em.py` | `organelle7_instance` (7-class organelle instance segmentation) and `cell_wall_semantic` (cell-wall segmentation, multi-size inference) |
| `app/models/emview_sam2_variants.py` | SAM 2.1 Hiera Tiny / Small / Base+ / Large; one object per prompt |
| `app/models/emview_micro_sam.py` | micro-SAM `vit_b_em_organelles` (optional; needs the `micro_sam` package) |
| `app/api/predict.py` | upstream endpoint, changed to return HTTP error codes with the error message |
| `configs/` | enabled models, server settings and one YAML file per model |

## Install (Linux, NVIDIA GPU, Python 3.10+)

    bash install.sh                                   # clones upstream into ./X-AnyLabeling-Server
    bash download_weights.sh                          # iView weights (Zenodo) + SAM 2.1 weights
    XANYLABELING_API_KEY=<same as EMVIEW_XAL_API_KEY> bash run.sh

The service listens on port 8008 (set `XAL_HOST` and `XAL_PORT` to change this). The iView
back end reaches it through `XAL_URL` and authenticates with `EMVIEW_XAL_API_KEY`.

Without an NVIDIA GPU (for example on macOS), change `device: "cuda:0"` to `device: "cpu"` in
`X-AnyLabeling-Server/configs/auto_labeling/*.yaml` after `install.sh`. Inference then runs
on the CPU, more slowly.

Optional models:

* **micro-SAM**: `conda install -c conda-forge micro_sam`. Without it the model is skipped.
* **SAM 3**: install its dependencies with `pip install -e "X-AnyLabeling-Server[sam3]"`
  (needs PyTorch 2.7 or later), request access to the weights from the SAM 3 release, place
  `sam3.pt` in `weights/sam3/`, and add `segment_anything_3` to `configs/models.yaml`
  (it is listed there by default; without the weights it fails to load and is skipped).

With Docker, `docker compose --profile gpu up -d --build` in the repository root builds and
starts this service; weights go into the `xal_weights` volume.

After publishing a newly trained model from the web interface, restart the model service
so that it loads the new weights.
