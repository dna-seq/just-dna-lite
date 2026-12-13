"""Where a sample's PRS results live on disk, shared by the web UI (writer) and the report (reader).

Kept free of heavy imports: the web UI's compute workers import it, and `report_logic` runs module
discovery when it is imported.
"""

#: The PRS checkpoint beside each sample's normalized parquet (`webui.prs_checkpoint` writes it).
PRS_CHECKPOINT_FILENAME = "prs_results.json"
