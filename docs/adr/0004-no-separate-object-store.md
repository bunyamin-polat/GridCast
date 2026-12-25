# 4. No separate object store on the local computer

Status: accepted, 25 December 2026

**Decision:** MLflow keeps model files in a Docker volume. We do not run MinIO.

**Why:** the plan was to use MinIO, a local copy of Amazon S3. Its open-source repository was archived in April 2026, so it gets no more fixes. For one user and small model files, a volume is enough.

**Other option:** RustFS, which MLflow uses in its own example. The version used there is still an alpha release.

**Cost:** we do not practise S3 locally. When we move to AWS, real S3 replaces the volume by changing one MLflow setting, `--artifacts-destination`.
