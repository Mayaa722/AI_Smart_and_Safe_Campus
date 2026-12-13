# Smart Campus — Crowd & Violence Detection

Final deployment package for the **Crowd & Violence Detection** module of the AI Smart and Safe Campus project.

## Folder Structure

- **`Papers/`** — All 5 reference research papers (PDFs), `REFERENCES.bib`, and analysis/comparison PDFs (`RESEARCH_GAPS_AND_CONTRIBUTIONS.pdf`, `RESULTS_VS_PUBLISHED_PAPERS.pdf`, `OLD_CODE_VS_NEW_CODE.pdf`).
- **`Models/`** — Final production model checkpoints + `MODEL_COMPARISON.pdf`, `MODEL_USER_GUIDE.pdf`, and `ALL_SAVED_MODELS.csv`:
  - **`FGN_VICREG_RUCF101/expC_ssl_rucf101_finetune_best.pth`** — Primary Violence Classifier (**Exp C — FGN + R-UCF101 VICReg SSL**; 80.75% RWF-2000 Test Acc, 0.8889 ROC-AUC, 0.8413 zero-shot RLVS-399 AUC, ~9.2 ms GPU latency).
  - **`YOLO_PERSON_DETECTION/yolov8n_spatial_gate_ultralytics2023_104fps.pt`** — Stage-1 Crowd Counter & Spatial Person Gate (**YOLOv8n**).
- **`Final_Notebook/`** — Final executed research notebooks (`.ipynb`) and offline HTML reports (`.html`).
- **`Clean_Results/`** — Verified fresh-evaluation CSVs, plain-English Excel workbook (`Smart_Campus_Crowd_And_Violence_Simple_Readable.xlsx`), and high-resolution charts (`Charts/`).

## Production Models Summary

| Model | Role | Path | Key Metrics |
|---|---|---|---|
| **Exp C — FGN + R-UCF101 SSL** | Stage-2 Violence Classifier (Primary) | `Models/FGN_VICREG_RUCF101/expC_ssl_rucf101_finetune_best.pth` | 80.75% Acc, 0.8889 RWF AUC, 0.8413 RLVS AUC, ~9.2 ms |
| **YOLOv8n Person Detector** | Stage-1 Crowd Counter & Spatial Gate | `Models/YOLO_PERSON_DETECTION/yolov8n_spatial_gate_ultralytics2023_104fps.pt` | 3.16M params, 6.25 MB, real-time person detection |
