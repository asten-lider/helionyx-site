# Paid order watchdog (manual VPS deployment)

Independent safeguard. Every 10 minutes it reads the production order DB in **SQLite read-only mode** and sends a Telegram alert for every `paid` order that has not been acknowledged; it repeats once an hour until acknowledgement. It does NOT alter the order, payment, CDEK, or existing notification pipeline. It is independent of `order_notifications.sent_at` (which only means Telegram accepted a message, not that an employee noticed it).

## Install on hanna (root)

Copy `tools/paid-order-watchdog.py` to `/opt/helionyx-order-watchdog.py` (do not overwrite app.py). The service reads the existing `/etc/helionyx-api.env`; NEVER print or share its tokens. Setup units:

```ini
# /etc/systemd/system/helionyx-order-watch.service
[Unit]
Description=HELIONYX independent paid order watchdog
After=network-online.target
Wants=network-online.target
[Service]
Type=oneshot
EnvironmentFile=/etc/helionyx-api.env
ExecStart=/usr/bin/python3 /opt/helionyx-order-watchdog.py
```

```ini
# /etc/systemd/system/helionyx-order-watch.timer
[Unit]
Description=Check HELIONYX paid orders every 10 minutes
[Timer]
OnBootSec=2min
OnUnitActiveSec=10min
AccuracySec=1min
Persistent=true
Unit=helionyx-order-watch.service
[Install]
WantedBy=timers.target
```

```bash
systemctl daemon-reload
systemctl enable --now helionyx-order-watch.timer
systemctl start helionyx-order-watch.service
journalctl -u helionyx-order-watch.service -n 20 --no-pager
```

Acknowledge only after an employee actually takes responsibility for the order:
```bash
python3 /opt/helionyx-order-watchdog.py --ack HNX-20261205-C785A7825DF0
```

This acknowledgment is independent of fulfillment; it silences reminders but **does not mark shipped/paid/fulfilled**. Test Telegram without changing DB:
```bash
set -a; . /etc/helionyx-api.env; set +a
python3 /opt/helionyx-order-watchdog.py --test
```

The script only logs order IDs, counts and send successes. No customer names, contacts or Telegram credentials appear in the messages or logs. Alert state in `/var/lib/helionyx/order-watch-state.json`, chmod 0600. For urgent reliability, add a secondary channel such as email/SMS and monitor timer failures independently. A confirmed Telegram HTTP 200 is still not proof a human has read an alert.
