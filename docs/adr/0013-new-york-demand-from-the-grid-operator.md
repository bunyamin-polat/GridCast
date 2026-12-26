# 13. New York demand from the grid operator

Status: accepted, 26 December 2026

**Decision:** the demand of New York comes from the grid operator NYISO, no longer from the energy agency EIA. We also keep the demand of each of the 11 zones of the state's grid.

**Why:**

- **It is on time.** NYISO publishes an hour less than one hour after it ends. The EIA file for the day before appeared at 10:45 on 24 December 2026, and on 25 December it was still missing at 11:05. Our forecast is made at 10:00. For 97% of the 2,125 days since March 2021, the NYISO file was complete before 10:00 on the next day. On the other 58 days it was written later, because it was late or corrected. Then the missing hours are filled with the day before.
- **It has the zones.** The next step is a model that forecasts every zone.
- **It is smaller.** All months since 2021 are about 14 MB, together with the operator's forecasts. The EIA files are about 530 MB.

**Are the numbers the same?** Yes. From March 2021 to December 2025, the 11 zones add up to the EIA value, with an average difference of 0.3 MWh per hour. Only two hours differ by more than 100 MWh. NYISO has no missing hours.

**The operator's own forecast** comes from NYISO now too. It is the same as the EIA column in every hour we checked. In all 58 months from 2021 to 2025, the file was published between 07:05 and 08:25 on the day before. So it is known at 10:00, although we wrote before that it is published later. We still do not use it as a model input, only to compare.

**Cost:** NYISO does not give an open licence for its website, while EIA data is free of any rights. We name the source and show numbers that EIA publishes as well. The code for EIA stays as a way back, but it is not ready to use: it has no zones, it needs the second forecast at 10:50 again, and it still asks for the file of the next half-year on 30 June and 31 December.
