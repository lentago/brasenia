"""Home producer: Home Assistant's states into the home, weather and shopping panes.

Reads Home Assistant's REST API with a long-lived token (a systemd credential
on pub, never in git or on the share) and keeps three resting panes on the bus:
``<webroot>/viewport/panes/home/`` (alarm, people, doors and locks, water,
climate), ``<webroot>/viewport/panes/weather/`` (now, the next day by the
hour, the week) and ``<webroot>/viewport/panes/shopping/`` (the open items on
the household's shopping list) for the compositor to rank (brasenia#86). Stdlib only,
Python 3.11+.
"""
