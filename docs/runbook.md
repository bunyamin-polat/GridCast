# What to do when an alert arrives

Start with the dashboard: http://localhost:3000/d/gridcast. The box "Problems" often already shows the reason.

| Alert | It means | What to do |
|---|---|---|
| **No forecast for tomorrow** | It is after 11:00 local time and nothing is stored | Look at http://localhost:4200 for a failed job. Run `make forecast REGION=...` |
| **The model often fails** | "Same hour in an earlier week" replaced the model on more than 2 days in a week | Read the reason under "Problems". Usually the weather service or MLflow cannot be reached |
| **The forecasts are worse than usual** | The error of the last 7 known days is more than 1.5 times the expected one | Look at the charts. "Too high or too low?" shows the direction. One extreme or special day is normal. If it goes on, run `make retrain REGION=...` |
| **Demand data is late** | The newest demand is 3 days later than normal | Nothing is broken on our side. Forecasts go on, but get worse. Check the website of the source |
| **A job failed** | A job stopped with an error, after Prefect tried again | Read the reason under "Problems", then run the same job by hand |
| **The API does not answer** | No answer for 10 minutes | Normal after `make stop`. Otherwise run `make start` |
| **A new model waits for your decision** | A new model was at least as good as the one in use | Look at the results in MLflow. `recent_difference` shows how much better it is: when the range from `low` to `high` includes zero, it is a tie. Then run `make promote REGION=...` or do nothing |

You get one reminder per day while a problem lasts, and a message when it is solved.

**A new model is worse than expected?** Run `make rollback REGION=...`. It also forecasts tomorrow again. The API uses the old model within about a minute.

## Backups

Forecasts, models and raw data only exist on this computer. The sources change old values and do not keep old weather forecasts forever, so they cannot be made again.

1. Set `BACKUP_DIR` in `.env` to a folder on another disk or in a cloud drive. A backup on the same disk does not help when the disk breaks. Write the full path in quotes: `BACKUP_DIR="/Volumes/My Disk/gridcast"`.
2. Run `make backup` once a week, and always before a big change. It takes a few seconds, and nothing has to stop. Raw files are only copied once.
3. Run `make check-backup` from time to time. It restores the newest backup into temporary containers, counts the rows and loads the models in use.

**On a new computer:** clone the repository, copy your `.env`, run `make up` and then `make restore`. Then run `make data` for both regions, because an older backup may not have every table that a newer version needs. After that, `make start` runs everything as before. On a computer that already has forecasts, `make restore` stops, unless you add `REPLACE=yes`.

A backup does not contain `.env`. Keep your passwords in a password manager.

## Alerts on your phone

1. In Telegram, write `/newbot` to @BotFather and follow the steps.
2. Paste the token in `.env` after `TELEGRAM_BOT_TOKEN=`. Never share it.
3. Open your new bot and write any message to it.
4. Run `make telegram`. You should get a test message.

To see real alerts without breaking anything, run `make drill`. It adds a made-up region where everything goes wrong. After about 12 minutes you should have four messages. Run `make drill-end` afterwards.

Alerts are sent by this computer. When it is off or asleep, no alert arrives.

## Why these limits

We checked them on 2025:

- **Error of 7 days:** a limit of 1.3 times the expected error would have been passed 9 to 10 times per region in one year, 1.5 only 3 times.
- **Error of 28 days:** it never passed 1.3 times. If it does, or if the simple forecast is better, a new model competes on its own. You still decide whether it is used.
