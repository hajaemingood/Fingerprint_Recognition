# Full-population verification reference

`reference-lr150.csv` covers the 93 cells of the 979ea897 DLL with the 60-step FVC2002 adapter trained at 0.0015. Input and template digests are shared with the previous release. Score digests, operating points and error counts come from the frozen candidate's direct full-population evaluations in `log/fvc-lr-refinement/official/02-fixed150-cells.csv`. The verifier selects the older reference when checking the byte-identical rollback DLL.

`reference.csv` covers 93 cells of the released 9294c8d4 DLL. The input digests come from the official clean manifest and five noise manifests. The template digests come from the reflection study's final template and two sensor-regression receipts. The scores are the `candidate` column in its three verified `*-final-pairs.csv.gz` archives. The installed deployment's `cells.csv` supplies the operating points and EERs.

For each cell, order captures by finger 101–110 then shot 1–8. Hash the concatenated lowercase ASCII SHA-256 strings (no separators) for the 80 TIFF files and separately for the 80 template blobs. For scores, visit all index pairs i < j in lexicographic order and hash their 3,160 unsigned 16-bit little-endian KISA scores (0–1000). This compact reference allows a source-only build to verify every comparison.
