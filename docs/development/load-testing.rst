Load testing
============

``loadtests/locustfile.py`` drives the JSON API. Start the server with accounts on, then run locust against it:

.. code-block:: bash

   python3 main.py --port 8132 --auth admin:change-me-please --data /tmp/load_data
   python3 -m locust -f loadtests/locustfile.py --headless -u 10 -r 5 -t 20s --host http://localhost:8132

``LOAD_USER`` and ``LOAD_PASSWORD`` override the credentials.

To run it in Docker instead, use ``.dev/scripts/loadtest.sh`` (``--headless 10 15s`` for a headless run).

Multiple users and mentions
---------------------------

``LOAD_USERS=4`` makes the admin create accounts ``lt1`` to ``lt4`` at the start of the test. Each simulated user logs in
as one of them. Users comment on a shared public sigil (``loadtest-mentions``) and mention the next account. They then
check that account's notifications and mark them read. Mentions need ``LOAD_USERS`` of 2 or more.
