# 5. Several regions in one system

Status: accepted, 25 December 2026

**Decision:** the system can forecast more than one region. Each region has its own settings file, model, folders and rows in the database. Code, tests, API, Docker image and schedule are shared. New York State is the first region, and the city of Zurich is planned next.

**Why:** a second region with different data shows whether the design is general. It also makes a comparison possible: a large grid with fresh data and a city with late data.

**How:**

- `configs/base.yaml` holds what all regions share. `configs/regions/<key>.yaml` holds the rest.
- The database tables have a `region` column. Old rows became `new_york` rows.
- Each region has its own model in MLflow, such as `gridcast-new-york`.

**Other option:** one copy of the project per region. That is simpler at first, but every fix has to be made twice.

**Cost:** one more setting to pass around, and a mistake in shared code now affects all regions.
