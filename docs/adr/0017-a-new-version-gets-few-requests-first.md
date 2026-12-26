# 17. A new version gets few requests first

Status: accepted, 26 December 2026

**Decision:** `make canary` starts one pod with the new version next to the old pods in the cluster. For one minute it gets a part of the requests, about one third. Then the numbers of both versions are compared. The new version only replaces the old one when it has at most one percentage point more errors and takes at most 1.5 times as long. Otherwise it is removed.

**Why:** the health checks only notice a version that does not start. A version can also start well and then give wrong or slow answers. This way only some requests are affected, and only for a short time.

**What we measured:**

| New version | Answers | Errors | Average time | Decision |
|---|---|---|---|---|
| Good | 711 | 0% | 6 ms (old: 7 ms) | It replaces the old one |
| It cannot find MLflow, so it has no model | 148 | 10% | 2,738 ms (old: 6 ms) | The old version stays |

The second version passed every health check. Only the comparison found the problem.

**How it differs from the shadow** ([decision 16](0016-a-model-in-the-background.md)): the shadow tests a **model**. Nobody sees its forecasts, and it takes weeks. The canary tests a new version of the **program**. Real requests get its answers, and it takes a minute.

**Limits:**

- There are no real visitors yet, so the command makes the requests itself.
- The part of the requests follows from the number of pods. A smaller part would need a gateway in front of the pods.
- One minute does not show slow problems, such as a program that needs more and more memory.
