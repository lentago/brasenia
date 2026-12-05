"""Home producer: Home Assistant's states into the home, weather, shopping and homework panes.

Reads Home Assistant's REST API with a long-lived token (a systemd credential
on pub, never in git or on the share) and keeps its resting panes on the bus:
``<webroot>/viewport/panes/home/`` (alarm, people, doors and locks, water,
climate), ``<webroot>/viewport/panes/weather/`` (now, the next day by the
hour, the week) and ``<webroot>/viewport/panes/shopping/`` (the open items on
the household's shopping list) for the compositor to rank (brasenia#86), plus,
when a homework list is named, ``<webroot>/viewport/panes/homework/`` (a
kid-facing checklist that shows progress), whose items the Roku remote can
tick through pub-signals (ADR-0025). Stdlib only,
Python 3.11+.
"""
