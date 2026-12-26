# 18. Ray for the search of better settings

Status: accepted, 26 December 2026

**Decision:** `make search` tries many settings of one model with Ray, several at the same time. The same file also runs in the Kubernetes cluster: `make cluster-search` starts a RayJob with KubeRay. Everything else, such as the daily jobs and the training, stays without Ray.

**Why:** one trial of the model for all zones takes about a minute, and a search needs many trials. They do not depend on each other, so they can run side by side.

**What we measured** (the same 5 trials on a laptop with 10 cores):

| How | Time |
|---|---|
| One after the other, each with all 10 cores | 360 s |
| 2 at the same time, with 5 cores each | 250 s |
| 5 at the same time, with 2 cores each | 238 s |

The errors are the same in all three cases. Ray saves about a third of the time here, not more, because XGBoost already uses several cores by itself. The real gain comes with more computers, and we only have one.

**What the search found:** nothing better. We tried 11 other settings for the model of all zones in 412 seconds. The best ones have the same error as the settings we already had (435.5 MWh), the worst 451.5. So better settings are not where the next gain is.

**In the cluster:** KubeRay started the pods, ran 3 trials in 93 seconds and removed the pods again. This is a small search on purpose. Ray itself needs about 1.2 GB before the first trial starts, and each trial about 0.7 GB more. Two larger attempts showed the limit of a computer that gives 8 GB to Docker:

- With too little memory for the first pod, Ray stopped its own job.
- With two trials and the API in the same cluster, the memory ran out and the cluster no longer answered. We stopped it. The services in Docker Compose kept running.

So `make cluster-search` runs one trial at a time, does not need the API in the cluster, and its pods are the first to stop when memory runs out.

**Rules:**

- The search only shows results. A person changes the settings in `configs/`, and the new model still has to pass the quality gate on new days.
- Every search uses the 2025 validation period again. The more we try, the more the best result is luck.
- Ray is not in the normal image. It has its own group of packages and its own image.

**Other option:** the parallel tools of Python itself are enough for one computer. We chose Ray to learn how the same code moves to a cluster.
